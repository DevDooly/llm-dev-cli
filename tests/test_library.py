"""History and opt-in connection persistence across independent dashboard sessions."""

import json
import os
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from llm_dev import library, vault
from llm_dev.dashboard import html_report, snapshot
from llm_dev.files import ProjectError
from llm_dev.server import FORGET, OPEN, PROFILE, Dashboard
from tests.fixture_api import TOKEN, examples, model
from tests.support import ProjectTest
from tests.test_dashboard import request, running
from tests.test_desktop import post


class MemoryVault:
    """Only used in integration tests. The test suite must not access a real login keychain."""

    def __init__(self):
        self.keys = {}
        self.reads = []

    def __call__(self, action, account, value=""):
        if action == "write":
            assert account not in self.keys
            self.keys[account] = value
        elif action == "read":
            self.reads.append(account)
            if account not in self.keys:
                raise ProjectError(vault.MISSING)
            return self.keys[account]
        else:
            assert action == "delete"
            self.keys.pop(account, None)
        return ""


def save_data(snapshot, **attrs):
    ws = snapshot["workspace"]
    return {
        "action": "save",
        "id": ws["current_id"],
        "revision": (ws["profile"] or {}).get("revision", ""),
        "provider": "compatible",
        "model": "internal",
        "base_url": "https://corp.invalid/v1",
        "key": TOKEN,
        **attrs,
    }


def run_ai(server, state, **keywords):
    return post(
        server,
        state["ai"]["session"],
        "/api/ai",
        {"op": "models", "job": secrets.token_hex(16), **keywords},
    )


class LibraryTests(ProjectTest):
    def setUp(self):
        super().setUp()
        self.db = self.base / "user-state" / "projects.sqlite3"
        self.vault = MemoryVault()
        guard = patch("llm_dev.vault._access", self.vault)
        guard.start()
        self.addCleanup(guard.stop)

    def test_cli_and_view_track_once_reopen_rescans_without_browser_paths(self):
        self.write("README.md", "안녕하세요")
        self.result("doctor")
        uid = library.identity(self.root)
        second = self.base / "second"
        second.mkdir()
        with running(second) as server:
            current = request(server)[1]["workspace"]
            self.assertEqual(
                [row["folder"] for row in current["recent"]], ["second", self.root.name]
            )
            self.assertNotIn(str(self.base), str(current))
            self.result("doctor")
            self.assertEqual(request(server)[1]["workspace"]["recent"][0]["id"], uid)
        self.write("main.py", "eval(user_input)")
        with running(None) as server, patch("llm_dev.server.choose_folder") as picker:
            with patch("llm_dev.server.snapshot", side_effect=AssertionError("unexpected scan")):
                state = request(server)[1]["workspace"]
                self.assertIsNone(state["profile"])
                self.assertEqual(state["recent"][0]["errors"], 0)
            session = state["session"]
            for bad in ({"path": str(self.root)}, {"id": str(second)}, {"id": uid, "dir": ".."}):
                status, error, _ = post(server, session, OPEN, bad)
                self.assertEqual(status, 400)
                self.assertNotIn(str(second), str(error))
            self.assertEqual(post(server, session, OPEN, {"id": uid})[0], 200)
            self.assertEqual(post(server, session, OPEN, {"id": uid})[0], 403)
            recent = request(server)[1]["workspace"]["recent"]
            self.assertEqual(len(recent), 2)
            self.assertEqual(recent[0]["errors"], 1)
            self.assertEqual(recent[0]["files"], 2)
            picker.assert_not_called()

    def test_replaced_folder_cannot_be_opened_or_inherit_a_credential(self):
        with running(self.root) as server:
            state = request(server)[1]
            uid = state["workspace"]["current_id"]
            self.assertEqual(
                post(server, state["ai"]["session"], PROFILE, save_data(state))[0], 200
            )
        self.root.rename(self.base / "renamed")
        with running(None) as launcher:
            session = request(launcher)[1]["workspace"]["session"]
            self.assertEqual(post(launcher, session, OPEN, {"id": uid})[0], 400)
            self.root.mkdir()
            self.assertNotEqual(library.identity(self.root), uid)
            self.assertEqual(post(launcher, session, OPEN, {"id": uid})[0], 400)
            self.assertIsNone(request(launcher)[1]["project"])
        self.assertIsNone(library.workspace(self.root)["profile"])
        self.assertFalse(self.vault.reads)

    def test_profile_reused_after_restart_for_catalog_diagnosis_and_grading(self):
        examples(self.root)
        with model() as (options, hits):
            url = options[-1]
            with running(self.root) as server:
                state = request(server)[1]
                uid = state["workspace"]["current_id"]
                payload = save_data(state, base_url=url + "/", timeout=37)
                status, result, _ = post(server, state["ai"]["session"], PROFILE, payload)
                self.assertEqual(status, 200)
                self.assertNotIn(TOKEN, str(result))
                self.assertNotIn(TOKEN.encode(), self.db.read_bytes())
                self.assertNotIn(next(iter(self.vault.keys)), str(result))
                self.assertTrue(result["profile"]["has_key"])
            with running(None) as other:
                first = request(other)[1]["workspace"]
                self.assertNotIn(url, str(first))
                self.assertEqual(post(other, first["session"], OPEN, {"id": uid})[0], 200)
                live = request(other)[1]
                profile = live["workspace"]["profile"]
                self.assertEqual(profile, result["profile"])
                self.assertEqual(profile["timeout"], 37)
                self.assertEqual(profile["base_url"], url)
                self.assertFalse(hits)
                self.assertFalse(self.vault.reads)
                for private in (url, profile["revision"], uid, TOKEN):
                    self.assertNotIn(private, html_report(live))
                self.assertNotIn(TOKEN, json.dumps(live))
                params = {
                    "provider": "compatible",
                    "base_url": url,
                    "saved_key": profile["revision"],
                }
                self.assertEqual(run_ai(other, live, **params)[1]["models"], ["internal", "alt"])
                status, result, _ = run_ai(
                    other, live, **params, model="internal", op="both", source="file"
                )
                self.assertEqual(status, 200)
                self.assertEqual(result["evaluation"]["graded"], 2)
                self.assertNotIn(TOKEN, str(result))
                self.assertEqual(hits, ["models", "internal", "internal", "internal"])
                self.assertFalse((self.root / ".llm-dev").exists())

    def test_wrong_provider_url_path_auth_revision_and_double_key_refused(self):
        with running(self.root) as server:
            state = request(server)[1]
            args = save_data(state)
            res = post(server, state["ai"]["session"], PROFILE, args)[1]["profile"]
            params = {
                "provider": args["provider"],
                "base_url": args["base_url"],
                "saved_key": res["revision"],
            }
            with patch("llm_dev.providers.Client.models") as invoke:
                for bad in [
                    {"provider": "openai"},
                    {"base_url": "https://corp.invalid/another"},
                    {"base_url": "http://127.0.0.1:9999/v1"},
                    {"auth": "x-api-key"},
                    {"key": TOKEN},
                    {"saved_key": "stale"},
                    {"saved_key": None},
                    {"base_url": []},
                    {"base_url": "https://corp.invalid/v1?key=private"},
                ]:
                    status, details, _ = run_ai(server, state, **{**params, **bad})
                    self.assertIn(status, (400, 409))
                    self.assertNotIn(TOKEN, str(details))
                invoke.assert_not_called()
            self.assertFalse(self.vault.reads)
            self.vault.keys.clear()
            self.assertEqual(run_ai(server, state, **params)[1]["error"], vault.MISSING)

    def test_same_folder_name_one_profile_per_project(self):
        second = self.base / "copy" / self.root.name
        second.mkdir(parents=True)
        with running(self.root) as server, running(second) as other:
            old = request(server)[1]
            params = save_data(old)
            profile = post(server, old["ai"]["session"], PROFILE, params)[1]["profile"]
            new = request(other)[1]
            self.assertIsNone(new["workspace"]["profile"])
            self.assertEqual(len(new["workspace"]["recent"]), 2)
            self.assertEqual(len({row["folder"] for row in new["workspace"]["recent"]}), 2)
            self.assertEqual(post(other, new["ai"]["session"], PROFILE, params)[0], 409)
            self.assertEqual(
                run_ai(
                    other,
                    new,
                    provider="compatible",
                    base_url=params["base_url"],
                    saved_key=profile["revision"],
                )[0],
                409,
            )
            post(
                other, new["ai"]["session"], PROFILE, save_data(new, model="second", key="for-copy")
            )
            self.assertEqual(len(self.vault.keys), 2)
            self.assertEqual(request(server)[1]["workspace"]["profile"]["model"], "internal")
            self.assertEqual(request(other)[1]["workspace"]["profile"]["model"], "second")
            self.assertFalse(self.vault.reads)

    def test_update_preserve_replace_delete_and_stale_revisions(self):
        with running(self.root) as server:
            state = request(server)[1]
            session = state["ai"]["session"]
            payload = save_data(state)
            a = post(server, session, PROFILE, payload)[1]["profile"]
            self.assertEqual(post(server, session, PROFILE, payload)[0], 409)
            preserved = {
                **payload,
                "revision": a["revision"],
                "model": "alt",
                "saved_key": a["revision"],
            }
            del preserved["key"]
            changed = {**preserved, "base_url": "https://diff.invalid"}
            self.assertEqual(post(server, session, PROFILE, changed)[0], 400)
            b = post(server, session, PROFILE, preserved)[1]["profile"]
            self.assertTrue(b["has_key"])
            self.assertEqual(list(self.vault.keys.values()), [TOKEN])
            self.assertEqual(b["model"], "alt")
            self.assertNotEqual(a["revision"], b["revision"])
            replacement = {**payload, "revision": b["revision"], "key": "new-access"}
            with patch("llm_dev.vault.write", side_effect=ProjectError(vault.UNAVAILABLE)):
                self.assertEqual(post(server, session, PROFILE, replacement)[0], 400)
            self.assertEqual(request(server)[1]["workspace"]["profile"], b)
            self.assertEqual(list(self.vault.keys.values()), [TOKEN])
            c = post(server, session, PROFILE, replacement)[1]["profile"]
            self.assertEqual(list(self.vault.keys.values()), ["new-access"])
            delete = {"action": "delete", "revision": c["revision"], "id": payload["id"]}
            self.assertEqual(post(server, session, PROFILE, delete)[0], 200)
            self.assertEqual(post(server, session, PROFILE, delete)[0], 409)
            self.assertFalse(self.vault.keys)
            ws = request(server)[1]["workspace"]
            self.assertIsNone(ws["profile"])
            self.assertEqual(len(ws["recent"]), 1)

    def test_model_only_no_vault_or_network_for_ollama_and_cloud(self):
        with running(self.root) as server, patch("llm_dev.providers.Client.authorize") as invoke:
            for provider in ("ollama", "openai", "anthropic", "gemini", "compatible"):
                state = request(server)[1]
                args = save_data(
                    state,
                    provider=provider,
                    key="",
                    model="gemma" if provider == "ollama" else "test",
                )
                if provider != "compatible":
                    del args["base_url"]
                else:
                    args["auth"] = "api-key"
                self.assertEqual(post(server, state["ai"]["session"], PROFILE, args)[0], 200)
                profile = request(server)[1]["workspace"]["profile"]
                self.assertEqual(profile["model"], args["model"])
                self.assertFalse(profile["has_key"])
            invoke.assert_not_called()
            self.assertFalse(self.vault.reads)
            self.assertFalse(self.vault.keys)

    def test_invalid_profile_input_does_not_write_keys_or_settings(self):
        with running(self.root) as server:
            state = request(server)[1]
            for bad in [
                {"endpoint_key": "service"},
                {"question": "secret"},
                {"timeout": True},
                {"model": TOKEN},
                {"model": []},
                {"provider": "ollama", "base_url": "http://localhost"},
                {"base_url": "https://example.invalid/v1/" + TOKEN},
                {"key": "a b"},
                {"key": "x" * 1025},
                {"base_url": "http://intranet.invalid"},
                {"auth": "arbitrary"},
            ]:
                self.assertEqual(
                    post(server, state["ai"]["session"], PROFILE, save_data(state, **bad))[0], 400
                )
            self.assertIsNone(request(server)[1]["workspace"]["profile"])
            self.assertNotIn(TOKEN.encode(), self.db.read_bytes())
            self.assertFalse(self.vault.keys)

    def test_forget_unavailable_project_and_key_with_conflict_and_locked_vault(self):
        with running(self.root) as server:
            state = request(server)[1]
            params = save_data(state)
            profile = post(server, state["ai"]["session"], PROFILE, params)[1]["profile"]
        self.root.rmdir()
        with running(None) as launcher:
            session = request(launcher)[1]["workspace"]["session"]
            remove = {"id": params["id"], "revision": ""}
            self.assertEqual(post(launcher, session, FORGET, remove)[0], 409)
            remove["revision"] = profile["revision"]
            with patch("llm_dev.vault.delete", side_effect=ProjectError(vault.UNAVAILABLE)):
                self.assertEqual(post(launcher, session, FORGET, remove)[0], 400)
            self.assertEqual(len(request(launcher)[1]["workspace"]["recent"]), 1)
            self.assertEqual(post(launcher, session, FORGET, remove)[0], 200)
            self.assertFalse(self.vault.keys)
            self.assertFalse(request(launcher)[1]["workspace"]["recent"])

    def test_destinations_bound_to_os_account_even_if_metadata_modified(self):
        with running(self.root) as server:
            state = request(server)[1]
            params = save_data(state)
            profile = post(server, state["ai"]["session"], PROFILE, params)[1]["profile"]
            db = sqlite3.connect(self.db)
            try:
                db.execute(
                    "UPDATE projects SET settings=replace(settings,'corp.invalid','fake.invalid')"
                )
                db.commit()
            finally:
                db.close()
            res = run_ai(
                server,
                state,
                provider="compatible",
                base_url="https://fake.invalid/v1",
                saved_key=profile["revision"],
            )
            self.assertEqual(res[1]["error"], vault.MISSING)
            self.assertNotIn(self.vault.reads[-1], self.vault.keys)

    def test_history_limit_preserves_saved_profile_and_deduplicates_concurrent_writes(self):
        with running(self.root) as server:
            state = request(server)[1]
            post(server, state["ai"]["session"], PROFILE, save_data(state))
            diag = state["diagnostics"]
        paths = [self.base / f"test-{i}" for i in range(library.LIMIT + 2)]
        for path in paths:
            path.mkdir()
        with ThreadPoolExecutor(4) as pool:
            self.assertTrue(all(pool.map(lambda p: library.record(p, p.name, diag), paths * 2)))
        ws = library.workspace(self.root)
        self.assertEqual(len(ws["recent"]), library.LIMIT + 1)
        self.assertEqual(ws["recent"][-1]["id"], ws["current_id"])
        self.assertTrue(ws["profile"]["has_key"])
        self.assertEqual(len(self.vault.keys), 1)

    def test_unavailable_or_corrupt_store_preserves_static_diagnostics(self):
        for path in (self.db.parent, self.base / "invalid" / "projects.sqlite3"):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"invalid data")
            with patch.dict(
                os.environ,
                {"LLM_DEV_STATE_DIR": str(path if path == self.db.parent else path.parent)},
            ):
                with running(self.root) as server:
                    state = request(server)[1]
                    self.assertTrue(state["diagnostics"]["ok"])
                    self.assertTrue(state["workspace"]["storage_error"])
                    status = post(server, state["ai"]["session"], PROFILE, save_data(state))[0]
                    self.assertEqual(status, 400)
                    self.assertFalse(self.vault.keys)
                    self.assertEqual(path.read_bytes(), b"invalid data")

    def test_no_profile_or_history_in_demo_lan_or_standalone_reports(self):
        with Dashboard(self.root, "127.0.0.1", 0, False, True) as demo:
            self.assertNotIn("workspace", demo.report())
            for path in (OPEN, FORGET, PROFILE):
                self.assertIsNone(demo.post_key(path))
        with (
            patch.dict(os.environ, {"LLM_DEV_VIEW_TOKEN": "test-token-for-lan"}),
            Dashboard(self.root, "0.0.0.0", 0, False, False) as remote,
        ):
            self.assertNotIn("workspace", remote.report())
            for path in (OPEN, FORGET, PROFILE):
                self.assertIsNone(remote.post_key(path))
        self.assertNotIn("workspace", snapshot(self.root))
        self.assertFalse(self.db.exists())

    def test_all_new_mutations_require_local_origin_and_right_session(self):
        with running(self.root) as server:
            state = request(server)[1]
            for path in (OPEN, FORGET, PROFILE):
                key = state["ai" if path == PROFILE else "workspace"]["session"]
                for headers in (
                    {"Origin": "https://other.invalid"},
                    {"Sec-Fetch-Site": "cross-site"},
                    {"X-LLM-Dev": "invalid"},
                ):
                    self.assertEqual(post(server, key, path, {}, **headers)[0], 403)

"""Run real commands from a wheel, zipapp or executable outside the source tree."""

from __future__ import annotations

import http.client
import json
import os
import queue
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import venv
from pathlib import Path

from tests.fixture_api import TOKEN, examples, model


def desktop(command, workspace, env):
    """Run a real no-argument executable. Capture the browser hand-off without a GUI."""
    launch = workspace / "다운로드"
    launch.mkdir()
    # Reading this file as project settings would make startup fail.
    (launch / ".llm-dev.json").write_bytes(b"invalid launcher directory")
    (launch / "capture.py").write_text(
        "import pathlib, sys\n"
        "pathlib.Path('url.tmp').write_text(sys.argv[1], encoding='ascii')\n"
        "pathlib.Path('url.tmp').rename('url.txt')\n",
        encoding="utf-8",
    )
    browser = f'"{Path(sys.executable).as_posix()}" -I -S capture.py %s'
    process = subprocess.Popen(
        command,
        cwd=launch,
        env={**env, "BROWSER": browser},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
    )
    try:
        link = launch / "url.txt"
        deadline = time.monotonic() + 30
        while not link.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert link.exists(), "the native launcher did not open a browser"
        url = link.read_text(encoding="ascii")
        match = re.fullmatch(r"http://127\.0\.0\.1:(\d+)/", url)
        assert match, "expected a numeric loopback address"
        port = int(match[1])

        def fetch(path, session=None, payload=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                if session is None:
                    conn.request("GET", path)
                else:
                    conn.request(
                        "POST",
                        path,
                        json.dumps(payload or {}),
                        {
                            "Origin": url.rstrip("/"),
                            "Content-Type": "application/json",
                            "X-LLM-Dev": session,
                        },
                    )
                response = conn.getresponse()
                assert response.status == 200, (path, response.status)
                return response.read()
            finally:
                conn.close()

        state = json.loads(fetch("/api/snapshot"))
        session = state["workspace"]["session"]
        try:
            assert state["project"] is None and state["workspace"]["launcher"]
            assert "diagnostics" not in state and "ai" not in state and not state["edit_key"]
            assert b"launch-title" in fetch("/assets/app.js")
            assert json.loads(fetch("/api/project/ping", session))["ok"]
            recent = state["workspace"]["recent"]
            assert len(recent) == 1 and recent[0]["folder"] == "테스트 sample"
            assert json.loads(fetch("/api/project/open", session, {"id": recent[0]["id"]}))[
                "changed"
            ]
            reopened = json.loads(fetch("/api/snapshot"))
            session = reopened["workspace"]["session"]
            assert reopened["workspace"]["profile"]["model"] == "gemma:4b"
            assert not reopened["workspace"]["profile"]["has_key"]
            runs = json.loads(fetch("/api/history/list", session, {"project": recent[0]["id"]}))
            assert runs["diagnosis"][0]["origin"] == "open"
            assert [r["origin"] for r in runs["evaluation"]] == ["web", "web", "cli"]
        finally:
            assert json.loads(fetch("/api/project/quit", session))["closed"]
        assert process.wait(timeout=15) == 0
        print(
            "  desktop launch / recent project / restored profile & history / shutdown passed",
            flush=True,
        )
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        process.stdout.close()


def dashboard(command, workspace, target, env):
    """Start the packaged server, exercising the bundled assets and the web-only model flow."""
    scratch = workspace / "server-tmp"
    scratch.mkdir()
    args = [*command, "view", "-d", target, "--port", "0", "--stop-on-eof"]
    # Exercise the packaged TLS runtime without contacting a real model. Reuse a
    # public certificate already trusted by this test machine, never a private key.
    roots = ssl.create_default_context().get_ca_certs(binary_form=True)
    if roots:
        ca = scratch / "authority.pem"
        ca.write_text(ssl.DER_cert_to_PEM_cert(roots[0]), encoding="ascii")
        args.extend(["--ca-file", str(ca)])
    process = subprocess.Popen(
        args,
        env={**env, "TEMP": str(scratch), "TMP": str(scratch), "TMPDIR": str(scratch)},
        cwd=workspace,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
    )
    ready: queue.Queue = queue.Queue()

    def read_port():
        for line in process.stdout:
            if found := re.search(r"http://127\.0\.0\.1:(\d+)/", line):
                ready.put(int(found[1]))
        ready.put(None)

    reader = threading.Thread(target=read_port, daemon=True)
    reader.start()
    try:
        port = ready.get(timeout=30)
        assert port, "dashboard failed to start, check the packaged TLS runtime and CA support"

        def fetch(path, body=None, session=""):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                if body is None:
                    conn.request("GET", path)
                else:
                    conn.request(
                        "POST",
                        path,
                        json.dumps(body),
                        {
                            "Origin": f"http://127.0.0.1:{port}",
                            "Content-Type": "application/json",
                            "X-LLM-Dev": session,
                        },
                    )
                resp = conn.getresponse()
                raw = resp.read()
                assert resp.status == 200, (path, resp.status)
                assert TOKEN.encode() not in raw
                return json.loads(raw) if path.startswith("/api/") else raw
            finally:
                conn.close()

        assert b"/assets/ai.js" in fetch("/")
        assert b"ai-form" in fetch("/assets/ai.js")
        assert b"/assets/history.js" in fetch("/")
        assert b"run-comparison" in fetch("/assets/history.js")
        assert b"/assets/compare.js" in fetch("/")
        assert b"cmp-table" in fetch("/assets/compare.css")
        assert b"cmp-run" in fetch("/assets/compare.js")
        assert b"/assets/trends.js" in fetch("/")
        assert b"trend-scope" in fetch("/assets/trends.js")
        assert b"batchWorkbook" in fetch("/assets/xlsx.js")
        assert b"batchReport" in fetch("/assets/batch-export.js")
        assert b"printing-batch" in fetch("/assets/batch-print.css")
        data = fetch("/api/snapshot")
        assert not data["edit_key"]
        ws = data["workspace"]
        assert ws["current_id"] == ws["recent"][0]["id"] and ws["profile"] is None
        profile = fetch(
            "/api/ai/profile",
            {
                "id": ws["current_id"],
                "action": "save",
                "revision": "",
                "provider": "ollama",
                "model": "gemma:4b",
            },
            data["ai"]["session"],
        )["profile"]
        assert not profile["has_key"] and profile["model"] == "gemma:4b"
        assert fetch("/api/snapshot")["workspace"]["profile"] == profile
        with model() as (options, hits):
            payload = {
                "provider": "compatible",
                "base_url": options[-1],
                "key": TOKEN,
                "job": secrets.token_hex(16),
                "op": "models",
            }
            key = data["ai"]["session"]
            assert fetch("/api/ai", payload, key)["models"] == ["internal", "alt"]
            payload.update(op="both", job=secrets.token_hex(16), model="internal", source="file")
            answer = fetch("/api/ai", payload, key)
            assert answer["review"]["model"] == "internal" and not answer["saved"]
            assert answer["evaluation"]["graded"] == 2
            assert answer["evaluation"]["quality_failed"] == 1
            assert hits == ["models", "internal", "internal", "internal"]
            project = {"project": ws["current_id"]}
            previous = answer["history"]["evaluation"]
            payload.update(op="judge", job=secrets.token_hex(16), min_score=1)
            current = fetch("/api/ai", payload, key)["history"]["evaluation"]
            pair = fetch(
                "/api/history/compare",
                {**project, "current": current, "previous": previous},
                ws["session"],
            )
            assert pair["previous"]["passed"] == 1 and pair["current"]["passed"] == 2
            assert pair["changes"]["limit"] == "criteria"
            assert not any(
                v in json.dumps(pair, ensure_ascii=False)
                for v in ["500권", "검증용 피드백", "signatures", options[-1]]
            )
            index = fetch("/api/history/list", project, ws["session"])
            assert index["diagnosis"][0]["id"] == answer["history"]["diagnosis"]
            assert len(index["evaluation"]) == 3 and index["evaluation"][0]["id"] == current
            cfg = {"provider": "compatible", "base_url": options[-1], "key": TOKEN}
            compared = fetch(
                "/api/ai",
                {
                    **project,
                    "op": "compare",
                    "job": secrets.token_hex(16),
                    "models": [
                        {**cfg, "model": "internal", "prices": [1.25, 10]},
                        {**cfg, "model": "alt", "prices": [0.2, 1.25]},
                    ],
                    "question": "최대 몇 권입니까?",
                    "reference": "5권",
                    "judge": 0,
                },
                key,
            )
            assert hits[-4:] == ["internal", "alt", "internal", "internal"]
            a, b = compared["rows"]
            assert a["scores"]["accuracy"] == 5 and b["scores"]["accuracy"] == 1
            assert a["usage"]["cost_usd"] == 0.00024 and b["usage"]["cost_usd"] == 0.0000371
            assert a["latency_ms"] > 0 and b["latency_ms"] > 0
            saved = fetch("/api/history/comparisons", project, ws["session"])["items"][0]
            assert saved["id"] == compared["id"] and saved["rows"][0]["scores"] == a["scores"]
            assert all(
                term not in json.dumps(saved, ensure_ascii=False)
                for term in ("500권", "검증용 피드백", "몇 권", "answer", "question", options[-1])
            )
            book = fetch("/api/history/questions", project, ws["session"])
            for question in ("권수 한도는?", "최대 몇 권 빌리나요?"):
                book = fetch(
                    "/api/history/save-question",
                    {
                        **project,
                        "revision": book["revision"],
                        "id": "",
                        "question": question,
                        "reference": "모범 5권",
                    },
                    ws["session"],
                )
            batch = fetch(
                "/api/ai",
                {
                    **project,
                    "op": "compare",
                    "job": secrets.token_hex(16),
                    "case_ids": [r["id"] for r in book["items"]],
                    "save_details": True,
                    "revision": book["revision"],
                    "models": [
                        {**cfg, "model": "internal", "prices": [1.25, 10]},
                        {**cfg, "model": "alt", "prices": [0.2, 1.25]},
                    ],
                    "judge": {**cfg, "model": "grader", "prices": [1, 2]},
                },
                key,
            )
            assert batch["case_count"] == 2 and len(batch["cases"]) == 2
            assert [r["total"]["cost_usd"] for r in batch["rows"]] == [0.001272, 0.0008662]
            snapshot = fetch("/api/history/comparisons", project, ws["session"])["items"][0]
            assert "cases" not in snapshot and snapshot["rows"] == batch["rows"]
            detail = fetch(
                "/api/history/comparison-detail",
                {**project, "id": snapshot["id"]},
                ws["session"],
            )
            assert len(detail["cases"]) == 2 and snapshot["has_details"]
            assert "검증용 피드백" in str(detail) and "fixture-only-access" not in str(detail)
            for actual, archived in zip(batch["cases"], detail["cases"], strict=True):
                assert archived["question"] == actual["question"]
                for row, saved_row in zip(actual["rows"], archived["rows"], strict=True):
                    assert all(
                        row[k] == saved_row[k]
                        for k in ("answer", "reason", "scores", "usage", "grading", "latency_ms")
                    )
            assert all(r["graded"] == 2 and r["latency_ms"] > 0 for r in batch["rows"])
        print(
            "  live dashboard / web catalog / diagnosis / grading / history / single and batch comparison passed",
            flush=True,
        )
    finally:
        process.stdin.close()
        assert process.wait(timeout=15) == 0
        reader.join(2)
        process.stdout.close()


def smoke(artifact: Path):
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        env = os.environ.copy()
        env["LLM_DEV_STATE_DIR"] = str(workspace / "user-state")
        env.pop("PYTHONPATH", None)
        if artifact.suffix == ".whl":
            install = workspace / "installation"
            venv.EnvBuilder(with_pip=False).create(install)
            scripts = install / ("Scripts" if os.name == "nt" else "bin")
            python = scripts / ("python.exe" if os.name == "nt" else "python")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "--python",
                    str(python),
                    "install",
                    "--no-index",
                    "--no-deps",
                    "--no-cache-dir",
                    str(artifact),
                ],
                env=env,
                cwd=workspace,
                check=True,
            )
            command = [str(scripts / ("llm-dev.exe" if os.name == "nt" else "llm-dev"))]
        elif artifact.suffix == ".pyz":
            command = [sys.executable, "-I", str(artifact)]
        else:
            command = [str(artifact)]

        def invoke(*args, expected=0):
            result = subprocess.run(
                [*command, *args],
                env=env,
                cwd=workspace,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                encoding="utf-8",
                timeout=45,
            )
            if result.returncode != expected:
                raise RuntimeError(
                    f"{args} exited {result.returncode}\n{result.stderr}\n{result.stdout[:300]}"
                )
            return result.stdout

        print(artifact.name, invoke("--version").strip(), flush=True)
        target = "테스트 sample"
        init = json.loads(invoke("init", target, "--json"))
        assert init["counts"]["create"] >= 25
        assert json.loads(invoke("doctor", "--strict", "-d", target, "--json"))["ok"]
        pending = json.loads(invoke("status", "-d", target, "--json"))
        assert pending["done"] == 0 and pending["total"] >= 10
        changed = json.loads(
            invoke("task", pending["tasks"][0]["id"], "--done", "-d", target, "--json")
        )
        assert changed["done"]
        assert json.loads(invoke("eval", "--sample", "-d", target, "--json"))["passed"] == 6
        examples(workspace / target)
        env["LLM_DEV_API_KEY"] = TOKEN
        with model() as (options, hits):
            ping = invoke("ai", "--check", *options, "--json")
            assert json.loads(ping)["ok"] and TOKEN not in ping
            graded = invoke("ai", *options, "-d", target, "--judge", "--save", "--json", expected=1)
            evaluation = json.loads(graded)["evaluation"]
            assert evaluation["graded"] == 2 and evaluation["quality_failed"] == 1
            assert TOKEN not in graded and hits == ["internal"] * 4
        invoke("report", "-d", target, "--include-docs", "-o", "summary.html")
        report = (workspace / "summary.html").read_text(encoding="utf-8")
        assert 'id="snapshot"' in report and "llm-foundation-setup.md" in report
        assert '<script defer src="/' not in report
        assert TOKEN not in report and "검증용 피드백" not in report and '"graded":2' in report
        dashboard(command, workspace, target, env)
        if artifact.suffix not in (".whl", ".pyz"):
            desktop(command, workspace, env)
        invoke("init", "jvm", "--stack", "spring", "--preset", "minimal")
        assert (workspace / "jvm" / "pom.xml").is_file()
        (workspace / target / "risk.py").write_text("eval(data)\n", encoding="utf-8")
        failed = json.loads(invoke("doctor", "-d", target, "--json", expected=1))
        assert not failed["ok"]
        print("  init / doctor / status / task / eval / ai / report / exit codes passed")


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("Pass a wheel, zipapp or executable path")
    for argument in sys.argv[1:]:
        smoke(Path(argument).resolve(strict=True))

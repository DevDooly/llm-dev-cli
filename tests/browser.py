"""Optional browser checks. Run with python -m tests.browser after installing Playwright for Node."""

import io
import os
import subprocess
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from llm_dev.cli import main as cli
from llm_dev.dashboard import export_report, seed_demo
from llm_dev.tasks import collect
from tests.fixture_api import TOKEN, examples, model
from tests.test_dashboard import running
from tests.test_library import MemoryVault


def main():
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.dict(os.environ, {"LLM_DEV_STATE_DIR": str(Path(temp) / "user-state")}),
    ):
        root = Path(temp) / "demo"
        seed_demo(root)
        report = Path(temp) / "report.html"
        export_report(root, str(report), "html", include_docs=True, demo=True)
        graded_root = Path(temp) / "graded"
        seed_demo(graded_root)
        examples(graded_root)
        issue = graded_root / "previous.py"
        issue.write_bytes(b"eval(data)\n")
        with redirect_stdout(io.StringIO()):
            assert cli(["doctor", "--json", "-d", str(graded_root)]) == 1
        issue.unlink()
        graded = Path(temp) / "graded.html"
        with (
            model() as (options, hits),
            patch.dict(os.environ, {"LLM_DEV_API_KEY": TOKEN}),
            redirect_stdout(io.StringIO()),
        ):
            assert cli(["ai", *options, "--judge", "--save", "--json", "-d", str(graded_root)]) == 1
            assert hits == ["internal"] * 3
        export_report(graded_root, str(graded), "html", demo=True)
        previous = collect(root).summary()
        selected = Path(temp) / "첫 프로젝트"
        selected.mkdir()
        (selected / "README.md").write_text("# First project\n- [ ] first task\n", encoding="utf-8")
        (selected / "issue.py").write_bytes(b"eval(data)\n")
        examples(selected)
        store = MemoryVault()
        with (
            patch("llm_dev.vault._access", store),
            running(root, True) as server,
            running(graded_root, True) as editable,
            running(None) as launcher,
            running(None) as restarted,
            patch(
                "llm_dev.server.choose_folder", side_effect=[None, selected, None, root]
            ) as choose,
            model() as (options, hits),
        ):
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_suffix(".cjs")),
                    f"http://127.0.0.1:{server.server_port}/",
                    report.as_uri(),
                    graded.as_uri(),
                    f"http://127.0.0.1:{editable.server_port}/",
                    options[-1],
                    f"http://127.0.0.1:{launcher.server_port}/",
                    f"http://127.0.0.1:{restarted.server_port}/",
                ],
                check=True,
                timeout=120,
            )
            assert choose.call_count == 4
            # Each batch resolves two targets and a separate judge once. History is local.
            assert len(store.reads) == 14 and not store.keys
            assert not (selected / ".llm-dev").exists()
            assert hits == [
                "models",
                "alt",
                "alt",
                "alt",
                "internal",
                "internal",
                "internal",
                "service",
                "internal",
                "service",
                "internal",
                "internal",
                "internal",
                "internal",
                "models",
                "internal",
                "internal",
                "internal",
                "models",
                "internal",
                "alt",
                "grader",
                "grader",
                "internal",
                "internal",
                "alt",
                "alt",
                "grader",
                "grader",
                "grader",
                "grader",
                "internal",
                "internal",
                "alt",
                "alt",
                "grader",
                "grader",
                "grader",
                "grader",
                "internal",
                "alt",
            ]
        final = collect(root).summary()
        assert previous["done"] == final["done"], (
            "the second edit should restore the original marker"
        )


if __name__ == "__main__":
    main()

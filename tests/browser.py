"""Optional browser checks. Run with python -m tests.browser after installing Playwright for Node."""

import io
import os
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from llm_dev.cli import main as cli
from llm_dev.dashboard import export_report, seed_demo
from llm_dev.tasks import collect
from tests.fixture_api import TOKEN, examples, model
from tests.test_dashboard import running
from tests.test_library import MemoryVault


def verify_exports(folder):
    for name, count in (("live", 4), ("history", 8), ("summary", 0), ("focus", 4)):
        with ZipFile(folder / (name + ".xlsx")) as archive:
            assert archive.testzip() is None
            parts = {p: ET.fromstring(archive.read(p)) for p in archive.namelist()}
        text = "".join(t for root in parts.values() for t in root.itertext())
        assert TOKEN not in text and "127.0.0.1" not in text
        assert text.count("검증용 피드백") == count
        assert ("질문 A" in text) == (name in ("live", "history"))
        details = parts.get("xl/worksheets/sheet4.xml")
        assert (details is not None) == bool(count)
        if details is not None:
            assert not details.findall(".//{*}f")
            assert len(details.findall(".//{*}row")) == count + 3
        if name in ("live", "history"):
            assert "=1+1 모범 A" in text and "<em>제목</em>" in text
        summary = parts["xl/worksheets/sheet1.xml"]
        assert len(summary.findall(".//{*}f")) == (0 if name == "live" else 6)
        for i in range(1, 4):
            chart = parts[f"xl/charts/chart{i}.xml"]
            series = chart.findall(".//{*}ser")
            assert len(series) == (1 if name == "live" else 2)
            assert all(len(s.findall(".//{*}val//{*}pt")) == 2 for s in series)
            assert all("비교 요약" in (f.text or "") for f in chart.findall(".//{*}f"))
        if name == "history":
            assert any(c.text == "-0.00048" for c in summary.findall(".//{*}v"))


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
                    temp,
                ],
                check=True,
                timeout=120,
            )
            verify_exports(Path(temp))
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

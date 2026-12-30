"""Optional browser checks. Run with python -m tests.browser after installing Playwright for Node."""

import subprocess
import tempfile
from pathlib import Path

from llm_dev.dashboard import export_report, seed_demo
from llm_dev.tasks import collect
from tests.test_dashboard import running


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "demo"
        seed_demo(root)
        report = Path(temp) / "report.html"
        export_report(root, str(report), "html", include_docs=True, demo=True)
        previous = collect(root).summary()
        with running(root, True) as server:
            subprocess.run(
                [
                    "node",
                    str(Path(__file__).with_suffix(".cjs")),
                    f"http://127.0.0.1:{server.server_port}/",
                    report.as_uri(),
                ],
                check=True,
                timeout=120,
            )
        final = collect(root).summary()
        assert previous["done"] == final["done"], (
            "the second edit should restore the original marker"
        )


if __name__ == "__main__":
    main()

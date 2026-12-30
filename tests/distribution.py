"""Run real commands from a wheel, zipapp or executable outside the source tree."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from tests.fixture_api import TOKEN, examples, model


def smoke(artifact: Path):
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        env = os.environ.copy()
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

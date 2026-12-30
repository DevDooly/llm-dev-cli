"""Optional full-stack smoke tests. Requires the chosen starter's tools to be installed."""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from llm_dev.doctor import diagnose
from llm_dev.evaluation import evaluate
from llm_dev.project import MODES, configure
from llm_dev.scaffold import plan


def api_test(root: Path, stack: str):
    plan(root, configure(root, None, stack=stack, preset="minimal")).apply()
    assert diagnose(root, fail_on="warning")["ok"]
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    if stack == "fastapi":
        subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=root, check=True
        )
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
    else:
        mvn = os.environ.get("MAVEN") or shutil.which("mvn")
        if not mvn:
            raise RuntimeError("Set MAVEN to your Maven executable")
        subprocess.run([mvn, "-B", "-ntp", "-q", "package"], cwd=root, check=True, timeout=360)
        cmd = ["java", "-jar", "target/starter-0.1.0.jar", f"--server.port={port}"]
    with patch.dict(os.environ, {"APP_API_KEY": secrets.token_hex(18), "OLLAMA_MODEL": ""}):
        with subprocess.Popen(
            cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL
        ) as app:
            try:
                for _ in range(120):
                    if app.poll() is not None:
                        raise RuntimeError("Sample server stopped during startup")
                    try:
                        with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                            break
                    except OSError:
                        time.sleep(0.15)
                else:
                    raise RuntimeError("Sample server didn't start in time")
                url = f"http://127.0.0.1:{port}/ask"
                passed = evaluate(root, endpoint=url, save=True)
                assert passed["ok"] and passed["passed"] == 6, passed
                with patch.dict(os.environ, {"APP_API_KEY": ""}):
                    denied = evaluate(root, endpoint=url, no_regressions=True, save=True)
                assert not denied["ok"] and len(denied["regressed"]) == 6 and not denied["saved"]
                assert all(row["failures"] == ["http"] for row in denied["rows"])
                print(
                    f"{stack}: {passed['passed']} successful and {len(denied['regressed'])} denied"
                )
            finally:
                app.terminate()
                try:
                    app.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    app.kill()


def docker_test(base: Path):
    for mode in MODES:
        root = base / mode
        remote = {"es_host": "logs.example.org"} if mode == "remote_es" else {}
        plan(root, configure(root, None, name="도서관", docker_mode=mode, **remote)).apply()
        path = root / "docker-compose.llm-dev.yml"
        if mode == "none":
            assert not path.exists()
            continue
        services = subprocess.check_output(
            ["docker", "compose", "-f", str(path), "config", "--services"],
            text=True,
            timeout=20,
        ).splitlines()
        expected = {"qdrant", "redis", "ollama"}
        if mode == "local_efk":
            expected.update({"elasticsearch", "kibana", "fluent-bit"})
        if mode == "remote_es":
            expected.add("fluent-bit")
        assert set(services) == expected
        print(f"{mode}: {len(services)} services validated")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "target", choices=["spring", "fastapi", "docker", "all"], default="all", nargs="?"
    )
    choice = parser.parse_args().target
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        for item in ("fastapi", "spring"):
            if choice in (item, "all"):
                api_test(base / item, item)
        if choice in ("docker", "all"):
            docker_test(base)

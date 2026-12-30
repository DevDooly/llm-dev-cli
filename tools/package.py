"""Build a portable zipapp, a distribution, and optionally a native console binary."""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
PACKAGE = ROOT / "llm_dev"
LAUNCHER = ROOT / "tools" / "launcher.py"


def zipapp():
    paths = [
        *PACKAGE.glob("*.py"),
        *(PACKAGE / "assets").glob("*"),
        *(PACKAGE / "templates").glob("*/*"),
    ]
    with ZipFile(DIST / "llm-dev.pyz", mode="w") as archive:
        for path in [LAUNCHER, *sorted(paths)]:
            if not path.is_file() or path.is_symlink():
                continue
            name = "__main__.py" if path == LAUNCHER else path.relative_to(ROOT).as_posix()
            archive.writestr(ZipInfo(name), path.read_bytes(), compress_type=ZIP_DEFLATED)


def run(*args):
    subprocess.run([sys.executable, "-m", *args], cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dist",
        action="store_true",
        help="Build a wheel and sdist using installed build dependencies",
    )
    parser.add_argument(
        "--native", action="store_true", help="Build a local binary using PyInstaller"
    )
    args = parser.parse_args()
    DIST.mkdir(exist_ok=True)
    zipapp()
    if args.dist:
        run("build", "--no-isolation", "--outdir", str(DIST))
    if args.native:
        run(
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onefile",
            "--console",
            "--noupx",
            "--name",
            "llm-dev",
            "--paths",
            str(ROOT),
            "--specpath",
            "build",
            "--distpath",
            "dist",
            "--workpath",
            "build/native",
            "--collect-data",
            "llm_dev",
            str(LAUNCHER),
        )
    checksums = []
    for path in sorted(DIST.iterdir()):
        if path.is_file() and path.name.startswith(("llm-dev", "llm_dev_cli-")):
            checksums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(checksums))


if __name__ == "__main__":
    main()

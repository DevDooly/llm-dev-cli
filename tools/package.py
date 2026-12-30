"""Build a zipapp, Python distributions and native desktop/CLI packages."""

from __future__ import annotations

import argparse
import hashlib
import platform
import plistlib
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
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


def mac_packages():
    """Wrap the same executable for Finder and preserve a separate CLI download."""
    name = f"llm-dev-macos-{platform.machine()}"
    version = runpy.run_path(str(PACKAGE / "__init__.py"))["__version__"]
    executable = DIST / "llm-dev"
    with tarfile.open(DIST / f"{name}.tar.gz", "w:gz") as cli:
        cli.add(executable, arcname="llm-dev")
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as stage:
        app = Path(stage) / "llm-dev.app"
        contents = app / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        shutil.copy(executable, contents / "MacOS" / "llm-dev")
        shutil.copy(ROOT / "tools" / "llm-dev.icns", contents / "Resources")
        info = {
            "CFBundleName": "llm-dev",
            "CFBundleIdentifier": "io.github.devdooly.llm-dev",
            "CFBundleExecutable": "llm-dev",
            "CFBundleIconFile": "llm-dev.icns",
            "CFBundlePackageType": "APPL",
            "CFBundleInfoDictionaryVersion": "6.0",
            "CFBundleVersion": version,
            "CFBundleShortVersionString": version,
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
        }
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
        with ZipFile(DIST / f"{name}.zip", "w", compression=ZIP_DEFLATED) as archive:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(stage))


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
            *(
                ["--hide-console", "hide-early", "--icon", str(ROOT / "tools" / "llm-dev.ico")]
                if sys.platform == "win32"
                else []
            ),
            *(["--exclude-module", "tkinter"] if sys.platform == "darwin" else []),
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
        if sys.platform == "darwin":
            mac_packages()
    checksums = []
    for path in sorted(DIST.iterdir()):
        if path.is_file() and path.name.startswith(("llm-dev", "llm_dev_cli-")):
            checksums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
    (DIST / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(checksums))


if __name__ == "__main__":
    main()

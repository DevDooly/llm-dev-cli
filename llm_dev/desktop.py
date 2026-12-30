"""Small native dialogs. The browser never supplies a filesystem path."""

from __future__ import annotations

import subprocess
import sys
import webbrowser
from pathlib import Path

from .files import ProjectError

MAC_PICKER = """
try
    activate
    return POSIX path of (choose folder with prompt "llm-dev · 진단할 프로젝트 폴더를 선택하세요")
on error number -128
    return ""
end try
"""
MAC_ADDRESS = """
on run argv
    activate
    display dialog "기본 브라우저를 열지 못했습니다. 주소를 복사해 브라우저에 붙여 넣으세요." default answer (item 1 of argv) with title "llm-dev" buttons {"확인"} default button "확인"
end run
"""


def _tk_dialog(address: str = "") -> str:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    class DialogWindow(tk.Tk):
        # Do not load .py / .tcl profiles from the launch directory or home folder.
        def readprofile(self, *args):
            pass

    try:
        window = DialogWindow()
        try:
            window.withdraw()
            window.attributes("-topmost", True)
            if address:
                messagebox.showinfo(
                    "llm-dev",
                    f"기본 브라우저를 열지 못했습니다. 다음 주소로 접속하세요.\n\n{address}",
                    parent=window,
                )
                return ""
            return str(
                filedialog.askdirectory(
                    parent=window, title="llm-dev · 프로젝트 폴더 선택", mustexist=True
                )
                or ""
            )
        finally:
            window.destroy()
    except tk.TclError:
        raise OSError("Desktop dialog unavailable") from None


def _dialog(address: str = "") -> str:
    if sys.platform == "darwin":
        script = [MAC_ADDRESS, address] if address else [MAC_PICKER]
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", *script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            encoding="utf-8",
        )
        return result.stdout.removesuffix("\n")
    return _tk_dialog(address)


def choose_folder() -> Path | None:
    try:
        chosen = _dialog()
    except (ImportError, OSError, RuntimeError, UnicodeError, subprocess.SubprocessError):
        raise ProjectError(
            "폴더 선택 창을 열 수 없습니다. 데스크톱에서 실행하거나 터미널에서 "
            'llm-dev view -d "프로젝트 경로" --open을 사용하세요.'
        ) from None
    if not chosen:
        return None
    path = Path(chosen)
    if not path.is_absolute():
        raise ProjectError("프로젝트 폴더의 전체 경로를 확인할 수 없습니다.")
    return path


def open_dashboard(url: str) -> None:
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    # Finder and Explorer launches may have no visible terminal.
    try:
        _dialog(url)
    except (ImportError, OSError, RuntimeError, UnicodeError, subprocess.SubprocessError):
        print(f"브라우저에서 다음 주소로 접속하세요. {url}", file=sys.stderr, flush=True)

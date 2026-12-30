import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from llm_dev.cli import main


class ProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        state = patch.dict(os.environ, {"LLM_DEV_STATE_DIR": str(self.base / "user-state")})
        state.start()
        self.addCleanup(state.stop)
        self.root = self.base / "샘플 프로젝트"
        self.root.mkdir()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="")
        return path

    def cli(self, command, *arguments, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([command, "--dir", str(self.root), *arguments])
        self.assertEqual(status, code, f"stdout {out.getvalue()[:500]} stderr {err.getvalue()}")
        return out.getvalue(), err.getvalue()

    def result(self, command, *arguments, code=0):
        out, err = self.cli(command, *arguments, "--json", code=code)
        self.assertFalse(err)
        return json.loads(out)

    def link(self, path: Path, target: Path):
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links unavailable for this user")

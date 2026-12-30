import codecs
from unittest.mock import patch

from llm_dev.files import Conflict
from llm_dev.tasks import collect, parse_document, set_task
from tests.support import ProjectTest


class ChecklistTests(ProjectTest):
    def test_old_layouts_and_headings(self):
        self.write("README.md", "# 작업\n- [ ] 기타\n")
        self.write("docs/setup.md", "# Phase 1. 설계\n  * [x] 설계 검토\n")
        self.write("llm-development/llm-eval-and-benchmarks.md", "- [X] 평가\n")
        self.write("docs/llm-development/dev.md", "## Day 3 구현\n1. [ ] 테스트\n+ [X] 로그")
        self.write("docs/nested/a.md", "- [ ] outside configured scope")
        self.write(".venv/README.md", "- [x] ignore")
        summary = self.result("status")
        self.assertEqual((summary["done"], summary["total"], summary["percent"]), (3, 5, 60))
        self.assertEqual([t["phase"] for t in summary["tasks"]], [1, 3, 3, 4, None])
        self.assertEqual(self.result("status", "--phase", "3")["total"], 2)
        self.assertEqual(len(self.result("status", "--phase", "3")["files"]), 1)

    def test_fenced_examples_and_comments_are_not_tasks(self):
        text = """# Day 0 · 준비
````md
- [x] false
```
- [ ] still false
````
~~~bash
- [ ] skip
~~~
<!--
- [x] disabled
-->
> - [ ] quoted
- [ ]
- [ ] **실제** `작업` [링크](doc.md)
"""
        doc = parse_document("notes.md", text.encode())
        self.assertEqual(len(doc.tasks), 1)
        self.assertEqual(doc.tasks[0].label, "실제 작업 링크")
        self.assertEqual(doc.tasks[0].phase, 0)

    def test_nested_heading_inheritance_and_reset(self):
        doc = parse_document(
            "notes.md",
            """# 2단계 입력
## 상황 A
- [x] 1
## Phase 4 평가
### 회귀
- [ ] 2
## 원래 단계
- [ ] 3
# 메모
- [ ] 4""".encode(),
        )
        self.assertEqual([t.phase for t in doc.tasks], [2, 4, 2, None])

    def test_edit_only_marker_preserves_utf8_bom_crlf_and_final_byte(self):
        raw = codecs.BOM_UTF8 + "# Day 2\r\n\t* [X] 작업 A  \r\n- [ ] 작업 B".encode()
        path = self.write("docs/note.md", raw)
        before = self.result("status")["tasks"]
        self.result("task", before[1]["id"], "--done")
        self.assertEqual(path.read_bytes(), raw.replace(b"[ ]", b"[x]"))
        self.assertFalse(self.result("task", before[1]["id"], "--done")["changed"])
        self.result("task", before[1]["id"], "--open")
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(self.result("status")["tasks"], before)

    def test_identity_stable_when_other_lines_move(self):
        path = self.write("one.md", "- [ ] same\n- [ ] same\n")
        first, second = self.result("status")["tasks"]
        self.assertNotEqual(first["id"], second["id"])
        path.write_bytes(b"prefix\n" + path.read_bytes())
        set_task(self.root, second["id"], True)
        self.assertEqual(path.read_bytes(), b"prefix\n- [ ] same\n- [x] same\n")

    def test_stale_or_missing_task_keeps_newer_contents(self):
        path = self.write("TODO.md", "- [ ] verify\n")
        doc = collect(self.root).documents[0]
        path.write_bytes(b"- [ ] verify\nmore\n")
        self.assertRaises(Conflict, set_task, self.root, doc.tasks[0].id, True, doc.revision)
        self.cli("task", "not-a-task", "--open", code=1)
        self.assertEqual(path.read_bytes(), b"- [ ] verify\nmore\n")

    def test_no_work_is_not_reported_as_complete(self):
        self.write("README.md", "# readme\n")
        self.write("docs/bad.md", b"\xff\x81")
        summary = collect(self.root).summary()
        self.assertIsNone(summary["percent"])
        self.assertEqual(summary["total"], 0)
        self.assertIn("docs/bad.md", summary["notices"][0])

    def test_document_count_budget_is_visible(self):
        self.write("a.md", "- [x] A\n")
        self.write("b.md", "- [ ] B\n")
        with patch("llm_dev.tasks.MAX_DOCUMENTS", 1):
            summary = self.result("status")
        self.assertEqual(summary["total"], 1)
        self.assertTrue(summary["notices"])

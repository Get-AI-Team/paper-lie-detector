"""报告：论文里的文字不能变成网页代码，没写全依据的定级不能发布。"""
import copy
import html
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "skills/paper-lie-detector/scripts/make_report.py"
sys.path.insert(0, str(SCRIPT.parent))
import make_report as m  # noqa: E402

EVIL = '<script>alert(1)</script><img src=x onerror="alert(2)">'
FULL = {"grade": "fabrication", "title": "两组数恰好差 3.10", "why": "论文说两组独立", "tried": "选错列：不成立", "open": "上传了示例表", "need": "原始导出文件"}


class Validate(unittest.TestCase):
    scan = {"papers": [{"id": "p01", "leads": [{"id": "p01-1"}]}], "cross": []}

    def test_grade_needs_evidence(self):
        self.assertEqual(m.problems(self.scan, {"leads": {"p01-1": FULL}}), ([], []))
        for k in ("title", "why", "tried", "open", "need"):
            r = copy.deepcopy(FULL)
            del r[k]
            self.assertTrue(m.problems(self.scan, {"leads": {"p01-1": r}})[0], k)

    def test_unknown_ids_and_grades(self):
        self.assertTrue(m.problems(self.scan, {"leads": {"p09-9": FULL}})[0])
        self.assertTrue(m.problems(self.scan, {"leads": {"p01-1": {**FULL, "grade": "fraud"}}})[0])

    def test_conclusive_wording(self):
        self.assertTrue(m.problems(self.scan, {"headline": "此人学术造假"})[1])
        self.assertEqual(m.problems(self.scan, {"headline": "2 篇的数据疑似伪造"})[1], [])


class Page(unittest.TestCase):
    def test_paper_text_is_escaped(self):
        s = m.esc(EVIL) + m.text(EVIL)
        self.assertNotIn("<script", s)
        self.assertNotIn("<img", s)
        self.assertIn("alert(1)", html.unescape(s))

    def test_published_samples(self):
        """网站上的示例报告：标明虚构，不被搜索引擎收录，导航的每个目标都存在，不从外部加载东西。"""
        for f, word in (("site/demo/index.html", "全部虚构"), ("site/en/demo/index.html", "all fictional")):
            page = (ROOT / f).read_text(encoding="utf-8")
            self.assertIn(word, page)
            self.assertIn("noindex", page)
            ids = set(re.findall(r'\bid="([^"]+)"', page))
            links = set(re.findall(r'href="#([^"]+)"', page))
            self.assertGreaterEqual(len(links), 26)
            self.assertLessEqual(links, ids)
            self.assertFalse(re.findall(r'(?:src|srcset)="(?!data:)[^"]+', page))
            self.assertFalse(re.findall(r'<link[^>]+href="https?:', page))


if __name__ == "__main__":
    unittest.main()

# 运行：uv run --with numpy --with opencv-python-headless --with pypdfium2 --with openpyxl --with xlrd python -m unittest tests.test_batch
"""不联网。用虚构学者的示例走完 check 和出报告，再单测几处容易认错的地方。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import cv2
    import numpy as np  # noqa: F401
    import pypdfium2  # noqa: F401
except ImportError:
    raise unittest.SkipTest("需要 numpy、opencv-python-headless 和 pypdfium2")

ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / "skills/paper-lie-detector/scripts"
sys.path.insert(0, str(SCRIPTS))
import batch as b  # noqa: E402


class Names(unittest.TestCase):
    def test_same_person(self):
        for x, y in (("Xiaoming Wang", "Wang Xiaoming"), ("Xiao-Ming Wang", "Xiaoming Wang"), ("José García", "Jose Garcia"), ("Jane Q. Doe", "Jane Doe"), ("王小明", "王小明")):
            self.assertEqual(b.same_name(x, y), "full", (x, y))

    def test_initials_are_only_a_hint(self):
        self.assertEqual(b.same_name("Xiaoming Wang", "Wang X"), "initial")

    def test_other_people(self):
        for x, y in (("Xiaoming Wang", "Xiaohong Wang"), ("Xiaoming Wang", "Wang Y"), ("Jane Doe", "Jane Roe"), ("王小明", "王小红"), ("", "Jane Doe")):
            self.assertEqual(b.same_name(x, y), "", (x, y))

    def test_org(self):
        self.assertTrue(b.has_org("Dept. of Physics, The University of Example, Exampletown", "University of Example"))
        self.assertTrue(b.has_org("Sample Institute", "University of Example; Sample Institute"))
        self.assertFalse(b.has_org("Example College", "University of Example"))


class Parts(unittest.TestCase):
    def table(self, *cells):
        return {"label": "Table 1", "caption": "", "rows": [["", "Group A (n = 200)"], *([f"row {i}", c] for i, c in enumerate(cells))]}

    def test_percent(self):
        good = ["20 (10.0)", "31 (15.5)", "50 (25.0)", "66 (33.0)", "100 (50.0)", "142 (71.0)"]
        self.assertEqual(b.table_percents(self.table(*good)), [])
        r = b.table_percents(self.table(*good, "84 (24.0)"))
        self.assertEqual([x["type"] for x in r], ["percent"])
        self.assertIn("42.00%", r[0]["detail"])
        self.assertEqual(b.table_percents(self.table("20 (12.0)", "31 (18.1)", "50 (29.9)", "66 (39.0)", "100 (59.9)", "142 (85.0)")), [], "分母不是全组时，整列都对不上，不该报")

    def test_leftover_ai_text(self):
        self.assertEqual([r["type"] for r in b.text_leads("Results. As an AI language model, I cannot access the data.")], ["ai_leftover"])
        self.assertEqual(b.text_leads("We measured the weight of each mouse once a week."), [])

    def test_side_by_side_figures_are_one_lead(self):
        """处理前后对比、连续帧：三张图以上合成一条，其他线索原样保留。"""
        def rec(f, row):
            return {"where": f"{f} 内部两处", "files": [f], "size": 9, "captions": [""], "strong": True, "_row": row}
        got = b.merge_rows([rec("图 1", True), rec("图 1", True), rec("图 2", True), rec("图 3", True), rec("图 4", False)])
        self.assertEqual([(r["where"], r["strong"]) for r in got], [("图 4 内部两处", True), ("3 张图，各自内部", False)])
        self.assertEqual(len(b.merge_rows([rec("图 1", True), rec("图 2", True), rec("图 2", False)])), 3)

    def test_reference_ids(self):
        refs = {"p01": [{"text": "Doe J. A study of widgets and gears. arXiv:2101.00001", "id": "1"}, {"text": "Roe R. Another topic entirely. arXiv:2101.00002", "id": "2"}]}
        known = {"2101.00001": {"title": "A study of widgets and gears", "authors": ["Jane Doe"]}, "2101.00002": {"title": "Galactic rotation curves", "authors": ["Someone Else"]}}
        with mock.patch.object(b, "arxiv_by_id", return_value=known):
            bad, n = b.wrong_refs([{"id": "p01", "arxiv": ""}], refs)
        self.assertEqual(n, 2)
        self.assertIn("2101.00002", bad["p01"]["detail"])
        self.assertNotIn("2101.00001", bad["p01"]["detail"])


class Demo(unittest.TestCase):
    def test_whole_run(self):
        """埋了什么就查出什么，不多也不少；两种语言的报告都能生成。"""
        with tempfile.TemporaryDirectory() as t:
            cache = Path(t) / "cache/paper-lie-detector"
            cache.mkdir(parents=True)
            (cache / "retraction_watch.csv").write_text("OriginalPaperDOI,RetractionNature,RetractionDate,Reason\n", encoding="utf-8")
            env = {**os.environ, "XDG_CACHE_HOME": f"{t}/cache"}
            for lang in ("zh", "en"):
                d = Path(t) / lang
                for cmd in ([ROOT / "examples/batch-demo/make_demo.py", d, "--lang", lang], [SCRIPTS / "batch.py", "check", d]):
                    subprocess.run([sys.executable, *map(str, cmd)], check=True, capture_output=True, env=env)
                scan = json.loads((d / "scan.json").read_text(encoding="utf-8"))
                self.assertEqual({x["id"]: x["type"] for p in scan["papers"] for x in p["leads"]},
                                 {"p02-1": "arxiv_overlap", "p03-1": "uniform_random", "p06-1": "constant_difference", "p07-1": "image_reuse", "p09-1": "p_value", "p13-1": "percent"})
                self.assertEqual([(x["type"], sorted(x["papers"])) for x in scan["cross"]], [("image_reuse", ["p04", "p12"])])
                (d / "review.json").write_text((ROOT / f"examples/batch-demo/review.{lang}.json").read_text(encoding="utf-8"), encoding="utf-8")
                r = json.loads(subprocess.run([sys.executable, str(SCRIPTS / "make_report.py"), str(d), "--lang", lang], check=True, capture_output=True, text=True).stdout)
                self.assertEqual((r["papers"], r["not_reviewed_total"], r["warnings"]), (24, 0, []))


if __name__ == "__main__":
    unittest.main()

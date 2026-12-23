import csv
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "skills/paper-lie-detector/scripts"))
import check_data as d  # noqa: E402


def table(**cols):
    return [list(cols)] + [list(r) for r in zip(*cols.values())]


def scan(*tables):
    return d.scan([(f"表{i}", t, None) for i, t in enumerate(tables)])[1]


def kinds(*tables):
    return [f["type"] for f in scan(*tables)]


class Data(unittest.TestCase):
    def setUp(self):
        self.r = random.Random(7)

    def col(self, n=30, mu=20, sd=3, dec=2):
        return [f"{self.r.gauss(mu, sd):.{dec}f}" for _ in range(n)]

    def test_independent_columns_are_clean(self):
        for _ in range(60):
            self.assertEqual(kinds(table(a=self.col(), b=self.col(), c=self.col(mu=300, sd=40, dec=1))), [])

    def test_false_alarms_on_honest_tables(self):
        """600 张随机的诚实数据表（计数、评分、一至三位小数混合），误报要少于 1%。"""
        r, hits, n_tables = random.Random(1), 0, 600
        for _ in range(n_tables):
            n, cols = r.choice([12, 30, 80, 200]), {}
            for j in range(r.randint(2, 8)):
                draw = r.choice([lambda: f"{r.gauss(20, 3):.2f}", lambda: f"{r.gauss(5, 1):.1f}", lambda: str(r.randint(1, 7)),
                                 lambda: f"{r.lognormvariate(3, 1):.3f}", lambda: str(round(r.gauss(70, 10)))])
                cols[f"c{j}"] = [draw() for _ in range(n)]
            hits += bool(scan(table(**cols)))
        self.assertLess(hits / n_tables, 0.01)

    def test_constant_difference_with_exceptions(self):
        a = self.col()
        b = [f"{float(v) - 3.1:.2f}" for v in a]
        b[4] = "15.55"
        f = scan(table(a=a, b=b))
        self.assertEqual([x["type"] for x in f], ["constant_difference"])
        self.assertEqual(f[0]["exception_rows"], [6])  # 含表头的行号

    def test_constant_ratio(self):
        a = self.col(mu=1300, sd=90, dec=0)
        self.assertEqual(kinds(table(mg=a, g=[f"{float(v) / 1000:.3f}" for v in a])), ["constant_ratio"])

    def test_copied_block(self):
        a, b = self.col(), self.col()
        b[10:18] = a[2:10]
        f = scan(table(a=a, b=b))
        self.assertEqual([x["type"] for x in f], ["repeated_run"])
        self.assertIn("连续 8 个", f[0]["detail"])

    def test_duplicate_rows(self):
        a, b = self.col(), self.col()
        a[20], b[20] = a[3], b[3]
        self.assertEqual(kinds(table(a=a, b=b)), ["duplicate_rows"])

    def test_same_decimals(self):
        a = self.col()
        b = [f"{float(v) + self.r.randint(1, 9):.2f}" for v in a]
        self.assertEqual(kinds(table(a=a, b=b)), ["same_decimals"])

    def test_short_high_precision_panel(self):
        """8 行里 7 行小数部分相同：行数少，但小数位多，不可能是巧合。"""
        a = [f"{self.r.uniform(10, 40):.8f}" for _ in range(8)]
        b = [f"{float(v) + s:.8f}" for v, s in zip(a, [10, 20, 30, 7, -20, -4, -20, -7])]
        b[3] = "30"
        self.assertEqual(kinds(table(a=a, b=b)), ["same_decimals"])

    def test_index_and_scores_ignored(self):
        self.assertEqual(kinds(table(id=[str(i) for i in range(1, 41)], score=[str(self.r.randint(1, 5)) for _ in range(40)])), [])

    def test_panels_stacked_in_one_sheet(self):
        """Source Data 常见排版：一张表里上下左右拼了几块，标题有合并单元格。"""
        a, c = self.col(12), self.col(12)
        b = [f"{float(v) - 0.3:.2f}" for v in a]
        rows = [["Fig.4c", "", "", ""], ["shA", "", "shB", ""], ["0 h", "24 h", "0 h", "24 h"]]
        rows += [list(r) for r in zip(a, b, c, self.col(12))] + [[""] * 4] * 2
        rows += [["Fig.4f", "", "", ""], ["0 h", "", "", ""]] + [[v, "", "", ""] for v in c]
        f = scan(rows)
        self.assertEqual(sorted(x["type"] for x in f), ["constant_difference", "repeated_run"])
        diff = next(x for x in f if x["type"] == "constant_difference")
        self.assertIn("Fig.4c / shA / 24 h [B4:B15]", diff["where"])

    def test_copy_across_sheets(self):
        a = self.col(20)
        self.assertEqual(kinds(table(x=a, y=self.col(20)), table(z=self.col(20), w=a)), ["repeated_run"])

    def test_sorted_columns_are_not_suspicious(self):
        for _ in range(40):
            self.assertEqual(kinds(table(a=sorted(self.col(30, dec=1), key=float), b=sorted(self.col(30, dec=1), key=float))), [])

    def test_sort_break_and_duplicate_id(self):
        cond = ["0"] * 20 + ["1"] * 20
        pid = [str(2 * i + 1) for i in range(20)] + [str(2 * i + 2) for i in range(20)]
        pid[19], pid[39] = "12", "7"
        self.assertEqual(sorted(kinds(table(pid=pid, cond=cond))), ["duplicate_id", "sort_break"])

    def test_sort_break_in_repeated_scores(self):
        """分数有重复值，先按组、再按分数排序，其中几行被改过。"""
        a, b = sorted(self.r.randint(0, 25) for _ in range(60)), sorted(self.r.randint(0, 25) for _ in range(40))
        b[3], b[8], b[12] = 24, 25, 23
        rows = table(group=["0"] * 60 + ["1"] * 40, score=[str(v) for v in a + b], other=[str(self.r.randint(0, 25)) for _ in range(100)])
        f = scan(rows)
        self.assertEqual([x["type"] for x in f], ["sort_break"])
        self.assertEqual(f[0]["rows"], [65, 70, 74])

    def test_round_numbers(self):
        typed = [str(self.r.choice([round(self.r.randint(2000, 90000), -3), self.r.randint(2000, 90000)])) for _ in range(400)]
        self.assertIn("round_numbers", kinds(table(t1=typed, t2=[str(self.r.randint(2000, 90000)) for _ in range(400)])))

    def test_last_digit(self):
        bad = [f"{self.r.randint(100, 900)}.{self.r.choice('3377125')}" for _ in range(300)]
        self.assertIn("last_digit", kinds(table(a=bad)))
        self.assertAlmostEqual(d.chi2_sf9(16.919), 0.05, places=4)  # 参考值由 scipy 算出
        self.assertAlmostEqual(d.chi2_sf9(30), 0.00043872, places=7)

    def test_uniform_random(self):
        """像随机数一样平的数据要报；钟形、偏态和按编号排列的不报。"""
        r = self.r
        self.assertIn("uniform_random", kinds(table(steps=[str(r.randint(0, 20000)) for _ in range(600)])))
        for name, f in (("钟形", lambda: r.gauss(8000, 2500)), ("偏态", lambda: r.lognormvariate(9, .5))):
            self.assertNotIn("uniform_random", kinds(table(steps=[str(round(f())) for _ in range(600)])), name)
        self.assertNotIn("uniform_random", kinds(table(row=[str(i) for i in range(1, 601)])))

    def test_demo_table(self):
        with open(ROOT / "examples/demo/table_s1.csv", encoding="utf-8") as f:
            self.assertEqual(sorted(kinds(list(csv.reader(f)))), ["constant_difference", "constant_ratio"])


if __name__ == "__main__":
    unittest.main()

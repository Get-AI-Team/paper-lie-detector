import random
import statistics
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/paper-lie-detector/scripts"))
import check_stats as c  # noqa: E402


class Distributions(unittest.TestCase):
    def test_known_values(self):
        # 参考值由 scipy.stats 算出
        for got, want in [(c.p_t(2.0, 10), 0.07338803), (c.p_f(3.4, 2, 45), 0.04215625),
                          (c.p_chi2(4.1, 1), 0.04288321), (c.p_z(1.96), 0.04999579), (c.p_r(0.31, 48), 0.02846095)]:
            self.assertAlmostEqual(got, want, places=6)


class Grim(unittest.TestCase):
    def test_paper_example(self):
        # Brown & Heathers：n=28 的整数数据得不到 5.19
        self.assertEqual(c.grim("5.19", 28)["status"], "inconsistent")
        self.assertEqual(c.grim("5.18", 28)["status"], "consistent")

    def test_large_n_is_not_testable(self):
        self.assertEqual(c.grim("5.19", 100)["status"], "not_testable")
        self.assertEqual(c.grim("5.19", 28, items=4)["status"], "not_testable")

    def test_trailing_zero_matters(self):
        self.assertEqual(c.grim("3.50", 9)["status"], "inconsistent")
        self.assertEqual(c.grim("3.5", 9)["status"], "inconsistent")
        self.assertEqual(c.grim("3.5", 10)["status"], "not_testable")

    def test_swapped_digits_offered(self):
        errors = c.grim("5.92", 28)["honest_errors"]
        self.assertIn("5.29", next(s["fits"] for s in errors if "写反" in s["error"]))

    def test_honest_integer_data_never_flagged(self):
        rnd = random.Random(3)
        for _ in range(1500):
            n, k = rnd.randint(3, 60), rnd.choice([1, 1, 2, 5])
            x = [sum(rnd.randint(1, 7) for _ in range(k)) / k for _ in range(n)]
            r = c.grimmer(f"{statistics.mean(x):.2f}", f"{statistics.stdev(x):.2f}", n, items=k, scale=[1, 7])
            self.assertNotEqual(r["status"], "inconsistent", (x, r))

    def test_impossible_sd(self):
        # 1–7 分量表，均值 4、n=20，SD 最大约 3.08
        self.assertEqual(c.grimmer("4.00", "3.50", 20, scale=[1, 7])["status"], "inconsistent")


class Others(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(c.percent("42.9", 28, 12)["status"], "consistent")
        self.assertEqual(c.percent("43.5", 28, 12)["status"], "inconsistent")
        self.assertEqual(c.percent("43.5", 28)["status"], "inconsistent")

    def test_sem_labelled_as_sd(self):
        r = c.ttest("42.1", "2.4", 12, "35.3", "2.1", 12, "=0.044")
        self.assertEqual(r["status"], "inconsistent")
        self.assertTrue(any("SEM" in s["error"] for s in r["honest_errors"]))

    def test_swapped_mean_explains_t_and_p(self):
        r = c.ttest("7.11", "1.75", 28, "5.92", "1.46", 28, "<0.001", t="4.23")
        self.assertEqual(r["status"], "inconsistent")
        self.assertTrue(any("5.92 应为 5.29" in s["fits"] for s in r["honest_errors"]))
        self.assertEqual(c.ttest("7.11", "1.75", 28, "5.29", "1.46", 28, "<0.001", t="4.23")["status"], "consistent")

    def test_ci(self):
        self.assertEqual(c.ci("1.52", "1.10", "2.10", "=0.011", "ratio")["status"], "consistent")
        r = c.ci("1.52", "1.10", "2.10", "=0.21", "ratio")
        self.assertTrue(r["decision_flip"])
        self.assertEqual(c.ci("2.52", "1.10", "2.10")["status"], "inconsistent")

    def test_text(self):
        res = c.check_text("*t*(30) = 1.85, *p* = .041；χ²(1, N = 90) = 4.10，p < 0.05；F(2, 45) = 3.40, η2 = .13, p = .042；"
                           "r(48) = −.31, p＝.03; z = 2.10, p = .036")
        self.assertEqual([r["status"] for r in res], ["inconsistent"] + ["consistent"] * 4)
        self.assertTrue(res[0]["decision_flip"])

    def test_batch_reports_bad_rows_without_stopping(self):
        out = c.run_batch([{"check": "grim", "loc": "a", "mean": "5.19", "n": 28}, {"check": "nope", "loc": "b"}])
        self.assertEqual([r["status"] for r in out], ["inconsistent", "error"])


if __name__ == "__main__":
    unittest.main()

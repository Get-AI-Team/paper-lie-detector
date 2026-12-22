import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/paper-lie-detector/scripts"))
import check_refs as c  # noqa: E402

GRIM = {"title": ["The GRIM Test"], "subtitle": ["A Simple Technique Detects Numerous Anomalies"], "DOI": "10.1177/x", "issued": {"date-parts": [[2017]]}}
RETRACTED = {"title": ["RETRACTED: Some Famous Paper About Things"], "DOI": "10.1/r",
             "updated-by": [{"type": "retraction", "DOI": "10.1/n", "source": "retraction-watch", "updated": {"date-parts": [[2010, 2, 6]]}}]}


def fake(routes):
    def fetch(url, accept=""):
        for key, val in routes.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return None
    return mock.patch.object(c, "fetch", fetch)


class Refs(unittest.TestCase):
    def test_ok_ignores_subtitle(self):
        with fake({"works/10.1177/x": {"message": GRIM}}):
            self.assertEqual(c.check({"title": "The GRIM test.", "doi": "https://doi.org/10.1177/x"})["status"], "ok")

    def test_retracted_and_timing(self):
        ref = {"title": "Some famous paper about things", "doi": "10.1/r"}
        with fake({"works/10.1/r": {"message": RETRACTED}}):
            early, late = c.check(ref, "2024-05"), c.check(ref, "2009")
        self.assertEqual((early["status"], early["timing"]), ("retracted", "撤稿早于本文"))
        self.assertIn("不早于", late["timing"])

    def test_wrong_doi_but_real_title(self):
        with fake({"works?": {"message": {"items": [GRIM]}}, "doiRA": [{"status": "DOI does not exist"}]}):
            r = c.check({"title": "The GRIM Test: a simple technique detects numerous anomalies", "doi": "10.1177/y"})
        self.assertEqual(r["status"], "doi_not_found")
        self.assertIn("title_exists_as", r)

    def test_doi_points_elsewhere(self):
        with fake({"works/10.1177/x": {"message": GRIM}, "works?": {"message": {"items": []}}}):
            self.assertEqual(c.check({"title": "Deep learning for protein folding", "doi": "10.1177/x"})["status"], "title_mismatch")

    def test_other_registrar_is_not_called_fake(self):
        with fake({"doiRA": [{"RA": "ISTIC"}]}):
            self.assertEqual(c.check({"title": "某中文论文", "doi": "10.3969/j.issn.1"})["status"], "check_manually")

    def test_network_failure_is_not_a_finding(self):
        with fake({"works/": OSError("down")}):
            self.assertEqual(c.check({"title": "x", "doi": "10.1/a"})["status"], "lookup_failed")


if __name__ == "__main__":
    unittest.main()

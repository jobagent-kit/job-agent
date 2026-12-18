import unittest

import yaml

from tests.helpers import ROOT
import check_claims
import render_cv
import style_lint


class CvToolsTest(unittest.TestCase):
    def load(self, name):
        return yaml.safe_load((ROOT / "profile" / name).read_text(encoding="utf-8"))

    def test_master_cv_renders_without_placeholders(self):
        tex = render_cv.render(ROOT / "profile" / "master_cv.yaml", ROOT / "profile" / "template.tex")
        self.assertNotIn("{{", tex)
        self.assertIn("Alex Example", tex)

    def test_example_cv_data_renders(self):
        tex = render_cv.render(ROOT / "profile" / "cv_data.yaml", ROOT / "profile" / "template.tex")
        self.assertNotIn("{{", tex)

    def test_latex_special_characters_are_escaped(self):
        self.assertEqual(render_cv.tex("Item #1 & 100%"), r"Item \#1 \& 100\%")

    def test_master_cv_claims_match_the_pool(self):
        res = check_claims.check(self.load("master_cv.yaml"), self.load("cv_data.yaml"))
        self.assertTrue(res["ok"], res)

    def test_new_number_is_listed_as_estimate(self):
        cv = self.load("master_cv.yaml")
        cv["experience"][0]["bullets"][0] += " for 987654 users"
        res = check_claims.check(cv, self.load("cv_data.yaml"))
        self.assertIn("987654", [n["number"] for n in res["new_numbers"]])

    def test_invented_role_fails(self):
        cv = self.load("master_cv.yaml")
        cv["experience"][0]["company"] = "Invented Corp"
        res = check_claims.check(cv, self.load("cv_data.yaml"))
        self.assertFalse(res["ok"])

    def test_invented_skill_fails(self):
        cv = self.load("master_cv.yaml")
        cv["skills"][0]["items"].append("Haskell")
        res = check_claims.check(cv, self.load("cv_data.yaml"))
        self.assertFalse(res["ok"])

    def test_style_rules_catch_buzzwords_and_double_dash(self):
        self.assertTrue(style_lint.lint_text("Leveraged cutting-edge tools"))
        self.assertTrue(style_lint.lint_text("from 2020--2022"))

    def test_plain_sentence_passes_style_rules(self):
        self.assertEqual(style_lint.lint_text("Built an order API in Java that handles 2,000 requests per second."), [])


if __name__ == "__main__":
    unittest.main()

import unittest

from tests.helpers import load_scanner

GERMANY = {
    "country": "Germany",
    "country_words": ["deutschland", "de"],
    "commute_cities": ["berlin", "potsdam"],
    "remote_ok": ["europe", "eu", "emea", "dach"],
    "remote_maybe": ["netherlands", "austria"],
    "languages_needed": ["german"],
}


class ScannerLocationTest(unittest.TestCase):
    def setUp(self):
        self.scan = load_scanner()
        self.scan.apply_location(GERMANY)

    def job(self, location, workplace="", text="", ats=False):
        return self.scan.Job(source="linkedin", title="Backend Engineer", company="Contoso", url="https://example.com/1",
                             location=location, workplace=workplace, text=text, ats=ats)

    def test_empty_country_refuses_to_run(self):
        scan = load_scanner()
        with self.assertRaises(SystemExit):
            scan.apply_location({"country": ""})

    def test_commute_city_is_kept(self):
        self.assertEqual(self.scan.locate(self.job("Berlin, Germany", "onsite")), "")

    def test_other_city_in_country_is_filtered(self):
        self.assertIn("outside commute range", self.scan.locate(self.job("Munich, Germany", "hybrid")))

    def test_onsite_abroad_is_filtered(self):
        self.assertIn("outside Germany", self.scan.locate(self.job("Paris, France", "onsite")))

    def test_remote_in_allowed_region_is_kept(self):
        self.assertEqual(self.scan.locate(self.job("Europe", "remote")), "")

    def test_remote_limited_to_other_region_is_filtered(self):
        self.assertIn("remote limited to", self.scan.locate(self.job("United States", "remote")))

    def test_remote_maybe_region_is_kept_with_flag(self):
        j = self.job("Netherlands", "remote")
        self.assertEqual(self.scan.locate(j), "")
        self.assertTrue(any("Netherlands" in f for f in j.flags))

    def test_needed_language_is_flagged(self):
        j = self.job("Berlin, Germany", "onsite", text="We need fluent German and English for this role. " * 3)
        self.scan.locate(j)
        self.scan.check_text(j)
        self.assertIn("German required", j.flags)

    def test_empty_commute_list_accepts_whole_country(self):
        self.scan.apply_location({**GERMANY, "commute_cities": []})
        self.assertEqual(self.scan.locate(self.job("Munich, Germany", "onsite")), "")

    def test_fold_removes_accents(self):
        self.assertEqual(self.scan.fold("München Straße"), "munchen strasse")


if __name__ == "__main__":
    unittest.main()

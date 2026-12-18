import tempfile
import unittest
from datetime import date
from pathlib import Path

from tests import helpers  # noqa: F401
import gate

TODAY = date(2026, 6, 1)


def jd(body, title="Backend Engineer", location="Remote", posted="2026-05-25", source="linkedin"):
    return (f"# {title}\n\n- **Company:** Contoso\n- **Location:** {location}\n- **Posted:** {posted}\n- **Source:** {source}\n"
            f"\n---\n{body}\n")


class GateTest(unittest.TestCase):
    def run_gate(self, text, **kw):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "jd.md"
            p.write_text(text, encoding="utf-8")
            return gate.check(p, today=TODAY, **kw)

    def rules(self, res):
        return {s["rule"] for s in res["skips"]}

    def test_plain_ad_passes(self):
        res = self.run_gate(jd("We build APIs in Java and TypeScript. You will work with our team on payments."))
        self.assertEqual(res["verdict"], "pass")

    def test_citizenship_required_is_skipped(self):
        res = self.run_gate(jd("U.S. citizenship is required for this role."))
        self.assertIn("citizenship_required", self.rules(res))

    def test_citizenship_with_permit_alternative_is_a_note(self):
        res = self.run_gate(jd("Applicants must be an EU citizen or hold a valid work permit."))
        self.assertEqual(res["verdict"], "pass")

    def test_security_vetting_is_never_a_skip(self):
        res = self.run_gate(jd("The selected candidate will go through security vetting."))
        self.assertEqual(res["verdict"], "pass")
        self.assertIn("security_vetting", {n["rule"] for n in res["notes"]})

    def test_deadline_passed_is_skipped(self):
        res = self.run_gate(jd("Apply by 2026-05-01. We look forward to your application."))
        self.assertIn("deadline_passed", self.rules(res))

    def test_future_deadline_passes(self):
        res = self.run_gate(jd("Apply by 2026-07-01. We look forward to your application."))
        self.assertNotIn("deadline_passed", self.rules(res))

    def test_remote_locked_to_other_region_is_skipped(self):
        res = self.run_gate(jd("This is a remote role within the United States."))
        self.assertIn("remote_region_locked", self.rules(res))

    def test_manager_title_is_skipped(self):
        res = self.run_gate(jd("Lead a team of engineers.", title="Engineering Manager"))
        self.assertIn("manager_title", self.rules(res))

    def test_stale_ad_is_skipped(self):
        res = self.run_gate(jd("We build APIs.", posted="2025-01-01"), max_age_days=180)
        self.assertIn("stale_ad", self.rules(res))


if __name__ == "__main__":
    unittest.main()

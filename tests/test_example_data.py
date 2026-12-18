import re
import unittest

import yaml

from tests.helpers import ROOT

TEXT_SUFFIXES = {".md", ".yaml", ".yml", ".toml", ".py", ".ps1", ".cmd", ".csv", ".txt", ".tex", ".json"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL = re.compile(r"@(?:example\.(?:com|org|net)|users\.noreply\.github\.com|anthropic\.com)$", re.I)
KEY_RE = re.compile(r"\b(?:sk-or-v1-[0-9a-f]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16})\b")
PRIVATE_FILES = ["tracker.xlsx", "jobs.html", "profile/voice_sample.md", ".env"]


def shipped_files():
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if p.is_file() and not {".git", "__pycache__", "build", "applications", "logs", "reports"} & set(rel.parts):
            yield rel, p


class ExampleDataTest(unittest.TestCase):
    def test_profile_is_still_the_fictional_example(self):
        for name in ("cv_data.yaml", "master_cv.yaml"):
            data = yaml.safe_load((ROOT / "profile" / name).read_text(encoding="utf-8"))
            self.assertEqual(data["name"], "Alex Example", f"profile/{name} must keep the fictional example person")

    def test_only_example_email_addresses(self):
        bad = []
        for rel, p in shipped_files():
            if p.suffix.lower() in TEXT_SUFFIXES:
                for m in EMAIL_RE.finditer(p.read_text(encoding="utf-8", errors="ignore")):
                    if not ALLOWED_EMAIL.search(m.group(0)):
                        bad.append(f"{rel}: {m.group(0)}")
        self.assertEqual(bad, [], "use addresses at example.com instead of real ones")

    def test_no_api_keys_or_tokens(self):
        bad = [str(rel) for rel, p in shipped_files() if p.suffix.lower() in TEXT_SUFFIXES
               and KEY_RE.search(p.read_text(encoding="utf-8", errors="ignore"))]
        self.assertEqual(bad, [], "remove API keys and tokens")

    def test_no_private_files(self):
        self.assertEqual([f for f in PRIVATE_FILES if (ROOT / f).exists() and not (ROOT / f).is_dir()
                          and f in _tracked()], [])


def _tracked():
    import subprocess
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    return set(out.split("\n"))


if __name__ == "__main__":
    unittest.main()

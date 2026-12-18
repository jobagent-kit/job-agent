import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
CV_NAME = CONFIG.get("cv_name") or "Resume"
LETTER_NAME = CONFIG.get("cover_letter_name") or "Cover-Letter"
GATE = CONFIG.get("gate") or {}
JOB_SEARCH = str(CONFIG.get("job_search") or "jobspy").strip().lower()


def _path(p: str) -> Path:
    return ROOT / Path(os.path.expandvars(os.path.expanduser(str(p))))


OPENCLAW_WORKSPACE = _path(CONFIG.get("openclaw_workspace") or "~/.openclaw/workspace")
SOURCE_CSV = OPENCLAW_WORKSPACE / "seen_jobs.csv" if JOB_SEARCH == "openclaw" else _path(CONFIG.get("source_csv") or "inbox/jobs.csv")

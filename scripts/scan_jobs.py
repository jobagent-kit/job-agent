import argparse
import csv
import hashlib
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tracker
from settings import CONFIG, JOB_SEARCH, OPENCLAW_WORKSPACE, ROOT, SOURCE_CSV

HEADER = ["date_posted", "company", "title", "city", "url", "status", "reason", "source", "workplace", "flags", "score", "jd_path", "first_seen"]
DESC_DIR = ROOT / "inbox" / "descriptions"


def _clean(v) -> str:
    if v is None or (isinstance(v, float) and v != v):
        return ""
    return str(v).strip()


def _iso(v) -> str:
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return _clean(v)[:10]


def existing_urls(path: Path) -> set[str]:
    if not path.exists():
        return set()
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {tracker.normalize_url(r.get("url") or "") for r in csv.DictReader(f) if r.get("url")}


def search(s: dict, defaults: dict) -> list[dict]:
    from jobspy import scrape_jobs

    out = []
    for site in s.get("sites") or defaults.get("sites") or ["indeed", "linkedin"]:
        kw = dict(site_name=[site], search_term=s["term"], location=s.get("location"),
                  results_wanted=int(s.get("results") or defaults.get("results_per_search") or 20),
                  country_indeed=s.get("country_indeed") or defaults.get("country_indeed") or "usa",
                  description_format="markdown", linkedin_fetch_description=False, verbose=0)
        hours = s.get("hours_old") or defaults.get("hours_old")
        if hours:
            kw["hours_old"] = int(hours)
        if s.get("remote"):
            kw["is_remote"] = True
        try:
            df = scrape_jobs(**kw)
        except Exception as e:
            out.append({"error": f"{site} '{s['term']}': {type(e).__name__}: {e}"})
            continue
        for r in df.to_dict("records"):
            out.append({"site": site, **{k: r.get(k) for k in ("title", "company", "job_url", "location", "date_posted", "is_remote", "description")}})
    return out


def run_openclaw(dry_run: bool) -> int:
    scanner = OPENCLAW_WORKSPACE / "skills" / "job-search" / "scanner"
    if not (scanner / "scan.py").exists():
        print(json.dumps({"ok": False, "error": f"openclaw scanner not found in {scanner}: run openclaw\\install_skill.ps1 (README Part 2)"}))
        return 1
    steps = [["scan.py"] + (["--dry-run"] if dry_run else [])] + ([] if dry_run else [["discover.py"]])
    codes = []
    for step in steps:
        r = subprocess.run([sys.executable, *step], cwd=scanner, capture_output=True, text=True, encoding="utf-8", errors="replace")
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr[-3000:])
        codes.append(r.returncode)
    print(json.dumps({"ok": codes[0] == 0, "engine": "openclaw", "scanner": str(scanner), "exit_codes": codes,
                      "job_list": str(OPENCLAW_WORKSPACE / "seen_jobs.csv"), "report": str(OPENCLAW_WORKSPACE / "reports" / "latest.md")}))
    return codes[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Find new jobs: JobSpy searches from config.yaml 'search', or the openclaw scanner when job_search is openclaw.")
    ap.add_argument("--out", type=Path, default=SOURCE_CSV)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if JOB_SEARCH == "openclaw":
        return run_openclaw(args.dry_run)

    cfg = CONFIG.get("search") or {}
    searches = cfg.get("searches") or []
    if not searches:
        print(json.dumps({"ok": False, "error": "no searches in config.yaml (search.searches)"}))
        return 1
    try:
        import jobspy  # noqa: F401
    except ImportError:
        print(json.dumps({"ok": False, "error": "JobSpy is not installed: run  python -m pip install python-jobspy"}))
        return 1

    exclude = [str(w).lower() for w in cfg.get("exclude_title_words") or []]
    seen = existing_urls(args.out) | tracker.known_urls()
    today = date.today().isoformat()
    rows, errors, filtered = [], [], 0
    for s in searches:
        for j in search(s, cfg):
            if "error" in j:
                errors.append(j["error"])
                continue
            url = _clean(j["job_url"])
            title = _clean(j["title"])
            if not url or tracker.normalize_url(url) in seen:
                continue
            seen.add(tracker.normalize_url(url))
            if any(w in title.lower() for w in exclude):
                filtered += 1
                continue
            jd_path = ""
            desc = _clean(j["description"])
            if len(desc) >= 300 and not args.dry_run:
                DESC_DIR.mkdir(parents=True, exist_ok=True)
                p = DESC_DIR / f"{hashlib.sha1(url.encode('utf-8')).hexdigest()[:12]}.md"
                p.write_text(desc, encoding="utf-8")
                jd_path = str(p)
            remote = j["is_remote"]
            rows.append({"date_posted": _iso(j["date_posted"]), "company": _clean(j["company"]), "title": title,
                         "city": _clean(j["location"]) or "-", "url": url, "status": "", "reason": "", "source": j["site"],
                         "workplace": "remote" if (remote is True or _clean(remote).lower() == "true") else "",
                         "flags": "", "score": "", "jd_path": jd_path, "first_seen": today})

    if not args.dry_run and rows:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        new_file = not args.out.exists()
        with args.out.open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=HEADER)
            if new_file:
                w.writeheader()
            w.writerows(rows)
    print(json.dumps({"ok": True, "added": len(rows), "filtered_by_title": filtered, "errors": errors,
                      "out": str(args.out), "dry_run": args.dry_run,
                      "jobs": [f"{r['company']} | {r['title']} | {r['city']}" for r in rows[:50]]}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

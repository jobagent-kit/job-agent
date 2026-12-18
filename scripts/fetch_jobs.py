import argparse
import csv
import json
import random
import re
import sys
import time
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tracker
from settings import CV_NAME, SOURCE_CSV
from fetch_jd import FetchError, closed_reason, fetch, to_markdown

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = SOURCE_CSV
DEFAULT_APPS = ROOT / "applications"
BROWSER_KINDS = {"blocked", "disallowed", "too_short", "parse"}
CV_PDF = f"{CV_NAME}.pdf"


def slug(s: str, n: int) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    s = re.sub(r"\(.*?\)", "", s)
    s = re.sub(r"[^A-Za-z0-9.+#]+", "-", s).strip("-.")
    return s[:n].rstrip("-.") or "Unknown"


def folder_name(company: str, role: str, day: str) -> str:
    return f"{day}_{slug(company, 30)}_{slug(role, 50)}"


def unique_folder(apps_dir: Path, company: str, role: str, day: str, url: str, city: str = "") -> Path:
    base = folder_name(company, role, day)
    candidates = [base] + ([f"{base}_{slug(city, 20)}"] if city and city != "-" else []) + [f"{base}_{i}" for i in range(2, 50)]
    key = tracker.normalize_url(url)
    for name in candidates:
        folder = apps_dir / name
        jd = folder / "jd.md"
        if not jd.exists():
            return folder
        m = re.search(r"^- \*\*URL:\*\* (\S+)", jd.read_text(encoding="utf-8"), re.M)
        if m and tracker.normalize_url(m.group(1)) == key:
            return folder
    raise RuntimeError(f"no free folder name for {base}")


LEGAL_SUFFIX = re.compile(r"\b(oyj?|abp|ab|ltd|limited|inc|gmbh|plc|as|a/s|llc|corp|corporation|group|ag|bv|nv|sa|sas|srl|pty|kg|aps|societa cooperativa)\b\.?", re.I)
SOURCE_RANK = {"linkedin": 1, "indeed": 3}


def job_key(company: str, title: str) -> str:
    def norm(s: str) -> str:
        s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
        s = re.sub(r"\(.*?\)|\b(m/f/d|f/m/d|m/w/d|w/m/d)\b", " ", s)
        s = LEGAL_SUFFIX.sub(" ", s)
        s = re.sub(r"\s*[-–|,]\s*english\b", " ", s)
        return " ".join(re.findall(r"[a-z0-9.+#]+", s))
    return f"{norm(company)}|{norm(title)}"


def load_jobs(source: Path) -> list[dict]:
    with source.open(encoding="utf-8-sig", newline="") as f:
        jobs = []
        for r in csv.DictReader(f):
            status = (r.get("status") or "").strip().lower()
            if status in ("", "reported") and (r.get("url") or "").strip():
                jobs.append({k: (v or "").strip() for k, v in r.items() if k})
    seen, out = set(), []
    for j in jobs:
        key = tracker.normalize_url(j["url"])
        if key not in seen:
            seen.add(key)
            out.append(j)
    return out


def _is_linkedin(url: str) -> bool:
    return (urlparse(url).hostname or "").lower().endswith("linkedin.com")


def fetch_with_backoff(url: str, delay: float, backoff: float) -> dict:
    if _is_linkedin(url):
        time.sleep(delay + random.uniform(0, delay / 2))
    try:
        return fetch(url)
    except FetchError as e:
        if e.kind == "blocked" and _is_linkedin(url) and backoff > 0:
            time.sleep(backoff)
            return fetch(url)
        raise


def run(args) -> dict:
    jobs = load_jobs(args.source)
    retry = {
        tracker.normalize_url(r["job_url"])
        for r in tracker.rows(args.tracker)
        if r.get("status") == "error" and str(r.get("error") or "").startswith("network:")
    }
    known = tracker.known_urls(args.tracker) - retry
    todo = [j for j in jobs if tracker.normalize_url(j["url"]) not in known]
    todo.sort(key=lambda j: SOURCE_RANK.get(str(j.get("source") or "").strip().lower(), 0))
    if args.limit:
        todo = todo[: args.limit]
    today = date.today().isoformat()
    summary = {"source_rows": len(jobs), "already_tracked": len(jobs) - len([j for j in jobs if tracker.normalize_url(j["url"]) not in known]), "processed": 0, "fetched": [], "needs_browser": [], "skipped": [], "errors": []}
    if args.dry_run:
        summary["would_process"] = [j["url"] for j in todo]
        return summary

    seen_keys = {}
    for r in tracker.rows(args.tracker):
        if r.get("job_url") and r.get("status") not in ("error",):
            seen_keys.setdefault(job_key(r.get("company"), r.get("role")), r["job_url"])
    summary["duplicates"] = []

    for j in todo:
        url = j["url"]
        base = {"company": j.get("company"), "role": j.get("title"), "date_posted": j.get("date_posted"), "date_fetched": today}
        key = job_key(j.get("company"), j.get("title"))
        first = seen_keys.get(key)
        if first and tracker.normalize_url(first) != tracker.normalize_url(url):
            tracker.upsert(url, {**base, "status": "skipped", "decision": "skip", "error": f"duplicate of {first}"}, args.tracker)
            summary["duplicates"].append({"url": url, "duplicate_of": first})
            summary["processed"] += 1
            continue
        seen_keys.setdefault(key, url)
        saved = Path(j.get("jd_path") or "")
        try:
            if j.get("jd_path") and saved.is_file():
                d, jd_text, method = {}, saved.read_text(encoding="utf-8"), "saved"
                if not re.search(r"^- \*\*URL:\*\* \S+", jd_text, re.M):
                    jd_text = to_markdown({"title": j.get("title"), "company": j.get("company"), "location": j.get("city"), "posted": j.get("date_posted"), "url": url, "fetched": today, "method": "saved", "text": jd_text})
            else:
                d = fetch_with_backoff(url, args.delay, args.backoff)
                jd_text, method = to_markdown(d), "http"
        except FetchError as e:
            if e.kind == "expired":
                tracker.upsert(url, {**base, "status": "skipped", "decision": "skip", "error": f"expired: {e.detail}"}, args.tracker)
                summary["skipped"].append({"url": url, "reason": e.detail})
            elif e.kind in BROWSER_KINDS:
                tracker.upsert(url, {**base, "status": "needs_browser", "error": f"{e.kind}: {e.detail}"}, args.tracker)
                summary["needs_browser"].append({"url": url, "reason": f"{e.kind}: {e.detail}"})
            else:
                kind = f"{e.kind} (retried)" if tracker.normalize_url(url) in retry else e.kind
                tracker.upsert(url, {**base, "status": "error", "error": f"{kind}: {e.detail}"}, args.tracker)
                summary["errors"].append({"url": url, "reason": f"{e.kind}: {e.detail}"})
            summary["processed"] += 1
            continue
        folder = unique_folder(args.apps_dir, j.get("company") or d.get("company"), j.get("title") or d.get("title"), today, url, j.get("city", ""))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "jd.md").write_text(jd_text, encoding="utf-8")
        tracker.upsert(url, {**base, "status": "fetched", "fetch_method": method, "output_folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder), "error": None}, args.tracker)
        summary["fetched"].append({"url": url, "folder": str(folder)})
        summary["processed"] += 1
    return summary


def ingest(args) -> dict:
    row = next((r for r in tracker.rows(args.tracker) if tracker.normalize_url(r["job_url"]) == tracker.normalize_url(args.url)), None)
    if row is None:
        return {"ok": False, "error": "URL not in tracker; run `run` first"}
    text = args.text_file.read_text(encoding="utf-8").strip()
    if len(text) < 300:
        tracker.upsert(args.url, {"status": "error", "error": "browser fallback: page text too short (sign-in wall, captcha or removed posting)", "fetch_method": "browser"}, args.tracker)
        return {"ok": False, "error": "text too short"}
    reason = closed_reason(text)
    if reason:
        tracker.upsert(args.url, {"status": "skipped", "decision": "skip", "error": f"expired: page says: {reason}", "fetch_method": "browser"}, args.tracker)
        return {"ok": True, "skipped": f"expired: {reason}"}
    today = date.today().isoformat()
    folder = unique_folder(args.apps_dir, row.get("company"), row.get("role"), today, args.url)
    folder.mkdir(parents=True, exist_ok=True)
    d = {"title": args.title or row.get("role") or "", "company": row.get("company"), "location": args.location, "posted": row.get("date_posted"), "url": args.url, "fetched": today, "method": "browser", "text": text}
    (folder / "jd.md").write_text(to_markdown(d), encoding="utf-8")
    tracker.upsert(args.url, {"status": "fetched", "fetch_method": "browser", "date_fetched": today, "output_folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder), "error": None}, args.tracker)
    return {"ok": True, "folder": str(folder)}


def restore_one(url: str, tracker_path: Path = tracker.DEFAULT_TRACKER, apps_dir: Path = DEFAULT_APPS, source: Path = DEFAULT_SOURCE) -> dict:
    key = tracker.normalize_url(url)
    row = next((r for r in tracker.rows(tracker_path) if r.get("job_url") and tracker.normalize_url(r["job_url"]) == key), None)
    if row is None:
        return {"ok": False, "error": "job not in tracker"}
    if row.get("status") != "removed":
        return {"ok": False, "error": f"job is {row.get('status')}, not removed"}
    url = row["job_url"]
    folder = ROOT / row["output_folder"] if row.get("output_folder") else None
    if folder and (folder / "jd.md").exists():
        if (folder / "review.md").exists() and (folder / CV_PDF).exists():
            status = "done"
        elif (folder / "review_master.md").exists():
            status = "reviewed"
        else:
            status = "fetched"
        tracker.upsert(url, {"status": status, "error": None}, tracker_path)
        return {"ok": True, "status": status, "folder": str(folder), "how": "folder was back"}
    today = date.today().isoformat()
    src = None
    if source.exists():
        with source.open(encoding="utf-8-sig", newline="") as f:
            src = next((r for r in csv.DictReader(f) if tracker.normalize_url(r.get("url") or "") == key), None)
    saved = Path((src or {}).get("jd_path") or "")
    if src and src.get("jd_path") and saved.is_file():
        jd_text, method = saved.read_text(encoding="utf-8"), "saved"
        if not re.search(r"^- \*\*URL:\*\* \S+", jd_text, re.M):
            jd_text = to_markdown({"title": row.get("role"), "company": row.get("company"), "location": src.get("city"), "posted": src.get("date_posted"), "url": url, "fetched": today, "method": "saved", "text": jd_text})
    else:
        try:
            jd_text, method = to_markdown(fetch(url)), "http"
        except FetchError as e:
            if e.kind == "expired":
                tracker.upsert(url, {"status": "skipped", "decision": "skip", "error": f"expired: {e.detail}"}, tracker_path)
                return {"ok": True, "status": "skipped", "how": f"the ad has closed: {e.detail}"}
            tracker.upsert(url, {"status": "needs_browser", "error": f"restored; {e.kind}: {e.detail}"}, tracker_path)
            return {"ok": True, "status": "needs_browser", "how": "couldn't download it; open the ad or run /apply-jd with the link"}
    folder = unique_folder(apps_dir, row.get("company"), row.get("role"), today, url, (src or {}).get("city", ""))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "jd.md").write_text(jd_text, encoding="utf-8")
    tracker.upsert(url, {"status": "fetched", "fetch_method": method, "date_fetched": today, "error": None, "decision": None,
                         "output_folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder)}, tracker_path)
    return {"ok": True, "status": "fetched", "folder": str(folder), "how": method}


def add(args) -> dict:
    import hashlib

    text = args.text_file.read_text(encoding="utf-8").strip() if args.text_file else ""
    url = args.url or f"https://manual.local/{hashlib.sha1(text.encode('utf-8')).hexdigest()[:10]}"
    existing = next((r for r in tracker.rows(args.tracker) if tracker.normalize_url(r["job_url"]) == tracker.normalize_url(url)), None)
    if existing and existing.get("output_folder") and (ROOT / existing["output_folder"] / "jd.md").exists() and not args.force:
        return {"ok": True, "existing": True, "folder": str(ROOT / existing["output_folder"]), "status": existing.get("status")}
    today = date.today().isoformat()
    if text:
        if len(text) < 300:
            return {"ok": False, "error": "text too short to be a job ad"}
        d = {"title": args.role or "", "company": args.company or "", "location": args.location, "url": url, "fetched": today, "method": "manual", "text": text}
        method = "manual"
    else:
        try:
            d = fetch(url)
        except FetchError as e:
            return {"ok": False, "error": e.kind, "detail": e.detail, "hint": "expired" if e.kind == "expired" else "use the built-in browser, save the ad text to a file, and rerun with --text-file"}
        method = "http"
    company = args.company or d.get("company") or "Unknown"
    role = args.role or d.get("title") or "Role"
    d["company"], d["title"] = company, role
    folder = unique_folder(args.apps_dir, company, role, today, url, args.location or "")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "jd.md").write_text(to_markdown(d), encoding="utf-8")
    tracker.upsert(url, {"company": company, "role": role, "date_fetched": today, "status": "fetched", "fetch_method": method,
                         "output_folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder), "error": None}, args.tracker)
    return {"ok": True, "folder": str(folder), "company": company, "role": role, "method": method}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fetch new job ads from the job list CSV (config.yaml source_csv) into application folders and tracker.xlsx.")
    ap.add_argument("--tracker", type=Path, default=tracker.DEFAULT_TRACKER)
    ap.add_argument("--apps-dir", type=Path, default=DEFAULT_APPS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--delay", type=float, default=6.0, help="seconds between LinkedIn requests (plus jitter)")
    r.add_argument("--backoff", type=float, default=60.0, help="seconds to wait before one retry after a LinkedIn 429")
    r.add_argument("--dry-run", action="store_true")
    i = sub.add_parser("ingest", help="save page text captured with the browser fallback")
    i.add_argument("--url", required=True)
    i.add_argument("--text-file", type=Path, required=True)
    i.add_argument("--title")
    i.add_argument("--location")
    a = sub.add_parser("add", help="add one job by hand (URL, or ad text from a file) for /apply-jd")
    a.add_argument("--url")
    a.add_argument("--text-file", type=Path)
    a.add_argument("--company")
    a.add_argument("--role")
    a.add_argument("--location")
    a.add_argument("--force", action="store_true", help="re-create the folder even if the job is already tracked")
    rs = sub.add_parser("restore", help="bring back a job marked 'removed' (its folder was deleted)")
    rs.add_argument("--url", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "add" and not (args.url or args.text_file):
        ap.error("add needs --url or --text-file")
    try:
        if args.cmd == "restore":
            res = restore_one(args.url, args.tracker, args.apps_dir)
        else:
            res = {"run": run, "ingest": ingest, "add": add}[args.cmd](args)
    except tracker.TrackerLocked as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

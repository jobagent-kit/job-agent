import argparse
import html
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from settings import CONFIG

BLOCKED_HOSTS = {str(h).strip().lower().removeprefix("www.") for h in (CONFIG.get("browser_only_hosts") or []) if str(h).strip()}
MIN_CHARS = 600
BLOCK_TAGS = ["p", "li", "h1", "h2", "h3", "h4", "br", "div", "section", "tr"]
CLOSED_RE = re.compile(
    r"no longer accepting applications|this job (?:has )?expired|job (?:posting )?is no longer available"
    r"|(?:opportunity|position|role|vacancy|posting) is no longer available"
    r"|position has been filled|applications? (?:are|is) (?:now )?closed|this (?:job|position|vacancy) is (?:now )?closed",
    re.I,
)


def closed_reason(text: str) -> str | None:
    m = CLOSED_RE.search(text or "")
    return m.group(0) if m else None


class FetchError(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def html_to_text(fragment: str) -> str:
    soup = BeautifulSoup(fragment, "html.parser")
    for t in soup(["script", "style", "noscript", "svg", "button", "form"]):
        t.decompose()
    for li in soup.find_all("li"):
        li.insert_before("\n- ")
    for h in soup.find_all(["h1", "h2", "h3", "h4", "strong", "b"]):
        if h.get_text(strip=True) and len(h.get_text(strip=True)) < 80 and h.name.startswith("h"):
            h.insert_before("\n\n### ")
    for t in soup.find_all(BLOCK_TAGS):
        t.insert_after("\n")
    text = soup.get_text()
    text = html.unescape(text).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.splitlines()]
    out, blank = [], 0
    for l in lines:
        if l in ("-", "###"):
            continue
        if not l:
            blank += 1
            if blank == 1:
                out.append("")
            continue
        blank = 0
        out.append(l)
    return "\n".join(out).strip()


def _get(url: str) -> requests.Response:
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9,fi;q=0.8"}, timeout=25)
    except requests.RequestException as e:
        raise FetchError("network", str(e)[:200])
    if r.status_code in (404, 410):
        raise FetchError("expired", f"HTTP {r.status_code}")
    if r.status_code in (401, 403, 429, 999):
        raise FetchError("blocked", f"HTTP {r.status_code}")
    if r.status_code >= 400:
        raise FetchError("http", f"HTTP {r.status_code}")
    return r


def _jsonld_posting(soup: BeautifulSoup) -> dict | None:
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if isinstance(it, dict) and it.get("@type") in ("JobPosting", ["JobPosting"]):
                return it
    return None


def _location(p: dict) -> str:
    locs = p.get("jobLocation") or []
    locs = locs if isinstance(locs, list) else [locs]
    parts = []
    for l in locs:
        a = (l or {}).get("address") or {}
        if isinstance(a, dict):
            parts.append(", ".join(x for x in (a.get("addressLocality"), a.get("addressCountry") if isinstance(a.get("addressCountry"), str) else None) if x))
    if p.get("jobLocationType") == "TELECOMMUTE":
        parts.append("Remote")
    return "; ".join(x for x in parts if x)


def fetch_linkedin(url: str) -> dict:
    m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", url) or re.search(r"currentJobId=(\d+)", url)
    if not m:
        raise FetchError("parse", "no LinkedIn job id in URL")
    r = _get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}")
    soup = BeautifulSoup(r.text, "html.parser")
    desc = soup.select_one(".show-more-less-html__markup") or soup.select_one(".description__text")
    if not desc:
        raise FetchError("parse", "LinkedIn description block not found")
    closed = soup.find(string=re.compile(r"No longer accepting applications", re.I))
    crit = {}
    for li in soup.select(".description__job-criteria-item"):
        k = li.select_one(".description__job-criteria-subheader")
        v = li.select_one(".description__job-criteria-text")
        if k and v:
            crit[k.get_text(strip=True)] = v.get_text(strip=True)

    def txt(sel):
        el = soup.select_one(sel)
        return el.get_text(" ", strip=True) if el else ""

    return {
        "title": txt(".top-card-layout__title") or txt("h2"),
        "company": txt(".topcard__org-name-link") or txt(".topcard__flavor"),
        "location": txt(".topcard__flavor--bullet"),
        "posted": txt(".posted-time-ago__text"),
        "status": "closed" if closed else "open",
        "criteria": crit,
        "text": html_to_text(str(desc)),
    }


def fetch_generic(url: str) -> dict:
    r = _get(url)
    soup = BeautifulSoup(r.text, "html.parser")
    p = _jsonld_posting(soup)
    if p and p.get("description"):
        org = p.get("hiringOrganization") or {}
        return {
            "title": p.get("title", ""),
            "company": org.get("name", "") if isinstance(org, dict) else str(org),
            "location": _location(p),
            "posted": p.get("datePosted", ""),
            "deadline": p.get("validThrough", ""),
            "employment_type": p.get("employmentType", ""),
            "status": "open",
            "text": html_to_text(html.unescape(p["description"])),
        }
    main = soup.find("main") or soup.find("article") or soup.body
    title = soup.find("h1")
    return {
        "title": title.get_text(" ", strip=True) if title else (soup.title.string if soup.title else ""),
        "company": "",
        "location": "",
        "posted": "",
        "status": "unknown",
        "text": html_to_text(str(main)) if main else "",
    }


def fetch(url: str) -> dict:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host in BLOCKED_HOSTS:
        raise FetchError("disallowed", f"{host} forbids automated access (robots.txt); use the browser fallback or open manually")
    data = fetch_linkedin(url) if host.endswith("linkedin.com") else fetch_generic(url)
    if data.get("status") == "closed":
        raise FetchError("expired", "posting no longer accepting applications")
    reason = closed_reason(data.get("text", ""))
    if reason:
        raise FetchError("expired", f"page says: {reason}")
    deadline = str(data.get("deadline") or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", deadline) and deadline < date.today().isoformat():
        raise FetchError("expired", f"application deadline {deadline} has passed")
    if len(data.get("text", "")) < MIN_CHARS:
        raise FetchError("too_short", f"only {len(data.get('text', ''))} chars extracted; needs browser fallback")
    data["url"] = url
    data["fetched"] = date.today().isoformat()
    data["method"] = "http"
    return data


def to_markdown(d: dict) -> str:
    meta = [
        ("Company", d.get("company")),
        ("Location", d.get("location")),
        ("Posted", d.get("posted")),
        ("Deadline", d.get("deadline")),
        ("Employment type", d.get("employment_type")),
        ("URL", d.get("url")),
        ("Fetched", f"{d.get('fetched')} ({d.get('method')})"),
    ]
    meta += list((d.get("criteria") or {}).items())
    head = "\n".join(f"- **{k}:** {v}" for k, v in meta if v)
    return f"# {d.get('title', '').strip()}\n\n{head}\n\n---\n\n{d['text'].strip()}\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fetch a job ad over plain HTTP and save it as clean Markdown.")
    ap.add_argument("url")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        d = fetch(args.url)
    except FetchError as e:
        print(json.dumps({"ok": False, "error": e.kind, "detail": e.detail, "url": args.url}))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(to_markdown(d), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out), "title": d.get("title"), "company": d.get("company"), "chars": len(d["text"])}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

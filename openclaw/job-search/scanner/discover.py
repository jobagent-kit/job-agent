import argparse
import concurrent.futures as cf
import logging
import re
import sys
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

import scan
from scan import READERS, REGISTRY, REGISTRY_FIELDS, allowed, fold, load_csv, norm_company, save_csv, tomllib

UA = scan.FEED_UA
CAREER_RE = r"career|jobs?\b|join|open positions|work with us|hiring|vacanc"
CAREER_PATHS = ["/careers", "/en/careers", "/jobs", "/join-us"]
FEEDS = [
    ("greenhouse", r"greenhouse\.io/embed/job_board(?:/js)?\?for=([a-z0-9_-]+)", "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"),
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?!embed)([a-z0-9_-]+)", "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"),
    ("lever", r"jobs\.(?:eu\.)?lever\.co/([a-z0-9_.-]+)", "https://api.lever.co/v0/postings/{}?mode=json"),
    ("workable", r"apply\.workable\.com/([a-z0-9_-]+)", "https://apply.workable.com/api/v1/widget/accounts/{}?details=true"),
    ("ashby", r"jobs\.ashbyhq\.com/([a-z0-9_.-]+)", "https://api.ashbyhq.com/posting-api/job-board/{}"),
    ("personio", r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)", "https://{}.jobs.personio.de/xml"),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/([a-z0-9_-]+)", "https://api.smartrecruiters.com/v1/companies/{}/postings"),
    ("teamtailor", r"([a-z0-9-]+)\.teamtailor\.com", "https://{}.teamtailor.com/jobs.rss"),
    ("workday", r"([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[a-z]{2}/)?(?!wday)([a-z0-9_-]+)", "https://{0}.{1}.myworkdayjobs.com/wday/cxs/{0}/{2}/jobs"),
]
UNSUPPORTED = [("recruitee", r"\.recruitee\.com"), ("talentadore", r"talentadore"),
               ("hr-manager", r"hr-manager\.net"), ("varbi", r"varbi\.com"), ("reachmee", r"reachmee"), ("jobylon", r"jobylon"),
               ("workday", r"myworkdayjobs\.com"), ("successfactors", r"successfactors|jobs\.sap\.com")]
GUESS = ["greenhouse", "lever", "ashby", "teamtailor", "personio"]
log = logging.getLogger("discover")


def page(url: str):
    try:
        if not allowed(url):
            return None
        r = requests.get(url, headers=UA, timeout=12)
    except Exception:
        return None
    return r if r.ok and "html" in r.headers.get("content-type", "") else None


def feed_works(platform: str, url: str, name: str):
    try:
        return READERS[platform](url, name)
    except Exception:
        return None


def home_jobs(jobs) -> bool:
    return any(scan.near_home(j.location) or re.search(r"\bremote\b", fold(j.location)) for j in jobs)


def find_website(name: str):
    words = re.findall(r"[a-z0-9]+", norm_company(name))
    if not words:
        return None
    stems = list(dict.fromkeys(["".join(words), "-".join(words), words[0]]))
    for stem in stems:
        for tld in dict.fromkeys(scan.DOMAINS + ["com", "io", "ai"]):
            r = page(f"https://www.{stem}.{tld}") or page(f"https://{stem}.{tld}")
            if not r:
                continue
            title = fold((BeautifulSoup(r.text, "html.parser").title or BeautifulSoup("", "html.parser")).get_text())
            if words[0] in title or words[0] in fold(urlparse(r.url).hostname):
                if not re.search(r"for sale|parked|domain", title):
                    return r
    return None


def detect(html: str, final_url: str, name: str):
    hay = html + " " + final_url
    for platform, pat, tpl in FEEDS:
        for slug in dict.fromkeys(re.findall(pat, hay, re.I)):
            parts = slug if isinstance(slug, tuple) else (slug,)
            if parts[0].lower() in ("www", "app", "embed", "career", "careers", "jobs", "my-applications"):
                continue
            url = tpl.format(*parts)
            jobs = feed_works(platform, url, name)
            if jobs is not None and (jobs or platform != "smartrecruiters"):
                return platform, url
    if "teamtailor" in hay.lower():
        o = urlparse(final_url)
        url = f"{o.scheme}://{o.netloc}/jobs.rss"
        if feed_works("teamtailor", url, name) is not None:
            return "teamtailor", url
    for platform, pat in UNSUPPORTED:
        if re.search(pat, hay, re.I):
            return platform, ""
    return "", ""


def careers_pages(home) -> list:
    soup = BeautifulSoup(home.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        if re.search(CAREER_RE, fold(a.get_text(" ") + " " + a["href"])):
            links.append(urljoin(home.url, a["href"]))
    links += [urljoin(home.url, p) for p in CAREER_PATHS]
    out = []
    for u in list(dict.fromkeys(links))[:8]:
        if re.search(r"linkedin|facebook|instagram|twitter|x\.com|youtube|mailto:", u):
            continue
        r = page(u)
        if r:
            out.append(r)
        if len(out) >= 3:
            break
    return out


def guess_feed(name: str):
    words = re.findall(r"[a-z0-9]+", norm_company(name))
    for slug in dict.fromkeys(["".join(words), "-".join(words), "".join(words) + re.sub(r"[^a-z]", "", fold(scan.COUNTRY))]):
        for platform in GUESS:
            tpl = next(t for p, _, t in FEEDS if p == platform)
            jobs = feed_works(platform, tpl.format(slug), name)
            if jobs and home_jobs(jobs):
                return platform, tpl.format(slug)
    return "", ""


def check(c: dict) -> dict:
    c["last_checked"] = date.today().isoformat()
    if c.get("status") == "ok" and c.get("feed_url") and feed_works(c["platform"], c["feed_url"], c["name"]) is not None:
        c["fails"] = "0"
        return c
    platform, feed, pages = "", "", []
    if c.get("careers_url"):
        platform, feed = detect("", c["careers_url"], c["name"])
        known = page(c["careers_url"])
        if not feed and known:
            pages = [known]
            platform, feed = detect(known.text, known.url, c["name"])
    home = None
    if not feed:
        home = page(c["website"]) if c.get("website") else find_website(c["name"])
    if home:
        c["website"] = f"{urlparse(home.url).scheme}://{urlparse(home.url).netloc}"
        platform, feed = detect(home.text, home.url, c["name"])
        found = [] if feed or pages else careers_pages(home)
        for p in found:
            if feed:
                break
            c["careers_url"] = p.url
            platform, feed = detect(p.text, p.url, c["name"])
        pages += found
    if feed:
        c.update(platform=platform, feed_url=feed, method="platform feed", status="ok", fails="0")
        return c
    for p in pages:
        if feed_works("page", p.url, c["name"]):
            c.update(platform="page", feed_url=p.url, careers_url=p.url, method="careers page links", status="ok", fails="0")
            return c
    if platform:
        c.update(platform=platform, method="", status="no feed")
        return c
    if home or pages:
        c["status"] = "no feed" if pages else "no jobs page"
    platform, feed = guess_feed(c["name"])
    if feed:
        c.update(platform=platform, feed_url=feed, method="platform feed (guessed slug)", status="ok", fails="0")
    elif not home and not pages:
        c["status"] = "not found"
    return c


def safe_check(c: dict) -> dict:
    try:
        return check(c)
    except Exception as e:
        log.warning("%s: %s", c["name"], str(e)[:120])
        c["status"] = "error"
        return c


def add(registry: list[dict], known: set, name: str, **fields) -> int:
    key = norm_company(name)
    if not key or key in known:
        return 0
    known.add(key)
    registry.append({"name": name, "status": "new", "fails": "0", **fields})
    return 1


def feed_name(platform: str, url: str) -> str:
    try:
        r = requests.get(url, headers=UA, timeout=20)
        if platform == "greenhouse":
            return (r.json().get("jobs") or [{}])[0].get("company_name", "")
        if platform == "teamtailor":
            return re.search(r"<title>(.*?)</title>", r.text).group(1).strip()
        if platform == "workable":
            return r.json().get("name", "")
    except Exception:
        pass
    return ""


def seed(registry: list[dict], cfg: dict) -> int:
    known = {norm_company(c["name"]) for c in registry}
    added = 0
    for platform, slugs in cfg.get("ats", {}).items():
        tpl = next(t for p, _, t in FEEDS if p == platform)
        for s in slugs:
            jobs = feed_works(platform, tpl.format(s), s)
            name = (feed_name(platform, tpl.format(s)) or s.title()).split(" - ")[0].strip()
            if norm_company(name) not in known:
                registry.append({"name": name, "feed_url": tpl.format(s), "platform": platform, "method": "platform feed",
                                 "source": "config", "status": "ok" if jobs is not None else "new", "fails": "0"})
                known.add(norm_company(name))
                added += 1
    rows = load_csv(scan.workspace_path(cfg) / "seen_jobs.csv")
    for r in rows:
        key = norm_company(r["company"])
        if key and key not in known and r.get("source") in ("linkedin", "indeed", "") and scan.near_home(r["city"]):
            registry.append({"name": scan.clean_name(r["company"]),
                             "source": f"boards:{r.get('source') or 'seen_jobs'}", "status": "new", "fails": "0"})
            known.add(key)
            added += 1
    return added


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Find careers pages and job feeds for companies in companies.csv.")
    ap.add_argument("--seed", action="store_true", help="add companies from seen_jobs.csv and config [ats]")
    ap.add_argument("--recheck-days", type=int, default=30)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--status", default="", help="also recheck companies with this status now, e.g. 'no feed'")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    cfg = tomllib.loads((scan.HERE / "config.toml").read_text(encoding="utf-8"))
    scan.apply_location(cfg.get("location", {}))
    registry = load_csv(REGISTRY)
    if args.seed:
        log.info("seeded %d companies", seed(registry, cfg))
    due = (date.today() - timedelta(days=args.recheck_days)).isoformat()
    todo = [c for c in registry if c.get("status") in ("new", "error", "") or (c.get("last_checked") or "") < due or c.get("status") == args.status]
    if args.limit:
        todo = todo[: args.limit]
    log.info("checking %d of %d companies", len(todo), len(registry))
    with cf.ThreadPoolExecutor(6) as ex:
        for c in ex.map(safe_check, todo):
            log.info("%-30s %-12s %-16s %s", c["name"][:30], c.get("status"), c.get("platform", ""), c.get("feed_url") or c.get("careers_url") or c.get("website", ""))
    feeds = set()
    for c in registry:
        if c.get("status") == "ok":
            if c["feed_url"] in feeds:
                c["status"] = "duplicate"
            feeds.add(c["feed_url"])
    save_csv(REGISTRY, registry, REGISTRY_FIELDS)
    ok = [c for c in registry if c.get("status") == "ok"]
    by = {}
    for c in ok:
        by[c["platform"]] = by.get(c["platform"], 0) + 1
    statuses = {}
    for c in registry:
        statuses[c.get("status")] = statuses.get(c.get("status"), 0) + 1
    print(f"registry: {len(registry)} companies · {len(ok)} with a working feed {by} · statuses {statuses}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

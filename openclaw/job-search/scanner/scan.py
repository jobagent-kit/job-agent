import argparse
import csv
import hashlib
import html
import json
import logging
import os
import random
import re
import sys
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

HERE = Path(__file__).resolve().parent
REGISTRY = HERE / "companies.csv"
REGISTRY_FIELDS = ["name", "website", "careers_url", "method", "feed_url", "platform", "source", "last_checked", "status", "fails"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
FEED_UA = {"User-Agent": "Mozilla/5.0 (compatible; openclaw-job-scan/1.0; personal job search, one request per feed per scan)"}
FIELDS = ["date_posted", "company", "title", "city", "url", "status", "reason", "source", "workplace", "flags", "score", "jd_path", "first_seen"]
PRIORITY = {"greenhouse": 0, "teamtailor": 0, "workable": 0, "lever": 0, "ashby": 0, "personio": 0, "smartrecruiters": 0, "workday": 0, "careers page": 0, "indeed": 2, "linkedin": 3}
log = logging.getLogger("scan")

PLACES = ["united states", "usa", "u.s.", "us", "canada", "north america", "americas", "latin america", "latam", "south america",
          "brazil", "mexico", "argentina", "chile", "colombia", "india", "apac", "asia", "singapore", "australia", "new zealand", "japan",
          "china", "hong kong", "korea", "philippines", "indonesia", "malaysia", "vietnam", "pakistan", "africa", "south africa", "nigeria",
          "kenya", "egypt", "middle east", "uae", "dubai", "saudi arabia", "israel", "turkey", "ukraine", "united kingdom", "uk", "england",
          "scotland", "london", "ireland", "switzerland", "serbia", "europe", "european union", "eu", "eea", "emea", "dach", "nordics",
          "austria", "belgium", "bulgaria", "croatia", "cyprus", "czech", "denmark", "estonia", "finland", "france", "germany", "greece",
          "hungary", "italy", "latvia", "lithuania", "luxembourg", "malta", "netherlands", "poland", "portugal", "romania", "slovakia",
          "slovenia", "spain", "sweden", "norway", "iceland"]
REMOTE_RE = r"\bremote\b|work from (home|anywhere)|distributed team"
CORE_RE = r"(?!)"
OTHER_LANG_RE = r"\b(java(?!script)|python|golang|ruby|php|kotlin|scala|rust|elixir|node\.?js|c\+\+)\b"
CITIZENSHIP_RE = (r"citizenship (is |are )?(required|mandatory|needed)|must (be|hold) (a |an )?[a-z]+ citizen|"
                  r"(requires?|need) (a |an )?[a-z]+ citizenship|\b[a-z]+ citizens? only|security clearance (is )?required")
CONTRACT_RE = r"\bfreelanc\w*|\bcontract (role|position|assignment)|fixed.term"
REGION_RES = [
    r"\b(" + "|".join(re.escape(x) for x in PLACES) + r")[ -](only|based)\b",
    r"(?:must|need to|required to|should|have to)\s+(?:be\s+)?(?:physically\s+)?(?:located|based|resid\w*|living|live)\s+(?:with)?in\s+(?:the\s+)?([a-z][a-z .]{2,30}?)(?=[.,;:)\n]| or | and | to | time)",
    r"(?:authori[sz]ed|eligible|legally (?:able|allowed)|right) to work in (?:the\s+)?([a-z][a-z .]{1,30}?)(?=[.,;:)\n]| without| and| or)",
]
INDEED_COUNTRY, COUNTRY = "", ""
HOME_WORDS, HOME_CODES, COMMUTE, REMOTE_OK, REMOTE_MAYBE, LANG_RES, DOMAINS = [], [], [], [], [], [], []
REMOTE_OK_TEXT_RE = r"(?!)"
SCORE = [(CORE_RE, 3)]


def words(v) -> list[str]:
    return [fold(x).strip() for x in (v or []) if str(x).strip()]


def apply_location(loc: dict) -> None:
    global INDEED_COUNTRY, COUNTRY, HOME_WORDS, HOME_CODES, COMMUTE, REMOTE_OK, REMOTE_MAYBE, LANG_RES, DOMAINS, REMOTE_RE, REMOTE_OK_TEXT_RE
    COUNTRY = str(loc.get("country") or "").strip()
    if not COUNTRY:
        raise SystemExit("Set your location first: fill in [location] (country, country_words, commute_cities, remote_ok) in " + str(HERE / "config.toml"))
    INDEED_COUNTRY = str(loc.get("indeed_country") or "").strip().lower()
    home = list(dict.fromkeys(words([COUNTRY]) + words(loc.get("country_words"))))
    HOME_WORDS = [w for w in home if len(w) > 3 or "." in w]
    HOME_CODES = [w for w in home if w not in HOME_WORDS]
    COMMUTE = words(loc.get("commute_cities"))
    REMOTE_OK = list(dict.fromkeys(words(loc.get("remote_ok")) + ["anywhere", "worldwide", "global"]))
    REMOTE_MAYBE = words(loc.get("remote_maybe"))
    DOMAINS = words(loc.get("website_domains")) or ["com"]
    if extra := words(loc.get("remote_words")):
        REMOTE_RE += "|" + "|".join(re.escape(w) for w in extra)
    ok = "|".join(re.escape(w) for w in REMOTE_OK + HOME_WORDS)
    REMOTE_OK_TEXT_RE = rf"remote[^.\n]{{0,60}}\b({ok})\b|\b({ok})\b[^.\n]{{0,30}}remote"
    LANG_RES = []
    for lang in words(loc.get("languages_needed")):
        l = re.escape(lang)
        LANG_RES.append((rf"fluent (in )?{l}|{l} (language )?(skills? )?(is |are )?(required|mandatory|a must|needed|essential)|"
                         rf"excellent {l}|native(-level)? {l}|proficiency in {l}|business.level {l}|{l} and english|english and {l}",
                         f"{lang.title()} required"))
    for pattern, flag in ((x.get("pattern"), x.get("flag")) for x in loc.get("language_patterns") or []):
        if pattern and flag:
            LANG_RES.append((pattern, flag))


def is_home(text: str) -> bool:
    t = fold(text)
    return bool(has_word(HOME_WORDS, t)) or any(re.search(rf"(^|[,(/;]\s*){re.escape(c)}\s*\)?$", t) for c in HOME_CODES)


def apply_profile(profile: dict) -> None:
    global CORE_RE, OTHER_LANG_RE, SCORE
    CORE_RE = profile.get("core_stack") or CORE_RE
    if profile.get("other_languages"):
        OTHER_LANG_RE = r"\b(" + profile["other_languages"] + r")\b"
    SCORE = [(CORE_RE, 3)] + [(s["pattern"], int(s["weight"])) for s in profile.get("score", [])]


@dataclass
class Job:
    source: str
    title: str
    company: str
    url: str
    location: str = ""
    workplace: str = ""
    remote_hint: bool = False
    posted: str = ""
    deadline: str = ""
    text: str = ""
    ats: bool = False
    city: str = ""
    in_home: bool = False
    flags: list = field(default_factory=list)
    reason: str = ""
    score: int = 0
    fill: object = None
    fill_url: str = ""


FOLD = str.maketrans({"ß": "ss", "ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "ł": "l", "Ł": "l", "đ": "d", "Đ": "d", "þ": "th"})


def fold(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "").translate(FOLD)).encode("ascii", "ignore").decode().lower()


def md(fragment: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", markdownify(fragment or "", heading_style="ATX")).strip()


def iso(v) -> str:
    if v in (None, "") or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000, timezone.utc).date().isoformat()
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    s = str(v).strip()
    if re.match(r"\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    try:
        return parsedate_to_datetime(s).date().isoformat()
    except (TypeError, ValueError):
        return ""


def normalize_url(url: str) -> str:
    u = urlparse(url.strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    q = parse_qs(u.query)
    if host.endswith("linkedin.com"):
        m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", u.path)
        job_id = m.group(1) if m else (q.get("currentJobId") or [""])[0]
        if job_id:
            return f"https://linkedin.com/jobs/view/{job_id}"
    keep = "&".join(f"{k}={q[k][0]}" for k in ("jk", "gh_jid") if k in q)
    return f"https://{host}{u.path.rstrip('/')}".lower() + (f"?{keep}" if keep else "")


def norm_company(company: str) -> str:
    c = re.sub(r"\b(oyj|oy|ab|ag|as|aps|bv|nv|sa|sas|sarl|srl|spa|gmbh|kg|ltd|limited|pty|inc|plc|llc|group|corporation|corp|a/s|s\.p\.a)\b\.?", "", fold(company).split(" - ")[0])
    return re.sub(r"[^a-z0-9#+]+", " ", c).strip()


def job_key(company: str, title: str, city: str) -> str:
    t = fold(re.sub(r"\(.*?\)", "", title or ""))
    return "|".join([norm_company(company)] + [re.sub(r"[^a-z0-9#+]+", " ", x).strip() for x in (t, fold(city))])


def clean_name(company: str) -> str:
    return re.sub(r"[\s,]+(Oyj|Oy|Ab|AB|AG|AS|ApS|BV|B\.V\.|NV|SA|SAS|GmbH|GmbH & Co\. KG|Ltd\.?|Limited|Pty Ltd|Plc|PLC|Inc\.?|LLC)$", "",
                  company.split(" - ")[0].strip())


def near_home(location: str) -> bool:
    loc = fold(location)
    return is_home(loc) or bool(has_word(COMMUTE, loc))


def learn_companies(jobs: list, registry: list[dict]) -> int:
    known = {norm_company(c["name"]) for c in registry}
    added = 0
    for j in jobs:
        key = norm_company(j.company)
        if j.source in ("linkedin", "indeed") and key and key not in known and near_home(j.location):
            name = clean_name(j.company)
            registry.append({"name": name, "source": f"boards:{j.source}", "status": "new", "fails": "0"})
            known.add(key)
            added += 1
    return added


def slug(s: str, n: int) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", fold(s)).strip("-")[:n] or "x"


def has_word(words, text: str) -> str:
    return next((w for w in words if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", text)), "")


def region(text: str):
    if is_home(text) or has_word(REMOTE_OK, text):
        return None
    if w := has_word(REMOTE_MAYBE, text):
        return "maybe", w
    if w := has_word([p for p in PLACES if p not in HOME_WORDS + HOME_CODES], text):
        return "other", w
    return None


def get(url: str, feed: bool = False, **kw) -> requests.Response:
    if feed:
        time.sleep(0.5)
    r = requests.get(url, headers=FEED_UA if feed else UA, timeout=30, **kw)
    r.raise_for_status()
    return r


def from_jobspy(s: dict) -> list[Job]:
    from jobspy import scrape_jobs

    kw = dict(site_name=[s["site"]], search_term=s["term"], location=s.get("location") or COUNTRY, results_wanted=s.get("results", 20),
              country_indeed=s.get("country") or INDEED_COUNTRY or COUNTRY.lower(), description_format="markdown",
              linkedin_fetch_description=False, verbose=0)
    if s.get("hours_old"):
        kw["hours_old"] = s["hours_old"]
    if s.get("remote"):
        kw["is_remote"] = True
    out = []
    for r in scrape_jobs(**kw).to_dict("records"):
        v = {k: ("" if x is None or (isinstance(x, float) and x != x) else x) for k, x in r.items()}
        out.append(Job(s["site"], str(v["title"]), str(v["company"]), str(v["job_url"]), location=str(v["location"]),
                       workplace="remote" if v["is_remote"] != "" and bool(v["is_remote"]) else "",
                       remote_hint=bool(s.get("remote")), posted=iso(v["date_posted"]), text=str(v["description"])))
    return out


def workplace_from(text: str) -> str:
    t = fold(text)
    return "remote" if re.search(REMOTE_RE, t) else "hybrid" if "hybrid" in t else ""


def from_greenhouse(url: str, company: str) -> list[Job]:
    return [Job("greenhouse", j["title"].strip(), company, j["absolute_url"], location=j["location"]["name"],
                workplace=workplace_from(j["location"]["name"]), posted=iso(j.get("first_published") or j.get("updated_at")),
                deadline=iso(j.get("application_deadline")), text=md(html.unescape(j.get("content", ""))), ats=True)
            for j in get(url, feed=True).json()["jobs"]]


def from_teamtailor(url: str, company: str) -> list[Job]:
    ns = {"tt": "https://teamtailor.com/locations"}
    out = []
    for it in ET.fromstring(get(url, feed=True).content).find("channel").findall("item"):
        locs = [", ".join(x for x in (l.findtext("tt:city", "", ns), l.findtext("tt:country", "", ns)) if x)
                for l in it.findall("tt:locations/tt:location", ns)]
        wp = {"fully": "remote", "hybrid": "hybrid", "none": "onsite"}.get((it.findtext("remoteStatus") or "").lower(), "")
        out.append(Job("teamtailor", (it.findtext("title") or "").strip(), company, it.findtext("link") or "",
                       location="; ".join(locs), workplace=wp, posted=iso(it.findtext("pubDate")),
                       text=md(it.findtext("description") or ""), ats=True))
    return out


def from_workable(url: str, company: str) -> list[Job]:
    return [Job("workable", j["title"], company, j.get("url") or j.get("shortlink") or "",
                location=", ".join(x for x in (j.get("city"), j.get("country")) if x), workplace="remote" if j.get("telecommuting") else "",
                posted=iso(j.get("published_on") or j.get("created_at")), text=md(j.get("description", "")), ats=True)
            for j in get(url, feed=True).json()["jobs"]]


def from_lever(url: str, company: str) -> list[Job]:
    out = []
    for j in get(url, feed=True).json():
        cat = j.get("categories") or {}
        lists = "\n\n".join(f"### {l.get('text', '')}\n\n{md('<ul>' + l.get('content', '') + '</ul>')}" for l in j.get("lists", []))
        out.append(Job("lever", j["text"], company, j["hostedUrl"], location="; ".join(cat.get("allLocations") or [cat.get("location", "")]),
                       workplace={"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(j.get("workplaceType", ""), ""),
                       posted=iso(j.get("createdAt")), text="\n\n".join(x for x in (j.get("descriptionPlain", ""), lists, j.get("additionalPlain", "")) if x), ats=True))
    return out


def from_ashby(url: str, company: str) -> list[Job]:
    out = []
    for j in get(url, feed=True).json().get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        wp = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite"}.get(fold(j.get("workplaceType")), "remote" if j.get("isRemote") else "")
        out.append(Job("ashby", j["title"], company, j.get("jobUrl", ""), location="; ".join(x for x in locs if x), workplace=wp,
                       posted=iso(j.get("publishedAt")), text=j.get("descriptionPlain") or md(j.get("descriptionHtml", "")), ats=True))
    return out


def from_personio(url: str, company: str) -> list[Job]:
    base = url.rsplit("/xml", 1)[0]
    out = []
    for p in ET.fromstring(get(url, feed=True).content).findall("position"):
        text = "\n\n".join(f"### {d.findtext('name', '')}\n\n{md(d.findtext('value', ''))}" for d in p.findall("jobDescriptions/jobDescription"))
        out.append(Job("personio", p.findtext("name", ""), company, f"{base}/job/{p.findtext('id', '')}", location=p.findtext("office", ""),
                       workplace=workplace_from(p.findtext("office", "")), posted=iso(p.findtext("createdAt")), text=text, ats=True))
    return out


def from_smartrecruiters(url: str, company: str) -> list[Job]:
    ident = url.split("/companies/")[1].split("/")[0]
    out = []
    for j in get(url, feed=True, params={"limit": 100}).json().get("content", []):
        loc = j.get("location") or {}
        out.append(Job("smartrecruiters", j.get("name", ""), company, f"https://jobs.smartrecruiters.com/{ident}/{j.get('id', '')}",
                       location=", ".join(x for x in (loc.get("city"), loc.get("country")) if x),
                       workplace="remote" if loc.get("remote") else "", posted=iso(j.get("releasedDate")), ats=True))
    return out


def workday_detail(job: Job) -> None:
    i = job.url.index("/job/")
    info = get(job.fill_url + job.url[i + 4:], feed=True).json().get("jobPostingInfo", {})
    job.text = md(info.get("jobDescription", ""))
    job.location = f"{info.get('location', '')}, {(info.get('country') or {}).get('descriptor', '')}".strip(", ")
    job.posted, job.deadline = iso(info.get("startDate")) or job.posted, iso(info.get("endDate"))


def from_workday(url: str, company: str) -> list[Job]:
    def search(facets: dict, offset: int) -> dict:
        time.sleep(0.5)
        r = requests.post(url, json={"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": ""}, headers=FEED_UA, timeout=30)
        r.raise_for_status()
        return r.json()

    def home(facets: list):
        for f in facets:
            for v in f.get("values", []):
                if fold(v.get("descriptor")) in HOME_WORDS:
                    return {f["facetParameter"]: [v["id"]]}
                if v.get("values") and (hit := home([v])):
                    return hit

    facets = home(search({}, 0).get("facets", []))
    if not facets:
        return []
    o = urlparse(url)
    site = o.path.rstrip("/").split("/")[-2]
    out, offset, total = [], 0, 1
    while offset < min(total, 200):
        d = search(facets, offset)
        total = d.get("total") or total if offset else d.get("total", 0)
        for j in d.get("jobPostings", []):
            m = re.search(r"(today|yesterday|(\d+) days? ago)", fold(j.get("postedOn")))
            days = 0 if m and m.group(1) == "today" else 1 if m and m.group(1) == "yesterday" else int(m.group(2)) if m and m.group(2) else None
            loc = j.get("locationsText", "")
            out.append(Job("workday", j.get("title", ""), company, f"https://{o.netloc}/{site}{j.get('externalPath', '')}",
                           location=COUNTRY if re.match(r"\d+ locations", fold(loc)) else f"{loc}, {COUNTRY}",
                           posted=(date.today() - timedelta(days=days)).isoformat() if days is not None else "",
                           fill=workday_detail, fill_url=url[: -len("/jobs")] + "/job", ats=True))
        offset += 20
    return out


robots: dict = {}


def allowed(url: str) -> bool:
    o = urlparse(url)
    base = f"{o.scheme}://{o.netloc}"
    if base not in robots:
        rp = RobotFileParser()
        try:
            r = requests.get(base + "/robots.txt", headers=FEED_UA, timeout=10)
            rp.parse(r.text.splitlines() if r.ok else [])
        except requests.RequestException:
            rp.parse([])
        robots[base] = rp
    return robots[base].can_fetch(FEED_UA["User-Agent"], url)


JOB_PATH_RE = r"/(jobs?|positions?|openings?|vacanc\w*|careers?|job-?posting|o)/"
JOB_TITLE_RE = (r"\b(engineer|developer|manager|specialist|consultant|analyst|"
                r"technician|coordinator|lead|director|architect|researcher|scientist|designer|executive|officer|advisor|administrator|"
                r"assistant|intern|trainee|owner|expert|head|accountant|operator|controller|programmer)\b")


def page_detail(job: Job) -> None:
    if not allowed(job.url):
        return
    soup = BeautifulSoup(get(job.url, feed=True).content, "html.parser")
    h1 = " ".join((soup.h1 or soup.new_tag("h1")).get_text(" ").split())
    if len(h1) >= 8 and fold(h1) in fold(job.title):
        job.title = h1
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(s.string or "", strict=False)
        except ValueError:
            continue
        for x in d if isinstance(d, list) else d.get("@graph", [d]):
            if isinstance(x, dict) and x.get("@type") == "JobPosting":
                places = x.get("jobLocation") or []
                addr = [(p.get("address") or {}) for p in (places if isinstance(places, list) else [places]) if isinstance(p, dict)]
                addr = [a for a in addr if isinstance(a, dict)]
                job.location = "; ".join(", ".join(str(v) for v in (a.get("addressLocality"), a.get("addressCountry")) if v and isinstance(v, str)) for a in addr)
                job.text = md(html.unescape(x.get("description", "")))
                job.posted, job.deadline = iso(x.get("datePosted")), iso(x.get("validThrough"))
                if x.get("jobLocationType") == "TELECOMMUTE":
                    job.workplace = "remote"
    if not job.text:
        for t in soup(["script", "style", "nav", "header", "footer", "form"]) + soup.select("[id*=cookie i], [class*=cookie i]"):
            t.decompose()
        job.text = md(str(soup.find("main") or soup.body or soup))
    if not job.location.strip() and (c := has_word(COMMUTE, fold(" ".join((job.title, unquote(job.url), job.text))))):
        job.location = f"{c.title()}, {COUNTRY}"


def from_page(url: str, company: str) -> list[Job]:
    if not allowed(url):
        return []
    r = get(url, feed=True)
    here = urlparse(r.url).path.rstrip("/")
    out, seen = [], set()
    for a in BeautifulSoup(r.content, "html.parser").find_all("a", href=True):
        title = " ".join(a.get_text(" ").split())
        u = urljoin(r.url, a["href"]).split("#")[0]
        path = urlparse(u).path.rstrip("/")
        if not 8 <= len(title) <= 120 or u in seen or path == here or not re.search(r"\d|-", path.rsplit("/", 1)[-1]) \
                or not re.search(JOB_PATH_RE, path.lower() + "/") or not re.search(JOB_TITLE_RE, fold(title)):
            continue
        seen.add(u)
        out.append(Job("careers page", title, company, u, fill=page_detail, ats=True))
    return out


READERS = {"greenhouse": from_greenhouse, "teamtailor": from_teamtailor, "workable": from_workable, "lever": from_lever,
           "ashby": from_ashby, "personio": from_personio, "smartrecruiters": from_smartrecruiters, "workday": from_workday,
           "page": from_page}


class LinkedInDetails:
    def __init__(self, run: dict):
        self.left, self.delay, self.backoff, self.blocked = run["max_linkedin_details"], run["linkedin_delay"], run["linkedin_backoff"], False

    def fill(self, job: Job) -> None:
        m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", job.url)
        if self.blocked or self.left <= 0 or not m:
            return
        self.left -= 1
        for attempt in (1, 2):
            time.sleep(self.delay + random.uniform(0, 3))
            try:
                r = requests.get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{m.group(1)}", headers=UA, timeout=25)
            except requests.RequestException as e:
                log.warning("LinkedIn description failed for %s: %s", job.url, type(e).__name__)
                return
            if r.status_code != 429:
                break
            if attempt == 1:
                log.warning("LinkedIn 429, waiting %ss", self.backoff)
                time.sleep(self.backoff)
        if r.status_code == 429:
            self.blocked = True
            log.warning("LinkedIn still rate-limited; remaining descriptions left to the pipeline")
            return
        if r.status_code in (404, 410):
            job.reason = "expired"
            return
        if r.status_code != 200:
            return
        soup = BeautifulSoup(r.text, "html.parser")
        if soup.find(string=re.compile("No longer accepting applications", re.I)):
            job.reason = "expired"
            return
        desc = soup.select_one(".show-more-less-html__markup") or soup.select_one(".description__text")
        if desc:
            job.text = md(str(desc))
        loc = soup.select_one(".topcard__flavor--bullet")
        if loc and not job.location.strip():
            job.location = loc.get_text(" ", strip=True)
        for li in soup.select(".description__job-criteria-item"):
            if "seniority" in fold(li.get_text(" ")) and re.search(r"internship|entry level", fold(li.get_text(" "))):
                job.reason = "junior"


def locate(job: Job) -> str:
    loc = fold(job.location)
    near = has_word(COMMUTE, loc)
    job.in_home = bool(near) or is_home(loc)
    parts = [p.strip() for p in re.split(r"[,;/]", job.location) if p.strip()]
    job.city = next((p for p in parts if near and fold(p).startswith(near)), parts[0] if parts else "-")
    if job.workplace == "remote" or (not job.workplace and (job.remote_hint or re.search(REMOTE_RE, loc + " " + fold(job.title)))):
        job.workplace = "remote"
        if job.ats and not job.in_home and loc.strip() and not re.search(r"[;/]", loc) and not has_word(REMOTE_OK + REMOTE_MAYBE + PLACES, loc) \
                and not re.search(REMOTE_OK_TEXT_RE, fold(job.text)):
            job.workplace = "onsite"
            return f"on-site outside {COUNTRY} ({job.location})"
        rc = None if job.in_home else region(loc)
        if rc and rc[0] == "other":
            return f"remote limited to {rc[1].upper() if len(rc[1]) <= 4 else rc[1].title()}"
        if rc:
            job.flags.append(f"Remote may be limited to {rc[1].title()}")
        return ""
    if job.in_home:
        if near or not COMMUTE:
            return ""
        rest = [p for p in parts if not is_home(p)]
        if rest:
            return f"on-site outside commute range ({rest[0]})"
        job.flags.append("City not stated")
        return ""
    if loc.strip() in ("", "-"):
        job.flags.append("Location unknown")
        return ""
    return f"on-site outside {COUNTRY} ({job.location})"


def check_text(job: Job) -> str:
    t, title = fold(job.text), fold(job.title)
    if job.workplace == "remote" and not job.in_home and job.text:
        if job.remote_hint and not re.search(REMOTE_RE, t):
            return f"listed as remote but the ad describes on-site work ({job.location})"
        hits = (region(m.group(1) or m.group(0)) for pat in REGION_RES for m in re.finditer(pat, t))
        if rc := next((h for h in hits if h), None):
            if rc[0] == "other":
                return f"remote limited to {rc[1].upper() if len(rc[1]) <= 4 else rc[1].title()}"
            job.flags.append(f"Remote may be limited to {rc[1].title()}")
    if (m := re.search(OTHER_LANG_RE, title)) and not re.search(CORE_RE, title + " " + t):
        return f"core stack: {m.group(1)}"
    for pat, flag in LANG_RES + [(CITIZENSHIP_RE, "Citizenship required"), (CONTRACT_RE, "Contract/freelance")]:
        if any(not re.search(r"advantage|\bplus\b|nice to have|bonus|preferred|desirable", t[m.end():m.end() + 60]) for m in re.finditer(pat, t)):
            job.flags.append(flag)
    if not re.search(CORE_RE, t) and (m := re.search(r"\b\d+\+?\s*(?:years?|yrs)\b[^.\n]{0,40}?" + OTHER_LANG_RE, t)):
        job.flags.append(f"Stack: {m.group(1)} required, your core stack not mentioned")
    if not job.text:
        job.flags.append("JD not fetched")
    if not job.posted:
        job.flags.append("Date unknown")
    s = sum(w for p, w in SCORE if re.search(p, t + " " + title))
    s += bool(re.search(r"senior|lead|staff|principal|architect", title)) + bool(re.search(CORE_RE, title))
    s -= 2 * any(f in job.flags for _, f in LANG_RES) + 2 * any(f.startswith("Stack:") for f in job.flags)
    job.score = max(0, min(10, s))
    return ""


def title_reason(job: Job, f: dict) -> str:
    t = fold(job.title)
    for key, reason in (("title_junior", "junior"), ("title_generic", "open application"), ("title_non_target", "non-target role")):
        if re.search(f[key], t):
            return reason
    return ""


def save_jd(job: Job, ws: Path, today: str) -> str:
    if len(job.text) < 300:
        job.flags.append("JD not saved")
        return ""
    p = ws / "jd" / f"{today}_{slug(job.company, 30)}_{slug(job.title, 50)}_{hashlib.sha1(job.url.encode()).hexdigest()[:6]}.md"
    meta = [("Company", job.company), ("Location", job.location), ("Workplace", job.workplace), ("Posted", job.posted),
            ("Deadline", job.deadline), ("URL", job.url), ("Source", job.source), ("Fetched", f"{today} (openclaw scan)"),
            ("Flags", "; ".join(job.flags))]
    head = "\n".join(f"- **{k}:** {v}" for k, v in meta if v)
    p.parent.mkdir(exist_ok=True)
    p.write_text(f"# {job.title.strip()}\n\n{head}\n\n---\n\n{job.text.strip()}\n", encoding="utf-8")
    return str(p)


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [{k: (v or "") for k, v in r.items() if k} for r in csv.DictReader(fh)]


def save_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        rows = [{k: (v or "") for k, v in r.items() if k} for r in csv.DictReader(fh)]
    for r in rows:
        r["status"] = r.get("status") or "reported"
        r["first_seen"] = r.get("first_seen") or r.get("date_posted") or date.today().isoformat()
    return rows


def write_rows(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    for attempt in range(6):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(10)
    raise SystemExit(f"{path} is locked (open in Excel?). New rows kept in {tmp}; close the file and rerun.")


def block(j: Job) -> str:
    meta = " · ".join(x for x in ({"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}.get(j.workplace, ""),
                                  j.posted and f"posted {j.posted}", j.deadline and f"deadline {j.deadline}",
                                  j.source.title(), f"fit {j.score}/10") if x)
    lines = [f"**{j.title}** — {j.company} — {j.city}", meta, j.url]
    if j.flags:
        lines.append("⚠️ " + " · ".join(j.flags))
    return "\n".join(lines)


def build_report(reported: list[Job], n_filtered: int, errors: list[str], top: int, today: str, last_run: str) -> str:
    out = [f"# Job scan {today}", ""]
    if not reported:
        out.append(f"No new matches since {last_run or 'the last run'}.")
    else:
        best = sorted(reported, key=lambda j: -j.score)[:top]
        for name, group in (("On-site / Hybrid", [j for j in best if j.workplace != "remote"]), ("Remote", [j for j in best if j.workplace == "remote"])):
            if group:
                out += [f"## {name}", ""] + [block(j) + "\n" for j in group]
        remote = sum(j.workplace == "remote" for j in reported)
        out.append(f"{len(reported)} new ({len(reported) - remote} on-site/hybrid, {remote} remote) · "
                   f"{sum(bool(j.flags) for j in reported)} flagged · {n_filtered} filtered")
        if len(reported) > top:
            out.append(f"{len(reported) - top} more in seen_jobs.csv")
    if errors:
        out += ["", "Source errors: " + "; ".join(errors)]
    return "\n".join(out) + "\n"


def poll(c: dict) -> list[Job]:
    try:
        got = READERS[c["platform"]](c["feed_url"], c["name"])
    except Exception:
        c["fails"] = str(int(c.get("fails") or 0) + 1)
        if int(c["fails"]) >= 3:
            c["status"] = "error"
        raise
    c["fails"] = "0"
    return got


def workspace_path(cfg: dict) -> Path:
    p = (cfg.get("paths") or {}).get("workspace")
    return Path(os.path.expandvars(os.path.expanduser(p))) if p else HERE.parents[2]


def collect(cfg: dict, only: set[str], dry_run: bool, registry: list[dict]) -> tuple[list[Job], list[str]]:
    jobs, errors = [], []

    def run(group: str, name: str, fn):
        if only and group not in only:
            return
        try:
            got = fn()
            jobs.extend(got)
            log.info("%s: %d", name, len(got))
        except Exception as e:
            errors.append(f"{name}: {str(e)[:150]}")
            log.warning("%s failed: %s", name, e)

    for s in cfg.get("search", []):
        run(s["site"], f"{s['site']} '{s['term']}'", lambda s=s: from_jobspy(s))
    for c in registry:
        if c.get("status") == "ok" and c.get("platform") in READERS:
            run("ats", f"{c['platform']}/{c['name']}", lambda c=c: poll(c))
    return jobs, errors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Scan job sources, filter, dedupe against seen_jobs.csv and write a report.")
    ap.add_argument("--config", type=Path, default=HERE / "config.toml")
    ap.add_argument("--only", default="", help="comma list: linkedin,indeed,ats")
    ap.add_argument("--dry-run", action="store_true", help="print the report, write nothing")
    args = ap.parse_args(argv)
    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    ws, run_cfg, today = workspace_path(cfg), cfg["run"], date.today().isoformat()
    ws.mkdir(parents=True, exist_ok=True)
    apply_location(cfg.get("location", {}))
    apply_profile(cfg.get("profile", {}))
    handlers = [logging.StreamHandler(sys.stderr)]
    if not args.dry_run:
        (ws / "logs").mkdir(exist_ok=True)
        handlers.append(logging.FileHandler(ws / "logs" / f"scan-{today}.log", encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)

    csv_path = ws / "seen_jobs.csv"
    rows = load_rows(csv_path)
    last_run = max((r["first_seen"] for r in rows), default="")
    seen_urls = {normalize_url(r["url"]) for r in rows if r.get("url")}
    seen_keys = {job_key(r["company"], r["title"], "" if r.get("workplace") == "remote" else r["city"]) for r in rows}
    registry = load_csv(REGISTRY)
    jobs, errors = collect(cfg, {x.strip() for x in args.only.split(",") if x.strip()}, args.dry_run, registry)
    jobs.sort(key=lambda j: (not j.text, PRIORITY.get(j.source, 9), j.remote_hint))

    f = cfg["filters"]
    added = learn_companies(jobs, registry)
    linkedin = LinkedInDetails(run_cfg)
    oldest = (date.today() - timedelta(days=run_cfg["max_age_days"])).isoformat()
    reported, new_rows, n_filtered = [], [], 0
    for j in jobs:
        if not j.url or not j.title or not re.search(f["role_family"], fold(j.title)):
            if j.url and not j.ats:
                log.info("not a developer title: %s | %s | %s", j.title, j.company, j.url)
            continue
        u = normalize_url(j.url)
        if u in seen_urls:
            continue
        loc_reason = locate(j)
        reason = title_reason(j, f) or loc_reason
        k = job_key(j.company, j.title, "" if j.workplace == "remote" else j.city)
        if k in seen_keys:
            if not j.ats:
                log.info("same company, title and city as a seen job: %s | %s | %s", j.title, j.company, j.url)
            continue
        seen_urls.add(u)
        seen_keys.add(k)
        if not reason and j.deadline and j.deadline < today:
            reason = "expired"
        if not reason and j.source == "linkedin" and not j.text:
            had_location = bool(j.location.strip())
            linkedin.fill(j)
            if not j.text and linkedin.blocked:
                continue
            if not had_location and j.location:
                j.flags = []
                reason = locate(j)
            reason = reason or j.reason
        if not reason and j.fill and not j.text:
            try:
                j.fill(j)
            except Exception as e:
                log.warning("details for %s failed: %s", j.url, str(e)[:120])
            j.flags = []
            reason = title_reason(j, f) or locate(j)
            if not reason and j.deadline and j.deadline < today:
                reason = "expired"
        if not reason and j.posted and j.posted < oldest:
            reason = f"older than {run_cfg['max_age_days']} days"
        reason = reason or check_text(j)
        row = {"date_posted": j.posted, "company": j.company, "title": j.title, "city": j.city, "url": j.url,
               "status": "filtered" if reason else "reported", "reason": reason, "source": j.source, "workplace": j.workplace,
               "first_seen": today}
        if reason:
            n_filtered += 1
        else:
            row["jd_path"] = "" if args.dry_run else save_jd(j, ws, today)
            row["flags"], row["score"] = "; ".join(j.flags), j.score
            reported.append(j)
        new_rows.append(row)

    report = build_report(reported, n_filtered, errors, run_cfg["report_top"], today, last_run)
    print(report)
    if args.dry_run:
        return 0
    keep_from = (date.today() - timedelta(days=run_cfg["retention_days"])).isoformat()
    kept = [r for r in rows if r["first_seen"] >= keep_from]
    for r in rows:
        if r["first_seen"] < keep_from and r.get("jd_path") and Path(r["jd_path"]).parent == ws / "jd":
            Path(r["jd_path"]).unlink(missing_ok=True)
    write_rows(csv_path, kept + new_rows)
    save_csv(REGISTRY, registry, REGISTRY_FIELDS)
    log.info("registry: %d companies, %d with a working feed, %d added this scan",
             len(registry), sum(c.get("status") == "ok" for c in registry), added)
    (ws / "reports").mkdir(exist_ok=True)
    (ws / "reports" / "latest.md").write_text(report, encoding="utf-8")
    with (ws / "reports" / f"{today}.md").open("a", encoding="utf-8") as fh:
        fh.write(report + "\n")
    log.info("done: %d reported, %d filtered, %d errors", len(reported), n_filtered, len(errors))
    return 0


if __name__ == "__main__":
    sys.exit(main())

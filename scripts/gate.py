import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_jd import closed_reason
from settings import GATE

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], start=1)}
MONTHS |= {k[:3]: v for k, v in MONTHS.items()}
DEADLINE_LEAD = (
    r"(?:deadline|apply (?:by|before|no later than)|applications? (?:by|before|until|close[sd]?)|application period (?:ends|closes)"
    r"|closing date|last day to apply)"
)
CITIZEN_RE = re.compile(
    r"\b(?:[a-z]+|u\.s\.) citizenship (?:is )?(?:required|mandatory|needed)|must be an? (?:[a-z]+|u\.s\.) citizen\b"
    r"|\b[a-z]+ citizens only\b|open (?:only )?to [a-z]+ citizens\b",
    re.I,
)
CLEARANCE_RE = re.compile(r"security clearance|security vetting|background check", re.I)
PERMIT_ALT_RE = re.compile(r"work permit|residence permit|permanent resident|right to work|work authori[sz]ation|eu citizen", re.I)
REGION_RE = re.compile(
    r"\b(?:remote|work from anywhere)\b[^.\n]{0,40}\b(?:within|in|across) (?:the )?(?:us|usa|united states|canada|north america|uk|united kingdom|india|latam|latin america|apac|australia)\b"
    r"|\b(?:us|usa|united states|canada|north america|uk|india|latam|apac)[- ](?:only|based) (?:candidates|applicants|remote|role)"
    r"|must (?:be located|reside|live|be based) in (?:the )?(?:us|usa|united states|canada|north america|uk|united kingdom|india)\b"
    r"|(?:open|available) (?:only )?to (?:candidates|applicants) (?:based |located |residing )?in (?:the )?(?:us|usa|united states|canada|uk|india)\b",
    re.I,
)
COMMUTE_PLACES = [str(p).strip().lower() for p in (GATE.get("commute_places") or []) if str(p).strip()]
COMMUTE_RE = re.compile("|".join(re.escape(p) for p in COMMUTE_PLACES), re.I) if COMMUTE_PLACES else None
GENERIC_PLACE_RE = re.compile(r"^\s*-?\s*$|remote|anywhere|worldwide|global|europe|\beu\b|eea|emea|nordic|scandinavia|international", re.I)
FULL_REMOTE_RE = re.compile(
    r"\b(?:fully|100\s?%|completely|entirely|full|vollständig|komplett|voll)[ -]?remote|remote[- ]first|work(?:ing)? from anywhere"
    r"|\bremote\b[^.\n]{0,30}\b(?:within|from|in|across) (?:the )?(?:eu|europe|eea|emea|nordics|anywhere|any (?:eu )?country)\b"
    r"|\b(?:eu|europe|emea)[- ]remote\b",
    re.I,
)
HYBRID_RE = re.compile(
    r"\bhybrid\b|\b(?:one|two|three|four|[1-4]) days? (?:a|per) week\b[^.\n]{0,40}\boffice|\boffice\b[^.\n]{0,40}\b(?:one|two|three|four|[1-4]) days? (?:a|per) week"
    r"|\bin[- ]office\b|\bon[- ]?site\b",
    re.I,
)
REMOTE_WORK_RE = re.compile(
    r"remote(?:ly)? work|work(?:ing)? remotely|remote (?:role|position|job|option|setup|employees?|friendly|possible)|work from home|home office"
    r"|\bremote\b[^.\n]{0,20}\b(?:possible|allowed|available)",
    re.I,
)
OFFICE_RE = re.compile(r"\blocated in\b|\bour (?:office|site|headquarters|hq)\b|\boffice in\b|\bbased (?:in|at) our\b|\bat our (?:office|site)\b", re.I)
OWN_CITIZENSHIPS = [str(c).strip().lower() for c in (GATE.get("citizenships") or []) if str(c).strip()]
LOCAL_BOARDS = {str(b).strip().lower() for b in (GATE.get("local_boards") or [])}
CAREER_FEEDS = {"greenhouse", "teamtailor", "workable", "lever", "recruitee", "smartrecruiters", "personio"}
MANAGER_TITLE_RE =re.compile(r"\b(?:manager|director|head of|vice president|vp|chief|cto|cio)\b", re.I)
LOCAL_LANGUAGE = str(GATE.get("local_language") or "").strip()
LANG_REQ_RE = re.compile(
    rf"(?:fluent|excellent|good|native|strong|professional|full)[ -](?:level )?(?:written and (?:spoken|oral) |spoken and written )?{re.escape(LOCAL_LANGUAGE)}"
    rf"|{re.escape(LOCAL_LANGUAGE)} (?:language )?(?:skills? |proficiency )?(?:is|are) (?:required|a must|mandatory|essential|needed)"
    rf"|(?:proficiency|fluency) in {re.escape(LOCAL_LANGUAGE)}|business[- ]level {re.escape(LOCAL_LANGUAGE)}",
    re.I,
) if LOCAL_LANGUAGE else None
SOFT_RE = re.compile(r"plus|advantage|bonus|nice to have|preferred|desirable|beneficial|asset", re.I)
EN_WORDS = {"the", "and", "to", "of", "you", "with", "our", "we", "for", "in", "is", "are", "will", "your"}


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    b_dot, b_nl = text.find(".", end), text.find("\n", end)
    b = min(x for x in (b_dot, b_nl, len(text)) if x != -1)
    return text[a:b].strip()


def text_deadline(text: str, today: date) -> tuple[str, str] | None:
    pats = [
        (rf"{DEADLINE_LEAD}[^\n]{{0,40}}?(\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}})", lambda m: date(int(m[3]), int(m[2]), int(m[1]))),
        (rf"{DEADLINE_LEAD}[^\n]{{0,40}}?(\d{{4}})-(\d{{2}})-(\d{{2}})", lambda m: date(int(m[1]), int(m[2]), int(m[3]))),
        (rf"{DEADLINE_LEAD}[^\n]{{0,40}}?({'|'.join(MONTHS)})\.? (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})", lambda m: date(int(m[3]), MONTHS[m[1].lower()], int(m[2]))),
        (rf"{DEADLINE_LEAD}[^\n]{{0,40}}?(\d{{1,2}})(?:st|nd|rd|th)? ({'|'.join(MONTHS)})\.?,? (\d{{4}})", lambda m: date(int(m[3]), MONTHS[m[2].lower()], int(m[1]))),
    ]
    for pat, conv in pats:
        for m in re.finditer(pat, text, re.I):
            try:
                d = conv(m)
            except ValueError:
                continue
            if d < today:
                return d.isoformat(), m.group(0).strip()
    return None


def language(text: str) -> str:
    words = re.findall(r"\w+", text.lower())
    en = sum(w in EN_WORDS for w in words)
    return "en" if words and en / len(words) > 0.08 else "other"


def split_jd(md: str) -> tuple[dict, str]:
    head, _, body = md.partition("\n---\n")
    meta = {k.lower(): v.strip() for k, v in re.findall(r"^- \*\*(.+?):\*\* (.*)$", head, re.M)}
    title = re.search(r"^# (.+)$", head, re.M)
    meta["title"] = title.group(1).strip() if title else ""
    return meta, body or md


def check(jd_path: Path, today: date | None = None, language_action: str | None = None, max_age_days: int | None = None) -> dict:
    language_action = language_action or "review"
    today = today or date.today()
    meta, body = split_jd(jd_path.read_text(encoding="utf-8"))
    flags = meta.get("flags", "")
    skips, notes = [], []

    posted = str(meta.get("posted", ""))[:10]
    if max_age_days and re.fullmatch(r"\d{4}-\d{2}-\d{2}", posted):
        try:
            age = (today - date.fromisoformat(posted)).days
        except ValueError:
            age = None
        if age is not None and age > max_age_days:
            evidence = f"posted {posted} ({age} days ago, limit {max_age_days})"
            if meta.get("source", "").lower() in CAREER_FEEDS:
                notes.append({"rule": "evergreen_ad", "evidence": evidence + "; still listed on the company's live career feed"})
            else:
                skips.append({"rule": "stale_ad", "evidence": evidence})

    r = closed_reason(body)
    if r:
        skips.append({"rule": "expired", "evidence": r})
    dl = text_deadline(body, today)
    if dl:
        skips.append({"rule": "deadline_passed", "evidence": f"{dl[1]} (= {dl[0]})"})
    m = CITIZEN_RE.search(body)
    if m:
        s = _sentence(body, m.start(), m.end())
        if PERMIT_ALT_RE.search(s) or any(c in s.lower() for c in OWN_CITIZENSHIPS):
            notes.append({"rule": "citizenship_or_permit", "evidence": s})
        else:
            skips.append({"rule": "citizenship_required", "evidence": s})
    elif "citizenship required" in flags.lower():
        notes.append({"rule": "citizenship_flag", "evidence": "scanner flag: Citizenship required (not confirmed in the ad text)"})
    m = CLEARANCE_RE.search(body)
    if m:
        notes.append({"rule": "security_vetting", "evidence": _sentence(body, m.start(), m.end())})
    m = REGION_RE.search(body)
    if m:
        skips.append({"rule": "remote_region_locked", "evidence": _sentence(body, m.start(), m.end())})
    loc = meta.get("location", "")
    if (COMMUTE_RE and loc and meta.get("source", "").lower() not in LOCAL_BOARDS and not COMMUTE_RE.search(loc)
            and not GENERIC_PLACE_RE.search(loc) and not FULL_REMOTE_RE.search(body)):
        m = HYBRID_RE.search(body)
        o = OFFICE_RE.search(body)
        if m:
            skips.append({"rule": "onsite_outside_commute", "evidence": f"{loc}: {_sentence(body, m.start(), m.end())}"})
        elif o and not REMOTE_WORK_RE.search(body):
            skips.append({"rule": "onsite_outside_commute", "evidence": f"{loc}: {_sentence(body, o.start(), o.end())} (no remote option in the ad; the job board's \"remote\" tag is not evidence)"})
        else:
            notes.append({"rule": "remote_unclear", "evidence": f"{loc}: the ad doesn't say fully remote; check the job board's remote tag"})
    m = MANAGER_TITLE_RE.search(meta["title"])
    if m:
        skips.append({"rule": "manager_title", "evidence": meta["title"]})

    required = None
    for m in (LANG_REQ_RE.finditer(body) if LANG_REQ_RE else []):
        s = _sentence(body, m.start(), m.end())
        if not SOFT_RE.search(s):
            required = s
            break
    lang = language(body)
    if required:
        notes.append({"rule": "local_language_required", "evidence": required})
    elif LOCAL_LANGUAGE and f"{LOCAL_LANGUAGE.lower()} required" in flags.lower():
        notes.append({"rule": "local_language_flag", "evidence": f"job list flag: {LOCAL_LANGUAGE} required"})

    lang_hit = next((n for n in notes if n["rule"] == "local_language_required"), None)
    if lang_hit and language_action == "skip":
        skips.append(lang_hit)

    verdict = "skip" if skips else "pass"
    return {"verdict": verdict, "skips": skips, "notes": notes, "language": lang, "title": meta["title"], "flags": flags}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Free rule-based pre-check of a jd.md before the full review.")
    ap.add_argument("jd", type=Path, nargs="+")
    ap.add_argument("--local-language", choices=["review", "skip"], default="review")
    args = ap.parse_args(argv)
    out = {str(p): check(p, language_action=args.local_language) for p in args.jd}
    print(json.dumps(out if len(out) > 1 else next(iter(out.values())), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

import argparse
import html
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tracker
from settings import CV_NAME, GATE, LETTER_NAME

LOCAL_LANGUAGE = (GATE.get("local_language") or "").strip()

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "jobs.html"
CV = f"{CV_NAME}.pdf"
LETTER = f"{LETTER_NAME}.pdf"

NO_REPLY_DAYS = 30

GROUPS = [
    ("ready", "Ready to apply", "CV is final. Read the review and any claims to verify, then apply."),
    ("applied", "Applied, no reply yet", "Submitted. Set the response when the employer answers and the job moves to its stage."),
    ("noreply", "No reply", f"Submitted more than {NO_REPLY_DAYS} days ago with no answer. Set a response if one comes."),
    ("screen", "Screening", "The employer replied or set up a first call."),
    ("interview", "Interview", "You have an interview."),
    ("offer", "Offer", "You got an offer."),
    ("rejected", "Rejected", "The employer said no."),
    ("withdrawn", "Withdrawn", "You withdrew."),
    ("waiting", "Waiting for review", "Passed the cheap check; the next scheduled runs review them, best fit first."),
    ("browser", "Needs the browser", "Couldn't be downloaded automatically. Open the ad yourself, or run /apply-jd with the link."),
    ("skipped", "Skipped", "Not a fit, closed, or blocked. The reason is shown."),
    ("removed", "Removed", "You deleted these folders. Restore brings a job back for review (open the page through Open jobs page.cmd)."),
    ("other", "Other", "Errors."),
]


GHOST_TITLE = re.compile(r"talent (pool|community)|open application|future opportunit", re.I)
GHOST_AGENCY = re.compile(r"adecco|manpower|randstad|hays\b|michael page|robert half|on behalf of|our client", re.I)
GHOST_DEADLINE = re.compile(r"deadline|closing date|apply by|last day|\d{1,2}\.\d{1,2}\.20\d\d", re.I)
FIRST_SEEN: dict = {}
AFTER_APPLY = ("applied", "noreply", "screen", "interview", "offer", "rejected", "withdrawn")


def ghost_key(company, title) -> tuple:
    return (str(company or "").lower().strip(), re.sub(r"\W+", " ", str(title or "").lower()).strip())


def ghost_reason(r: dict, company: str, title: str, folder) -> str:
    if GHOST_TITLE.search(title):
        return "talent-pool ad"
    first, fetched = FIRST_SEEN.get(ghost_key(company, title)), str(r.get("date_fetched") or "")[:10]
    try:
        if first and fetched and (date.fromisoformat(fetched) - date.fromisoformat(first)).days >= 30:
            return f"reposted, first seen {first}"
    except ValueError:
        pass
    jd = folder / "jd.md" if folder else None
    if jd and jd.exists():
        text = jd.read_text(encoding="utf-8")
        if GHOST_AGENCY.search(text) and not GHOST_DEADLINE.search(text):
            return "recruiting agency, no deadline"
    return ""


def rel(p: Path) -> str:
    return quote(p.relative_to(ROOT).as_posix())


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""))


def jd_meta(folder: Path) -> dict:
    jd = folder / "jd.md"
    if not jd.exists():
        return {}
    head = jd.read_text(encoding="utf-8").partition("\n---\n")[0]
    return {k.lower(): v.strip() for k, v in re.findall(r"^- \*\*(.+?):\*\* (.*)$", head, re.M)}


def gate_info(folder: Path) -> dict:
    try:
        return json.loads((folder / "gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def letter_mode(folder: Path) -> str:
    cl = folder / "cover_letter.md"
    if not cl.exists():
        return ""
    m = re.search(r"^- Mode:\s*(\w+)", cl.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else ""


def group_of(r: dict) -> str:
    status = r.get("status")
    if status == "done":
        if not r.get("applied"):
            return "ready"
        resp = str(r.get("response") or "").strip().lower()
        if resp in ("screen", "interview", "offer", "rejected", "withdrawn"):
            return resp
        try:
            if (date.today() - date.fromisoformat(str(r.get("applied"))[:10])).days > NO_REPLY_DAYS:
                return "noreply"
        except ValueError:
            pass
        return "applied"
    if status in ("fetched", "reviewed", "tailored"):
        return "waiting"
    if status == "needs_browser":
        return "browser"
    if status == "skipped":
        return "skipped"
    if status == "removed":
        return "removed"
    return "other"


def fmt_date(v) -> str:
    return str(v)[:10] if v else ""


def row_html(r: dict, served: bool = False) -> str:
    folder = ROOT / r["output_folder"] if r.get("output_folder") else None
    exists = bool(folder and folder.is_dir())
    meta = jd_meta(folder) if exists else {}
    gate = gate_info(folder) if exists else {}
    url = r.get("job_url") or ""
    title = r.get("role") or meta.get("title") or "(untitled)"
    company = r.get("company") or meta.get("company") or ""
    location = meta.get("location", "")
    flags = []
    lang_name = LOCAL_LANGUAGE or "Local language"
    if gate.get("local_language") == "required":
        flags.append(f"{lang_name} required")
    elif gate.get("local_language") == "plus":
        flags.append(f"{lang_name} a plus")
    if meta.get("flags"):
        flags += [f.strip() for f in meta["flags"].split(";") if f.strip() and f.strip() not in flags and not (LOCAL_LANGUAGE and LOCAL_LANGUAGE.lower() in f.lower())]
    ghost = ghost_reason(r, company, title, folder if exists else None)
    if ghost:
        flags.append(f"Possible ghost job: {ghost}")

    links = []
    if url and not url.startswith("https://manual.local/"):
        links.append(f'<a href="{esc(url)}" target="_blank" rel="noopener">Job ad</a>')
    if exists:
        if (folder / CV).exists():
            links.append(f'<a href="{rel(folder / CV)}">CV</a>')
        if (folder / LETTER).exists():
            links.append(f'<a href="{rel(folder / LETTER)}">Cover letter</a>')
        if (folder / "cover_letter_notes.md").exists():
            links.append(f'<a href="{rel(folder / "cover_letter_notes.md")}">Notes for your own answer</a>')
        if (folder / "answers.md").exists():
            links.append(f'<a href="{rel(folder / "answers.md")}">Answers</a>')
        for name, label in (("review.md", "Review"), ("review_master.md", "Review")):
            if (folder / name).exists():
                links.append(f'<a href="{rel(folder / name)}">{label}</a>')
                break
        tailoring = sorted(folder.glob("tailor_*/tailoring.md"))
        if tailoring:
            links.append(f'<a href="{rel(tailoring[-1])}">Tailoring notes</a>')
        links.append(f'<a href="{rel(folder / "jd.md")}">Saved ad</a>')
        links.append(f'<a href="{quote(folder.relative_to(ROOT).as_posix())}/">Folder</a>')

    sb, sa = r.get("score_before"), r.get("score_after")
    if sb is not None and sa is not None and sa != sb:
        score = f"{sb} &rarr; <b>{sa}</b>"
    elif sb is not None:
        score = f"<b>{sb}</b>"
    elif gate.get("quick_fit") is not None:
        score = f'<span class="muted">fit {esc(gate.get("quick_fit"))}</span>'
    else:
        score = ""
    decision = esc(r.get("decision") or "")
    mode = letter_mode(folder) if exists else ""
    detail = []
    if r.get("status") in ("skipped", "error", "removed") and (r.get("error") or r.get("blockers")):
        detail.append(esc(r.get("error") or r.get("blockers")))
    elif r.get("blockers"):
        detail.append("Note: " + esc(r.get("blockers")))
    if mode and mode != "none":
        detail.append({"letter": "Cover letter written", "answer": "Written answers prepared",
                       "own_words": "Employer wants your own words: see the notes"}.get(mode, mode))
    if r.get("response"):
        detail.append(f"Response: <b>{esc(r.get('response'))}</b>")
    if r.get("notes") and "folder removed" not in str(r.get("notes")):
        detail.append(esc(r.get("notes")))
    want = tracker.requested(r)
    if want:
        names = " and ".join({"tailor": "tailoring", "letter": "a cover letter"}[w] for w in want)
        detail.insert(0, f'<span class="req">You asked for {names}. It runs first in the next pipeline run.</span>')

    applied = fmt_date(r.get("applied"))
    if served and r.get("status") == "removed":
        submit = '<button class="link" data-act="unremove">Restore</button>'
    elif served:
        if applied:
            opts = "".join(f'<option value="{o}"{" selected" if (r.get("response") or "") == o else ""}>{o or "response…"}</option>' for o in [""] + tracker.RESPONSES)
            submit = (f'<span class="ok">Submitted {esc(applied)}</span> <button class="link" data-act="undo">Undo</button>'
                      f'<br><select data-act="response" aria-label="Response">{opts}</select>')
        else:
            submit = '<button class="primary" data-act="submit">Mark submitted</button>'
        discarded = str(r.get("error") or "").startswith("Discarded by you")
        if discarded:
            submit = '<button class="link" data-act="restore">Restore</button>'
        elif not applied:
            submit += ' <button class="danger" data-act="discard">Discard</button>'
        if not applied and not discarded and exists and (folder / "jd.md").exists() and r.get("status") not in ("needs_browser", "error"):
            reqs = []
            for w, on, off in (("tailor", "Cancel tailoring", "Tailor CV"), ("letter", "Cancel cover letter", "Write cover letter")):
                reqs.append(f'<button class="link" data-act="req" data-want="{w}">{on if w in want else off}</button>')
            submit += '<div class="reqs">' + " · ".join(reqs) + "</div>"
    else:
        submit = f'<span class="ok">Submitted {esc(applied)}</span>' if applied else ""
    search = " ".join(str(x) for x in (company, title, location, decision, r.get("status"), " ".join(flags))).lower()
    flag_html = "".join(f'<span class="flag">{esc(f)}</span>' for f in flags)
    posted = fmt_date(r.get("date_posted") or meta.get("posted"))
    return (
        f'<tr data-search="{esc(search)}" data-url="{esc(url)}" data-request="{esc(",".join(want))}">'
        f'<td><div class="role">{esc(title)}</div><div class="company">{esc(company)}</div>{flag_html}</td>'
        f'<td>{esc(location)}</td>'
        f'<td class="nowrap">{esc(posted)}</td>'
        f'<td class="nowrap">{score}</td>'
        f'<td>{decision}</td>'
        f'<td class="links">{" · ".join(links)}</td>'
        f'<td class="detail">{"<br>".join(detail)}</td>'
        f'<td class="submit">{submit}</td>'
        "</tr>"
    )


def build(served: bool = False) -> str:
    rows = tracker.rows()
    FIRST_SEEN.clear()
    for r in rows:
        k, d = ghost_key(r.get("company"), r.get("role")), str(r.get("date_fetched") or "")[:10]
        if d and (k not in FIRST_SEEN or d < FIRST_SEEN[k]):
            FIRST_SEEN[k] = d
    grouped = {g: [] for g, _, _ in GROUPS}
    for r in rows:
        grouped[group_of(r)].append(r)

    for g in grouped:
        grouped[g].sort(key=lambda r: (str(r.get("date_fetched") or "")[:10], str(r.get("date_posted") or "")[:10]), reverse=True)

    counts = {g: len(v) for g, v in grouped.items()}
    sections, tabs = [], []
    for g, name, hint in GROUPS:
        items = grouped[g]
        if not items:
            continue
        body = "".join(row_html(r, served) for r in items)
        stage = " after" if g in AFTER_APPLY else ""
        tabs.append(f'<button type="button" role="tab" class="tab{stage}" data-tab="{g}" aria-controls="{g}">{name} <span class="count">{len(items)}</span></button>')
        sections.append(
            f'<section class="group" id="{g}" role="tabpanel" hidden><h2>{name} <span class="count">{len(items)}</span></h2>'
            f'<p class="hint">{hint}</p>'
            '<div class="table-wrap"><table><thead><tr><th>Role</th><th>Location</th><th>Posted</th><th>Score</th>'
            '<th>Decision</th><th>Links</th><th>Details</th><th>Submitted</th></tr></thead>'
            f"<tbody>{body}</tbody></table></div></section>"
        )
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    chips = '<nav class="tabs" role="tablist">' + "".join(tabs) + "</nav>"
    return PAGE.replace("{{STAMP}}", stamp).replace("{{CHIPS}}", chips).replace("{{SECTIONS}}", "".join(sections)).replace("{{TOTAL}}", str(len(rows))).replace("{{SERVED_NOTE}}", "" if served else '<p class="sub">Read-only copy. To use the <b>Mark submitted</b> buttons, open the page with <b>Open jobs page.cmd</b> in the project folder.</p>')


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Job Pipeline</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--text:#1d1d1b;--muted:#6b6b66;--line:#e4e3de;--accent:#2f5d9e;--flag-bg:#fff2d6;--flag-text:#7a5200}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1d;--text:#ecebe6;--muted:#a3a29b;--line:#34332f;--accent:#8fb3ec;--flag-bg:#3b3020;--flag-text:#f0cf8e}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1280px;margin:0 auto;padding:24px 16px 48px}
header h1{margin:0 0 4px;font-size:24px}
.sub{color:var(--muted);margin:0 0 16px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:20px}
.tabs{display:flex;flex-wrap:wrap;gap:4px;border-bottom:1px solid var(--line);margin-bottom:12px;width:100%}
.tab{background:none;border:0;border-bottom:3px solid transparent;border-radius:0;padding:8px 12px;color:var(--muted);font-size:14px}
.tab:hover{color:var(--text)}
.tab[aria-selected=true]{color:var(--text);border-bottom-color:var(--accent);font-weight:600}
.tab.after{background:color-mix(in srgb,var(--accent) 7%,transparent)}
.tab.after:first-of-type,.tab:not(.after)+.tab.after{margin-left:8px}
input[type=search]{flex:1 1 240px;min-width:0;padding:8px 12px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--text);font:inherit}
.group{background:var(--card);border:1px solid var(--line);border-radius:12px;margin-bottom:16px;padding:4px 16px 12px}
summary{cursor:pointer;list-style:none}
summary::-webkit-details-marker{display:none}
h2{font-size:18px;margin:12px 0 2px}
.count{color:var(--muted);font-weight:400}
.hint{color:var(--muted);margin:0 0 10px;font-size:14px}
.table-wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;color:var(--muted);font-weight:600;border-bottom:1px solid var(--line);padding:6px 8px}
td{border-bottom:1px solid var(--line);padding:8px;vertical-align:top}
tr:last-child td{border-bottom:none}
.role{font-weight:600}
.company{color:var(--muted)}
.flag{display:inline-block;margin:4px 4px 0 0;padding:1px 8px;border-radius:999px;background:var(--flag-bg);color:var(--flag-text);font-size:12px}
.links a{color:var(--accent);white-space:nowrap}
.nowrap{white-space:nowrap}
.muted{color:var(--muted)}
.detail{color:var(--muted);max-width:360px}
.hidden{display:none}
.submit{white-space:nowrap}
.ok{color:#2e7d32;font-weight:600}
.reqs{margin-top:6px;font-size:13px}
.req{color:var(--accent);font-weight:600}
@media (prefers-color-scheme:dark){.ok{color:#81c784}}
button{font:inherit;cursor:pointer;border-radius:6px}
button.primary{background:var(--accent);color:#fff;border:0;padding:4px 10px}
@media (prefers-color-scheme:dark){button.primary{color:#111}}
button.danger{background:none;color:#b3261e;border:1px solid #b3261e;padding:3px 10px}
@media (prefers-color-scheme:dark){button.danger{color:#f2b8b5;border-color:#f2b8b5}}
button.link{background:none;border:0;color:var(--accent);padding:0;text-decoration:underline}
select{margin-top:4px;font:inherit;background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:6px}
#toast{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:#b3261e;color:#fff;padding:8px 14px;border-radius:8px;display:none}
</style>
</head>
<body>
<main>
<header>
<h1>Job Pipeline</h1>
<p class="sub">{{TOTAL}} jobs tracked · updated {{STAMP}} · regenerated after every run</p>
{{SERVED_NOTE}}
</header>
<div class="bar">{{CHIPS}}<input type="search" id="q" placeholder="Search all jobs by company, role, city, status…" aria-label="Search jobs"></div>
{{SECTIONS}}
</main>
<div id="toast" role="alert"></div>
<script>
const q=document.getElementById('q');
const tabs=[...document.querySelectorAll('.tab')],panels=[...document.querySelectorAll('section.group')];
function show(id){if(!tabs.some(b=>b.dataset.tab===id))id=tabs[0]&&tabs[0].dataset.tab;
  tabs.forEach(b=>b.setAttribute('aria-selected',b.dataset.tab===id));panels.forEach(s=>s.hidden=s.id!==id);
  try{localStorage.setItem('jobsTab',id)}catch(e){}if(location.hash!=='#'+id)history.replaceState(null,'','#'+id);}
tabs.forEach(b=>b.addEventListener('click',()=>{q.value='';filter();show(b.dataset.tab);}));
let saved='';try{saved=localStorage.getItem('jobsTab')||''}catch(e){}
show(location.hash.slice(1)||saved||'ready');
function filter(){const t=q.value.trim().toLowerCase();
  document.querySelectorAll('tbody tr').forEach(tr=>tr.classList.toggle('hidden',!!t&&!tr.dataset.search.includes(t)));
  if(t){panels.forEach(s=>s.hidden=!s.querySelector('tbody tr:not(.hidden)'));tabs.forEach(b=>b.setAttribute('aria-selected',false));}
  else show(location.hash.slice(1)||'ready');}
q.addEventListener('input',filter);
const toast=m=>{const e=document.getElementById('toast');e.textContent=m;e.style.display='block';setTimeout(()=>e.style.display='none',5000);};
async function update(url,field,value){
  const r=await fetch('/api/update',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url,field,value})});
  const j=await r.json().catch(()=>({ok:false,error:'no answer from the jobs server'}));
  if(!j.ok){toast(j.error||'Update failed');return false;}return true;}
document.addEventListener('click',async e=>{const b=e.target.closest('button[data-act]');if(!b)return;
  const url=b.closest('tr').dataset.url;
  if(b.dataset.act==='submit'&&await update(url,'applied','today'))location.reload();
  if(b.dataset.act==='discard'&&confirm('Discard this job? It moves to Skipped and is never reviewed.')&&await update(url,'discard','1'))location.reload();
  if(b.dataset.act==='restore'&&await update(url,'discard',''))location.reload();
  if(b.dataset.act==='unremove'){b.disabled=true;b.textContent='Restoring…';if(await update(url,'unremove','1'))location.reload();else{b.disabled=false;b.textContent='Restore';}}
  if(b.dataset.act==='req'){const tr=b.closest('tr'),w=b.dataset.want,cur=(tr.dataset.request||'').split(',').filter(Boolean);
    const next=cur.includes(w)?cur.filter(x=>x!==w):[...cur,w];if(await update(url,'request',next.join(',')))location.reload();}
  if(b.dataset.act==='undo'&&confirm('Undo "submitted" for this job?')&&await update(url,'applied',''))location.reload();});
document.addEventListener('change',async e=>{const s=e.target.closest('select[data-act=response]');if(!s)return;
  await update(s.closest('tr').dataset.url,'response',s.value);location.reload();});
</script>
</body>
</html>
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Regenerate jobs.html: one clickable page for every tracked job.")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    try:
        page = build()
    except tracker.TrackerLocked as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    args.out.write_text(page, encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

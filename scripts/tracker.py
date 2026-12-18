import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRACKER = ROOT / "tracker.xlsx"

COLUMNS = [
    ("job_url", 50),
    ("company", 22),
    ("role", 40),
    ("date_posted", 12),
    ("date_fetched", 12),
    ("status", 12),
    ("score_before", 10),
    ("score_after", 10),
    ("potential", 10),
    ("decision", 14),
    ("cover_letter", 12),
    ("output_folder", 45),
    ("blockers", 40),
    ("error", 40),
    ("fetch_method", 10),
    ("updated", 18),
    ("applied", 12),
    ("response", 14),
    ("notes", 40),
    ("request", 14),
]
REQUESTS = ("tailor", "letter")
RESPONSES = ["none", "rejected", "screen", "interview", "offer", "withdrawn"]
NAMES = [c for c, _ in COLUMNS]
STATUSES = {"fetched", "needs_browser", "reviewed", "tailored", "done", "skipped", "error", "removed"}


class TrackerLocked(RuntimeError):
    pass


def normalize_url(url: str) -> str:
    u = urlparse(url.strip())
    host = (u.hostname or "").lower().removeprefix("www.")
    if host.endswith("linkedin.com"):
        m = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)", u.path)
        job_id = m.group(1) if m else (parse_qs(u.query).get("currentJobId") or [""])[0]
        if job_id:
            return f"https://linkedin.com/jobs/view/{job_id}"
    q = parse_qs(u.query)
    keep = "&".join(f"{k}={q[k][0]}" for k in ("jk", "gh_jid") if k in q)
    return f"https://{host}{u.path.rstrip('/')}".lower() + (f"?{keep}" if keep else "")


def _create(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "applications"
    ws.append(NAMES)
    for i, (_, width) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="305496")
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}1"
    _save(wb, path)


def _save(wb, path: Path) -> None:
    try:
        wb.save(path)
    except PermissionError:
        raise TrackerLocked(f"{path} is open in another program (close it in Excel and rerun)")


def _open(path: Path):
    if not path.exists():
        _create(path)
    wb = load_workbook(path)
    ws = wb["applications"]
    header = [c.value for c in ws[1]]
    widths = dict(COLUMNS)
    for name in NAMES:
        if name not in header:
            col = len(header) + 1
            cell = ws.cell(row=1, column=col, value=name)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="305496")
            ws.column_dimensions[get_column_letter(col)].width = widths[name]
            header.append(name)
    cols = {name: header.index(name) + 1 for name in header}
    if not any("response" in str(dv.formula1) or dv.sqref and get_column_letter(cols["response"]) in str(dv.sqref) for dv in ws.data_validations.dataValidation):
        letter = get_column_letter(cols["response"])
        dv = DataValidation(type="list", formula1='"' + ",".join(RESPONSES) + '"', allow_blank=True)
        dv.add(f"{letter}2:{letter}5000")
        ws.add_data_validation(dv)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}1"
    return wb, ws, cols


def rows(path: Path = DEFAULT_TRACKER) -> list[dict]:
    if not path.exists():
        return []
    wb, ws, cols = _open(path)
    out = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if any(v is not None for v in r):
            out.append({name: r[i - 1] if i - 1 < len(r) else None for name, i in cols.items()})
    return out


def requested(row: dict) -> list[str]:
    parts = {p.strip() for p in str(row.get("request") or "").split(",")}
    return [p for p in REQUESTS if p in parts]


def known_urls(path: Path = DEFAULT_TRACKER) -> set[str]:
    return {normalize_url(r["job_url"]) for r in rows(path) if r.get("job_url")}


def upsert(url: str, fields: dict, path: Path = DEFAULT_TRACKER) -> str:
    from datetime import datetime

    unknown = set(fields) - set(NAMES)
    if unknown:
        raise ValueError(f"unknown tracker fields: {sorted(unknown)}")
    if "status" in fields and fields["status"] not in STATUSES:
        raise ValueError(f"status must be one of {sorted(STATUSES)}")
    wb, ws, cols = _open(path)
    key = normalize_url(url)
    target = None
    for row in range(2, ws.max_row + 1):
        v = ws.cell(row=row, column=cols["job_url"]).value
        if v and normalize_url(str(v)) == key:
            target = row
            break
    action = "updated"
    if target is None:
        target = ws.max_row + 1
        ws.cell(row=target, column=cols["job_url"], value=url)
        action = "added"
    for k, v in fields.items():
        ws.cell(row=target, column=cols[k]).value = v
    ws.cell(row=target, column=cols["updated"], value=datetime.now().strftime("%Y-%m-%d %H:%M"))
    _save(wb, path)
    return action


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read and update tracker.xlsx (the pipeline's own state).")
    ap.add_argument("--tracker", type=Path, default=DEFAULT_TRACKER)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    ls = sub.add_parser("list")
    ls.add_argument("--status")
    up = sub.add_parser("upsert")
    up.add_argument("--url", required=True)
    up.add_argument("--set", nargs="+", default=[], metavar="FIELD=VALUE")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "init":
            wb = _open(args.tracker)[0]
            _save(wb, args.tracker)
            print(json.dumps({"ok": True, "tracker": str(args.tracker)}))
        elif args.cmd == "list":
            out = [r for r in rows(args.tracker) if not args.status or r.get("status") == args.status]
            print(json.dumps(out, indent=2, default=str, ensure_ascii=False))
        else:
            fields = {}
            for kv in args.set:
                k, _, v = kv.partition("=")
                fields[k] = float(v) if re.fullmatch(r"\d+(\.\d+)?", v) and k.startswith(("score", "potential")) else v
            print(json.dumps({"ok": True, "action": upsert(args.url, fields, args.tracker)}))
    except (TrackerLocked, ValueError) as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

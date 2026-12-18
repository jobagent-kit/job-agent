import argparse
from datetime import date, timedelta
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate as gate_rules
import tracker

ROOT = Path(__file__).resolve().parent.parent
CONFIG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
HIGH = float(CONFIG["thresholds"]["high"])
LOW = float(CONFIG["thresholds"]["low"])
MAX_ATTEMPTS = int(CONFIG["max_tailor_attempts"])
TAILOR_MIN_POTENTIAL = float(CONFIG.get("tailoring", {}).get("min_potential", LOW))
TAILOR_MIN_GAIN = float(CONFIG.get("tailoring", {}).get("min_gain", 0))
SECOND_OVERALL_BAND = float(CONFIG.get("second_review", {}).get("overall_band", 0))
SECOND_POTENTIAL_BAND = float(CONFIG.get("second_review", {}).get("potential_band", 0))
CV_NAME = CONFIG["cv_name"]
REQUIRED = {"overall", "potential", "blockers", "gaps", "cover_letter_requested"}


class PipelineError(ValueError):
    pass


def read_score(review: Path) -> dict:
    if not review.exists():
        raise PipelineError(f"missing review: {review}")
    text = review.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if not blocks:
        raise PipelineError(f"no JSON score block in {review}")
    try:
        score = json.loads(blocks[-1])
    except json.JSONDecodeError as e:
        raise PipelineError(f"invalid JSON score block in {review}: {e}")
    missing = REQUIRED - set(score)
    if missing:
        raise PipelineError(f"score block in {review} lacks {sorted(missing)}")
    score["overall"] = float(score["overall"])
    score["potential"] = float(score["potential"])
    return score


def job_url(folder: Path) -> str:
    m = re.search(r"^- \*\*URL:\*\* (\S+)", (folder / "jd.md").read_text(encoding="utf-8"), re.M)
    if not m:
        raise PipelineError(f"no URL in {folder / 'jd.md'}")
    return m.group(1)


def rel(p: Path) -> str:
    p = p.resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


def _norm(s: str) -> str:
    return " ".join(str(s).split()).lower()


def gate_rules_stage(folder: Path) -> dict:
    g = gate_rules.check(folder / "jd.md", max_age_days=CONFIG.get("gate", {}).get("max_age_days"))
    if g["verdict"] == "skip":
        reason = "; ".join(f"{s['rule']}: {s['evidence'][:150]}" for s in g["skips"])
        tracker.upsert(job_url(folder), {"status": "skipped", "decision": "skip", "error": f"gate (rules): {reason}"})
        return {"action": "skip", "reason": reason}
    return {"action": "model_gate", "notes": g["notes"]}


def gate_model_stage(folder: Path) -> dict:
    gj = folder / "gate.json"
    if not gj.exists():
        raise PipelineError(f"missing {gj}")
    try:
        g = json.loads(gj.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise PipelineError(f"invalid gate.json: {e}")
    jd = _norm((folder / "jd.md").read_text(encoding="utf-8"))
    verified, rejected = [], []
    for b in g.get("blockers") or []:
        (verified if b.get("quote") and _norm(b["quote"]) in jd else rejected).append(b)
    reasons = [f"{b['type']}: \"{b['quote'][:150]}\"" for b in verified]
    fit = g.get("quick_fit")
    lang = _norm(g.get("core_language_required") or "")
    if not reasons and isinstance(fit, (int, float)) and fit <= 2 and (g.get("role_type") == "non_engineering" or (g.get("stack_fit") == "mismatch" and lang and lang in jd)):
        reasons.append(f"poor fit: quick_fit {fit}, {g.get('role_type')}, requires {g.get('core_language_required') or 'other field'}")
    min_fit = CONFIG.get("gate", {}).get("min_quick_fit")
    if not reasons and min_fit is not None and isinstance(fit, (int, float)) and fit < min_fit:
        reasons.append(f"low fit: quick_fit {fit} < {min_fit} ({g.get('stack_fit')}, {g.get('role_type')})")
    fq = g.get("local_language_quote") or ""
    lang_verified = g.get("local_language") == "required" and fq and _norm(fq) in jd
    lang_name = CONFIG.get("gate", {}).get("local_language") or "local language"
    if lang_verified and CONFIG.get("gate", {}).get("local_language_required") == "skip":
        reasons.append(f"{lang_name} required: \"{fq[:150]}\"")
    if reasons:
        tracker.upsert(job_url(folder), {"status": "skipped", "decision": "skip", "error": "gate (model): " + "; ".join(reasons)})
        return {"action": "skip", "reasons": reasons, "rejected_unquoted": len(rejected)}
    return {"action": "review", "local_language": g.get("local_language"), "local_language_verified": bool(lang_verified), "quick_fit": fit, "rejected_unquoted": len(rejected)}


def gate_rules_all() -> dict:
    limit = int(CONFIG.get("gate", {}).get("max_per_run") or 0)
    skipped, need_model = [], []
    for j in queue(limit, "gate"):
        f = ROOT / j["folder"]
        r = gate_rules_stage(f)
        (skipped if r["action"] == "skip" else need_model).append({"folder": str(f), **({"reason": r["reason"]} if r["action"] == "skip" else {})})
    return {"skipped": skipped, "need_model_gate": [x["folder"] for x in need_model]}


def gate_model_all() -> dict:
    out = {"skip": [], "review": [], "errors": []}
    for r in tracker.rows():
        if r.get("status") != "fetched" or not r.get("output_folder") or tracker.requested(r):
            continue
        f = ROOT / r["output_folder"]
        if not (f / "gate.json").exists() or (f / "review_master.md").exists():
            continue
        try:
            res = gate_model_stage(f)
        except PipelineError as e:
            out["errors"].append({"folder": str(f), "error": str(e)})
            continue
        out[res["action"]].append({"folder": str(f), **({"reasons": res["reasons"]} if res["action"] == "skip" else {"quick_fit": res.get("quick_fit")})})
    return out


def master_score(folder: Path) -> dict:
    s = read_score(folder / "review_master.md")
    second = folder / "review_master_2.md"
    if second.exists():
        s2 = read_score(second)
        s["reviews"] = [{"overall": s["overall"], "potential": s["potential"]}, {"overall": s2["overall"], "potential": s2["potential"]}]
        s["overall"] = round((s["overall"] + s2["overall"]) / 2, 2)
        s["potential"] = round((s["potential"] + s2["potential"]) / 2, 2)
        s["blockers"] = s["blockers"] or s2["blockers"]
    return s


def borderline(s: dict) -> str:
    if s["blockers"] or s["potential"] < LOW:
        return ""
    if HIGH - SECOND_OVERALL_BAND <= s["overall"] < HIGH:
        return f"master {s['overall']} is just under HIGH {HIGH}"
    if TAILOR_MIN_POTENTIAL - SECOND_POTENTIAL_BAND <= s["potential"] < TAILOR_MIN_POTENTIAL:
        return f"potential {s['potential']} is just under the tailoring floor {TAILOR_MIN_POTENTIAL}"
    return ""


def initial(folder: Path, manual: bool = False) -> dict:
    if not manual and not (folder / "review_master_2.md").exists() and not any(folder.glob("tailor_*")):
        why = borderline(read_score(folder / "review_master.md"))
        if why:
            return {"action": "second_review", "reason": why, "out": rel(folder / "review_master_2.md")}
    s = master_score(folder)
    top_gap = next((g["requirement"] for g in s.get("gaps") or [] if g.get("severity") == "Critical"), None)
    if s["blockers"]:
        action, reason = "skip", f"blocker: {s['blockers'][0]}"
    elif s["potential"] < LOW:
        action, reason = "skip", f"poor fit: potential {s['potential']} < {LOW}" + (f"; top gap: {top_gap}" if top_gap else "")
    elif s["overall"] >= HIGH:
        action, reason = "master", f"master scores {s['overall']} >= {HIGH}"
    elif s["potential"] < TAILOR_MIN_POTENTIAL:
        action, reason = "skip", f"weak fit: potential {s['potential']} < {TAILOR_MIN_POTENTIAL}, tailoring can't make it competitive" + (f"; top gap: {top_gap}" if top_gap else "")
    elif s["potential"] - s["overall"] < TAILOR_MIN_GAIN:
        action, reason = "master", f"tailoring not worth it: potential {s['potential']} is less than {TAILOR_MIN_GAIN} above master {s['overall']}"
    else:
        action, reason = "tailor", f"master scores {s['overall']} < {HIGH}, potential {s['potential']}"
    fields = {
        "status": "skipped" if action == "skip" and not manual else "reviewed",
        "score_before": s["overall"],
        "potential": s["potential"],
        "blockers": "; ".join(s["blockers"]) or None,
    }
    if action == "skip" and not manual:
        fields.update({"decision": "skip", "error": reason})
    tracker.upsert(job_url(folder), fields)
    return {"action": action, "manual": manual, "reason": reason, "overall": s["overall"], "potential": s["potential"], "cover_letter_requested": s["cover_letter_requested"]}


def attempts(folder: Path) -> list[dict]:
    out = []
    for d in sorted(folder.glob("tailor_*")):
        review = d / "review.md"
        pdf = d / f"{CV_NAME}.pdf"
        if review.exists() and pdf.exists():
            s = read_score(review)
            out.append({"dir": d.name, "overall": s["overall"]})
    return out


def build(folder: Path, name: str) -> dict:
    d = folder / name
    cv = d / "cv.yaml"
    report = d / "build.json"
    if not cv.exists():
        res = {"ok": False, "error": f"tailor wrote no {rel(cv)}"}
    else:
        def run(cmd: list[str]) -> dict:
            p = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
            try:
                return json.loads(p.stdout)
            except ValueError:
                return {"ok": False, "error": (p.stdout + p.stderr).strip()[-2000:]}
        check = run(["scripts/check_claims.py", str(cv)])
        built = run(["scripts/build_cv.py", "--data", str(cv), "--out-dir", str(d), "--name", CV_NAME]) if check.get("ok") else None
        res = {"ok": bool(check.get("ok") and built and built.get("ok")), "check_claims": check, "build_cv": built}
    if res["ok"]:
        report.unlink(missing_ok=True)
    elif d.exists():
        report.write_text(json.dumps(res, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        res["report"] = rel(report)
    return res


def tailored(folder: Path) -> dict:
    master = master_score(folder)["overall"]
    tries = attempts(folder)
    dirs = sorted(folder.glob("tailor_*"))
    n_dirs = len(dirs)
    best = max(tries, key=lambda a: a["overall"], default=None)
    if best and best["overall"] > master:
        return {"action": "use_tailored", "best": best["dir"], "overall": best["overall"], "master": master}
    if n_dirs < MAX_ATTEMPTS:
        last = dirs[-1] if dirs else None
        if last and (last / "review.md").exists():
            feedback = rel(last / "review.md")
        elif last and (last / "build.json").exists():
            feedback = rel(last / "build.json")
        else:
            feedback = None
        return {"action": "retry", "next_dir": f"tailor_{n_dirs + 1}", "feedback": feedback, "master": master, "best": best}
    return {"action": "use_master", "master": master, "best": best}


def best_cv(folder: Path) -> dict:
    m = master_score(folder)["overall"]
    best = {"cv": "master", "overall": m}
    for a in sorted(attempts(folder), key=lambda a: int(a["dir"].split("_")[1])):
        if a["overall"] >= best["overall"]:
            best = {"cv": a["dir"], "overall": a["overall"]}
    review = "review_master.md" if best["cv"] == "master" else f"{best['cv']}/review.md"
    cv_yaml = "profile/master_cv.yaml" if best["cv"] == "master" else rel(folder / best["cv"] / "cv.yaml")
    return {**best, "master": m, "review": rel(folder / review), "cv_yaml": cv_yaml}


def requests() -> list[dict]:
    out = []
    for r in tracker.rows():
        want = tracker.requested(r)
        if not want or not r.get("output_folder") or r.get("applied"):
            continue
        folder = ROOT / r["output_folder"]
        if not (folder / "jd.md").exists():
            continue
        out.append({
            "folder": r["output_folder"], "company": r.get("company"), "role": r.get("role"), "want": want,
            "next": "tailor_or_letter" if (folder / "review_master.md").exists() else "review",
            "cover_letter": r.get("cover_letter") or "none",
            "feedback": _latest_feedback(folder),
        })
    return out


def _latest_feedback(folder: Path):
    dirs = sorted(folder.glob("tailor_*"), key=lambda d: int(d.name.split("_")[1]) if d.name.split("_")[1].isdigit() else 0)
    for d in reversed(dirs):
        for name in ("review.md", "build.json"):
            if (d / name).exists():
                return rel(d / name)
    return None


def next_tailor_dir(folder: Path) -> str:
    return f"tailor_{len(list(folder.glob('tailor_*'))) + 1}"


def finalize(folder: Path, cv: str, cover_letter: str) -> dict:
    m_score = master_score(folder)
    if cv == "master":
        for ext in ("pdf", "tex"):
            shutil.copy2(ROOT / "profile" / f"master_cv.{ext}", folder / f"{CV_NAME}.{ext}")
        shutil.copy2(folder / "review_master.md", folder / "review.md")
        after, decision = m_score["overall"], "master"
    else:
        src = folder / cv
        if not (src / f"{CV_NAME}.pdf").exists():
            raise PipelineError(f"no built CV in {src}")
        for ext in ("pdf", "tex"):
            shutil.copy2(src / f"{CV_NAME}.{ext}", folder / f"{CV_NAME}.{ext}")
        shutil.copy2(src / "review.md", folder / "review.md")
        after, decision = read_score(src / "review.md")["overall"], f"tailored ({cv})"
    tracker.upsert(job_url(folder), {
        "status": "done",
        "decision": decision,
        "score_after": after,
        "cover_letter": cover_letter,
        "output_folder": rel(folder),
        "error": None,
        "request": None,
    })
    return {"ok": True, "decision": decision, "score_before": m_score["overall"], "score_after": after, "cover_letter": cover_letter}


def fail(folder: Path, message: str) -> dict:
    tracker.upsert(job_url(folder), {"status": "error", "error": message})
    return {"ok": True, "logged": message}


def _quick_fit(folder: Path) -> float:
    try:
        return float(json.loads((folder / "gate.json").read_text(encoding="utf-8")).get("quick_fit") or 0)
    except (OSError, ValueError, TypeError):
        return 0.0


def queue(limit: int, stage: str = "review") -> list[dict]:
    out = []
    for r in tracker.rows():
        if r.get("status") not in ("fetched", "reviewed") or not r.get("output_folder") or tracker.requested(r) or r.get("applied"):
            continue
        folder = ROOT / r["output_folder"]
        gated = (folder / "gate.json").exists() or (folder / "review_master.md").exists()
        if (stage == "gate") == gated:
            continue
        job = {
            "folder": r["output_folder"], "company": r.get("company"), "role": r.get("role"),
            "status": r["status"], "quick_fit": _quick_fit(folder), "date_posted": str(r.get("date_posted") or "")[:10],
        }
        if stage == "review":
            job["next"] = "initial" if (folder / "review_master.md").exists() else "review"
        out.append(job)
    if stage == "review":
        cutoff = (date.today() - timedelta(days=int(CONFIG.get("gate", {}).get("max_age_days") or 180))).isoformat()
        out.sort(key=lambda j: j["date_posted"], reverse=True)
        out.sort(key=lambda j: (j["status"] != "reviewed", -j["quick_fit"], bool(j["date_posted"][:10]) and j["date_posted"][:10] < cutoff))
    return out[: limit or None]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic pipeline decisions: thresholds, tailoring loop, finalizing outputs and tracker.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("queue", help="jobs waiting for the gate (--stage gate) or for full review, best fit first (--stage review)")
    q.add_argument("--limit", type=int, default=int(CONFIG["max_jobs_per_run"]))
    q.add_argument("--stage", choices=["gate", "review"], default="review")
    for name in ("initial", "tailored", "next-tailor-dir", "best-cv"):
        p = sub.add_parser(name)
        p.add_argument("--folder", type=Path, required=True)
        if name == "initial":
            p.add_argument("--manual", action="store_true", help="a job the user asked for: no second review, never marked skipped")
    sub.add_parser("requests", help="jobs the user asked to tailor or write a cover letter for")
    for name in ("gate-rules", "gate-model"):
        p = sub.add_parser(name)
        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument("--folder", type=Path)
        g.add_argument("--all", action="store_true", help="every fetched job waiting at this gate stage")
    b = sub.add_parser("build", help="check_claims + build_cv for one tailor attempt; writes <dir>/build.json on failure")
    b.add_argument("--folder", type=Path, required=True)
    b.add_argument("--dir", required=True, help="tailor_N")
    f = sub.add_parser("finalize")
    f.add_argument("--folder", type=Path, required=True)
    f.add_argument("--cv", required=True, help="'master' or a tailor_N directory name")
    f.add_argument("--cover-letter", required=True, choices=["none", "letter", "answer", "own_words"])
    e = sub.add_parser("fail")
    e.add_argument("--folder", type=Path, required=True)
    e.add_argument("--message", required=True)
    sc = sub.add_parser("score")
    sc.add_argument("review", type=Path)
    args = ap.parse_args(argv)
    try:
        if args.cmd in ("queue", "requests"):
            jobs = queue(args.limit, args.stage) if args.cmd == "queue" else requests()
            print('{"count": %d, "jobs": [' % len(jobs))
            print(",\n".join("  " + json.dumps(j, ensure_ascii=False, default=str) for j in jobs))
            print("]}")
            return 0
        elif args.cmd == "initial":
            res = initial(args.folder, args.manual)
        elif args.cmd == "best-cv":
            res = best_cv(args.folder)
        elif args.cmd == "gate-rules":
            res = gate_rules_all() if args.all else gate_rules_stage(args.folder)
        elif args.cmd == "gate-model":
            res = gate_model_all() if args.all else gate_model_stage(args.folder)
        elif args.cmd == "tailored":
            res = tailored(args.folder)
        elif args.cmd == "build":
            res = build(args.folder, args.dir)
        elif args.cmd == "next-tailor-dir":
            res = {"dir": next_tailor_dir(args.folder)}
        elif args.cmd == "finalize":
            res = finalize(args.folder, args.cv, args.cover_letter)
        elif args.cmd == "fail":
            res = fail(args.folder, args.message)
        else:
            res = read_score(args.review)
    except (PipelineError, tracker.TrackerLocked) as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1
    print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())

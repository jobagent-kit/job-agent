import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from render_cv import DEFAULT_DATA
from style_lint import lint_fields

NUM_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?:\+|%)?")
STOP_TERMS = {"and", "or", "with", "the", "of", "for", "in", "on", "to", "a", "an", "&", "via"}


def _norm_num(s: str) -> str:
    return s.replace(",", "").rstrip("+%")


def _d(s) -> str:
    return re.sub(r"\s*[-–—]+\s*", " - ", str(s or "").strip())


def _flatten(obj) -> list[str]:
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _flatten(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _flatten(v)]
    return [str(obj)] if obj is not None else []


def _text_fields(d: dict) -> list[tuple[str, str]]:
    out = [("headline", d.get("headline", "")), ("summary", d.get("summary", ""))]
    for r in d.get("experience") or []:
        out += [(f"{r.get('company')} description", r.get("companyDescription", ""))]
        out += [(f"{r.get('company')} bullet", b) for b in r.get("bullets") or []]
    for p in d.get("projects") or []:
        out += [(f"project {p.get('name')}", b) for b in p.get("bullets") or []]
        out += [(f"project {p.get('name')} stack", p.get("techStack", ""))]
    return out


def _skill_terms(item: str) -> list[str]:
    parts = re.split(r"[,()/]|\band\b", item)
    return [p.strip() for p in parts if p.strip() and p.strip().lower() not in STOP_TERMS]


def check(cv: dict, pool: dict) -> dict:
    pool_text = " ".join(_flatten(pool)).lower()
    pool_nums = {_norm_num(n) for n in NUM_RE.findall(pool_text)}
    errors, warnings = [], []

    if cv.get("name") != pool.get("name"):
        errors.append("name differs from cv_data.yaml")
    for k, v in (cv.get("contact") or {}).items():
        if (pool.get("contact") or {}).get(k) != v:
            errors.append(f"contact.{k} differs from cv_data.yaml")

    pool_roles = {(r["company"], r["title"], _d(r["dates"])) for r in pool.get("experience") or []}
    for r in cv.get("experience") or []:
        if (r.get("company"), r.get("title"), _d(r.get("dates"))) not in pool_roles:
            errors.append(f"role not in cv_data.yaml (company/title/dates must match exactly): {r.get('company')} | {r.get('title')} | {r.get('dates')}")
        src = next((p for p in pool.get("experience") or [] if p["company"] == r.get("company")), {})
        for key in ("employmentType", "location"):
            if r.get(key) and r.get(key) != src.get(key):
                errors.append(f"{r.get('company')}.{key} differs from cv_data.yaml")

    pool_edu = {(e["degree"], e["school"], _d(e["dates"])) for e in pool.get("education") or []}
    for e in cv.get("education") or []:
        if (e.get("degree"), e.get("school"), _d(e.get("dates"))) not in pool_edu:
            errors.append(f"education entry not in cv_data.yaml: {e.get('degree')}")

    pool_projects = {p["name"] for p in pool.get("projects") or []}
    for p in cv.get("projects") or []:
        if p.get("name") not in pool_projects:
            errors.append(f"project not in cv_data.yaml: {p.get('name')}")

    unknown_terms = []
    for g in cv.get("skills") or []:
        for item in g.get("items") or []:
            for term in _skill_terms(str(item)):
                if term.lower() not in pool_text:
                    unknown_terms.append(term)
    if unknown_terms:
        errors.append(f"skill terms not found anywhere in cv_data.yaml: {sorted(set(unknown_terms))}")

    new_numbers = []
    for where, text in _text_fields(cv):
        for n in NUM_RE.findall(str(text)):
            if _norm_num(n) not in pool_nums:
                new_numbers.append({"number": n, "where": where, "text": str(text)})
    if new_numbers:
        warnings.append(f"{len(new_numbers)} numbers not in cv_data.yaml; each must be listed as an estimate")

    for hit in lint_fields(_text_fields(cv)):
        errors.append(f"plain-writing rule (profile/style_rules.yaml): {hit}")

    return {"ok": not errors, "errors": errors, "warnings": warnings, "new_numbers": new_numbers}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a tailored CV YAML against cv_data.yaml for invented content.")
    ap.add_argument("cv", type=Path)
    ap.add_argument("--pool", type=Path, default=DEFAULT_DATA)
    args = ap.parse_args(argv)
    cv = yaml.safe_load(args.cv.read_text(encoding="utf-8"))
    pool = yaml.safe_load(args.pool.read_text(encoding="utf-8"))
    res = check(cv, pool)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

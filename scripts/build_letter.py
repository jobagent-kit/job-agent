import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_claims import NUM_RE, _flatten, _norm_num
from compile_tex import compile_tex
from settings import LETTER_NAME
from render_cv import DEFAULT_DATA, ROOT, CVDataError, fill, link_text, tex, url
from style_lint import lint_fields

DEFAULT_TEMPLATE = ROOT / "profile" / "cover_letter_template.tex"
WORDS_MIN, WORDS_MAX = 160, 300
AVG_SENTENCE_MAX, LONGEST_SENTENCE_MAX = 16, 25


def blocks(letter: dict) -> list:
    out = []
    for p in letter.get("paragraphs") or []:
        if isinstance(p, dict) and p.get("bullets"):
            out.append([" ".join(str(b).split()) for b in p["bullets"]])
        else:
            out.append(" ".join(str(p).split()))
    return out


def plain_lines(letter: dict) -> list[str]:
    lines = []
    for b in blocks(letter):
        lines.extend(b if isinstance(b, list) else [b])
    return [re.sub(r"\*\*", "", l) for l in lines]


def render_body(letter: dict) -> str:
    parts = []
    for b in blocks(letter):
        if isinstance(b, list):
            items = "\n".join(f"  \\item {tex(x)}" for x in b)
            parts.append(f"\\begin{{itemize}}\\setlength{{\\itemsep}}{{2pt}}\n{items}\n\\end{{itemize}}")
        else:
            parts.append(tex(b))
    return "\n\n".join(parts)


def build_values(letter: dict, pool: dict, cv: dict | None = None) -> dict:
    cv = cv or {}
    for key in ("company", "role", "greeting", "paragraphs"):
        if not letter.get(key):
            raise CVDataError(f"letter missing required field '{key}'")
    c = pool["contact"]
    recipient = [tex(x) for x in letter.get("recipient") or [letter["company"]]]
    return {
        "NAME": tex(pool["name"]),
        "HEADLINE": tex(letter.get("headline") or cv.get("headline") or pool["headline"]),
        "EMAIL": tex(c.get("email", "")),
        "PHONE": tex(c.get("phone", "")),
        "LINKEDIN": url(c.get("linkedin", "")),
        "LINKEDIN_TEXT": tex(link_text(c.get("linkedin", ""))),
        "GITHUB": url(c.get("github", "")),
        "GITHUB_TEXT": tex(link_text(c.get("github", ""))),
        "LOCATION": tex(cv.get("location") or pool.get("location", "")),
        "DATE": tex(letter.get("date") or date.today().strftime("%d %B %Y").lstrip("0")),
        "RECIPIENT": " \\\\\n".join(recipient),
        "SUBJECT": tex(letter.get("subject") or f"Application: {letter['role']}"),
        "GREETING": tex(letter["greeting"]),
        "BODY": render_body(letter),
        "CLOSING": tex(letter.get("closing") or "Kind regards,"),
    }


def sentences(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        line = re.sub(r"^[^:]{1,60}:\s+", "", line) if line[:60].count(":") else line
        for s in re.split(r"(?<=[.!?])\s+", line.strip()):
            if re.search(r"[A-Za-z]", s):
                out.append(s)
    return out


def lint(letter: dict, pool: dict, extra_sources: list[str]) -> dict:
    lines = plain_lines(letter)
    body = " ".join(lines)
    words = len(body.split())
    known = " ".join(_flatten(pool) + extra_sources).lower()
    known_nums = {_norm_num(n) for n in NUM_RE.findall(known)}
    new_numbers = sorted({n for n in NUM_RE.findall(body) if _norm_num(n) not in known_nums})
    style_hits = lint_fields([(f"paragraph {i + 1}", l) for i, l in enumerate(lines)])
    sents = sentences(lines)
    lengths = [len(s.split()) for s in sents]
    avg = round(sum(lengths) / len(lengths), 1) if lengths else 0
    longest = max(lengths, default=0)
    long_ones = [s for s in sents if len(s.split()) > LONGEST_SENTENCE_MAX]

    errors, warnings = [], []
    for hit in style_hits:
        errors.append(f"plain-writing rule (profile/style_rules.yaml): {hit}")
    if words > WORDS_MAX:
        errors.append(f"{words} words; keep the body at {WORDS_MAX} or fewer")
    elif words < WORDS_MIN:
        warnings.append(f"only {words} words; aim for {WORDS_MIN}-{WORDS_MAX}")
    if avg > AVG_SENTENCE_MAX:
        errors.append(f"average sentence is {avg} words; keep it at {AVG_SENTENCE_MAX} or less for plain English")
    if long_ones:
        errors.append(f"{len(long_ones)} sentence(s) over {LONGEST_SENTENCE_MAX} words: {[s[:80] for s in long_ones]}")
    if new_numbers:
        warnings.append(f"numbers not in cv_data.yaml or the JD/research: {new_numbers}")
    return {"words": words, "avg_sentence": avg, "longest_sentence": longest, "errors": errors, "warnings": warnings, "new_numbers": new_numbers}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render a cover letter YAML into the letter template, compile, and check it (length, plain English, banned phrases, untraced numbers).")
    ap.add_argument("--letter", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--name", default=LETTER_NAME)
    ap.add_argument("--pool", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    ap.add_argument("--cv", type=Path, help="the CV YAML used for this application; its headline and location head the letter")
    ap.add_argument("--sources", type=Path, nargs="*", default=[], help="JD / research files whose numbers may be quoted")
    args = ap.parse_args(argv)

    letter = yaml.safe_load(args.letter.read_text(encoding="utf-8"))
    pool = yaml.safe_load(args.pool.read_text(encoding="utf-8"))
    cv = yaml.safe_load(args.cv.read_text(encoding="utf-8")) if args.cv else None
    sources = [p.read_text(encoding="utf-8") for p in args.sources if p.exists()]
    try:
        src = fill(args.template.read_text(encoding="utf-8"), build_values(letter, pool, cv))
    except CVDataError as e:
        print(json.dumps({"ok": False, "errors": [str(e)]}))
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    tex_path = args.out_dir / f"{args.name}.tex"
    tex_path.write_text(src, encoding="utf-8")
    res = compile_tex(tex_path, max_pages=1, expect=plain_lines(letter))
    checks = lint(letter, pool, sources)
    res["errors"] = res.get("errors", []) + checks["errors"]
    res["warnings"] = res.get("warnings", []) + checks["warnings"]
    for k in ("words", "avg_sentence", "longest_sentence"):
        res[k] = checks[k]
    res["ok"] = res.get("ok", False) and not checks["errors"]
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

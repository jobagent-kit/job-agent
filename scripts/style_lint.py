import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "profile" / "style_rules.yaml"
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


@lru_cache(maxsize=1)
def rules() -> dict:
    return yaml.safe_load(RULES.read_text(encoding="utf-8")) or {}


def lint_text(text: str) -> list[str]:
    r = rules()
    low = str(text or "").lower()
    hits = []
    for w in (r.get("words") or []) + (r.get("phrases") or []):
        if re.search(r"(?<![a-z])" + re.escape(w.lower()), low):
            hits.append(f"'{w}'")
    for p in r.get("patterns") or []:
        m = re.search(p["regex"], low)
        if m:
            hits.append(f"'{m.group(0)}' ({p['why']})")
    for s in r.get("symbols") or []:
        if s["char"] in str(text or ""):
            hits.append(f"'{s['char'].strip()}' ({s['why']})")
    if EMOJI_RE.search(str(text or "")):
        hits.append("emoji")
    return hits


def lint_fields(fields: list[tuple[str, str]]) -> list[str]:
    out = []
    for where, text in fields:
        hits = lint_text(text)
        if hits:
            out.append(f"{where}: {', '.join(hits)} in \"{str(text)[:90]}\"")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check text against profile/style_rules.yaml (AI buzzwords, cliches, stiff grammar, symbols).")
    ap.add_argument("file", type=Path)
    args = ap.parse_args(argv)
    lines = [l for l in args.file.read_text(encoding="utf-8").splitlines() if l.strip()]
    hits = lint_fields([(f"line {i + 1}", l) for i, l in enumerate(lines)])
    print(json.dumps({"ok": not hits, "hits": hits}, indent=2, ensure_ascii=False))
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())

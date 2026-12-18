import argparse
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from compile_tex import compile_tex
from settings import CV_NAME
from render_cv import DEFAULT_DATA, DEFAULT_TEMPLATE, CVDataError, render


def expected_lines(data: dict) -> list[str]:
    lines = [str(data.get("name", "")), " ".join(str(data.get("summary", "")).split())]
    for role in data.get("experience") or []:
        lines += [role.get("title", ""), role.get("company", "")]
        lines += role.get("bullets") or []
    for p in data.get("projects") or []:
        lines += p.get("bullets") or []
    return [re.sub(r"\*\*", "", l) for l in lines if l]


def build(data_path: Path, out_dir: Path, name: str, template: Path, max_pages: int | None) -> dict:
    try:
        tex_src = render(data_path, template)
    except CVDataError as e:
        return {"ok": False, "errors": [str(e)]}
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_path = out_dir / f"{name}.tex"
    tex_path.write_text(tex_src, encoding="utf-8")
    data = yaml.safe_load(Path(data_path).read_text(encoding="utf-8"))
    return compile_tex(tex_path, max_pages=max_pages, expect=expected_lines(data))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render CV YAML to LaTeX, compile to PDF, and verify the result.")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--name", default=CV_NAME)
    ap.add_argument("--max-pages", type=int, default=2)
    args = ap.parse_args(argv)
    res = build(args.data, args.out_dir, args.name, args.template, args.max_pages or None)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

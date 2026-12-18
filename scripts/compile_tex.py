import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pypdf import PdfReader


PERL_DIRS = [r"C:\Program Files\Git\usr\bin", r"C:\Strawberry\perl\bin", r"C:\Program Files\Git\bin"]


def _env() -> dict:
    env = dict(os.environ)
    if not shutil.which("perl", path=env.get("PATH")):
        extra = [d for d in PERL_DIRS if Path(d, "perl.exe").exists()]
        env["PATH"] = os.pathsep.join([env.get("PATH", "")] + extra)
    return env


def _tokens(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def pdf_text(pdf: Path) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(pdf)).pages)


def compile_tex(tex_path: Path, max_pages: int | None = None, expect: list[str] | None = None) -> dict:
    tex_path = Path(tex_path).resolve()
    if not shutil.which("latexmk"):
        return {"ok": False, "errors": ["latexmk not found on PATH"]}
    cmd = ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error", tex_path.name]
    env = _env()
    if not shutil.which("perl", path=env["PATH"]):
        return {"ok": False, "errors": ["perl not found (needed by latexmk); install Git for Windows or Strawberry Perl"]}
    proc = subprocess.run(cmd, cwd=tex_path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    log_path = tex_path.with_suffix(".log")
    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    pdf = tex_path.with_suffix(".pdf")

    result = {
        "ok": True,
        "tex": str(tex_path),
        "pdf": str(pdf),
        "errors": [],
        "warnings": [],
    }
    errs = [l for l in log.splitlines() if re.match(r"^(.*:\d+: |! )", l)]
    if proc.returncode != 0 or not pdf.exists() or errs:
        result["ok"] = False
        result["errors"] = errs[:20] or [proc.stdout[-2000:], proc.stderr[-2000:]]
        return result

    overfull = re.findall(r"Overfull \\hbox \(([\d.]+)pt too wide\)", log)
    big = [float(x) for x in overfull if float(x) > 1.0]
    if big:
        result["warnings"].append(f"{len(big)} overfull lines (max {max(big):.1f}pt)")
    missing = sorted(set(re.findall(r"Missing character: There is no (.+?) in font", log)))
    if missing:
        result["ok"] = False
        result["errors"].append(f"missing glyphs: {missing}")
    undefined = re.findall(r"LaTeX Warning: (Reference|Citation) .* undefined", log)
    if undefined:
        result["warnings"].append(f"{len(undefined)} undefined references")

    reader = PdfReader(str(pdf))
    result["pages"] = len(reader.pages)
    result["size_kb"] = round(pdf.stat().st_size / 1024, 1)
    if max_pages and result["pages"] > max_pages:
        result["ok"] = False
        result["errors"].append(f"{result['pages']} pages, limit is {max_pages}")

    text = pdf_text(pdf)
    hyphen_breaks = re.findall(r"\b\w+-\n\w+", text)
    if hyphen_breaks:
        result["warnings"].append(f"possible hyphenated line breaks: {hyphen_breaks[:5]}")
    if expect:
        haystack = _tokens(text)
        not_found = [e for e in expect if _tokens(e) and _tokens(e) not in haystack]
        if not_found:
            result["ok"] = False
            result["errors"].append(f"{len(not_found)} expected lines not found intact in PDF text")
            result["not_found"] = not_found[:10]

    subprocess.run(["latexmk", "-c", tex_path.name], cwd=tex_path.parent, capture_output=True, env=env)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Compile a .tex file with latexmk and check the PDF.")
    ap.add_argument("tex", type=Path)
    ap.add_argument("--max-pages", type=int)
    args = ap.parse_args(argv)
    res = compile_tex(args.tex, args.max_pages)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

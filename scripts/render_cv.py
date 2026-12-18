import argparse
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "profile" / "cv_data.yaml"
DEFAULT_TEMPLATE = ROOT / "profile" / "template.tex"

_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "|": r"\textbar{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
}
_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in _ESCAPES))


class CVDataError(ValueError):
    pass


def tex(text) -> str:
    if text is None:
        return ""
    s = str(text).strip()
    s = _ESCAPE_RE.sub(lambda m: _ESCAPES[m.group()], s)
    s = re.sub(r'"([^"]*)"', r"``\1''", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", s)
    s = s.replace("--", "\u2013")
    return s


def url(u: str) -> str:
    return str(u).strip().replace("%", r"\%").replace("#", r"\#")


def link_text(u: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", str(u).strip()).rstrip("/")


def dates(d: str) -> str:
    return tex(re.sub(r"\s*[-\u2013\u2014]+\s*", " \u2013 ", str(d).strip()))


def itemize(bullets) -> str:
    if not bullets:
        return ""
    items = "\n".join(f"  \\item {tex(b)}" for b in bullets)
    return f"\\begin{{itemize}}\n{items}\n\\end{{itemize}}"


def render_skills(skills) -> str:
    lines = []
    for group in skills or []:
        items = ", ".join(tex(i) for i in group.get("items", []))
        if items:
            lines.append(f"\\textbf{{{tex(group['category'])}:}} {items}")
    return " \\\\\n".join(lines)


def render_experience(roles) -> str:
    blocks = []
    for r in roles or []:
        for key in ("title", "dates", "company"):
            if not r.get(key):
                raise CVDataError(f"experience entry missing '{key}': {r}")
        where = " \\textbar\\ ".join(x for x in (tex(r.get("location")), tex(r.get("employmentType"))) if x)
        head = (
            f"\\roleheading{{{tex(r['title'])}}}{{{dates(r['dates'])}}}"
            f"{{{tex(r['company'])}}}{{{where}}}"
            f"{{{tex(r.get('companyDescription', ''))}}}"
        )
        blocks.append(head + "\n" + itemize(r.get("bullets")))
    return "\n\n\\vspace{4pt}\n".join(blocks)


def render_education(entries) -> str:
    blocks = []
    for e in entries or []:
        where = " — ".join(x for x in (tex(e.get("school")), tex(e.get("location"))) if x)
        blocks.append(
            f"\\noindent\\textbf{{{tex(e['degree'])}}} \\hfill \\textbf{{{dates(e.get('dates', ''))}}}\\\\\n"
            f"\\textit{{{where}}}"
        )
    return "\n\n".join(blocks)


def render_projects(projects) -> str:
    if not projects:
        return ""
    blocks = []
    for p in projects:
        right = ""
        if p.get("link"):
            right = f"\\href{{{url(p['link'])}}}{{{tex(p.get('linkText') or link_text(p['link']))}}}"
        blocks.append(
            f"\\projectheading{{{tex(p['name'])}}}{{{tex(p.get('techStack', ''))}}}{{{right}}}\n"
            + itemize(p.get("bullets"))
        )
    return "\\section*{Projects}\n" + "\n\n\\vspace{4pt}\n".join(blocks)


def render_languages(langs) -> str:
    parts = []
    for l in langs or []:
        level = f" ({tex(l['level'])})" if l.get("level") else ""
        parts.append(f"{tex(l['language'])}{level}")
    return " \\textbar\\ ".join(parts)


def build_values(d: dict) -> dict:
    for key in ("name", "headline", "contact", "summary", "experience"):
        if not d.get(key):
            raise CVDataError(f"cv data missing required field '{key}'")
    c = d["contact"]
    return {
        "NAME": tex(d["name"]),
        "HEADLINE": tex(d["headline"]),
        "EMAIL": tex(c.get("email", "")),
        "PHONE": tex(c.get("phone", "")),
        "LINKEDIN": url(c.get("linkedin", "")),
        "LINKEDIN_TEXT": tex(link_text(c.get("linkedin", ""))),
        "GITHUB": url(c.get("github", "")),
        "GITHUB_TEXT": tex(link_text(c.get("github", ""))),
        "LOCATION": tex(d.get("location", "")),
        "AUTHORIZATION": tex(d.get("authorization", "")),
        "SUMMARY": tex(" ".join(str(d["summary"]).split())),
        "SKILLS": render_skills(d.get("skills")),
        "EXPERIENCE": render_experience(d["experience"]),
        "EDUCATION": render_education(d.get("education")),
        "PROJECTS": render_projects(d.get("projects")),
        "LANGUAGES": render_languages(d.get("languages")),
    }


def fill(template: str, values: dict) -> str:
    for key, val in values.items():
        if not val:
            template = re.sub(
                r"\\section\*\{[^}]*\}\s*\{\{" + key + r"\}\}", lambda _: "", template
            )
    for key, val in values.items():
        template = template.replace("{{" + key + "}}", val)
    left = sorted(set(re.findall(r"\{\{([A-Z_]+)\}\}", template)))
    if left:
        raise CVDataError(f"template placeholders not filled: {left}")
    return template


def render(data_path: Path, template_path: Path) -> str:
    data = yaml.safe_load(Path(data_path).read_text(encoding="utf-8"))
    template = Path(template_path).read_text(encoding="utf-8")
    return fill(template, build_values(data))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Render CV YAML into the LaTeX template.")
    ap.add_argument("--data", type=Path, default=DEFAULT_DATA)
    ap.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        out = render(args.data, args.template)
    except CVDataError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(out, encoding="utf-8")
    print(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

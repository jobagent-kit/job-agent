import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ok, warn = [], []
    bad = []

    if sys.version_info < (3, 10):
        bad.append(f"Python {sys.version.split()[0]} is too old; install Python 3.10 or newer")
    else:
        ok.append(f"Python {sys.version.split()[0]}")

    for mod, pkg in [("yaml", "pyyaml"), ("openpyxl", "openpyxl"), ("requests", "requests"), ("bs4", "beautifulsoup4"), ("pypdf", "pypdf")]:
        try:
            importlib.import_module(mod)
            ok.append(f"package {pkg}")
        except ImportError:
            bad.append(f"package {pkg} missing: run  python -m pip install -r requirements.txt")
    try:
        importlib.import_module("jobspy")
        ok.append("package python-jobspy (job search)")
    except ImportError:
        warn.append("python-jobspy not installed: automatic job search is off (optional: python -m pip install -r requirements-search.txt)")

    from settings import JOB_SEARCH, OPENCLAW_WORKSPACE

    if JOB_SEARCH == "openclaw":
        for mod, pkg in [("jobspy", "python-jobspy"), ("markdownify", "markdownify")]:
            try:
                importlib.import_module(mod)
            except ImportError:
                bad.append(f"package {pkg} missing (needed by the openclaw scanner): run  python -m pip install -r requirements-search.txt")
        scanner = OPENCLAW_WORKSPACE / "skills" / "job-search" / "scanner" / "scan.py"
        if scanner.exists():
            ok.append(f"openclaw scanner at {scanner.parent}")
            try:
                import tomllib
            except ModuleNotFoundError:
                import tomli as tomllib
            toml = scanner.parent / "config.toml"
            loc = tomllib.loads(toml.read_text(encoding="utf-8")).get("location", {})
            if not str(loc.get("country") or "").strip():
                warn.append(f"set your country, commute towns and remote regions in [location] of {toml} (README 2.2)")
            elif not loc.get("remote_ok"):
                warn.append(f"remote_ok is empty in {toml}: only remote jobs open to your own country or 'anywhere' will be kept (README 2.2)")
        else:
            warn.append(f"openclaw job scanner not installed yet ({scanner.parent}): README Part 2, or set job_search: jobspy in config.yaml (README 2.5)")

    if bad:
        print(json.dumps({"ok": False, "problems": bad, "warnings": warn, "fine": ok}, indent=2))
        return 1

    from compile_tex import _env

    env = _env()
    if shutil.which("latexmk", path=env.get("PATH")):
        ok.append("latexmk (LaTeX)")
    else:
        bad.append("latexmk not found: install MiKTeX (Windows) or TeX Live (Mac/Linux), then open a new terminal")
    if shutil.which("perl", path=env.get("PATH")):
        ok.append("perl (needed by latexmk)")
    else:
        bad.append("perl not found: install Git for Windows (it includes Perl) or Strawberry Perl")

    claude = shutil.which("claude") or (Path.home() / ".local" / "bin" / "claude.exe")
    if shutil.which("claude") or Path(claude).exists():
        ok.append("Claude Code CLI")
    else:
        bad.append("Claude Code not found: see README step 1.4")

    import yaml

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if str(cfg.get("cv_name", "")).startswith("Firstname-Lastname"):
        warn.append("config.yaml: cv_name / cover_letter_name still say Firstname-Lastname")
    pool = yaml.safe_load((ROOT / "profile" / "cv_data.yaml").read_text(encoding="utf-8"))
    if pool.get("name") == "Alex Example":
        warn.append("profile/cv_data.yaml still holds the example person (Alex Example)")
    if "Alex" in (ROOT / "profile" / "candidate.md").read_text(encoding="utf-8") or "Springfield" in (ROOT / "profile" / "candidate.md").read_text(encoding="utf-8"):
        warn.append("profile/candidate.md still holds the example facts (Springfield)")

    if not bad:
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_cv.py"), "--data", "profile/master_cv.yaml", "--out-dir", "profile", "--name", "master_cv"],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            res = json.loads(r.stdout)
        except json.JSONDecodeError:
            res = {"ok": False, "errors": [r.stdout[-500:], r.stderr[-500:]]}
        if res.get("ok"):
            ok.append(f"master CV builds: profile/master_cv.pdf ({res.get('pages')} page(s))")
        else:
            bad.append(f"master CV build failed: {res.get('errors')}")

    print(json.dumps({"ok": not bad, "problems": bad, "warnings": warn, "fine": ok}, indent=2, ensure_ascii=False))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

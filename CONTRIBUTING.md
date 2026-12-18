# Contributing

Thanks for helping. Bug reports, fixes, new job sources and country settings are all welcome.

## Before you open a pull request

- **Never commit personal data.** No real CVs, names, emails, phone numbers, employers, tracker files, application folders or job reports. Examples in the kit use the fictional "Alex Example"; keep it that way.
- **Never commit keys.** No API keys, tokens or `.env` files. Check `git diff --cached` before you commit.
- If you use the kit for your own job search, keep your real profile files out of your pull request. One way: work on a separate branch for your contribution, made from a clean `main`.

## What helps most

- **Bug reports:** what you ran, what you expected, what happened, and the JSON or error the script printed (remove anything personal first).
- **Country and location fixes:** changes to `openclaw/job-search/scanner/config.toml` examples or the location rules in `scan.py` and `scripts/gate.py`. Add a short test case showing a job that was wrongly kept or skipped.
- **Job sources:** a new board or ATS in `scan.py` / `discover.py`. Respect the site's terms and robots.txt; never add logins, captcha solving or block bypassing.
- **Agent instructions** (`.claude/agents`, `.claude/skills`, `.claude/commands`): keep them generic, not tied to one person, stack or country.

## Ground rules the code must keep

- The pipeline never applies, sends or submits anything for the user.
- Tailoring never invents experience; `profile/cv_data.yaml` is the only source of facts.
- Every CV must still build with `scripts/build_cv.py` and pass its checks.

## Translations

`README.fa.md` is a Persian translation of `README.md`. If you change the English guide, update the translation too, or say in your pull request that it needs updating. The English README is the reference when the two differ.

## Checking your change

```powershell
python -m unittest discover -s tests -t .
python scripts\check_setup.py
python scripts\build_cv.py --data profile\master_cv.yaml --out-dir build\test --name test
```

Every pull request runs the same checks on GitHub (`.github/workflows/test.yml`): the unit tests on Windows and Linux, and a full build of the example CV with MiKTeX. The tests also check that the example profile is still the fictional Alex Example and that no real email addresses or API keys were added. Add a test in `tests/` when you change a rule (location, gate, CV checks).

By contributing you agree your work is released under the MIT License in `LICENSE`.

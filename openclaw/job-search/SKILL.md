---
name: job-search
description: Report new software jobs from the daily job scan in reports/latest.md and seen_jobs.csv, for the user's own country and remote regions. Use when the user asks for new jobs, the latest job scan, or why a job was filtered.
---
# Job Search

A scanner (`scanner/scan.py`) runs outside openclaw, usually from the Job Agent kit's `run_pipeline.ps1`. It searches LinkedIn and Indeed (JobSpy) and the job feeds of companies in `scanner/companies.csv` (Greenhouse, Lever, Ashby, Workable, Teamtailor, Personio, SmartRecruiters, Workday, careers pages). It filters and dedupes with fixed rules from `scanner/config.toml`, saves each reported job's description to `jd/`, and writes `seen_jobs.csv` and `reports/latest.md` in the workspace. `scanner/discover.py` finds the job feeds of companies seen on the job boards. You do not search or write tracking files yourself.

## What to do

1. **"Any new jobs?" / "latest scan":** read `reports/latest.md` in the workspace and relay it as-is. Mention its date. If it is more than a day old, say the scan has not run and point to `logs/`.
2. **"Why was X dropped?" / "what did we see?":** read `seen_jobs.csv`. `status` is `reported` or `filtered`; `reason` explains every filtered row; `flags` lists caveats on reported rows; `jd_path` is the saved description.
3. **Change criteria** (country, towns, remote regions, search term, filter word): tell the user which entry to change in `scanner/config.toml` (`[location]`, `[[search]]`, `[filters]`). To follow a company, add a row with its `name` and `status` `new` to `scanner/companies.csv`; discovery fills in the rest. Do not edit either unless asked.
4. **Run now:** the user runs `python scan.py` in the `scanner` folder (or the Job Agent kit's `scripts\run_pipeline.ps1`). You do not run it.

Never edit `seen_jobs.csv`, `jd/` or `reports/` by hand; the scanner owns them and the Job Agent pipeline reads them.

## Report format

In English, two groups, **On-site / Hybrid** then **Remote**, top jobs by fit, one block per job:

```
**Backend Developer** — Example Ltd — <city>
Hybrid · posted 2026-10-12 · deadline 2026-10-30 · Linkedin · fit 7/10
https://...
⚠️ <Language> required
```

## Rules the scanner applies (all set in `[location]` of `config.toml`)

- **On-site/hybrid:** in `country`, within `commute_cities` (anywhere in the country when that list is empty). **Remote:** from the user's country or a region in `remote_ok`.
- **Dropped:** junior/trainee/intern roles, open applications, titles in `title_non_target`, titles naming another core language with no mention of `core_stack`, on-site outside the commute area or the country, remote limited to another country or region, expired ads, ads older than `max_age_days`.
- **Flagged, kept:** a language in `languages_needed` required, citizenship required, remote possibly limited to a `remote_maybe` region, another stack required, contract/freelance, unknown city or date, description not fetched.
- **Fit score:** `core_stack` and the `score` patterns, plus senior titles; minus for a required language or another stack.

Based on the "eu-job-search" skill first published on ClawHub by amoghpurohit; the scanner is a rewrite.

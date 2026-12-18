---
description: Review and tailor your CV for one job ad you choose (URL, file, or pasted text), outside the scheduled runs
argument-hint: "<job URL | path to a .md/.txt file with the ad | the ad text itself>"
---

Run the pipeline on **one job the user picked**: `$ARGUMENTS`. Follow `CLAUDE.md` throughout (hard rules, no invention, metrics policy, English output). Never apply, submit or send anything. The user is present, so report clearly at the end, but don't stop midway to ask unless the input is unusable.

All commands run from the project root.

## 1. Get the job ad into an application folder

- **URL:** `python scripts/fetch_jobs.py add --url "<url>"`.
  - If it fails with `blocked`, `disallowed`, `too_short` or `parse`: open the URL in the **built-in browser** (`preview_start`, then `get_page_text`), save only the job-ad text to a scratchpad file, close the tab, then run `python scripts/fetch_jobs.py add --url "<url>" --text-file <file> --company "<company>" --role "<title>"`.
  - If it fails with `expired`: tell the user the ad is closed and stop.
- **File path:** `python scripts/fetch_jobs.py add --text-file "<path>" --company "<company>" --role "<title>"` (read the file first to get company and title).
- **Pasted text:** save it to a scratchpad file, then as for a file path.

The JSON gives the `folder`. If it says `"existing": true`, the job was already processed: tell the user and show what the folder already holds (review, CV, cover letter). Only rerun with `--force` if the user asked for a fresh run.

## 2. Quick blocker check

`python scripts/gate.py "<folder>/jd.md"` (free). Don't skip the job: the user chose it. Instead, carry any blocker or note (expired, deadline passed, citizenship, region-locked remote, local language required, security vetting) into the final report.

## 3. Review the main CV

Launch the **reviewer** subagent with `jd: <folder>/jd.md`, `cv_yaml: profile/master_cv.yaml`, `cv_pdf: profile/master_cv.pdf`, `pool: profile/cv_data.yaml`, `out: <folder>/review_master.md`. Then run `python scripts/pipeline.py initial --folder "<folder>"`.

- `skip`: report the reason (blocker or poor fit) and the top gaps. Ask the user whether to tailor anyway; only continue if they say so.
- `master`: the main CV is strong enough as is; go to step 5 with `master`.
- `tailor`: go to step 4.

## 4. Tailor (at most 2 attempts)

Same loop as `/process-jobs` step 4: `pipeline.py next-tailor-dir` → **tailor** subagent (`jd`, `review: <folder>/review_master.md`, `pool`, `master`, `out_dir: <folder>/tailor_N`, optional `feedback`) → **reviewer** on `tailor_N/cv.yaml` (must not read `tailoring.md`) → `pipeline.py tailored` (`use_tailored` / `retry` / `use_master`).

## 5. Cover letter and finalize

Launch the **cover-letter** subagent with the chosen CV (`profile/master_cv.yaml` or `<folder>/<tailor_N>/cv.yaml`), its review, `pool`, and `out_dir: <folder>`. Then `python scripts/pipeline.py finalize --folder "<folder>" --cv <master|tailor_N> --cover-letter <mode>`.

## 6. Report

Run `python scripts/jobs_page.py` to refresh `jobs.html`.


- Decision, score before → after, and the folder.
- Blockers or notes from step 2 (e.g. "German required: …").
- Top 3 gaps that remain, and whether tailoring could close them.
- "Claims to verify" and "Estimated numbers" from the chosen CV's notes (only new ones; verified claims are already excluded).
- Cover-letter mode; for `own_words`, point to `cover_letter_notes.md`.
- Send the final PDF(s) to the user.

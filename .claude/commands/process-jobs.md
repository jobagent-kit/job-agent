---
description: Run the job-application pipeline on new jobs from the job list (fetch → review → tailor → cover letter → tracker)
argument-hint: "[max jobs, default from config.yaml]"
---

Run the job-application pipeline on **new jobs only**. Follow `CLAUDE.md` (hard rules, fetching policy, thresholds) throughout. Never apply, submit or send anything; the user submits applications themselves. Work unattended: never stop to ask the user; log problems in the tracker and continue.

Limit for this run: `$ARGUMENTS` jobs (if empty, use `max_jobs_per_run` from `config.yaml`).

All commands run from the project root. Every script prints JSON; read it, don't guess.

**Only run the commands written in this file**, one at a time, exactly as shown. No pipes (`|`, `head`, `Select-Object`), no `&&` or `;` chains, no loops, no redirects to files, and no ad-hoc Python or PowerShell scripts: unattended runs deny them and the run ends with nothing done. Every answer you need is already in a script's JSON output. If something isn't covered here, `pipeline.py fail` that job and continue with the next.

**Subagents.** Use the project subagent types `gate`, `reviewer`, `tailor` and `cover-letter`. If a type isn't available in this session, launch a `general-purpose` agent instead whose prompt starts with "Read `.claude/agents/<name>.md` and follow it exactly; also read the files it tells you to read", followed by the same inputs. For `gate` pass `model: haiku`.

## 0. Preflight

- Confirm the working directory is the project root (it contains `CLAUDE.md`, `config.yaml`, `scripts/`).
- `python scripts/tracker.py init`. If it reports the tracker is locked, stop and tell the user to close `tracker.xlsx` in Excel. This is the only reason to stop early.

## 1. Fetch

- `python scripts/fetch_jobs.py run`.
- Browser fallback for rows with status `needs_browser` (`python scripts/tracker.py list --status needs_browser`), at most `max_browser_fallbacks_per_run`, following "Fetching policy" in `CLAUDE.md`: built-in browser only, one page per job, `get_page_text`, save only the job-ad text to a scratchpad file, then `python scripts/fetch_jobs.py ingest --url <url> --text-file <file> [--title ...] [--location ...]`. Sign-in wall, captcha or empty page → `python scripts/tracker.py upsert --url <url> --set status=error "error=browser: <reason>"`. Close the tab afterwards. If the built-in browser tools aren't available (e.g. an unattended run), skip this step and leave those rows as `needs_browser` for the next interactive run.

## 2. Gate every new job (cheap pre-check)

The gate is cheap, so gate every new job, not just this run's review limit. Use the `--all` forms below (one command each); don't loop over jobs in the shell, because unattended runs refuse shell loops.

1. `python scripts/pipeline.py gate-rules --all`: free regex checks (expired, deadline passed, citizenship required, remote region-locked, manager title, stale career-site ad) on every un-gated job. Skips are recorded in the tracker. It returns `need_model_gate`, the folders that still need step 2.
2. For each folder in `need_model_gate`, launch the **gate** subagent (`subagent_type: gate`, runs on Haiku). Give each agent up to 10 folders and run up to 8 agents in parallel; each writes `<folder>/gate.json` with `jd: <folder>/jd.md` and `profile: profile/candidate.md`.
3. `python scripts/pipeline.py gate-model --all`. It accepts a skip only when every blocker quote is found verbatim in `jd.md`, and applies `gate.local_language_required` and `gate.min_quick_fit` from `config.yaml`. Skips are recorded; the rest go on to step 2b.

If a `gate.json` is missing or invalid, don't skip that job: it continues to the full review.

## 2a. Jobs the user asked for (before the queue)

`python scripts/pipeline.py requests` → `{"count", "jobs"}`: jobs where the user clicked **Tailor CV** or **Write cover letter** on the jobs page. Handle them before new jobs. Each one counts toward this run's limit. The gate and the thresholds don't apply: the user decided. For each job, in order:

1. `next: review` → launch the **reviewer** as in step 3 (`out: <folder>/review_master.md`), then `python scripts/pipeline.py initial --folder "<folder>" --manual`. It records the scores and never skips the job. Ignore its `action`, and don't run a second review.
2. `"tailor"` in `want` → one tailor attempt, exactly as step 4 items 1–4: `next-tailor-dir`, the **tailor** (with `feedback` = the job's `feedback` path when it isn't null), `pipeline.py build`, and the **reviewer** on the result if the build is ok. No retry.
3. `python scripts/pipeline.py best-cv --folder "<folder>"` → `cv` (`master` or `tailor_N`), `cv_yaml` and `review`: the highest-scoring CV; on a tie the newer tailored one.
4. `"letter"` in `want` → launch the **cover-letter** agent as in step 5 with that `cv_yaml` and `review`, plus `force: letter`. Its reply gives the mode. Without `"letter"`, the mode is the job's `cover_letter` value.
5. `python scripts/pipeline.py finalize --folder "<folder>" --cv <cv> --cover-letter <mode>`. This marks the job done and clears the request.

If a step fails, `pipeline.py fail` the job and go on. Then continue with step 2b using the slots left (limit minus the requests handled). If no slots are left, skip to step 7.

## 2b. Pick this run's jobs

`python scripts/pipeline.py queue --stage review --limit <limit>` → `{"count", "jobs"}`, one job per line: the jobs that passed the gate, interrupted jobs (`reviewed`) first, then highest `quick_fit`, then newest. Each job's `next` says where it stands: `review` (no `review_master.md` yet, go to step 3) or `initial` (already reviewed, skip straight to `initial`). `folder` is relative to the project root. Jobs beyond the limit wait for the next run. If `count` is 0 and no requests were handled, report "No new jobs" and stop. If `count` is 0 after handling requests, go to step 7.

## 3. Review the master CV (parallel, up to 4 at a time)

For each picked job with `next: review`, launch the **reviewer** subagent (Agent tool, `subagent_type: reviewer`) with:

```
jd: <folder>/jd.md
cv_yaml: profile/master_cv.yaml
cv_pdf: profile/master_cv.pdf
pool: profile/cv_data.yaml
out: <folder>/review_master.md
```

Then, for every queued job: `python scripts/pipeline.py initial --folder "<folder>"` → `action` is `second_review`, `skip`, `master` or `tailor`. The script records scores, blockers and skips in the tracker. If the review is missing or malformed, `python scripts/pipeline.py fail --folder "<folder>" --message "<what failed>"` and drop the job from this run.

`second_review` means the score sits just under a threshold, where one review's noise (about ±0.3) decides the outcome. Launch the **reviewer** again with the same inputs but `out: <folder>/review_master_2.md` (an independent review: don't pass it `review_master.md`), then run `initial` again. It averages both reviews and returns the final action. Run these second reviews in the same parallel batches as step 3.

## 4. Tailor (jobs with action `tailor`, parallel across jobs)

Per job, loop:

1. `python scripts/pipeline.py next-tailor-dir --folder "<folder>"` → `tailor_N`.
2. Launch the **tailor** subagent with:
   ```
   jd: <folder>/jd.md
   review: <folder>/review_master.md
   pool: profile/cv_data.yaml
   master: profile/master_cv.yaml
   out_dir: <folder>/tailor_N
   feedback: <path from step 4, only on a retry>
   ```
3. **Build it yourself:** `python scripts/pipeline.py build --folder "<folder>" --dir tailor_N`. This runs `check_claims.py` and `build_cv.py` on the tailor's `cv.yaml`, whatever the tailor reported (tailors sometimes lose Bash). If it returns `"ok": false`, skip the review and go to step 5: the errors are saved in `tailor_N/build.json` and become the next attempt's `feedback`.
4. Launch the **reviewer** subagent on the result. It must not read `tailoring.md`.
   ```
   jd: <folder>/jd.md
   cv_yaml: <folder>/tailor_N/cv.yaml
   cv_pdf: <folder>/tailor_N/<cv_name>.pdf   (cv_name from config.yaml)
   pool: profile/cv_data.yaml
   previous_review: <folder>/review_master.md
   out: <folder>/tailor_N/review.md
   ```
5. `python scripts/pipeline.py tailored --folder "<folder>"`:
   - `use_tailored` → the chosen CV is `best` (e.g. `tailor_1`).
   - `retry` → go back to 1 with `feedback` = the returned path (a re-review, or `build.json` when the build failed).
   - `use_master` → tailoring did not beat the master; the chosen CV is `master`.

## 5. Cover letter (every job not skipped)

Launch the **cover-letter** subagent with:

```
jd: <folder>/jd.md
cv_yaml: profile/master_cv.yaml   or   <folder>/<tailor_N>/cv.yaml   (the chosen CV)
pool: profile/cv_data.yaml
review: <folder>/review_master.md   or   <folder>/<tailor_N>/review.md
out_dir: <folder>
```

It replies with `mode`: `none`, `letter`, `answer` or `own_words`.

## 6. Finalize

`python scripts/pipeline.py finalize --folder "<folder>" --cv <master|tailor_N> --cover-letter <mode>`. This copies the chosen CV to `<folder>/<cv_name>.pdf/.tex` and its review to `<folder>/review.md`, and marks the job `done` in the tracker.

## 7. Report to the user

Reply with:

1. A table: Company · Role · Decision (master / tailored / skip + reason) · Score before → after · Cover letter mode · Folder.
2. **Needs your attention** before applying, per job:
   - "Claims to verify" and "Estimated numbers" (count, and the file to read: the chosen `tailoring.md` / `review.md`).
   - `own_words` jobs: the employer wants text written by the user; point to `cover_letter_notes.md`.
   - `answer`/`letter` jobs: read the text before sending.
3. Jobs that errored or still need the browser, with the reason.
4. Anything new for `IMPROVEMENTS.md`: append it there too.

Keep the report short; the details are in each folder.

Finally run `python scripts/jobs_page.py` to refresh `jobs.html`, the clickable page of all jobs.

Also save the same report to `reports/<YYYY-MM-DD>.md` (append with a `## Run <HH:MM>` heading if the file already exists), so runs started by the schedule leave a readable record.

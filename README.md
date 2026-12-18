# Job Agent

English · [فارسی](README.fa.md)

A job-application helper that runs on [Claude Code](https://code.claude.com). It:

1. **finds jobs** in the country, towns and remote regions you choose, with the openclaw job scanner (LinkedIn, Indeed and the job pages of companies hiring near you), a simpler search, or the links you give it;
2. **downloads each ad** into its own folder;
3. **filters out** jobs you can't take (expired, wrong country, required language, citizenship, wrong stack) with cheap checks first;
4. **scores your CV** against each ad like a hiring manager would (0–10, with a written review);
5. **tailors your CV** for the ad when that helps, using **only facts you wrote down**, and builds a clean, ATS-friendly PDF;
6. **writes a short cover letter** when the ad asks for one;
7. **tracks everything** in an Excel file and a clickable web page.

**It never applies for you.** You read the results and submit applications yourself.

It never invents experience. Everything it writes comes from one file you fill in: `profile/cv_data.yaml`. If an ad wants something you don't have, it's listed as a gap and stays out of the CV.

<details>
<summary><b>فارسی</b> (Persian)</summary>

<div dir="rtl">

یک دستیار درخواست شغل که روی [Claude Code](https://code.claude.com) اجرا می‌شود. این ابزار:

۱. **آگهی‌های شغلی را پیدا می‌کند** در کشور، شهرها و مناطق دورکاری که خودتان انتخاب می‌کنید؛ با اسکنر شغلی openclaw (لینکدین، Indeed و صفحه‌ی استخدام شرکت‌هایی که نزدیک شما نیرو می‌گیرند)، یک جست‌وجوی ساده‌تر، یا لینک‌هایی که خودتان می‌دهید؛<br>
۲. **هر آگهی را دانلود می‌کند** و در پوشه‌ی جداگانه‌ای ذخیره می‌کند؛<br>
۳. **شغل‌هایی را که برایتان ممکن نیست کنار می‌گذارد** (منقضی‌شده، کشور اشتباه، زبان الزامی، شرط تابعیت، تکنولوژی نامرتبط)، اول با بررسی‌های ارزان؛<br>
۴. **رزومه‌ی شما را با هر آگهی می‌سنجد**، مثل یک مدیر استخدام (نمره از ۰ تا ۱۰، همراه با بررسی نوشتاری)؛<br>
۵. **رزومه را برای همان آگهی تنظیم می‌کند** وقتی که کمک کند، فقط با **اطلاعاتی که خودتان نوشته‌اید**، و یک PDF تمیز و سازگار با ATS می‌سازد؛<br>
۶. **یک نامه‌ی پوششی کوتاه می‌نویسد** وقتی آگهی آن را بخواهد؛<br>
۷. **همه‌چیز را پیگیری می‌کند** در یک فایل اکسل و یک صفحه‌ی وب قابل کلیک.

**هیچ‌وقت به جای شما درخواست نمی‌فرستد.** نتیجه‌ها را خودتان می‌خوانید و درخواست را خودتان ارسال می‌کنید.

هیچ‌وقت سابقه‌ی کاری جعلی نمی‌سازد. هر چیزی که می‌نویسد از یک فایل می‌آید که خودتان پر می‌کنید: `profile/cv_data.yaml`. اگر آگهی چیزی بخواهد که شما ندارید، به عنوان کمبود ثبت می‌شود و وارد رزومه نمی‌شود.

راهنمای کامل نصب و استفاده به فارسی: [README.fa.md](README.fa.md)

</div>
</details>

---

## Contents

- [Part 1. Install the tools (one time, about 45–60 minutes)](#part-1-install-the-tools)
- [Part 2. Set up the job searcher (openclaw)](#part-2-set-up-the-job-searcher-openclaw)
- [Part 3. Put in your own details](#part-3-put-in-your-own-details)
- [Part 4. Try it on one job](#part-4-try-it-on-one-job)
- [Part 5. Process new jobs automatically](#part-5-process-new-jobs-automatically)
- [Part 6. Use the results and track your applications](#part-6-use-the-results)
- [Part 7. Run it on a schedule (optional)](#part-7-run-it-on-a-schedule)
- [How decisions are made](#how-decisions-are-made)
- [Settings reference](#settings-reference)
- [Troubleshooting](#troubleshooting)
- [Costs, limits and privacy](#costs-limits-and-privacy)
- [Contributing and license](#contributing-and-license)

The guide is written for **Windows 10/11**. Mac and Linux notes are marked 🍎🐧.

---

## Part 1. Install the tools

You need six things. Open **PowerShell** for the commands below (press the Windows key, type `PowerShell`, press Enter). Paste a command, press Enter, and wait for it to finish before the next one.

> After installing anything, **close PowerShell and open a new one**, so it can find the new program.

### 1.1 Python (runs the helper scripts)

```powershell
winget install -e --id Python.Python.3.12
```

Or download it from [python.org/downloads](https://www.python.org/downloads/). If you use the website installer, tick **"Add python.exe to PATH"** on the first screen.

Check it (in a new PowerShell): `python --version` should print `Python 3.10` or newer.

🍎 `brew install python` · 🐧 `sudo apt install python3 python3-pip` (then use `python3` wherever this guide says `python`).

### 1.2 Git for Windows (needed by the PDF builder and by Claude Code)

```powershell
winget install -e --id Git.Git
```

Or download it from [git-scm.com](https://git-scm.com/download/win). The default options are fine. It also brings Perl, which the PDF builder needs.

🍎🐧 Usually already installed.

### 1.3 MiKTeX (builds the CV and cover-letter PDFs)

```powershell
winget install -e --id MiKTeX.MiKTeX
```

Or download it from [miktex.org/download](https://miktex.org/download).

Then open **MiKTeX Console** (from the Start menu) → **Settings** → set **"Always install missing packages on-the-fly"**. The first PDF build downloads a few packages (for example the Arial-style font `uarial`); that's normal and happens once.

🍎 Install [MacTeX](https://www.tug.org/mactex/). 🐧 `sudo apt install texlive-full latexmk`.

### 1.4 Claude Code (the AI that reviews and writes)

You need a paid Claude account (a Pro or Max plan, or an Anthropic API account). The pipeline uses the strongest model (Opus) for reviews and writing; a Max plan is the comfortable choice if you process several jobs a day. See [Costs](#costs-limits-and-privacy).

Install it with the official installer (in PowerShell):

```powershell
irm https://claude.ai/install.ps1 | iex
```

🍎🐧 `curl -fsSL https://claude.ai/install.sh | bash`

If that command changed, follow the official page: [code.claude.com/docs/en/setup](https://code.claude.com/docs/en/setup).

Open a **new** PowerShell and run `claude`. The first time, it opens your browser so you can sign in to your Claude account. Type `/exit` to leave.

### 1.5 openclaw (the job scanner's home) and one free AI model

Needed for the openclaw job scanner (Part 2). If you'd rather not install openclaw, skip this step and use the simple search in [2.5](#25-without-openclaw-the-simple-search).

In PowerShell:

```powershell
iwr -useb https://openclaw.ai/install.ps1 | iex
```

🍎🐧 `curl -fsSL https://openclaw.ai/install.sh | bash`

The installer starts openclaw's setup (onboarding). When it asks for a model provider, choose **OpenRouter** (below). You can skip chat channels (Telegram, WhatsApp…). Official docs: [docs.openclaw.ai/install](https://docs.openclaw.ai/install).

**Connect one free model (OpenRouter).** openclaw's chat needs an AI model; a free one is enough, connected directly (no router or proxy program).

1. Create a free account at [openrouter.ai](https://openrouter.ai) and make an API key at [openrouter.ai/keys](https://openrouter.ai/keys). No payment is needed for free models (they have daily request limits).
2. Give the key to openclaw (if you didn't already in onboarding):

```powershell
openclaw onboard --auth-choice openrouter-api-key
```

3. Choose the free model:

```powershell
openclaw models set openrouter/google/gemma-4-31b-it:free
```

Free models come and go. If that one disappears, list the current free models and pick another one that supports tools:

```powershell
openclaw models scan
```

If `models set` fails with an error, run `openclaw configure` and pick the model there.

Free models are run by third parties that may log requests. The chat only reads your job reports, not your CV.

### 1.6 Get the kit and install its Python packages

1. Get the kit into a simple folder, e.g. `C:\JobAgent`. Avoid OneDrive or other synced folders (Excel and sync clients lock files). Either:
   - clone it with Git: `git clone https://github.com/jobagent-kit/job-agent.git C:\JobAgent` (easy to update later with `git pull`), or
   - on the repository page click **Code → Download ZIP** (or take the zip from **Releases**) and unzip it to `C:\JobAgent`.
2. In PowerShell, go into the folder and install the packages:

```powershell
cd C:\JobAgent
```

```powershell
python -m pip install -r requirements.txt
```

3. Install the job-search packages:

```powershell
python -m pip install -r requirements-search.txt
```

### 1.7 Check that everything works

```powershell
python scripts\check_setup.py
```

It prints `"ok": true` when everything is installed, and builds the example CV at `profile\master_cv.pdf`. Open that PDF: it's a CV for a made-up person, Alex Example. Under `"warnings"` it reminds you what still holds example data. You'll fix those in Parts 2 and 3.

If it prints `"ok": false`, read `"problems"`; each line says what to install. See also [Troubleshooting](#troubleshooting).

---

## Part 2. Set up the job searcher (openclaw)

The job scanner works for any country. **You tell it where you want to work**: your country, the towns you can reach for on-site or hybrid jobs, and the regions you may work remotely from. It then searches:

- **LinkedIn** and **Indeed** with your search terms;
- the **job pages of companies** hiring near you (Greenhouse, Lever, Ashby, Workable, Teamtailor, Personio, SmartRecruiters, Workday, careers pages). Every company it sees on the job boards in your country is added, and its job page is found automatically and rechecked monthly. You can also add companies you want to follow.

Then it drops jobs you can't take (on-site outside your commute area, remote limited to other countries, junior roles, another core language, old or expired ads), flags languages you don't speak, citizenship requirements and contract roles, and gives each job a 0–10 fit score.

The scanner is plain Python and **needs no AI model**. [openclaw](https://openclaw.ai) holds it as a skill and adds a chat assistant you can ask "any new jobs?" or "why was that job filtered?", running on the free model you set up in step 1.5.

### 2.1 Install the job-search skill

From the kit folder:

```powershell
powershell -ExecutionPolicy Bypass -File openclaw\install_skill.ps1
```

It copies the skill to `%USERPROFILE%\.openclaw\workspace\skills\job-search`. Running it again updates the code but keeps your settings. If your openclaw lives elsewhere, add `-OpenclawHome <folder>`.

### 2.2 Set your locations and search (required)

Open `%USERPROFILE%\.openclaw\workspace\skills\job-search\scanner\config.toml` in a text editor. **The scanner won't run until you fill in `[location]`.** Write words in lowercase, without accents (`munchen`, `montreal`).

| Setting | What to write | Germany example | Canada example | Australia example |
|---|---|---|---|---|
| `country` | your country, in English | `"Germany"` | `"Canada"` | `"Australia"` |
| `country_words` | other ways ads write it | `["deutschland", "de"]` | `["ca"]` | `["au"]` |
| `commute_cities` | towns you can reach for on-site/hybrid work (`[]` = anywhere in the country) | `["berlin", "potsdam"]` | `["toronto", "mississauga", "gta"]` | `["sydney", "parramatta"]` |
| `remote_ok` | regions you may work remotely from (your country is always included) | `["europe", "eu", "emea", "dach"]` | `["north america", "americas"]` | `["apac"]` |
| `remote_maybe` | regions where remote *might* work: kept with a warning | `["netherlands", "austria"]` | `[]` | `[]` |
| `languages_needed` | languages you **don't** speak well enough for work | `["german"]` | `["french"]` | `[]` |
| `indeed_country` | Indeed's site for your country (empty = your country) | `"germany"` | `"canada"` | `"australia"` |
| `website_domains` | web endings of companies in your country | `["de"]` | `["ca"]` | `["com.au"]` |

Indeed covers about 60 countries, including the US (`"usa"`), UK (`"uk"`), Canada, Australia, India, Singapore and most of Europe. LinkedIn works everywhere.

Then, in the same file:

- `[profile]` → `core_stack`, `other_languages`, `score`: your stack, the languages that are *not* yours, and extra fit points;
- the `[[search]]` blocks: your search terms. `location = ""` searches your whole country; for on-site and hybrid jobs also add searches with your own city as the location (country-wide results are mostly in other cities, and those get filtered). Terms can be in your local language too;
- `[filters]` → `title_non_target`: remove role words you *do* want (e.g. `devops`, `data engineer`, `mobile`); add local-language job words to `role_family` (e.g. `entwickler`);
- `[ats]` (optional): companies you want to follow from day one.

Also set the same towns and language in the kit's `config.yaml` → `gate` (Part 3.4), which the later checks use.

### 2.3 Test the scan

The kit's `config.yaml` already says `job_search: openclaw`. Test without saving anything (takes a few minutes):

```powershell
python scripts\scan_jobs.py --dry-run
```

It prints a report of the jobs it would keep. If something you want is filtered, or something you don't want slips through, adjust `config.toml` and run it again. `scripts\scan_jobs.py` and the scheduled `run_pipeline.ps1` run this scanner, and the pipeline reads its job list (`%USERPROFILE%\.openclaw\workspace\seen_jobs.csv`). Each real scan also writes a report to `%USERPROFILE%\.openclaw\workspace\reports\latest.md`. The first real scans are slower: they look up the job pages of every new company they see.

### 2.4 Chat with it

```powershell
openclaw chat
```

Ask: *"Any new jobs?"*, *"Why was the Acme job filtered?"*, *"Which jobs need German?"*.

### 2.5 Without openclaw: the simple search

If you skipped openclaw, set `job_search: jobspy` in `config.yaml` and put your searches under `search` (Indeed and LinkedIn through JobSpy, any country; no company job pages, fewer filters):

```yaml
search:
  sites: [indeed, linkedin]
  country_indeed: germany      # the Indeed country site to search
  hours_old: 72                # only jobs from the last 3 days
  results_per_search: 20
  exclude_title_words: [intern, director, head of, sales]
  searches:
    - term: "backend engineer"
      location: "Berlin"
    - term: "java developer"
      location: "Germany"
      remote: true
```

Try it without saving anything:

```powershell
python scripts\scan_jobs.py --dry-run
```

Then for real (it adds new jobs to `inbox\jobs.csv`):

```powershell
python scripts\scan_jobs.py
```

LinkedIn often blocks automated searches ("429"); Indeed usually works. Blocked searches just return fewer jobs.

**Adding jobs by hand instead:** open `inbox\jobs.csv` in a text editor and add one line per job: date, company, title, city, link, then commas for the empty columns. Example:
`2026-12-01,Contoso,Backend Engineer,Berlin,https://contoso.example/jobs/123,,,manual,,,,,`

---

## Part 3. Put in your own details

Everything personal lives in the `profile` folder and `config.yaml`. Open them in any text editor (Notepad works; [VS Code](https://code.visualstudio.com/) is nicer). Each file already contains an example you can overwrite.

> **YAML tips** (the `.yaml` files): indentation matters, use spaces (never tabs), keep the same structure as the example, and put text in double quotes if it contains a colon `:`.

### 3.1 `profile/cv_data.yaml`: your whole experience (most important)

This is **not** a CV. It's the pool of **everything true** about your work. The pipeline picks from it for each job. The more complete and honest it is, the better the results.

- `name`, `contact`, `location`, `authorization` (e.g. "EU citizen" or "Full work authorization, no sponsorship required").
- `summary`: 2–4 sentences about you.
- `skills`: grouped skills. Only things you've really used.
- `skillCompanies`: for each skill line, the employers where you used it (empty list `[]` if only personal use). This is evidence for the reviewer and is never printed.
- `experience`: every job, newest first. For each: `title`, `dates` (e.g. `Mar 2022 - Present`), `company`, `location`, optional `employmentType` (e.g. `Contract`), a one-line `companyDescription`, and **many** `bullets`. Write every bullet you could ever want: what you built or fixed, and what changed because of it (numbers help: users, speed, time saved). Extra bullets don't hurt; each CV picks the best ones.
- `education`, `projects` (optional), `languages`.
- `verified_claims`: facts you confirm you can defend in an interview. The reviewer stops asking you to verify them.

**Shortcut:** start Claude Code in the folder (`claude`) and say:
*"Read my old CV at C:\path\to\my-cv.pdf and my LinkedIn text below, and fill in profile/cv_data.yaml in the same format as the example. Don't invent anything. Ask me about anything unclear."*
Then read the result carefully and fix anything wrong. **You** are responsible for every fact.

### 3.2 `profile/master_cv.yaml`: your general CV

Same format, but only what you'd send to a typical job (1–2 pages). Every line in it must also be in `cv_data.yaml`. You can ask Claude Code: *"Use the cv-tailor skill to build profile/master_cv.yaml from profile/cv_data.yaml for my target roles in profile/candidate.md."*

Build and check it:

```powershell
python scripts\build_cv.py --data profile\master_cv.yaml --out-dir profile --name master_cv
```

```powershell
python scripts\check_claims.py profile\master_cv.yaml
```

Both must print `"ok": true`. Open `profile\master_cv.pdf` and check it looks right.

### 3.3 `profile/candidate.md`: short facts for filtering

Seniority, core languages, core stack, what you **don't** have, target roles, where you live and can commute to, work permit, spoken languages. The cheap filter and the reviewer use it to skip jobs you can't take.

### 3.4 `config.yaml`: settings

At minimum change:

- `cv_name` and `cover_letter_name`: the PDF file names employers will see, e.g. `Jane-Doe-Resume` and `Jane-Doe-Cover-Letter`.
- `gate.commute_places`: lowercase words that appear in the location of jobs you can reach in person, e.g. `[amsterdam, utrecht, netherlands]`. Jobs elsewhere that are on-site or hybrid get skipped. Leave `[]` to turn this check off.
- `gate.local_language` and `gate.local_language_required`: if you live somewhere where many ads require a language you don't speak (e.g. `German`), set it here and choose `skip` or `review`.
- `gate.citizenships`: your citizenships as written in ads (e.g. `[german]`), so "German citizenship required" ads aren't skipped for you.
- `job_search`: `openclaw` (Part 2) or `jobspy` (section 2.5).

### 3.5 Optional files

- `profile/application_answers.md`: your own answers to common application-form questions ("Why do you want to work here?", "Something you're proud of"). The cover-letter agent reuses them word for word. Delete the example answer.
- `profile/voice_sample.md`: create it and paste a few paragraphs **you** wrote and like (an old cover letter, a LinkedIn post). Letters will follow your style.
- `profile/style_rules.yaml`: words and symbols that are banned from CVs and letters (AI buzzwords, cliches). Add or remove entries as you like.

Run the check again; the warnings about example data should be gone:

```powershell
python scripts\check_setup.py
```

## Part 4. Try it on one job

Pick a real job ad you like. In PowerShell, inside the kit folder:

```powershell
claude
```

Then type (with your link):

```
/apply-jd https://example-company.com/careers/backend-engineer
```

You can also paste the whole ad text after `/apply-jd`, or give a path to a `.txt` file with the ad.

Claude Code asks for permission before some actions; answer **Yes** (or "Yes, and don't ask again" for the `python scripts/...` commands). It takes several minutes. It will:

1. save the ad to `applications\<date>_<Company>_<Role>\jd.md`;
2. run the free checks and tell you about any problem (expired, language, location);
3. review your master CV against the ad → `review_master.md` with a score;
4. tailor a CV if that helps → `tailor_1\`, then review it again;
5. write a cover letter or notes if the ad asks for one;
6. copy the final CV into the folder as `<cv_name>.pdf` and tell you what to check.

**Always read before sending:** the "Claims to verify" and "Estimated numbers" lists in `review.md` (and `tailoring.md` in the tailor folder). Estimated numbers are guesses based on your bullets; confirm or change them, and add confirmed numbers to `cv_data.yaml` so they stop being guesses.

## Part 5. Process new jobs automatically

Each run finds new jobs with the job searcher from Part 2, then:

```powershell
claude
```

```
/process-jobs 5
```

The number is how many jobs get the full (expensive) review in this run. It downloads all new ads, runs the cheap checks on all of them, then reviews the 5 best-fitting ones and tailors where it helps. At the end it shows a table and writes a report to `reports\<date>.md`.

Some sites can't be downloaded by a simple script. Those are marked `needs_browser`; for them, use `/apply-jd` with the ad text pasted in.

## Part 6. Use the results

### The jobs page

Double-click **`Open jobs page.cmd`**. It opens a page in your browser with tabs: **Ready to apply**, Applied, Interview, Offer, Rejected, Skipped (with the reason) and more. Each row links to the ad, CV, cover letter, review and folder.

- After you submit an application, click **Mark submitted**.
- When the employer answers, pick the stage in the **response** list (screen, interview, offer, rejected, withdrawn).
- **Tailor CV** / **Write cover letter** on a row asks the next `/process-jobs` run to do it for that job, even if it was skipped.

(The buttons need the page opened through `Open jobs page.cmd`. Opening `jobs.html` directly shows it read-only.)

🍎🐧 Run `python3 scripts/jobs_server.py` in the kit folder and open http://127.0.0.1:8765 in your browser. For scheduled runs use `cron` with `python3 scripts/scan_jobs.py`, `python3 scripts/fetch_jobs.py run` and `claude -p "/process-jobs 5" --permission-mode acceptEdits`.

### The tracker

`tracker.xlsx` holds every job and its status. You can open it in Excel to look, but **close it** before running the pipeline (Excel locks the file).

### Each application folder

| File | What it is |
|---|---|
| `jd.md` | the job ad |
| `review_master.md` | review of your master CV for this job |
| `tailor_1/` | tailored CV attempt: `cv.yaml`, PDF, `tailoring.md` (what changed and why), `review.md` |
| `review.md` | review of the final CV |
| `<cv_name>.pdf` | **the CV to send** |
| `<cover_letter_name>.pdf` | the cover letter, when one was needed |
| `answers.md` | answers to the ad's written questions, ready to paste |
| `cover_letter_notes.md` | notes when the employer wants text in your own words |

## Part 7. Run it on a schedule

`scripts\run_pipeline.ps1` does a full run: job search (openclaw scanner or JobSpy) → download → `/process-jobs` → jobs page. Log files go to `logs\`.

Run it by hand once to test (it takes a while):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_pipeline.ps1 -MaxJobs 3
```

To run it every day at 07:00, in PowerShell (change the folder if yours differs):

```powershell
$a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument '-NoProfile -ExecutionPolicy Bypass -File "C:\JobAgent\scripts\run_pipeline.ps1" -MaxJobs 5' -WorkingDirectory "C:\JobAgent"; Register-ScheduledTask -TaskName "Job Agent" -Action $a -Trigger (New-ScheduledTaskTrigger -Daily -At 7:00)
```

Turn it off later:

```powershell
Disable-ScheduledTask -TaskName "Job Agent"
```

The computer must be on and you must be logged in at that time. Scheduled runs can't use a browser, so `needs_browser` jobs wait for you.

Before scheduling, run `/process-jobs` by hand a few times and accept the permission prompts with "don't ask again", so unattended runs have the permissions they need (`.claude\settings.json` already allows the pipeline's own scripts).

## How decisions are made

The reviewer scores each CV with a fixed rubric (0–10):

- **overall**: this CV against this ad.
- **potential**: the best CV that could be built from your `cv_data.yaml` against this ad.

Then, with the defaults in `config.yaml`:

| Situation | Decision |
|---|---|
| A blocker (citizenship, location, mandatory other language, expired) | skip |
| potential below 6.0 | skip (poor fit) |
| master CV scores 7.5 or more | send the master CV as is |
| potential below 7.0 | skip (tailoring can't make it competitive) |
| potential only slightly above overall (less than 0.5) | send the master CV |
| otherwise | tailor (up to 2 tries); keep whichever CV scores highest |

Scores near a threshold get a second, independent review, and the two are averaged.

---

## Settings reference

`config.yaml`:

| Setting | Meaning |
|---|---|
| `thresholds.high` / `low` | the 7.5 / 6.0 limits above |
| `tailoring.min_potential` / `min_gain` | when tailoring is worth it |
| `max_jobs_per_run` | default for `/process-jobs` with no number |
| `job_search` | `openclaw` (Part 2, default) or `jobspy` (section 2.5) |
| `openclaw_workspace` | openclaw's workspace folder (default `~/.openclaw/workspace`) |
| `source_csv` | the job list when `job_search` is `jobspy` (default `inbox/jobs.csv`) |
| `cv_name`, `cover_letter_name` | output PDF names |
| `gate.commute_places` | where you can work on-site/hybrid |
| `gate.local_boards` | job-board names (the `source` column) whose jobs are always local |
| `gate.local_language`, `gate.local_language_required` | a language you don't speak, and `skip` or `review` |
| `gate.citizenships` | your citizenships |
| `gate.min_quick_fit` | skip jobs the quick check scores below this (0–10) |
| `gate.max_age_days` | skip ads older than this |
| `search.*` | the simple search (section 2.5) |

Models: each agent's model is set at the top of its file in `.claude\agents\` (`model: opus`, the gate uses `haiku`). Switching the reviewer to a cheaper model makes scores less reliable; the thresholds were tuned with Opus.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognized | Reinstall Python with "Add to PATH" ticked, then open a new PowerShell. |
| `latexmk not found` | Install MiKTeX, open a new PowerShell. |
| `perl not found` | Install Git for Windows (or Strawberry Perl). |
| PDF build hangs or fails on the first run | Open MiKTeX Console → Settings → "Always install missing packages", then run again. In MiKTeX Console, also run **Check for updates**. |
| `"ok": false` from `build_cv.py` with "pages" | The CV is too long. Remove bullets or shorten them in `master_cv.yaml`. |
| `check_claims.py` says a word is banned | It's in `profile/style_rules.yaml`. Reword, or remove the entry if you disagree. |
| "tracker is locked" | Close `tracker.xlsx` in Excel. |
| Jobs page buttons don't work | Open it with `Open jobs page.cmd`, not by double-clicking `jobs.html`. |
| Many jobs `needs_browser` | That site blocks scripts. Use `/apply-jd` and paste the ad text. |
| LinkedIn 429 in the scan | LinkedIn blocks automated search. Use Indeed or add jobs by hand. |
| Scan says "Set your location first" | Fill in `[location]` in the scanner's `config.toml` (section 2.2). |
| Good jobs are filtered as "on-site outside commute range" | Add that town to `commute_cities`, or empty the list to accept your whole country. |
| Remote jobs filtered as "remote limited to X" | Add X to `remote_ok` (or `remote_maybe`) if you can work from there. |
| Claude says a subagent type isn't available | Start `claude` from inside the kit folder, so it finds `.claude\agents`. |
| You hit your Claude usage limit | Use a smaller number with `/process-jobs`, or run less often. |

You can also ask Claude Code itself: start `claude` in the folder and describe the problem. It can read the scripts and logs.

---

## Costs, limits and privacy

- **Usage:** each fully processed job uses about 3–4 Opus agent runs (review, tailor, re-review, sometimes a letter). The cheap checks use almost nothing. Start with `/process-jobs 3` and watch your usage.
- **Your data stays on your computer**, except what Claude Code sends to Anthropic to do the work (your CV data and the job ads) and the job-board requests. The kit sends nothing anywhere else.
- **Job boards:** respect each site's terms. The scripts space out requests and never log in, solve captchas or bypass blocks. If a site's rules forbid automated access, add its jobs by hand.
- **Check everything before you send it.** The pipeline is careful, but you are the one applying.

---

## What's in the kit

```
CLAUDE.md                 rules the AI follows in this folder
config.yaml               your settings
profile/                  your data (cv_data, master_cv, candidate) + templates and style rules
inbox/jobs.csv            the job list for the simple search (section 2.5)
scripts/                  Python helpers (all print JSON)
.claude/agents/           gate, reviewer, tailor, cover-letter
.claude/commands/         /process-jobs, /apply-jd
.claude/skills/           cv-review, cv-tailor (the reviewing and writing playbooks)
Open jobs page.cmd        opens the jobs page with working buttons
openclaw/                 the job scanner (openclaw skill) + install_skill.ps1
tests/                    unit tests (python -m unittest discover -s tests -t .)
.github/workflows/        tests on every pull request; release zip built from each version tag
```

The openclaw skill is based on the "eu-job-search" skill first published on ClawHub by amoghpurohit; the scanner is a rewrite.

Created while running, not shipped: `applications/`, `tracker.xlsx`, `jobs.html`, `reports/`, `logs/`, `build/`.

---

## Contributing and license

Issues and pull requests are welcome; see `CONTRIBUTING.md`. Never include your own CV data, tracker or keys in a pull request.

Released under the MIT License (`LICENSE`).

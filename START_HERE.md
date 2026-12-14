# JobScout | Windows quick start

This is a development pilot for 100 employers. STATUS.md says what was tested and what was not. It is not certified for unattended daily use, because the multi-day validation is not finished.

## See the results immediately

Open Pilot_results.xlsx. The sample is from December 13, 2026. It does not represent jobs open today.

## Run it in three steps

1. Extract the entire ZIP to a short writable folder, for example C:\Work. Keep all files together. Close reports before regenerating them.
2. Install a standard 64-bit Python 3.11 or newer with pip, venv and the python command on PATH if necessary. Python 3.12.5 was tested. Double-click Install.cmd. No administrator access, internet or Rust is needed for this demo once Python is present.
3. When the checks pass, open runs\demo\results.xlsx. The Change log sheet may be empty because the first repeated feed reads matched. No live search has run.

For the next AI coding application, open the extracted JobScout directory as a project. Paste this message.

> Read AI_HANDOFF.md, STATUS.md and START_HERE.md. Continue this Rust-first project in place. Compile and fix the Rust collector, run the offline tests and recovery checks, then validate permitted live retrieval on the configured pilot. Protect the bundled database and fixtures. Report actual results, unresolved issues and commands run. Stay inside the existing pilot. Do not apply for jobs or schedule anything.

## Build and run from PowerShell

Open PowerShell in the extracted JobScout folder. Commands below are independent. Check the result of each before continuing.

    .\JobScout.cmd integrity
    .\JobScout.cmd demo
    .\JobScout.cmd build

The build uses the bundled `Cargo.lock`, Rust stable with Cargo, and a compatible C/C++ compiler/linker for bundled SQLite (either `x86_64-pc-windows-msvc` with Visual Studio Build Tools C++ + Windows SDK, or `x86_64-pc-windows-gnu` with MinGW-W64 `gcc` on `PATH`), plus Rust from https://rustup.rs/ . Restart the terminal after installation. The build runs the Rust tests, creates the release executable and verifies parity, forced-stop recovery, quarantine, DB binding and lock checks. If any step fails, stop and follow AI_HANDOFF.md. The developer can also use .\Setup.ps1 -Rust to install the offline demo and invoke this build. Respect local script policies.

After the build succeeds, run one collection at a time.

    .\JobScout.cmd compare-live
    .\JobScout.cmd collect --run-id pilot001
    .\JobScout.cmd collect --run-id pilot001b --boards

The first collect command reads two public feeds in a few seconds. With --boards it reads the boards of all supported employers. The first runs take several hours, because requests to a site are at least three seconds apart and every new job description is one request. These settings make a run smaller:

    .\JobScout.cmd collect --run-id try001 --boards --only 18,61
    $env:SCOUT_MAX_DETAILS = "20"

The first line reads two employers only. The second limits new descriptions to 20 per employer and run (200 without it). Job lists are always read in full.

Add --folder test to keep a trial in runs\test, apart from your daily data in runs\live.

Use the same run ID to resume after interruption. For the next independent observation use a new ID, for example pilot002. Then open runs\live\results.xlsx:

- Newly discovered: US jobs published since 12:00 AM New York time of the previous day that no earlier run listed.
- Matching: every job compared with your resume, with score, reasons and open points.
- Recent Postings: the same period, including jobs that an earlier run already listed.
- New without date: jobs seen for the first time whose publication date is not known.
- Unknown location and Held for review: jobs to check by hand.

## Your personal shortlist

Add your resume in Markdown to the command. It is read on this computer only.

    .\JobScout.cmd collect --run-id pilot003 --boards --resume C:\path\resume.md
    .\JobScout.cmd match --resume C:\path\resume.md

The second line matches the stored jobs again without visiting any site. You can also save the resume as private\resume.md and leave out --resume. Each run writes Shortlist_DATE.xlsx beside results.xlsx: the jobs that passed every mandatory check and reached 80 of 100 points. The list can be empty. Then look at the Matching sheet, where "review" marks jobs with an open question. Qualified_outside_window_DATE.xlsx holds the qualified jobs that are older or have no reliable posting date. A note on each job title says which. A second run on the same day keeps the jobs of the first one and adds new ones. On a later day a delivered job does not return, so keep the files until you have read them, and close them in Excel before the next run.

## If a run fails

Employer_coverage.xlsx shows how each of the 100 employers can be read. The workbook is refreshed even when some employers fail. The command then exits with an error and the Failures sheet gives the reasons. An empty Newly discovered sheet means that no job with date evidence fell in the window. A failed source is not evidence of zero jobs. Use .\JobScout.cmd report for manual reporting on partial history after inspecting errors. Never rely on old output after a failed run.

If Rust is blocked, .\JobScout.cmd reference uses the Python feed path in the same live data directory. Do not use it while Rust has a pending batch. For the optional single-page probes of the other portals, run .\Setup.ps1 -Browser with internet, test one portal with `.\.venv\Scripts\python.exe browser.py 27`, then add --browser. Employer 66 disallows automated reading and 25 and 85 have refused it. Those refusals are recorded and never bypassed.

## Files

- audit contains the December 2026 audit: findings, corrections, test results and remaining tasks.
- STATUS.md lists what ran and what remains unverified.
- AI_HANDOFF.md contains the development and acceptance checklist.
- README.md explains the methods, data and developer commands.
- employers.json configures all 100 employers and gives each a status. The Rust program must be rebuilt after a change to this file. locations.json lists reviewed US site names. research contains all four pilot workbooks and earlier Python research files.
- src/main.rs, src/boards.rs, src/portals.rs, src/sitemap.rs and Cargo.toml define the primary collector. identity.py, rules.py and fields.py define job identifiers, date and location rules, and derived fields. match.py compares jobs with a resume, using matching.json (words, weights, minimum) and sponsors.json (H-1B history). Python owns the browser fallback, shared history writer, reference collector, validation and Excel reporting.
- history.sqlite, first.json, evidence.json, Pilot_results.xlsx, http.json and benchmark.json are the supplied baseline. Keep them unchanged. The supported launcher puts new output under runs.
- wheels and offline.txt supply the offline reporting dependency. requirements.txt includes optional browser requirements. DEPENDENCIES.md lists the non-bundled components.
- SHA256SUMS.txt checks packaged file integrity. Run integrity before changing source code. A changed file after development will legitimately fail the original manifest.

No personal credentials, external database or paid API key is required. A resume is needed only for the personal shortlist.

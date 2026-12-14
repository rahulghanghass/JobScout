# JobScout | Windows quick start

This is a development pilot. The offline demo, Rust primary engine (`Cargo.lock` included), parser parity, crash-recovery/quarantine checks, and single-day live feed and permitted portal probes have been validated on `2026-12-13` (see `STATUS.md`). Unattended daily production readiness is not yet certified pending multi-day operational runs.

## See the results immediately

Open Pilot_results.xlsx. The sample is from December 13, 2026. It does not represent jobs open today.

## Run it in three steps

1. Extract the entire ZIP to a short writable folder, for example C:\Work. Keep all files together. Close reports before regenerating them.
2. Install a standard 64-bit Python 3.11 or newer with pip, venv and the python command on PATH if necessary. Python 3.12.5 was tested. Double-click Install.cmd. No administrator access, internet or Rust is needed for this demo once Python is present.
3. When the checks pass, open runs\demo\results.xlsx. The Change log sheet may be empty because the first repeated feed reads matched. No live search has run.

For the next AI coding application, open the extracted JobScout directory as a project. Paste this message.

> Read AI_HANDOFF.md, STATUS.md and START_HERE.md. Continue this Rust-first project in place. Compile and fix the Rust collector, run the offline tests and recovery checks, then validate permitted live retrieval on the configured pilot. Protect the bundled database and fixtures. Report actual results, unresolved issues and commands run. Stay inside the existing pilot. Do not apply for jobs, match resumes or schedule anything.

## Build and run from PowerShell

Open PowerShell in the extracted JobScout folder. Commands below are independent. Check the result of each before continuing.

    .\JobScout.cmd integrity
    .\JobScout.cmd demo
    .\JobScout.cmd build

The build uses the bundled `Cargo.lock`, Rust stable with Cargo, and a compatible C/C++ compiler/linker for bundled SQLite (either `x86_64-pc-windows-msvc` with Visual Studio Build Tools C++ + Windows SDK, or `x86_64-pc-windows-gnu` with MinGW-W64 `gcc` on `PATH`), plus Rust from https://rustup.rs/ . Restart the terminal after installation. The build runs Rust tests (`26` cases), creates the release executable and verifies parity, forced-stop recovery, quarantine, DB binding and lock checks. If any step fails, stop and follow AI_HANDOFF.md. The developer can also use .\Setup.ps1 -Rust to install the offline demo and invoke this build. Respect local script policies.

After the build and offline validation succeed, review access permissions for the two public feeds. Run one collection at a time.

    .\JobScout.cmd compare-live
    .\JobScout.cmd collect --run-id pilot001
    .\JobScout.cmd collect --run-id pilot001b --boards

The first collect command reads the two feeds in a few seconds. With --boards it also reads the full Workday, Oracle and iCIMS boards, which takes about ten minutes the first time because requests to a site are at least three seconds apart.

Use the same run ID to resume after interruption. For the next independent observation use a new ID, for example pilot002. Review runs\live\results.xlsx, strict.jsonl, the diagnostic log and history.sqlite. The workbook is refreshed even when some employers fail. The command then exits with an error and the Failures sheet gives the reasons. An empty strict file means no verified match among eligible observations. A failed source is not evidence of zero jobs. Use .\JobScout.cmd report for manual reporting on partial history after inspecting errors. Never rely on old output after a failed run.

If Rust is blocked, .\JobScout.cmd reference uses the Python feed path in the same live data directory. Do not use it while Rust has a pending batch. For the optional single-page probes of the other portals, run .\Setup.ps1 -Browser with internet, test one portal with `.\.venv\Scripts\python.exe browser.py 27`, then add --browser. Employer 66 disallows automated reading and 25 and 85 have refused it. Those refusals are recorded and never bypassed.

## Files

- audit contains the December 2026 audit: findings, corrections, test results and remaining tasks.
- STATUS.md lists what ran and what remains unverified.
- AI_HANDOFF.md contains the development and acceptance checklist.
- README.md explains the methods, data and developer commands.
- employers.json configures 23 selected employers from the 100. research contains all four pilot workbooks and earlier Python research files.
- src/main.rs, src/boards.rs and Cargo.toml define the primary collector. Python owns the browser fallback, shared history writer, reference collector, validation and Excel reporting.
- history.sqlite, first.json, evidence.json, Pilot_results.xlsx, http.json and benchmark.json are the supplied baseline. Keep them unchanged. The supported launcher puts new output under runs.
- wheels and offline.txt supply the offline reporting dependency. requirements.txt includes optional browser requirements. DEPENDENCIES.md lists the non-bundled components.
- SHA256SUMS.txt checks packaged file integrity. Run integrity before changing source code. A changed file after development will legitimately fail the original manifest.

No personal credentials, resume, external database or paid API key is required.

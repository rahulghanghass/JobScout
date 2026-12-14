# Test results

Windows 11, Python 3.12.5, rustc 1.100.1 (x86_64-pc-windows-gnu), 13 December 2026. All commands below were run during this audit.

## Before any correction (commit 3264443)

| Command | Exit | Result |
|---|---:|---|
| cargo check --all-targets --locked | 0 | no warnings |
| cargo fmt --all -- --check | 0 | clean |
| cargo test --all-targets --locked | 0 | 19 passed, 0 failed |
| cargo clippy --all-targets --locked -- -D warnings | 0 | no warnings |
| cargo build --release --locked | 0 | built |
| JobScout.cmd integrity, demo, parity | 0 | 16 Python tests passed |

The original suite passed while two critical defects were present.

## After correction

| Command | Exit | Result |
|---|---:|---|
| cargo check --all-targets --locked | 0 | no warnings |
| cargo fmt --all -- --check | 0 | clean |
| cargo clippy --all-targets --locked -- -D warnings | 0 | no warnings |
| cargo test --all-targets --locked | 0 | 26 passed, 0 failed |
| cargo build --release --locked | 0 | built |
| JobScout.cmd demo | 0 | 29 Python tests and the legacy script passed, baseline counts unchanged |
| JobScout.cmd build (tests, release build, parity, recovery) | 0 | 241 shared jobs, 0 differences in 10 fields |
| New Python tests against the original code | 1 | 13 of 29 fail, as intended |

## Clean installation

The ZIP was extracted into a folder named `clean audit with spaces`. Install.cmd, integrity, build and a live feed collection all exited 0, and integrity passed again afterwards. One Python test was added after this check.

Python, Rust and the C compiler were already on the computer. Installing those, installing Chromium, and building with the Microsoft C++ toolchain were not tested.

## Live runs

| Run | Exit | Result |
|---|---:|---|
| audit01: feeds, boards and browser probes | 1 | 20 of 23 employers read. Employers 25, 66 and 85 refused. About 11 minutes. |
| audit02: feeds and boards, killed after 50 seconds | 137 | 3 employers stored, database intact |
| audit02 resumed | 0 | 10 of 10 employers read, about 10 minutes |

Exit 1 for audit01 is the intended signal that some employers failed.

## Simulated, not observed live

New, modified, missing and removed jobs, reposts, mass loss, HTTP 429 and 503 handling, TLS failure, oversized responses, daylight saving changes and hung processes were tested with fixtures. No job changed between the two live runs.

## Not tested

Collection across several days, boards near the Workday limit, more than 23 employers, and other Windows versions.

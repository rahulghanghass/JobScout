# Dependency inventory

The offline demo requires Windows and a local Python 3.11+ distribution including sqlite3, ensurepip and venv. System Python and OS components are not redistributed.

## Included

- Python standard library code for history, CLI, reference HTTP, testing and replay.
- XlsxWriter 3.2.9, repackaged from the locally installed pure-Python distribution as a wheel with a regenerated RECORD. Its original LICENSE.txt and metadata are inside the wheel. offline.txt pins its local SHA-256. Install.cmd uses pip with --no-index and --require-hashes. This is a local build, not a byte-identical PyPI download. Use the PyPI version via requirements.txt for online development if needed.
- Cargo.toml specifies anyhow, tokio, reqwest, serde, serde_json, sqlx, governor, tracing, tracing-subscriber, chrono, scraper, html-escape and futures. requirements.txt lists XlsxWriter and the optional Playwright Python constraint.

## Must be obtained separately

Rust stable, Cargo, the MSVC build tools or equivalent C compiler and linker, a Windows SDK, Rust crate sources, Playwright, its transitive packages and Chromium. The current host cannot download or verify them. An offline Rust or browser build is not included. No untested lockfile has been fabricated.

After a successful networked build keep Cargo.lock. Capture the tested Python environment with python -m pip freeze. For an offline follow-up release use cargo vendor --locked vendor and the generated Cargo source configuration, then test cargo build --offline --locked. Build an appropriate Windows wheelhouse with pip download and explicitly install a compatible Playwright browser in the deployment environment. Check distribution licenses before redistributing third-party binaries.

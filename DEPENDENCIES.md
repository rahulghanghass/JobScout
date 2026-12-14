# Dependency inventory

The offline demo requires Windows and a local Python 3.11+ distribution including `sqlite3`, `ensurepip` and `venv`. System Python and OS components are not redistributed.

## Included in the package

- Python standard library code for history (`history.py`), CLI (`jobscout.py`), reference HTTP (`reference.py`), parser parity/benchmarking (`compare.py`), packaging (`package.py`), testing (`test_pipeline.py`, `test_scout.py`) and replay (`legacy.py`).
- `XlsxWriter 3.2.9`, packaged in `wheels/xlsxwriter-3.2.9-py3-none-any.whl` and pinned by SHA-256 in `offline.txt`. `Install.cmd` installs from `wheels` with `--no-index --require-hashes`.
- `tzdata 2026.6`, packaged and pinned the same way. Windows has no time zone database for Python, and New York daylight saving rules come from this package.
- `Cargo.toml` and a verified **`Cargo.lock`** resolved and tested with `rustc 1.100.1` / `cargo 1.100.1`. Key locked direct/core crate versions:
  - `reqwest 0.12.28` (`rustls 0.23.49`, `hyper 1.13.1`, gzip + JSON, no OpenSSL)
  - `tokio 1.54.2`
  - `sqlx 0.9.1` with `libsqlite3-sys 0.40.0` (bundled SQLite 3.54.1 + Tokio runtime). Needs Rust 1.94 or newer.
  - `governor 0.8.1`
  - `scraper 0.23.1` / `html-escape 0.2.13`
  - `serde` / `serde_json` 1.x, `chrono` 0.4.x, `tracing` 0.1.x, `tracing-subscriber` 0.3.x, `anyhow` 1.x, `futures` 0.3.x

## Verified external toolchain & optional browser runtime (2026-12-13)

- **Python**: `Python 3.12.5` (64-bit Windows)
- **Rust**: `rustc 1.100.1 (20ddd0171 2026-11-25)` and `cargo 1.100.1 (3acc79c0c 2026-11-05)` via official `rustup-init.exe`
- **Native C compiler / linker** (needed to compile bundled SQLite in `libsqlite3-sys`):
  - Verified with `x86_64-pc-windows-gnu` + MinGW-W64 `gcc.exe 16.2.0` (WinLibs `posix-seh-msvcrt-14.0.0-r3`), or alternatively `x86_64-pc-windows-msvc` with Visual Studio Build Tools C++ + Windows SDK.
- **Browser probe runtime (`Setup.ps1 -Browser` / `requirements.txt`)**:
  - `pip freeze` in tested `.venv`:
    - `greenlet==3.5.6`
    - `playwright==1.66.0`
    - `xlsxwriter==3.2.9`
  - Playwright Chromium headless bundle (`python -m playwright install chromium`).

## Known advisories (checked 2026-12-13)

`chrono` and `fxhash` are unmaintained. The SQLite advisory RUSTSEC-2026-0459 is fixed in the bundled SQLite 3.54.1. Python 3.12.5 brings its own SQLite 3.45.3, which is affected. The issue needs a hostile database and WAL file on this computer, and JobScout opens only its own files. Update Python to close it. See `audit/SECURITY_REVIEW.md`.

For fully air-gapped Rust builds after initial setup, run `cargo vendor --locked vendor`, configure `.cargo/config.toml` to point `crates-io` at `vendor`, and build with `cargo build --release --offline --locked`.

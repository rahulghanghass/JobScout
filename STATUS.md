# Evidence and limitations | 2026-12-13

## Validated locally

- Python 3.12.5 on Windows, clean virtual environment, local XlsxWriter installation, Install.cmd, Setup.ps1 default path, CLI demo, 14 Python unittest cases and the older research regression script.
- Offline replay of the captured browser data, repeated replay without duplicate history, Excel generation, SQLite integrity and expected counts. Tests cover bad timestamps, changed publication metadata, HTTP denial handling and retries using mocks, duplicate keys, reappearance, rollbacks, mass loss protection and pilot scope.
- Historical public browser evidence from two feeds and 21 known detail pages. No fresh live observations were added while packaging. The later two reads reused identical content recorded by equality and separate timestamps. No proof of independent cache refresh or next-day reliability.
- 241 feed listings worldwide plus 21 separate detail samples. 117 explicit US feed postings grouped into 79 keys. 103 US first-publication timestamps on Flexport, 14 DataLab USA postings without that field. Zero verified strict matches at the recorded end time. This says nothing about current vacancies.
- The earlier offline Python run in benchmark.json processed 241 rows in 0.445 seconds with 38.27 MiB peak working set. These figures describe that run only. The two recorded direct HTTP attempts in http.json failed at DNS resolution. Browser evidence and Python HTTP results are distinct.

## Not validated or incomplete

| Component | Status and remaining work |
|---|---|
| Rust primary engine | Source only. No available Cargo or rustc. DNS resolution failed for index.crates.io. No executable, Cargo.lock, vendored crates or successful Rust performance measurements. Resolve versions and compile. |
| Rust queue and recovery | SQLx queue, Python subprocess handoff, database binding, concurrency, timing, pooled requests, retries and replay tests exist in source. No executed Rust integration or interruption test here. |
| Browser fallback | Python Playwright package and its Chromium runtime were unavailable. Browser evidence used a separate in-app browser. Confirm frames, page readiness, redirects, terms, host limits and navigation on each configured portal. |
| Feed coverage | Greenhouse and Lever each have one configured tenant. No second tenant validation per platform. Greenhouse matched a declared total. Lever supplied an array without an independently verified total. Empty feeds stop for review. |
| Portal coverage | 21 detail samples check known links. Only Workday attempts two listing pages. No general full-board traversal, reliable daily discovery or removal inference for browser cases. Earlier manual Workday pagination found 40 links. |
| Data quality | Browser location and title labels come from reviewed configuration. Raw page text may contain navigation, placeholders or duplicates. Some group brands and US locations remain uncertain. Routes may lead to login. No applications submitted. One Greenhouse embedded application form and one Lever destination were manually checked. |
| Freshness | A first publication clock identifies the post, not the age of a requisition. Relative or ambiguous dates remain ineligible. Shared requisitions can have multiple titles. A changed source timestamp goes to review. Reposts under unrelated new IDs cannot be inferred reliably. |
| Operational limits | Pending invalid batches can block queue startup. Recovery is per employer, not per page. Browser subrequests are controlled by Chromium. Top-level rate gates are per process and hostname. Avoid overlapping commands. Logs and database backups need operational retention policies. |
| Benchmarks | Live Rust versus Python timing, failures, memory and accuracy remain open. Replay agreement is not independent ground truth. Live trials are sequential and Rust includes persistence. Peak memory excludes child processes. |
| Scope | 23 enabled, 100 historical employers, zero certified for unattended daily search. No scheduler, resume processing, AI ranking or applications. |

The files under research are historical inputs. Do not run their network collection scripts as the main application.

# Benchmark results

Same computer, 13 December 2026. Both programs parse the same two captured feeds (241 jobs).

## Offline parsing

15 runs each in alternating order, after one discarded warm-up run.

| | Median | Range | Peak memory |
|---|---:|---:|---:|
| Python 3.12.5 | 0.174 s | 0.164 to 0.183 s | 36.1 MiB |
| Rust release build | 0.049 s | 0.046 to 0.064 s | 16.4 MiB |

Rust is about 3.5 times faster and uses less than half the memory. These times include process start. Python needs 0.025 s just to start, and its parsing step alone takes 0.033 s.

Accuracy is equal: 241 shared jobs and no differences in any of the ten fields.

## Live feeds, one run

| | Time | Peak memory | Jobs | Failed |
|---|---:|---:|---:|---:|
| Python, fetch and parse | 1.18 s | 37.7 MiB | 241 | 0 |
| Rust, fetch, parse and store | 0.86 s | 26.6 MiB | 241 | 0 |

This is a single run of different workloads and depends on the network. It does not show which language is faster.

## Database

Writing 241 jobs to a file took a median of 0.14 s for the first observation and 0.15 s for a repeat (9 runs).

## Full boards

Board reading takes about 3 seconds per request in any language, because of the deliberate pause between requests. Employer 18 needed 101 requests in about 5 minutes. The reasons to keep this code in Rust are the existing retry, rate limit and queue code and the lower memory use, not speed.

## Not measured

CPU use, browser memory and repeated live timings. Browser probes were not timed separately.

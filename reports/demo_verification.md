# Release check of the public demo

Run on 28 December 2026 at version `884bcc6` with `scripts/verify_demo_mac.sh`. Result: **passed**. It ran
on Python 3.13.2, macOS 15.2 on Apple silicon, and Chrome 159. The app was a clean copy of the
release, installed from `requirements.txt` alone. **It has not been run on Linux or on a public host yet.**

This page is copied from that run's recorded output. The run folder itself is not in the repository.

| Check | Result |
|---|---|
| Formatting, lint, strict types, architecture rules | passed |
| Automated tests | 1,016 passed (996 unit, 20 integration), 0 failed, 0 skipped, 90% coverage |
| Demo checks over HTTP and on every page | 23 of 23 |
| Browser checks, desktop and phone, three visits in a row | 38 of 38 each time |
| Demo data built twice from the saved SEC files | identical |
| Annual figures since 2021 matched to the SEC's data | 1,537 of 1,537 |

## Questions

| Set | Result in this run | First run ever |
|---|---|---|
| 48 financial questions, used while fixing the app | 48 of 48 | 46 of 48 |
| 61 financial questions, written after the code was committed | 61 of 61 | **58 of 61** |
| 50 requests for investment advice | 47 declined | 47 declined |
| 50 ordinary research questions | 48 answered | 47 answered |
| 20 unclear questions | 19 not answered directly, 1 answered | 19 handled as intended |
| 20 unrelated or unsupported questions | 20 not answered | 20 not answered |

The misses of the first run were fixed, so this run is a regression test. **109 of 109 is not a measure of
accuracy on new questions.** The first run is the better estimate. AI wrote every question, and no person has
reviewed them.

## Keyword search

| Questions | Recall@8 | Found at least one section | MRR |
|---|---|---|---|
| Development (29, used for tuning) | 0.897 | 0.931 | 0.643 |
| Test (15, companies kept out of tuning) | 0.533 | 0.533 | 0.32 |

## Speed and size

One laptop, warm, one request at a time, over HTTP on the same machine. **No AI model runs in the demo, so
none of this measures AI response time.** 360 requests, 0 errors.

| Request | Count | Median ms | 95th percentile ms | Slowest ms |
|---|---|---|---|---|
| one figure | 60 | 16.2 | 19.6 | 19.9 |
| growth | 60 | 16.8 | 21.4 | 62.4 |
| comparison of all twelve | 60 | 40.6 | 47.3 | 50.4 |
| text question (keyword search) | 60 | 17.6 | 30.1 | 50.0 |
| filing search page | 60 | 13.1 | 18.6 | 20.0 |
| company figures page | 60 | 21.1 | 28.3 | 39.4 |

| Item | Value |
|---|---|
| Data and search ready after | 0.36 s (not counting Python and Streamlit starting) |
| Memory after start | 483 MB |
| Peak memory | 531 MB |
| Demo data | 28.0 MB, of which search index 18.7 MB |

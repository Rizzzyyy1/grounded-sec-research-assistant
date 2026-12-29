# Release check of the public demo

Run on 28 December 2026 at version `884bcc6` with `scripts/verify_demo_mac.sh`. Result: **passed**. It ran
on Python 3.13.2, macOS 15.2 on Apple silicon, and Chrome 159. The app was a clean copy of the
release, installed from `requirements.txt` alone. Linux and live-app results are at the end.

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

## Linux

GitHub ran the same demo check on the same day on Ubuntu with Python 3.13.18, before and after the merge
(pull request 2 and `1fc5d4c`). Both runs passed 23 of 23 checks. Peak memory was 590 MB before the merge and
585 MB after it. Median response times before the merge were 10 to 59 ms, by task.

The test suite passed on Python 3.11, 3.12 and 3.13 with 999 tests each. Seventeen more need the full local
database and were skipped there.

## Live app

Checked on 28 December 2026 at <https://finsight-rizwan-ahmmed.streamlit.app>, running `1fc5d4c` on Streamlit Community
Cloud with Python 3.13.18. These are manual and scripted checks in one desktop browser in Dhaka. The full browser
suite has not been run against the live app. The version after it was checked [the next day](#after-the-update).

| Check | Result |
|---|---|
| Start after deployment, including installing packages | about 25 seconds |
| All six pages, by menu and by direct address | open without errors |
| Figures, growth, comparisons, margins and rankings | match the published values; one was also read in the SEC filing it links to |
| Unclear, unsupported and investment-advice questions | asked for details or declined |
| Filing search, including words that match nothing | works, with a clear message |
| Charts and their pop-up values | correct |
| Phone size (390 by 844), all six pages | no sideways scrolling |
| Errors or restarts in the server log | none |

Waiting time from the click to the finished answer, one visitor, including the internet connection:

| Request | Count | Median | 95th percentile | Slowest | Errors |
|---|---|---|---|---|---|
| Question about one figure | 20 | 499 ms | 666 ms | 698 ms | 0 |
| Question about report text | 20 | 586 ms | 695 ms | 2,661 ms | 0 |
| Filing search | 10 | 617 ms | not given for 10 | 1,848 ms | 0 |

The server itself needed 6 to 20 ms for each of the 40 questions, so nearly all of the wait is the connection and
drawing the page. The first chart of a visit took about 7 seconds, because the browser downloads a 4 MB chart
library once.

**Not measured:** many visitors at once, and waking up after sleep.

**Found and fixed afterwards:** a link on the evaluation page that led nowhere, an example question that quoted
a cross-reference instead of an answer, and search words appearing in the private server log.

| Live app | Live app at phone size |
|---|---|
| ![Company overview on the live app](../docs/images/live-overview.jpg) | <img src="../docs/images/live-phone.jpg" alt="Company comparison at phone size" width="240"> |

### After the update

Checked on 29 December 2026, running `0b6f419`, in a browser frame that sends no cookies and has no stored data, so
as a visitor who is not signed in.

| Check | Result |
|---|---|
| All six pages from the menu, and at phone size | open without errors or sideways scrolling |
| Twelve questions, among them unsupported ones and investment advice | right figure, or declined as intended |
| Links to SEC filings, chart pop-ups, company selector, filing search | work |
| Link from the evaluation page to every question | opens the report on GitHub |
| 60 more questions, one after another | 0 errors; median 619 ms, 95th percentile 679 ms, slowest 991 ms |
| Marker words typed as a question and as a search | not in the server log |
| Network or email addresses in the server log | none |

Memory of the app on the live host, from its own log:

| Moment | Now | Highest so far |
|---|---|---|
| Start | 239 MB | 239 MB |
| Ready, with all data loaded | 571 MB | 604 MB |
| After all six pages | not logged | under 614 MB |
| After about 80 questions and searches | not logged | under 614 MB |

The log adds a line only when the highest value has grown by 10 MB, and none appeared. The host reported a limit of
3,221 MB. There was no restart in the six minutes of this test.

The update first went wrong: the host kept old modules in memory, and the evaluation page failed until the app was
[rebooted](../docs/DEMO.md#after-a-merge). An earlier restart, at 20:37 UTC on 28 December, has no known cause. Its
log was no longer available.

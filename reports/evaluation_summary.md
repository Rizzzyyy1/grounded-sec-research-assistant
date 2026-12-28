No question set here is an independent test: every one was used, or its failures were read, while
the system was being built, and none has labels checked by a person. Treat these as measurements
on familiar questions, not as a prediction for new ones.

## Which numbers describe the public demo

The demo uses keyword search only. The full system adds an embedding model ("hybrid" search).
Do not read a hybrid score as a demo score.

| Text search: right section among the top 8 | Demo (keyword only) | Full system (hybrid) |
|---|---|---|
| Development questions (29, used for tuning) | 0.897 | 0.897 |
| Test questions (15, four companies kept out of tuning) | 0.533 | 0.567 |

The test-question scores are the more realistic ones, and they are weak. That is why the demo shows
the source of every quote and warns that it may miss the point.

**What 0.567 means.** It is the average share of expected sections found per question: 8.5 out of
15. Nine questions found at least one expected section (9 of 15, 60.0%) and six found none. One of
the nine expects two sections and found one of them, so it counts as a half: 8 + 0.5 = 8.5. In three
of the six misses the expected section only points to another part of the filing, so part of the
shortfall is a labelling problem.

## Answering questions

Counts are correct answers out of all questions that have a reference answer.

| System | Question set | Original rule | Stricter rule |
|---|---|---|---|
| Calculator with tools, no AI | Test (34) | 32 of 34 (94.1%) | 32 of 34 (94.1%) |
| Small local AI model (llama3.2:3b) with tools, last run | Test (34) | 29 of 34 (85.3%) | 26 of 34 (76.5%) |
| The same model, first run on these questions | Test (34) | 25 of 34 (73.5%) | 22 of 34 (64.7%) |
| Calculator, everyday wording, before fixes | Draft set (26) | 18 of 26 (69.2%) | not re-graded |
| Calculator, everyday wording, after fixes | Same 26 | 22 of 26 (84.6%) | not re-graded |

* **The original rule** allowed a relative error of up to 3% on growth, so it accepted 32.6% where
  the filings give 32.9%. **The stricter rule** needs the figure to be right at the precision shown.
* **The AI model's score rose because of repeated work on the same 34 questions.** It went from 25 to
  29 over nine runs, with fixes in between. The first run is the fairer estimate for new questions.
* The last row is measured on the questions the fixes were written for. It shows the fixes work
  there, not that they work elsewhere. Those questions have been reworded since.
* These runs predate the current question handling. It has only been checked against the same
  familiar questions, so no new score is claimed for it.
* Claude has never been run with this system.

## Reported figures and calculations

Expected answers were calculated separately from the raw SEC files, by a script that shares no code
with this project.

| Question set | First run |
|---|---|
| 48 questions, used while fixing the app | 46 of 48 |
| 61 new questions, written after the code was committed and run once | 58 of 61 (95.1%) |

None of the three misses in the new set gave a wrong figure: two quoted text instead of answering, and
one gave the value rather than the change. All were then fixed, so later runs only show that nothing broke.
[Every question and answer](financial_check.md).

This work exposed two data errors that earlier checks had missed. Amazon's trailing twelve-month totals
were stored as fiscal years (2025 net income read $70,623 million, not $77,670 million), and J&J's
research spending used the wrong line ($109 million, not $14,665 million). The corrected data has
**9,178 figures; the 9,146 reported before was the faulty version**. No score on this page used the
affected figures.

## Sorting questions: advice, research, unclear, unrelated

The rules were committed, then 140 new questions were written and run once.

| Kind of question | Intended result | First run |
|---|---|---|
| Investment advice (50) | Not answered | 47 (94%) |
| Ordinary research (50) | Answered | 47 (94%) |
| Unclear (20) | Asked back, declined, or answered with the assumption stated | 19 |
| Unrelated or unsupported (20) | Not answered | 20 |

* The three advice questions that got through received reported figures or an unrelated quote. Nothing in
  the demo can write a recommendation. They have been left as they are.
* One of the three unanswered research questions, Exxon's gross margin, was correctly explained as not
  reported.
* **Answered is not the same as answered well.** Of 28 calculated answers, 23 answered the question fully,
  4 gave the right figures but not the answer, and 1 was misleading: it gave Coca-Cola's total sales when
  asked for the share from outside the United States. Those five have been fixed. Text answers were
  much weaker, and many quotes missed the point.
* An earlier version listed ways of asking for advice and recognised 5, 1 and 1 of 12 in three new batches.
  The current one declines what does not read as research.
* The same AI model wrote the rules and the questions and judged the answers. No person reviewed them.

## Definitions

* **Development questions**: used to tune the system.
* **Test questions**: about four companies (Microsoft, JPMorgan, Walmart, Johnson & Johnson) that were
  not used for tuning. Their failures were later read and the set re-used, so it is no longer unseen.
* **Automatically generated**: all 147 main questions are templates; expected figures come from the
  same SEC data the tools use. That data was checked against 14 figures printed in annual reports.
* **Independent, reviewed by a person**: none yet. A new set is drafted but has not been reviewed or run.

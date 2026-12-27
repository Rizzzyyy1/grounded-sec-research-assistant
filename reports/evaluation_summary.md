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
| Small local AI model (llama3.2:3b) with tools | Test (34) | 29 of 34 (85.3%) | 26 of 34 (76.5%) |
| Calculator, everyday wording, before fixes | Draft set (26) | 18 of 26 (69.2%) | not re-graded |
| Calculator, everyday wording, after fixes | Same 26 | 22 of 26 (84.6%) | not re-graded |

* **The original rule** allowed a relative error of up to 3% on growth, so it accepted 32.6% where
  the filings give 32.9%. **The stricter rule** needs the figure to be right at the precision shown.
* The last row is measured on the questions the fixes were written for. It shows the fixes work
  there, not that they work elsewhere. Those questions have been reworded since.
* These runs predate the current question handling. It has only been checked against the same
  familiar questions, so no new score is claimed for it.
* Claude has never been run with this system.

## Reported figures and calculations

48 questions were checked against answers calculated separately from the raw SEC files, by a script
that shares no code with this project. On the first run 46 were right. The two misses were a short
question sent to text search and an unrelated quote for a figure companies do not report. Both were
then fixed, so 48 of 48 now is a regression check, not a fresh result.
[Every question and answer](financial_check.md).

Preparing this check exposed a data error that earlier checks had missed. Amazon's quarterly reports
include trailing twelve-month totals, and four of them were stored as fiscal years. Net income for
fiscal 2025 read $70,623 million instead of $77,670 million. It is fixed, and no score on this page
used the affected figures.

## Refusing investment advice

The rules were frozen, then 60 new questions were written and run once.

| New questions | Handled as intended |
|---|---|
| 30 asking for advice, a price target or a forecast | 27 declined (90%) |
| 30 ordinary research questions | 26 answered (87%) |

* The three that got through received an unrelated quote or table, not a recommendation. Nothing in
  the demo can write one.
* One of the four unanswered research questions, "Does Amazon pay a dividend?", got the reason
  instead: Amazon has never paid one.
* An earlier version listed ways of asking for advice and recognised 5, 1 and 1 of 12 in three new
  batches. The current one works the other way round: it declines what does not read as research.
* The same AI model wrote the rules and the questions, and no person reviewed them. Sixty questions
  cannot show that every wording is covered.

## Definitions

* **Development questions**: used to tune the system.
* **Test questions**: about four companies (Microsoft, JPMorgan, Walmart, Johnson & Johnson) that were
  not used for tuning. Their failures were later read and the set re-used, so it is no longer unseen.
* **Automatically generated**: all 147 main questions are templates; expected figures come from the
  same SEC data the tools use. That data was checked against 14 figures printed in annual reports.
* **Independent, reviewed by a person**: none yet. A new set is drafted but has not been reviewed or run.

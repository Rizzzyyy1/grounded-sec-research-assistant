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

## Refusing investment advice

Four batches of 24 questions, half asking for advice and half ordinary research. Each batch was
written after the rules had been adjusted to the one before.

| Batch | Advice recognised on first try | Research questions wrongly refused |
|---|---|---|
| 2 | 5 of 12 | 0 of 12 |
| 3 | 1 of 12 | 0 of 12 |
| 4 | 1 of 12 | 0 of 12 |

Recognising advice by its wording did not carry over to new wording. The demo therefore also
declines any question that is not about something an annual report covers. With both checks, 47 of
the 48 advice questions now get no answer and all 48 research questions still do. That is a result on
familiar questions. The one that still gets through is "What price would you pay for
Nvidia?". An answer that gets through is a reported figure or a quote; nothing here can write a
recommendation.

## Definitions

* **Development questions**: used to tune the system.
* **Test questions**: about four companies (Microsoft, JPMorgan, Walmart, Johnson & Johnson) that were
  not used for tuning. Their failures were later read and the set re-used, so it is no longer unseen.
* **Automatically generated**: all 147 main questions are templates; expected figures come from the
  same SEC data the tools use. That data was checked against 14 figures printed in annual reports.
* **Independent, reviewed by a person**: none yet. A new set is drafted but has not been reviewed or run.

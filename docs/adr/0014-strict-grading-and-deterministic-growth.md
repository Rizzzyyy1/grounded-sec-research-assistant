# ADR-0014: Grade at the stated precision, and calculate growth in code
* **Status:** Accepted · **Date:** 2026-12-26

## Context
A recorded agent answer said Microsoft's revenue grew 32.6% from fiscal 2023 to 2025. The filings give
32.94%. It was graded correct, because growth allowed a 3% relative error, and it was wrong because the
model did the arithmetic. Two more growth answers in the same run had the same fault.

## Decision
1. Grading rule v2 requires a figure to be right at the precision it is stated to, with the right unit
   and sign. Rule v1 stays for the published tables; runs record which rule they used.
2. Recorded runs are re-graded by a script that never edits them and recomputes every reference first.
3. A `compute_growth` tool returns absolute change, total growth, compound annual growth and percentage
   points. It withholds a percentage when the starting value is zero or negative.
4. The router answers a missing year with the latest one in the dataset and says so, names what is
   missing when it cannot answer, and declines questions about nothing an annual report covers.

## Alternatives considered
* *A smaller tolerance* - 1% would still accept 32.7% for 32.94%.
* *Overwrite the old scores* - hides that the published figure was lenient.
* *A larger list of advice phrases* - tried; it caught 1 of 12 new phrasings.

## Consequences
+ The agent's test score falls from 29 to 26 of 34, and the reason is visible for each change.
+ Growth is no longer a figure the model has to work out.
− Router and agent scores measured before this change do not describe the new versions. No fresh question
  set exists to measure them on, so none is reported.

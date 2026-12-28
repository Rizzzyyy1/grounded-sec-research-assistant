# Data dictionary and calculation definitions

Every stored figure and every formula. The code is the reference: `src/finsight/ingestion/xbrl/concepts.py`
(figures), `src/finsight/analytics/ratios.py` and `growth.py` (formulas). Traps in the source data are in
[DATA](DATA.md#4-known-traps-in-sec-data-and-how-we-handle-them).

## From SEC filing to answer

```mermaid
flowchart LR
    f[Company files a<br/>10-K or 10-Q] --> x[SEC companyfacts JSON<br/>tag, value, period, filing number]
    x --> p[Parser<br/>picks the tag, sets the fiscal year,<br/>keeps the latest value filed]
    p --> d[(DuckDB facts<br/>value + tag + filing number)]
    d --> c[Calculator<br/>formula + inputs]
    c --> a[Answer<br/>figure, formula, link to the filing]
```

Each fact keeps its original tag, unit, period dates and filing number, so any figure can be traced back.
`scripts/reconcile_filings.py` compares annual figures with the SEC's own data
([last result](../reports/filing_reconciliation.md)).

## Reported figures (27)

The first tag a company used for that period wins. "Period" figures cover a year or quarter. "Date" figures
are balances on one day.

| Name | Statement | Covers | Unit | SEC tags, in order of preference |
|---|---|---|---|---|
| `revenue` | Income | period | USD | `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet` |
| `cost_of_revenue` | Income | period | USD | `CostOfRevenue`, `CostOfGoodsAndServicesSold`, `CostOfGoodsSold` |
| `gross_profit` | Income | period | USD | `GrossProfit` |
| `operating_income` | Income | period | USD | `OperatingIncomeLoss` |
| `pretax_income` | Income | period | USD | `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments` |
| `income_tax_expense` | Income | period | USD | `IncomeTaxExpenseBenefit` |
| `net_income` | Income | period | USD | `NetIncomeLoss`, `ProfitLoss` |
| `eps_diluted` | Income | period | USD/shares | `EarningsPerShareDiluted` |
| `interest_expense` | Income | period | USD | `InterestExpense`, `InterestExpenseNonoperating`, `InterestExpenseDebt` |
| `research_and_development` | Income | period | USD | `ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost`, `ResearchAndDevelopmentExpense` |
| `total_assets` | Balance sheet | date | USD | `Assets` |
| `current_assets` | Balance sheet | date | USD | `AssetsCurrent` |
| `total_liabilities` | Balance sheet | date | USD | `Liabilities` |
| `current_liabilities` | Balance sheet | date | USD | `LiabilitiesCurrent` |
| `shareholders_equity` | Balance sheet | date | USD | `StockholdersEquity`, `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` |
| `total_equity` | Balance sheet | date | USD | `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`, `StockholdersEquity` |
| `mezzanine_equity` | Balance sheet | date | USD | `RedeemableNoncontrollingInterestEquityCarryingAmount`, `TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests` |
| `cash_and_equivalents` | Balance sheet | date | USD | `CashAndCashEquivalentsAtCarryingValue`, `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` |
| `long_term_debt` | Balance sheet | date | USD | `LongTermDebtNoncurrent`, `LongTermDebt`, `LongTermDebtAndCapitalLeaseObligations` |
| `inventory` | Balance sheet | date | USD | `InventoryNet` |
| `accounts_receivable` | Balance sheet | date | USD | `AccountsReceivableNetCurrent`, `ReceivablesNetCurrent` |
| `accounts_payable` | Balance sheet | date | USD | `AccountsPayableCurrent`, `AccountsPayableTradeCurrent` |
| `operating_cash_flow` | Cash flow | period | USD | `NetCashProvidedByUsedInOperatingActivities` |
| `capex` | Cash flow | period | USD | `PaymentsToAcquirePropertyPlantAndEquipment`, `PaymentsToAcquireProductiveAssets` |
| `depreciation_amortization` | Cash flow | period | USD | `DepreciationDepletionAndAmortization`, `DepreciationAmortizationAndAccretionNet`, `DepreciationAndAmortization` |
| `dividends_paid` | Cash flow | period | USD | `PaymentsOfDividends`, `PaymentsOfDividendsCommonStock`, `PaymentsOfOrdinaryDividends` |
| `share_repurchases` | Cash flow | period | USD | `PaymentsForRepurchaseOfCommonStock` |

## Ratios (18)

Return on equity and return on assets use the year-end balance unless "average" is asked for.

| Ratio | Name in code | Formula | Shown as |
|---|---|---|---|
| Gross margin | `gross_margin` | `gross_profit / revenue` | percent |
| Operating margin | `operating_margin` | `operating_income / revenue` | percent |
| Net margin | `net_margin` | `net_income / revenue` | percent |
| Return on equity | `roe` | `net_income / shareholders_equity (year-end)` | percent |
| Return on equity (average equity) | `roe_avg` | `net_income / average(shareholders_equity, prior year)` | percent |
| Return on assets | `roa` | `net_income / total_assets (year-end)` | percent |
| Return on assets (average assets) | `roa_avg` | `net_income / average(total_assets, prior year)` | percent |
| Current ratio | `current_ratio` | `current_assets / current_liabilities` | multiple (x) |
| Quick ratio | `quick_ratio` | `(current_assets - inventory) / current_liabilities` | multiple (x) |
| Debt to equity | `debt_to_equity` | `long_term_debt / shareholders_equity` | multiple (x) |
| Interest coverage | `interest_coverage` | `operating_income / interest_expense` | multiple (x) |
| Asset turnover | `asset_turnover` | `revenue / average(total_assets, prior year)` | multiple (x) |
| Free cash flow | `free_cash_flow` | `operating_cash_flow - capex` | US dollars |
| Free cash flow margin | `fcf_margin` | `(operating_cash_flow - capex) / revenue` | percent |
| Effective tax rate | `effective_tax_rate` | `income_tax_expense / pretax_income` | percent |
| Days sales outstanding | `days_sales_outstanding` | `accounts_receivable / revenue x 365` | days |
| Days inventory outstanding | `days_inventory` | `inventory / cost_of_revenue x 365` | days |
| Days payables outstanding | `days_payable` | `accounts_payable / cost_of_revenue x 365` | days |

## Change over time

| Measure | Formula |
|---|---|
| Difference | `end - start` |
| Total growth | `(end - start) / start` |
| Average growth per year (two years or more) | `(end / start) ^ (1 / years) - 1` |
| Change in a ratio | `end % - start %`, in percentage points, before rounding |

## When no figure is given

* Division by zero, or a missing input: the calculation stops with a reason.
* Growth from zero, from a loss, or into a loss: the difference is shown without a percentage.
* Earnings per share across a stock split: refused, because older years keep their pre-split values.
* A figure that does not exist for a sector, such as a bank's gross profit: "not applicable".
* Johnson & Johnson, fiscal 2021 to 2023: shown with a caution, because revenue excludes the business
  separated in 2023 and net income includes it.

Rounding happens only when a number is displayed.

# CMBS Refinance-Risk Screen: BANK 2017-BNK9

**Question:** In this CMBS deal, which loans mature in the next 24 months, and which of them cannot refinance at today's rates and lending standards? How big is the refinance gap?

**Live app:** [cmbs-refi-screen-szaman.streamlit.app](https://cmbs-refi-screen-szaman.streamlit.app/) | **Credit note:** [output/credit_note_BANK2017-BNK9.pdf](output/credit_note_BANK2017-BNK9.pdf)

## Findings (base case, November 2026 remittance)

- 30 non-defeased loans with **$579.5M** of projected balance mature by November 2028, almost all between August and December 2027.
- At a 4.93% 10Y Treasury plus property-type spreads, **8 loans with $222.4M of balance (38%) fail** the refinance test, with a combined gap of **$88.4M**. 3 more loans ($51.9M) are marginal.
- **LTV binds for 6 of the 8 failures.** Income covers debt service at today's rates more often than it supports value, so the cap rate assumption drives the result.
- 2 failures (Park Square and BWI Airport Marriott, $102.4M) are already REO in special servicing. The other 6 ($120.1M) are paying today but cannot refinance at par.
- Stress case (+100 bp rates, -10% NOI, +50 bp cap rates): **12 loans and $340.7M fail**, total gap $133.5M.

## Data

| Item | Value |
|---|---|
| Deal | BANK 2017-BNK9 (conduit, 45 loans at issuance), EDGAR CIK 1721373 |
| Filing | Form ABS-EE filed 2026-11-30, accession 0001888524-26-021446, `exh_102.xml` |
| Rates | FRED DGS10, 4.93% on 2026-12-10 |
| Reconciliation | 40 active notes and $772,455,936.71 scheduled balance, equal to the trustee's 10-D (accession 0001888524-26-021444) to the cent |

Exhibit 102 is the monthly loan tape every public CMBS trust files under Regulation AB II (Schedule AL, Item 2). Each `<assets>` block is a loan; property data sits in a nested `<property>` block. Portfolio loans add one `<assets>` block per property (IDs like `13-001`). Of the 93 blocks in this file, 40 are active loan notes, 6 are loans already paid off or liquidated, and 47 are property sub-rows.

### Fields used (tag names as they appear in the file)

| Field | Exhibit 102 tag | Level |
|---|---|---|
| Loan ID | `assetNumber` | loan |
| Property name / type / state | `propertyName`, `propertyTypeCode`, `propertyState` | property |
| Current actual balance | `reportPeriodEndActualBalanceAmount` | loan |
| Scheduled balance (for reconciliation) | `reportPeriodEndScheduledLoanBalanceAmount` | loan |
| Interest rate | `reportPeriodInterestRatePercentage` | loan |
| Maturity date | `maturityDate` | loan |
| Amortization / IO terms | `originalAmortizationTermNumber`, `originalInterestOnlyTermNumber`, `originalTermLoanNumber`, `paymentTypeCode` | loan |
| Most recent NOI, NCF, debt service | `mostRecentNetOperatingIncomeAmount`, `mostRecentNetCashFlowAmount`, `mostRecentDebtServiceAmount` | property |
| Financial period | `mostRecentFinancialsStartDate`, `mostRecentFinancialsEndDate` | property |
| Most recent DSCR | `mostRecentDebtServiceCoverageNetOperatingIncomePercentage`, `mostRecentDebtServiceCoverageNetCashFlowpercentage` | property |
| Occupancy | `mostRecentPhysicalOccupancyPercentage` | property |
| Payment status | `paymentStatusLoanCode` | loan |
| Special servicing | `mostRecentSpecialServicerTransferDate`, `mostRecentMasterServicerReturnDate`, `workoutStrategyCode` | loan |
| Modification | `modifiedIndicator`, `modificationCode`, `postModificationMaturityDate` | loan |
| Defeasance | `DefeasedStatusCode` | property |
| Split loans | `loanStructureCode` (WL, PP, A1) | loan |

Capitalization in the SEC schema is inconsistent (`DefeasedStatusCode`, `...NetCashFlowpercentage`), so tags are copied exactly. Code values follow the CREFC Investor Reporting Package legends that Schedule AL adopted (see `src/codes.py`). There is no servicer watchlist field in Exhibit 102.

## Method

1. **Balance at maturity.** Amortizing loans roll forward month by month at the note rate using the original level payment. Interest-only loans, and loans 60+ days delinquent (not paying principal), keep their current balance.
2. **New loan terms.** Rate = 10Y Treasury + spread by property type. 30-year amortization (IO available as a toggle).
3. **Max new loan** = lowest of:
   - DSCR test: income / (min DSCR x annual loan constant)
   - Debt yield test: income / min debt yield
   - LTV test: (income / cap rate) x max LTV
4. **Refinance gap** = balance at maturity minus max new loan. **Pass**: no gap. **Marginal**: gap under 10% of balance. **Fail**: gap of 10% or more.
5. **Stress:** +100 bp rates, -10% NOI, +50 bp cap rates.

### How the data caveats are handled

| Issue | Treatment |
|---|---|
| Partial-year NOI (6 or 9 month YTD) | Annualized using the reported financial period dates. Flagged in notes. |
| Stale financials | Flagged if the statement ends more than 15 months before the reporting date. |
| Missing NOI | Result shown as "No data"; never imputed. |
| Defeased loans (6 loans, $65.4M) | Excluded: collateral is Treasuries. |
| Pari passu loans (Park Square, Warwick Mall, Bass Pro portfolio, Colorado Center) | NOI and debt service in the tape cover the whole loan; the balance is only the trust's note. Trust share = trust note's scheduled P&I over the period / reported whole-loan debt service. The whole loan is sized and the trust's pro rata share compared with its note. |
| Split notes in the trust (6 and 6A) | Combined into one loan. |
| Portfolio loans | Parent row used for financials; property type taken from the most common type among its properties. |
| Modified or extended loans | Reported current maturity used. Duane Morris Plaza was extended from Nov 2027 to Nov 2029, so it is outside the window. |

### Assumptions (illustrative, December 2026, all editable in the app)

| Type | Spread | Min DSCR | Min debt yield | Cap rate | Max LTV |
|---|---|---|---|---|---|
| Multifamily | 160 bp | 1.25x | 8.0% | 5.75% | 75% |
| Industrial | 170 bp | 1.25x | 8.0% | 6.00% | 70% |
| Mobile home park | 175 bp | 1.25x | 8.5% | 6.00% | 70% |
| Self storage | 190 bp | 1.30x | 9.0% | 6.25% | 70% |
| Retail | 210 bp | 1.30x | 9.5% | 7.25% | 65% |
| Mixed use | 225 bp | 1.30x | 9.5% | 7.25% | 65% |
| Office | 260 bp | 1.35x | 10.0% | 8.50% | 65% |
| Lodging | 275 bp | 1.40x | 10.5% | 9.00% | 65% |
| Other (ground lease) | 200 bp | 1.25x | 8.0% | 6.00% | 65% |

## Limitations

- Annualizing partial-year NOI distorts seasonal assets such as hotels.
- Pro rata allocation ignores seniority between notes of a split loan.
- Value comes from an assumed cap rate, not an appraisal; LTV binds most often, so results are most sensitive to cap rates.
- The balance projection uses 30/360 interest; loans accrue Actual/360, so true balances differ slightly.
- A screen to prioritize review, not a credit decision. Built from public SEC filings.

## Run it

```bash
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name your.email@example.com"   # EDGAR requires a contact
python src/fetch.py          # optional: re-download Exhibit 102 and DGS10 (raw files are already in data/)
python src/build.py          # parse, reconcile, run base and stress screens -> output/
python src/credit_note.py    # one-page PDF
python src/hand_check.py     # Excel workbook recomputing 5 loans with live formulas
streamlit run app/streamlit_app.py
```

To screen a different deal, change `CIK` and `ACCESSION` in `src/config.py`, update the 10-D reconciliation numbers, and rerun.

## Repository layout

```
src/config.py        deal, filing and paths
src/fetch.py         EDGAR + FRED download (User-Agent, rate limited)
src/parse.py         Exhibit 102 XML -> clean loan table, reconciliation, pari passu share
src/codes.py         Schedule AL / CREFC code lists
src/refi.py          balance at maturity, three sizing tests, gap, flags, stress
src/build.py         runs the pipeline and writes output/
src/credit_note.py   one-page PDF
src/hand_check.py    Excel check of 5 loans
app/streamlit_app.py interactive screen
```

Author: Saeed Zaman, MS Finance, Simon Business School.

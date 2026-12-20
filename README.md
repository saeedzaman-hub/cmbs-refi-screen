# CMBS Refinance-Risk Screen

**Question:** In a CMBS deal, which loans mature in the next 24 months, and which of them cannot refinance at today's rates and lending standards? How big is the refinance gap? And for the loans that cannot refinance: what happens to them next, how much does the trust lose, and which bond classes take the loss?

The screen works on **any public conduit CMBS deal**: pick one of six bundled 2017 to 2018 deals, search any trust on EDGAR and pull its latest loan tape live, or upload an Exhibit 102 file. The deep dive and credit note use BANK 2017-BNK9.

**Live app:** [cmbs-refi-screen-szaman.streamlit.app](https://cmbs-refi-screen-szaman.streamlit.app/) | **Credit note:** [output/credit_note_BANK2017-BNK9.pdf](output/credit_note_BANK2017-BNK9.pdf)

## Findings (base case, November 2026 remittance)

- 30 non-defeased loans with **$579.5M** of projected balance mature by November 2028, almost all between August and December 2027.
- At a 4.93% 10Y Treasury plus property-type spreads, **8 loans with $222.4M of balance (38%) fail** the refinance test, with a combined gap of **$88.4M**. 3 more loans ($51.9M) are marginal.
- **LTV binds for 6 of the 8 failures.** Income covers debt service at today's rates more often than it supports value, so the cap rate assumption drives the result.
- 2 failures (Park Square and BWI Airport Marriott, $102.4M) are already REO in special servicing. The other 6 ($120.1M) are paying today but cannot refinance at par.
- Stress case (+100 bp rates, -10% NOI, +50 bp cap rates): **12 loans and $340.7M fail**, total gap $133.5M.

## Six deals, same assumptions (November 2026 tapes)

| Deal | Active loans | Maturing in 24 months | Fail loans | Fail balance | Fail % of maturing | Refi gap |
|---|---|---|---|---|---|---|
| CSAIL 2017-CX10 | 27 | $456M | 10 | $335M | 74% | $121M |
| Citigroup Commercial Mortgage Trust 2017-P8 | 51 | $786M | 16 | $504M | 64% | $223M |
| BANK 2017-BNK9 | 39 | $579M | 8 | $222M | 38% | $90M |
| Wells Fargo Commercial Mortgage Trust 2017-C42 | 31 | $579M | 8 | $185M | 32% | $104M |
| UBS Commercial Mortgage Trust 2018-C8 | 59 | $719M | 17 | $226M | 31% | $99M |
| JPMDB Commercial Mortgage Securities Trust 2017-C7 | 30 | $620M | 7 | $180M | 29% | $57M |

Office-heavy deals (CSAIL 2017-CX10, Citi 2017-P8) show the largest share of maturing balance that cannot refinance. Refi gap includes Fail and Marginal loans. Same loan appearing in two deals (e.g. General Motors Building, Lakeside Shopping Center) gets the same debt yield in each, a useful consistency check on the pari passu logic.

## Outcomes and bond losses

Failing a refi test is not a loss. Industry data shows more CMBS loans sitting past maturity with the special servicer and fewer clean extensions, so the useful question is what happens next. The screen now carries each loan through to an outcome and a loss, then runs the loss through the deal's actual capital stack.

**BANK 2017-BNK9, base case:**

| Outcome | Loans | Balance | Projected loss |
|---|---|---|---|
| Pays off | 19 | $305.2M | $0 |
| Extends / pays down (marginal) | 3 | $51.9M | $0 |
| Extends / modifies (fails, but value covers the balance) | 4 | $96.8M | $0 |
| Stuck, loss likely (fails, value below the balance) | 2 | $23.3M | $8.3M |
| Liquidation (already REO) | 2 | $102.4M | $66.0M |

- **Projected loss $74.3M (9.6% of the pool).** Classes G, F and E are wiped out and D takes its first dollar of loss. A-S and above are untouched. G has already been written down $7.2M from past losses.
- **Park Square drives most of it.** The office is 40% occupied with NOI down 72% from underwriting; valued on income, the trust's share loses about $50M. Its October 2024 servicer appraisal is much higher, so the value basis matters: using fresh appraisals first, the projected loss drops to $45.6M and only G is wiped out. That range is the honest answer, and the app lets you switch.
- Stress case: $79.6M of loss, same classes hit.

**Six deals, base case:**

| Deal | Projected loss | % of pool | Highest class hit |
|---|---|---|---|
| CSAIL 2017-CX10 | $92M | 15.5% | C |
| Wells Fargo Commercial Mortgage Trust 2017-C42 | $87M | 13.7% | D |
| UBS Commercial Mortgage Trust 2018-C8 | $104M | 12.0% | D-RR |
| Citigroup Commercial Mortgage Trust 2017-P8 | $94M | 9.7% | D |
| BANK 2017-BNK9 | $74M | 9.6% | D |
| JPMDB Commercial Mortgage Securities Trust 2017-C7 | $25M | 2.9% | F-RR |

Class balances come from each deal's November 2026 trustee report (10-D, Exhibit 99.1). For every deal the classes sum to the loan tape's scheduled balance (CSAIL ties once the $58.4M of loan-specific STN classes on The Standard Highline are included).

**How it works**
1. **Value today** = income / cap rate, or the lower of that and a fresh servicer appraisal (dated more than a year after origination). Switchable.
2. **Outcome:** already in foreclosure, REO, bankruptcy, note sale or DPO, or 90+ days late = Liquidation. Pass = Pays off. Marginal = Extends / pays down. Fail with value above the balance = Extends / modifies (the sponsor has equity to protect). Fail with value below the balance = Stuck, loss likely. No usable value = Not modeled (value it by hand).
3. **Loss** = balance at maturity + servicer advances outstanding + 12 months of carry at the note rate, minus the trust's share of value after 8% workout costs.
4. **Waterfall:** loan-specific (rake) classes absorb their own loan's loss first; a vertical risk retention interest takes its pro rata share; the rest is written off from the bottom class up; the senior A classes share pro rata.
5. **Loss drivers** shown for every loan: NOI and occupancy change since underwriting, largest tenant lease ending near maturity (from the tape's tenant fields), special servicing, delinquency, prior extensions.

## Data (BANK 2017-BNK9 deep dive)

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
| Portfolio loans | Issuers use two layouts: a roll-up row plus property sub-rows (BANK, Wells Fargo, Citi), or several `<property>` blocks inside one loan (JPMDB, UBS, CSAIL). Both are read. Defeased or released properties are dropped; if only some remaining properties report income, the loan shows as "Partial data" rather than a false Fail. |
| Blank payment status | Some servicers leave it empty for current loans (CSAIL); treated as current. |
| Matured, unpaid loans | Loans past maturity and still outstanding are kept in the window and flagged. |
| Negative NOI | Supports no new debt (max loan floored at zero). |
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
- Servicers fill some fields differently; review the data checks panel when loading a new deal.
- Outcome rules are rules of thumb, not a default model. Losses are taken at once: no timing, no interest shortfalls, no appraisal reduction effect on interest, no paydown of the seniors before the loss.
- Income value understates lightly leased properties with lease-up upside (see Park Square); compare with the appraisal basis.
- The bond waterfall needs a deal's 10-D class table, on file for the six bundled deals. Deals pulled live from EDGAR get loan outcomes and losses but no waterfall.
- A screen to prioritize review, not a credit decision. Independent analysis of public SEC filings.

## Run it

```bash
pip install -r requirements.txt
export SEC_USER_AGENT="Your Name your.email@example.com"   # EDGAR requires a contact for automated requests
python src/pipeline.py                # BANK 2017-BNK9: parse, reconcile, base and stress screens, outcomes, bond losses -> output/
python src/pipeline.py ubs2018c8      # any bundled deal (slugs in src/deals.py)
python src/pipeline.py compare        # all bundled deals side by side
python src/edgar.py "Benchmark 2018-B3"   # find any trust on EDGAR and download its latest Exhibit 102
python src/credit_note.py          # one-page PDF (BANK 2017-BNK9)
python src/hand_check.py           # Excel workbook recomputing 5 loans with live formulas
streamlit run app/streamlit_app.py
```

**Live EDGAR search in the deployed app** needs the same contact string as a Streamlit secret: in Streamlit Community Cloud, open the app's Settings, then Secrets, and add `SEC_USER_AGENT = "Your Name your.email@example.com"`. Bundled deals and uploads work without it.

To add a bundled deal, save its Exhibit 102 to `data/raw/deals/` and add one entry to `src/deals.py`.

## Repository layout

```
src/config.py        paths and defaults
src/deals.py         bundled deals (CIK, filing, local tape, optional 10-D totals)
src/edgar.py         search any CMBS trust on EDGAR, find its latest ABS-EE and Exhibit 102
src/fetch.py         FRED DGS10 and single-filing download
src/tape_parser.py   any Exhibit 102 XML -> clean loan table, data checks, pari passu share
src/codes.py         Schedule AL / CREFC code lists
src/refi.py          balance at maturity, three sizing tests, gap, flags, stress
src/outcomes.py      likely outcome at maturity, value, exposure, projected loss, loss drivers
src/trustee.py       bond classes from each deal's 10-D trustee report (data/raw/10d)
src/waterfall.py     runs projected losses through the capital stack
src/pipeline.py      runs the pipeline and writes output/
src/credit_note.py   one-page PDF
src/hand_check.py    Excel check of 5 loans
app/streamlit_app.py interactive screen
```

Author: Saeed Zaman, MS Finance, Simon Business School.

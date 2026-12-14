"""Parse an Exhibit 102 CMBS asset data file into clean pandas tables.

Exhibit 102 structure (Reg AB II, Schedule AL Item 2):
  <assetData>
    <assets>                 one block per loan (assetNumber "7")
      loan-level tags ...    balance, rate, maturity, payment status
      <property> ... </property>   property tags: NOI, DSCR, occupancy, type
    </assets>
    <assets>                 portfolio loans add one block per property
      assetNumber "13-001"   with only a <property> section
    </assets>

Tag names below are copied from the filing itself. Capitalization is not
consistent in the SEC schema (e.g. DefeasedStatusCode), so do not "fix" them.
"""
import re

import numpy as np
import pandas as pd
from lxml import etree

from codes import PAYMENT_STATUS, PROPERTY_TYPE, DEFEASANCE, LIQUIDATION, WORKOUT, MODIFICATION, LOAN_STRUCTURE, PAYMENT_TYPE
from config import RAW_XML, PROCESSED_DIR, TEND_LOAN_COUNT, TEND_ENDING_SCHEDULED_BALANCE

NS = "{http://www.sec.gov/edgar/document/absee/cmbs/assetdata}"

DATE_COLS = [
    "reportingPeriodEndDate", "originationDate", "maturityDate", "firstLoanPaymentDueDate",
    "paidThroughDate", "p_mostRecentFinancialsStartDate", "p_mostRecentFinancialsEndDate",
    "mostRecentSpecialServicerTransferDate", "mostRecentMasterServicerReturnDate",
    "lastModificationDate", "postModificationMaturityDate", "p_mostRecentValuationDate",
    "p_valuationSecuritizationDate",
]
NUM_COLS = [
    "originalLoanAmount", "originalTermLoanNumber", "originalAmortizationTermNumber",
    "originalInterestOnlyTermNumber", "reportPeriodInterestRatePercentage",
    "reportPeriodEndActualBalanceAmount", "reportPeriodEndScheduledLoanBalanceAmount",
    "reportPeriodBeginningScheduleLoanBalanceAmount", "totalScheduledPrincipalInterestDueAmount",
    "scheduledPrincipalAmount", "NumberProperties", "NumberPropertiesSecuritization",
    "p_mostRecentNetOperatingIncomeAmount", "p_mostRecentNetCashFlowAmount",
    "p_mostRecentDebtServiceAmount", "p_mostRecentDebtServiceCoverageNetOperatingIncomePercentage",
    "p_mostRecentDebtServiceCoverageNetCashFlowpercentage", "p_mostRecentPhysicalOccupancyPercentage",
    "p_physicalOccupancySecuritizationPercentage", "p_netOperatingIncomeSecuritizationAmount",
    "p_netCashFlowFlowSecuritizationAmount", "p_debtServiceCoverageNetOperatingIncomeSecuritizationPercentage",
    "p_valuationSecuritizationAmount", "p_mostRecentValuationAmount",
    "p_netRentableSquareFeetNumber", "p_unitsBedsRoomsNumber",
]


def read_assets(path=RAW_XML) -> pd.DataFrame:
    """One row per <assets> block. Property tags get a 'p_' prefix."""
    root = etree.parse(str(path)).getroot()
    rows = []
    for a in root.iter(NS + "assets"):
        row = {}
        for child in a:
            tag = child.tag.replace(NS, "")
            if tag == "property":
                for p in child:
                    row["p_" + p.tag.replace(NS, "")] = p.text
            else:
                row[tag] = child.text
        rows.append(row)
    df = pd.DataFrame(rows)
    for c in DATE_COLS:
        if c in df:
            df[c] = pd.to_datetime(df[c], format="%m-%d-%Y", errors="coerce")
    for c in NUM_COLS:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def split_loans_properties(df: pd.DataFrame):
    """Loan rows have IDs like '7' or '6A'; property sub-rows look like '13-001'."""
    is_prop_row = df["assetNumber"].str.contains("-", regex=False)
    loans = df[~is_prop_row].copy()
    props = df[is_prop_row].copy()
    props["parent_loan"] = props["assetNumber"].str.split("-").str[0]
    return loans, props


def months_between(start, end):
    return (end.dt.year - start.dt.year) * 12 + (end.dt.month - start.dt.month)


FIXES = {"Bwi": "BWI", "Linq": "LINQ", "Mhp": "MHP", "Aaa": "AAA", "Dentalworks": "DentalWorks",
         "Lowes": "Lowe's", " - Oxnard, Ca": ", Oxnard CA", " - Las Vegas": ", Las Vegas", "Hq": "HQ", " At ": " at "}


def display_name(name):
    if not isinstance(name, str):
        return name
    out = name.title() if name.isupper() else name
    for k, v in FIXES.items():
        out = out.replace(k, v)
    return out


def clean_loans(loans: pd.DataFrame, props: pd.DataFrame) -> pd.DataFrame:
    """Return the loan table used by the refi screen. Keeps every reported note row."""
    out = pd.DataFrame({
        "loan_id": loans["assetNumber"],
        "property_name": loans["p_propertyName"].map(display_name),
        "property_type_code": loans.get("p_propertyTypeCode"),
        "city": loans.get("p_propertyCity"),
        "state": loans.get("p_propertyState"),
        "loan_structure": loans["loanStructureCode"],
        "num_properties": loans["NumberProperties"],
        "originator": loans["originatorName"],
        "origination_date": loans["originationDate"],
        "maturity_date": loans["maturityDate"],
        "original_term_months": loans["originalTermLoanNumber"],
        "amort_term_months": loans["originalAmortizationTermNumber"],
        "io_term_months": loans["originalInterestOnlyTermNumber"],
        "payment_type_code": loans["paymentTypeCode"],
        "first_payment_date": loans["firstLoanPaymentDueDate"],
        "original_balance": loans["originalLoanAmount"],
        "current_balance": loans["reportPeriodEndActualBalanceAmount"],
        "scheduled_balance": loans["reportPeriodEndScheduledLoanBalanceAmount"],
        "rate": loans["reportPeriodInterestRatePercentage"],
        "monthly_pi_due": loans["totalScheduledPrincipalInterestDueAmount"],
        "paid_through": loans["paidThroughDate"],
        "payment_status_code": loans["paymentStatusLoanCode"],
        "defeased_code": loans.get("p_DefeasedStatusCode"),
        "liquidation_code": loans.get("liquidationPrepaymentCode"),
        "modified": loans["modifiedIndicator"].eq("true"),
        "modification_code": loans.get("modificationCode"),
        "post_mod_maturity": loans.get("postModificationMaturityDate"),
        "ss_transfer_date": loans.get("mostRecentSpecialServicerTransferDate"),
        "ss_return_date": loans.get("mostRecentMasterServicerReturnDate"),
        "workout_code": loans.get("workoutStrategyCode"),
        "fin_start": loans["p_mostRecentFinancialsStartDate"],
        "fin_end": loans["p_mostRecentFinancialsEndDate"],
        "noi_period": loans["p_mostRecentNetOperatingIncomeAmount"],
        "ncf_period": loans["p_mostRecentNetCashFlowAmount"],
        "ds_period": loans["p_mostRecentDebtServiceAmount"],
        "dscr_noi_reported": loans["p_mostRecentDebtServiceCoverageNetOperatingIncomePercentage"],
        "dscr_ncf_reported": loans["p_mostRecentDebtServiceCoverageNetCashFlowpercentage"],
        "occupancy": loans["p_mostRecentPhysicalOccupancyPercentage"],
        "occupancy_at_issuance": loans["p_physicalOccupancySecuritizationPercentage"],
        "uw_noi": loans["p_netOperatingIncomeSecuritizationAmount"],
        "uw_ncf": loans["p_netCashFlowFlowSecuritizationAmount"],
        "uw_dscr_noi": loans["p_debtServiceCoverageNetOperatingIncomeSecuritizationPercentage"],
        "value_at_issuance": loans["p_valuationSecuritizationAmount"],
        "latest_appraisal": loans.get("p_mostRecentValuationAmount"),
        "latest_appraisal_date": loans.get("p_mostRecentValuationDate"),
        "reporting_date": loans["reportingPeriodEndDate"],
    }).reset_index(drop=True)

    # Portfolio loans: the parent row may lack a property type. Use the most common
    # type among its property sub-rows.
    for i, r in out.iterrows():
        if pd.isna(r["property_type_code"]):
            kids = props.loc[props["parent_loan"] == r["loan_id"], "p_propertyTypeCode"].dropna()
            if len(kids):
                out.at[i, "property_type_code"] = kids.mode().iloc[0]
                out.at[i, "state"] = "Various"

    out["property_type"] = out["property_type_code"].map(PROPERTY_TYPE).fillna(out["property_type_code"])
    out["payment_status"] = out["payment_status_code"].map(PAYMENT_STATUS)
    out["defeasance"] = out["defeased_code"].map(DEFEASANCE)
    out["liquidation"] = out["liquidation_code"].map(LIQUIDATION)
    out["workout"] = out["workout_code"].map(WORKOUT)
    out["modification"] = out["modification_code"].map(MODIFICATION)
    out["structure"] = out["loan_structure"].map(LOAN_STRUCTURE)
    out["payment_type"] = out["payment_type_code"].map(PAYMENT_TYPE)

    out["active"] = out["current_balance"].fillna(0) > 0
    out["is_defeased"] = out["defeased_code"].eq("F") | out["property_name"].str.lower().eq("defeased")
    # Specially serviced now = transferred and not yet returned to the master servicer
    out["in_special_servicing"] = out["ss_transfer_date"].notna() & (
        out["ss_return_date"].isna() | (out["ss_return_date"] < out["ss_transfer_date"])
    )
    out["original_maturity"] = [
        (fp + pd.DateOffset(months=int(t) - 1)) if pd.notna(fp) and pd.notna(t) else pd.NaT
        for fp, t in zip(out["first_payment_date"], out["original_term_months"])
    ]
    out["maturity_extended"] = out["maturity_date"] > out["original_maturity"] + pd.Timedelta(days=31)
    # Length of the most recent financial period, e.g. 6 for a 1/1 to 6/30 statement
    out["fin_months"] = ((out["fin_end"] - out["fin_start"]).dt.days / 30.4375).round()
    return out


def combine_split_notes(loans: pd.DataFrame) -> pd.DataFrame:
    """Notes like '6' and '6A' are pieces of the same mortgage loan held in this trust.
    Sum their balances and payments into one loan row for underwriting."""
    df = loans.copy()
    df["parent_id"] = df["loan_id"].str.extract(r"^(\d+)")[0]
    sum_cols = ["original_balance", "current_balance", "scheduled_balance", "monthly_pi_due"]
    agg = {c: "first" for c in df.columns if c not in sum_cols + ["loan_id", "parent_id"]}
    agg.update({c: "sum" for c in sum_cols})
    agg["loan_id"] = lambda s: " + ".join(s)
    combined = df.groupby("parent_id", sort=False).agg(agg).reset_index(drop=True)
    return combined


def estimate_trust_share(loans: pd.DataFrame) -> pd.DataFrame:
    """For pari passu loans the reported NOI and debt service cover the WHOLE loan,
    but the balance is only the trust's note. Estimate the trust's share as
    (trust's scheduled P&I over the financial period) / (reported whole-loan debt service).
    Whole loans should come out close to 1.0; small differences are day-count noise."""
    df = loans.copy()
    trust_ds = df["monthly_pi_due"] * df["fin_months"]
    ratio = df["ds_period"] / trust_ds
    share = (1 / ratio).where(ratio.notna() & (ratio > 0))
    share = share.where((share - 1).abs() > 0.05, 1.0)  # within 5% of 1: treat as whole loan
    share = share.clip(upper=1.0)
    df["trust_share"] = share
    df["whole_loan_balance_est"] = df["current_balance"] / df["trust_share"]
    return df


def reconcile(loans: pd.DataFrame) -> dict:
    active = loans[loans["active"]]
    res = {
        "tape_active_note_rows": int(len(active)),
        "tape_actual_balance": float(active["current_balance"].sum()),
        "tape_scheduled_balance": float(active["scheduled_balance"].sum()),
        "trustee_10d_loan_count": TEND_LOAN_COUNT,
        "trustee_10d_scheduled_balance": TEND_ENDING_SCHEDULED_BALANCE,
    }
    res["count_matches"] = res["tape_active_note_rows"] == TEND_LOAN_COUNT
    res["scheduled_balance_diff"] = round(res["tape_scheduled_balance"] - TEND_ENDING_SCHEDULED_BALANCE, 2)
    res["actual_minus_scheduled"] = round(res["tape_actual_balance"] - res["tape_scheduled_balance"], 2)
    return res


def build(path=RAW_XML):
    raw = read_assets(path)
    loans_raw, props = split_loans_properties(raw)
    loans = clean_loans(loans_raw, props)
    recon = reconcile(loans)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    loans.to_csv(PROCESSED_DIR / "loans_all_notes.csv", index=False)
    props.to_csv(PROCESSED_DIR / "property_rows.csv", index=False)
    return loans, props, recon


if __name__ == "__main__":
    loans, props, recon = build()
    print(f"<assets> blocks: {len(loans) + len(props)} | loan/note rows: {len(loans)} | property sub-rows: {len(props)}")
    for k, v in recon.items():
        print(f"  {k}: {v:,.2f}" if isinstance(v, float) else f"  {k}: {v}")

"""Parse any CMBS Exhibit 102 asset data file into a clean loan table.

Exhibit 102 (Reg AB II, Schedule AL Item 2) is the same schema for every public
CMBS deal, but issuers lay out portfolio loans in two ways:

  Style A (e.g. BANK, Wells Fargo, Citi):
    <assets> assetNumber "13"      loan tags + one <property> with roll-up financials
    <assets> assetNumber "13-001"  one block per property, property tags only

  Style B (e.g. JPMDB, UBS, CSAIL):
    <assets> assetNumber "9"       loan tags + one <property> per property

Both are handled. Tag names are copied from the filings; capitalization in the
SEC schema is not consistent (e.g. DefeasedStatusCode), so do not "fix" them.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd
from lxml import etree

from codes import (PAYMENT_STATUS, PROPERTY_TYPE, DEFEASANCE, LIQUIDATION, WORKOUT,
                   MODIFICATION, LOAN_STRUCTURE, PAYMENT_TYPE)

NS = "{http://www.sec.gov/edgar/document/absee/cmbs/assetdata}"

LOAN_DATES = ["reportingPeriodEndDate", "originationDate", "maturityDate", "firstLoanPaymentDueDate",
              "paidThroughDate", "mostRecentSpecialServicerTransferDate", "mostRecentMasterServicerReturnDate",
              "lastModificationDate", "postModificationMaturityDate"]
LOAN_NUMS = ["originalLoanAmount", "originalTermLoanNumber", "originalAmortizationTermNumber",
             "originalInterestOnlyTermNumber", "reportPeriodInterestRatePercentage",
             "reportPeriodEndActualBalanceAmount", "reportPeriodEndScheduledLoanBalanceAmount",
             "reportPeriodBeginningScheduleLoanBalanceAmount", "totalScheduledPrincipalInterestDueAmount",
             "scheduledPrincipalAmount", "unscheduledPrincipalCollectedAmount", "NumberProperties",
             "NumberPropertiesSecuritization", "totalPrincipalInterestAdvancedOutstandingAmount",
             "totalTaxesInsuranceAdvancesOutstandingAmount", "otherExpensesAdvancedOutstandingAmount"]
LOAN_TEXT = ["assetNumber", "originatorName", "loanStructureCode", "paymentTypeCode", "paymentStatusLoanCode",
             "liquidationPrepaymentCode", "modifiedIndicator", "modificationCode", "workoutStrategyCode"]
PROP_DATES = ["mostRecentFinancialsStartDate", "mostRecentFinancialsEndDate", "mostRecentValuationDate",
              "leaseExpirationLargestTenantDate"]
PROP_NUMS = ["mostRecentNetOperatingIncomeAmount", "mostRecentNetCashFlowAmount", "mostRecentDebtServiceAmount",
             "mostRecentPhysicalOccupancyPercentage", "physicalOccupancySecuritizationPercentage",
             "netOperatingIncomeSecuritizationAmount", "netCashFlowFlowSecuritizationAmount",
             "valuationSecuritizationAmount", "mostRecentValuationAmount",
             "mostRecentDebtServiceCoverageNetOperatingIncomePercentage",
             "debtServiceCoverageNetOperatingIncomeSecuritizationPercentage"]
PROP_TEXT = ["propertyName", "propertyCity", "propertyState", "propertyTypeCode", "DefeasedStatusCode",
             "propertyStatusCode", "largestTenant"]


def _source(path_or_bytes):
    if isinstance(path_or_bytes, (bytes, bytearray)):
        return io.BytesIO(path_or_bytes)
    return str(path_or_bytes)


def read_tape(path_or_bytes):
    """Return (loan_rows, property_rows). Property rows carry the parent loan ID and
    whether they sat inside the loan's own block ('inline') or in a sub-row ('subrow')."""
    root = etree.parse(_source(path_or_bytes)).getroot()
    loans, props = [], []
    for a in root.iter(NS + "assets"):
        aid = (a.findtext(NS + "assetNumber") or "").strip()
        is_sub = "-" in aid
        parent = aid.split("-")[0]
        row = {}
        for child in a:
            tag = child.tag.replace(NS, "")
            if tag == "property":
                p = {c.tag.replace(NS, ""): c.text for c in child}
                p.update(loan_id=parent, prop_id=aid, source="subrow" if is_sub else "inline")
                props.append(p)
            else:
                row[tag] = child.text
        if not is_sub:
            loans.append(row)

    L = pd.DataFrame(loans).reindex(columns=sorted(set(LOAN_DATES + LOAN_NUMS + LOAN_TEXT) | set(pd.DataFrame(loans).columns)))
    for c in LOAN_DATES:
        L[c] = pd.to_datetime(L[c], format="%m-%d-%Y", errors="coerce")
    for c in LOAN_NUMS:
        L[c] = pd.to_numeric(L[c], errors="coerce")
    P = pd.DataFrame(props)
    P = P.reindex(columns=sorted(set(PROP_DATES + PROP_NUMS + PROP_TEXT + ["loan_id", "prop_id", "source"]) | set(P.columns)))
    for c in PROP_DATES:
        P[c] = pd.to_datetime(P[c], format="%m-%d-%Y", errors="coerce")
    for c in PROP_NUMS:
        P[c] = pd.to_numeric(P[c], errors="coerce")
    # Annualize each property's income and debt service over its own statement period
    months = ((P["mostRecentFinancialsEndDate"] - P["mostRecentFinancialsStartDate"]).dt.days / 30.4375).round()
    P["fin_months"] = months.where(months > 0)
    for src, dst in [("mostRecentNetOperatingIncomeAmount", "noi_annual"),
                     ("mostRecentNetCashFlowAmount", "ncf_annual"),
                     ("mostRecentDebtServiceAmount", "ds_annual")]:
        P[dst] = P[src] * 12 / P["fin_months"]
    return L, P


FIXES = {"Bwi": "BWI", "Linq": "LINQ", "Mhp": "MHP", "Aaa": "AAA", "Dentalworks": "DentalWorks",
         "Lowes": "Lowe's", " - Oxnard, Ca": ", Oxnard CA", " - Las Vegas": ", Las Vegas", "Hq": "HQ",
         " At ": " at ", " Of ": " of ", " And ": " and ", "Llc": "LLC", "U-Haul": "U-Haul"}


def display_name(name):
    if not isinstance(name, str):
        return name
    out = name.title() if name.isupper() else name
    for k, v in FIXES.items():
        out = out.replace(k, v)
    return out


def _mode(s):
    s = s.dropna()
    return s.mode().iloc[0] if len(s) else np.nan


def summarize_properties(P: pd.DataFrame) -> pd.DataFrame:
    """One row of collateral data per loan. Uses the loan's own roll-up property when it
    has one with income; otherwise aggregates its individual properties."""
    out = []
    for loan_id, g in P.groupby("loan_id", sort=False):
        inline = g[g["source"] == "inline"]
        sub = g[g["source"] == "subrow"]
        has_inc = lambda d: d["mostRecentNetOperatingIncomeAmount"].notna().any()
        if len(inline) == 1 and (has_inc(inline) or sub.empty):
            use, rollup = inline, True
        elif len(inline) > 1:
            use, rollup = inline, False
        elif len(sub):
            use, rollup = sub, False
        else:
            use, rollup = inline, True
        head = inline.iloc[0] if len(inline) else g.iloc[0]
        n = len(use)
        name = head["propertyName"]
        if not rollup and n > 1 and isinstance(name, str) and name.lower() != "defeased":
            name = f"{display_name(name)} + {n - 1} more"
        # Type and state: a roll-up row may leave them blank, so look at every property
        pool = use if use["propertyTypeCode"].notna().any() else g
        states = pool["propertyState"].dropna().unique()
        weights = pool["valuationSecuritizationAmount"].fillna(0) + 1
        ptype = (pool.assign(w=weights).groupby("propertyTypeCode")["w"].sum().idxmax()
                 if pool["propertyTypeCode"].notna().any() else np.nan)
        defe = use["DefeasedStatusCode"].dropna()
        if len(defe) and (defe == "F").all():
            dcode = "F"
        elif (defe == "F").any():
            dcode = "P"
        else:
            dcode = _mode(defe) if len(defe) else np.nan
        # Properties defeased (3) or released (4) no longer back the loan
        live = use[~use["propertyStatusCode"].astype(str).isin(["3", "4"])] if n > 1 else use
        with_inc = live[live["noi_annual"].notna()]
        sumna = lambda c: use[c].sum(min_count=1)
        out.append({
            "loan_id": loan_id,
            "property_name": display_name(name),
            "property_type_code": ptype,
            "city": head["propertyCity"] if len(g) == 1 else "Various",
            "state": states[0] if len(states) == 1 else ("Various" if len(states) else head["propertyState"]),
            "num_properties_reported": max(len(live), 1),
            "props_with_financials": len(with_inc),
            "defeased_code": dcode,
            "fin_start": _mode(use["mostRecentFinancialsStartDate"]),
            "fin_end": use["mostRecentFinancialsEndDate"].max(),
            "fin_months": _mode(use["fin_months"]),
            "noi_period": with_inc["mostRecentNetOperatingIncomeAmount"].sum() if len(with_inc) else np.nan,
            "noi_annual": with_inc["noi_annual"].sum() if len(with_inc) else np.nan,
            "ncf_annual": with_inc["ncf_annual"].sum(min_count=1) if len(with_inc) else np.nan,
            "ds_annual": with_inc["ds_annual"].sum(min_count=1) if len(with_inc) else np.nan,
            "occupancy": use["mostRecentPhysicalOccupancyPercentage"].mean(),
            "occupancy_at_issuance": use["physicalOccupancySecuritizationPercentage"].mean(),
            "uw_noi": sumna("netOperatingIncomeSecuritizationAmount"),
            "uw_ncf": sumna("netCashFlowFlowSecuritizationAmount"),
            "value_at_issuance": sumna("valuationSecuritizationAmount"),
            "latest_appraisal": sumna("mostRecentValuationAmount"),
            "latest_appraisal_date": use["mostRecentValuationDate"].max(),
            # Largest tenant only means something for a single property
            "largest_tenant": head["largestTenant"] if len(use) == 1 else np.nan,
            "largest_tenant_lease_exp": use["leaseExpirationLargestTenantDate"].iloc[0] if len(use) == 1 else pd.NaT,
            "dscr_noi_reported": head["mostRecentDebtServiceCoverageNetOperatingIncomePercentage"] if rollup else np.nan,
        })
    return pd.DataFrame(out)


def clean_loans(L: pd.DataFrame, P: pd.DataFrame) -> pd.DataFrame:
    loans = pd.DataFrame({
        "loan_id": L["assetNumber"].str.strip(),
        "loan_structure": L["loanStructureCode"],
        "num_properties": L["NumberProperties"],
        "originator": L["originatorName"],
        "origination_date": L["originationDate"],
        "maturity_date": L["maturityDate"],
        "original_term_months": L["originalTermLoanNumber"],
        "amort_term_months": L["originalAmortizationTermNumber"],
        "io_term_months": L["originalInterestOnlyTermNumber"],
        "payment_type_code": L["paymentTypeCode"],
        "first_payment_date": L["firstLoanPaymentDueDate"],
        "original_balance": L["originalLoanAmount"],
        "current_balance": L["reportPeriodEndActualBalanceAmount"],
        "scheduled_balance": L["reportPeriodEndScheduledLoanBalanceAmount"],
        "beginning_scheduled_balance": L["reportPeriodBeginningScheduleLoanBalanceAmount"],
        "scheduled_principal": L["scheduledPrincipalAmount"],
        "unscheduled_principal": L["unscheduledPrincipalCollectedAmount"],
        "rate": L["reportPeriodInterestRatePercentage"],
        "monthly_pi_due": L["totalScheduledPrincipalInterestDueAmount"],
        "paid_through": L["paidThroughDate"],
        "payment_status_code": L["paymentStatusLoanCode"].str.strip(),
        "liquidation_code": L["liquidationPrepaymentCode"],
        "modified": L["modifiedIndicator"].astype(str).str.lower().eq("true"),
        "modification_code": L["modificationCode"],
        "post_mod_maturity": L["postModificationMaturityDate"],
        "ss_transfer_date": L["mostRecentSpecialServicerTransferDate"],
        "ss_return_date": L["mostRecentMasterServicerReturnDate"],
        "workout_code": L["workoutStrategyCode"],
        "reporting_date": L["reportingPeriodEndDate"],
        "advances_outstanding": L[["totalPrincipalInterestAdvancedOutstandingAmount",
                                   "totalTaxesInsuranceAdvancesOutstandingAmount",
                                   "otherExpensesAdvancedOutstandingAmount"]].sum(axis=1, min_count=1),
    })
    df = loans.merge(summarize_properties(P), on="loan_id", how="left")

    df["property_type"] = df["property_type_code"].map(PROPERTY_TYPE).fillna(df["property_type_code"])
    df["payment_status"] = df["payment_status_code"].map(PAYMENT_STATUS)
    df["defeasance"] = df["defeased_code"].map(DEFEASANCE)
    df["liquidation"] = df["liquidation_code"].map(LIQUIDATION)
    df["workout"] = df["workout_code"].map(WORKOUT)
    df["modification"] = df["modification_code"].map(MODIFICATION)
    df["structure"] = df["loan_structure"].map(LOAN_STRUCTURE)
    df["payment_type"] = df["payment_type_code"].map(PAYMENT_TYPE)

    df["active"] = df["current_balance"].fillna(0) > 0
    # Some servicers leave payment status blank for current loans (e.g. CSAIL)
    df["payment_status_blank"] = df["active"] & df["payment_status_code"].isna()
    df.loc[df["payment_status_blank"], "payment_status_code"] = "0"
    df["payment_status"] = df["payment_status_code"].map(PAYMENT_STATUS)
    df["is_defeased"] = df["defeased_code"].eq("F") | df["property_name"].astype(str).str.lower().eq("defeased")
    df["in_special_servicing"] = df["ss_transfer_date"].notna() & (
        df["ss_return_date"].isna() | (df["ss_return_date"] < df["ss_transfer_date"]))
    df["original_maturity"] = [
        (fp + pd.DateOffset(months=int(t) - 1)) if pd.notna(fp) and pd.notna(t) else pd.NaT
        for fp, t in zip(df["first_payment_date"], df["original_term_months"])]
    df["maturity_extended"] = df["maturity_date"] > df["original_maturity"] + pd.Timedelta(days=31)
    return df


def combine_split_notes(loans: pd.DataFrame) -> pd.DataFrame:
    """Notes like '6' and '6A' are pieces of the same mortgage loan held in this trust.
    Sum their balances and payments into one loan row for underwriting."""
    df = loans.copy()
    df["parent_id"] = df["loan_id"].str.extract(r"^(\d+)")[0].fillna(df["loan_id"])
    sum_cols = ["original_balance", "current_balance", "scheduled_balance", "monthly_pi_due",
                "beginning_scheduled_balance", "scheduled_principal", "unscheduled_principal",
                "advances_outstanding"]
    agg = {c: "first" for c in df.columns if c not in sum_cols + ["loan_id", "parent_id"]}
    agg.update({c: "sum" for c in sum_cols})
    agg["loan_id"] = lambda s: " + ".join(s)
    agg["active"] = "max"
    return df.groupby("parent_id", sort=False).agg(agg).reset_index(drop=True)


def estimate_trust_share(loans: pd.DataFrame) -> pd.DataFrame:
    """Pari passu loans report NOI and debt service for the WHOLE loan while the balance
    is only the trust's note. Trust share = trust's annual scheduled P&I / reported
    whole-loan annual debt service. Whole loans come out close to 1.0."""
    df = loans.copy()
    ratio = df["ds_annual"] / (df["monthly_pi_due"] * 12)
    share = (1 / ratio).where(ratio.notna() & (ratio > 0))
    share = share.where((share - 1).abs() > 0.05, 1.0).clip(upper=1.0)
    # Under 1% is not a real pari passu share: usually a debt service figure for a stub period
    share = share.where(share >= 0.01)
    df["trust_share"] = share
    df["whole_loan_balance_est"] = df["current_balance"] / df["trust_share"]
    return df


def reconcile(loans: pd.DataFrame, trustee: dict | None = None) -> dict:
    """Checks that need nothing but the tape, plus a 10-D comparison when provided."""
    a = loans[loans["active"]]
    roll = (a["beginning_scheduled_balance"] - a["scheduled_principal"].fillna(0)
            - a["unscheduled_principal"].fillna(0) - a["scheduled_balance"])
    res = {
        "loan_blocks": int(len(loans)),
        "active_notes": int(len(a)),
        "paid_off_or_liquidated": int((~loans["active"]).sum()),
        "actual_balance": float(a["current_balance"].sum()),
        "scheduled_balance": float(a["scheduled_balance"].sum()),
        "balance_roll_breaks": int((roll.abs() > 1).sum()),
        "defeased_loans": int(a["is_defeased"].sum()),
        "defeased_balance": float(a.loc[a["is_defeased"], "current_balance"].sum()),
        "reporting_date": a["reporting_date"].max(),
    }
    if trustee:
        res["trustee_loan_count"] = trustee["loan_count"]
        res["trustee_scheduled_balance"] = trustee["ending_scheduled_balance"]
        res["count_matches"] = res["active_notes"] == trustee["loan_count"]
        res["balance_diff_vs_trustee"] = round(res["scheduled_balance"] - trustee["ending_scheduled_balance"], 2)
    return res


def build_loan_table(path_or_bytes, trustee: dict | None = None):
    L, P = read_tape(path_or_bytes)
    notes = clean_loans(L, P)
    recon = reconcile(notes, trustee)
    loans = estimate_trust_share(combine_split_notes(notes))
    act = loans[loans["active"]]
    recon["loans_after_combining_notes"] = int(len(act))
    recon["split_notes_combined"] = int(len(notes[notes["active"]]) - len(act))
    recon["missing_income"] = int((act["noi_annual"].isna() & ~act["is_defeased"]).sum())
    return loans, notes, P, recon


if __name__ == "__main__":
    import sys
    from deals import DEALS
    for d in DEALS.values():
        loans, notes, P, r = build_loan_table(d["path"], d.get("trustee"))
        print(f"{d['name']:<40} notes {r['active_notes']:>3}  ${r['scheduled_balance'] / 1e6:,.1f}M  "
              f"roll breaks {r['balance_roll_breaks']}  missing NOI {r['missing_income']}  "
              f"defeased {r['defeased_loans']}" + (f"  vs 10-D diff {r['balance_diff_vs_trustee']}" if d.get('trustee') else ""))

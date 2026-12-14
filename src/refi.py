"""Refinance test for loans maturing inside the screening window.

For each loan:
  1. Project the balance at maturity (IO loans: unchanged).
  2. Price a new loan at 10Y Treasury + spread by property type.
  3. Max new loan = min(DSCR test, debt yield test, LTV test). Record which binds.
  4. Refinance gap = balance at maturity - max new loan.
  5. Flag: Pass (no gap), Marginal (gap under 10% of balance), Fail.

Pari passu loans: reported NOI covers the whole mortgage loan, while the trust holds
only one note. We size the whole loan and allocate pro rata by the trust's share.
"""
from copy import deepcopy

import numpy as np
import pandas as pd

from codes import SERIOUSLY_DELINQUENT
from config import WINDOW_MONTHS

# Illustrative December 2026 lending terms. These are assumptions, not market quotes:
# change them in the app or here.
DEFAULT_TERMS = {
    #       spread  min DSCR  min debt yield  cap rate  max LTV
    "MF": dict(spread=0.0160, dscr=1.25, debt_yield=0.080, cap_rate=0.0575, ltv=0.75),
    "IN": dict(spread=0.0170, dscr=1.25, debt_yield=0.080, cap_rate=0.0600, ltv=0.70),
    "MH": dict(spread=0.0175, dscr=1.25, debt_yield=0.085, cap_rate=0.0600, ltv=0.70),
    "SS": dict(spread=0.0190, dscr=1.30, debt_yield=0.090, cap_rate=0.0625, ltv=0.70),
    "RT": dict(spread=0.0210, dscr=1.30, debt_yield=0.095, cap_rate=0.0725, ltv=0.65),
    "MU": dict(spread=0.0225, dscr=1.30, debt_yield=0.095, cap_rate=0.0725, ltv=0.65),
    "OF": dict(spread=0.0260, dscr=1.35, debt_yield=0.100, cap_rate=0.0850, ltv=0.65),
    "LO": dict(spread=0.0275, dscr=1.40, debt_yield=0.105, cap_rate=0.0900, ltv=0.65),
    "98": dict(spread=0.0200, dscr=1.25, debt_yield=0.080, cap_rate=0.0600, ltv=0.65),
}
TYPE_LABELS = {"MF": "Multifamily", "IN": "Industrial", "MH": "Mobile Home Park", "SS": "Self Storage",
               "RT": "Retail", "MU": "Mixed Use", "OF": "Office", "LO": "Lodging", "98": "Other (ground lease)"}

DEFAULT_ASSUMPTIONS = {
    "treasury_10y": 0.0493,     # FRED DGS10, 2026-12-10
    "amort_years": 30,          # 0 means interest only
    "income_basis": "NOI",      # "NOI" or "NCF"
    "marginal_band": 0.10,      # gap under 10% of balance = Marginal
    "window_months": WINDOW_MONTHS,
    "stale_months": 15,         # financials older than this at the reporting date are stale
    "terms": DEFAULT_TERMS,
}

STRESS = {"rate_bp": 100, "noi_pct": -0.10, "cap_bp": 50}


def annual_constant(rate: float, amort_years: int) -> float:
    """Annual debt service per $1 of loan."""
    if amort_years == 0:
        return rate
    r, n = rate / 12, amort_years * 12
    return 12 * r / (1 - (1 + r) ** -n)


def months_between(a: pd.Timestamp, b: pd.Timestamp) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month)


def balance_at_maturity(row) -> float:
    """Roll the current balance forward to maturity on the loan's own schedule.
    Interest-only loans and seriously delinquent loans (no payments coming in)
    keep their current balance."""
    bal = row["current_balance"]
    if pd.isna(bal) or pd.isna(row["maturity_date"]) or pd.isna(row["paid_through"]):
        return bal
    if row["payment_status_code"] in SERIOUSLY_DELINQUENT:
        return bal
    io = row["io_term_months"] if pd.notna(row["io_term_months"]) else 0
    amort = row["amort_term_months"]
    if pd.isna(amort) or amort == 0 or io >= row["original_term_months"]:
        return bal  # full-term IO

    r = row["rate"] / 12
    # Level payment set on the original balance and amortization term
    pmt = row["original_balance"] * r / (1 - (1 + r) ** -amort)
    first = row["first_payment_date"]
    start = row["paid_through"]
    n_remaining = max(0, months_between(start, row["maturity_date"]))
    for k in range(1, n_remaining + 1):
        pay_no = months_between(first, start + pd.DateOffset(months=k)) + 1
        if pay_no > io:
            bal -= pmt - bal * r
    return max(bal, 0.0)


def prepare(loans: pd.DataFrame) -> pd.DataFrame:
    """Static fields that do not depend on assumptions."""
    df = loans[loans["active"]].copy()
    df["balance_at_maturity"] = df.apply(balance_at_maturity, axis=1)
    asof = df["reporting_date"].max()
    df["months_to_maturity"] = df["maturity_date"].apply(lambda d: months_between(asof, d))
    df["fin_age_months"] = df["fin_end"].apply(lambda d: months_between(d, asof) if pd.notna(d) else np.nan)
    df["annualized"] = df["fin_months"] < 12
    df["partial_financials"] = (df["num_properties_reported"].fillna(1) > 1) & (
        df["props_with_financials"].fillna(0) < df["num_properties_reported"].fillna(1)) & ~df["is_defeased"]
    return df


def run_screen(df: pd.DataFrame, a: dict = None, stress: dict = None) -> pd.DataFrame:
    a = deepcopy(a or DEFAULT_ASSUMPTIONS)
    stress = stress or {"rate_bp": 0, "noi_pct": 0.0, "cap_bp": 0}
    out = df.copy()

    income = out["noi_annual"] if a["income_basis"] == "NOI" else out["ncf_annual"]
    income = income * (1 + stress["noi_pct"])
    out["income_used"] = income
    # Loans already past maturity and still outstanding count as in the window
    out["in_window"] = out["months_to_maturity"] <= a["window_months"]

    terms = out["property_type_code"].map(lambda c: a["terms"].get(c, a["terms"]["98"]))
    out["new_rate"] = a["treasury_10y"] + terms.map(lambda t: t["spread"]) + stress["rate_bp"] / 10000
    out["req_dscr"] = terms.map(lambda t: t["dscr"])
    out["min_debt_yield"] = terms.map(lambda t: t["debt_yield"])
    out["cap_rate"] = terms.map(lambda t: t["cap_rate"]) + stress["cap_bp"] / 10000
    out["max_ltv"] = terms.map(lambda t: t["ltv"])
    out["loan_constant"] = out["new_rate"].map(lambda r: annual_constant(r, a["amort_years"]))

    # Size the whole mortgage loan, then take the trust's pro rata share
    share = out["trust_share"].fillna(1.0)
    out["max_loan_dscr"] = income / (out["req_dscr"] * out["loan_constant"]) * share
    out["max_loan_dy"] = income / out["min_debt_yield"] * share
    out["implied_value"] = income / out["cap_rate"]
    out["max_loan_ltv"] = out["implied_value"] * out["max_ltv"] * share
    tests = out[["max_loan_dscr", "max_loan_dy", "max_loan_ltv"]]
    out["max_new_loan"] = tests.min(axis=1, skipna=False).clip(lower=0)  # negative income supports no debt
    has_data = tests.notna().all(axis=1)
    out["binding_constraint"] = None
    out.loc[has_data, "binding_constraint"] = tests[has_data].idxmin(axis=1).map(
        {"max_loan_dscr": "DSCR", "max_loan_dy": "Debt yield", "max_loan_ltv": "LTV"})

    bal = out["balance_at_maturity"]
    out["refi_gap"] = bal - out["max_new_loan"]
    out["gap_pct"] = out["refi_gap"] / bal
    whole_bal = bal / share
    out["maturity_debt_yield"] = income / whole_bal
    out["maturity_dscr_new_terms"] = income / (whole_bal * out["loan_constant"])
    out["maturity_ltv"] = whole_bal / out["implied_value"]

    def flag(r):
        if r["is_defeased"]:
            return "Excluded: defeased"
        if pd.isna(r["refi_gap"]):
            return "No data"
        if r.get("partial_financials", False):
            return "Partial data"
        if r["refi_gap"] <= 0:
            return "Pass"
        if r["gap_pct"] < a["marginal_band"]:
            return "Marginal"
        return "Fail"

    out["test_result"] = out.apply(flag, axis=1)
    # Loans maturing after the window are tested for information but not counted
    out["result"] = out["test_result"].where(
        out["in_window"] | out["is_defeased"], "Outside window")
    out["refi_gap"] = out["refi_gap"].where(~out["is_defeased"])

    # Data-quality notes an analyst would want next to each result
    def notes(r):
        n = []
        if r["is_defeased"]:
            return "Defeased: collateral is Treasuries, no refi risk"
        if r["annualized"] and pd.notna(r["fin_months"]):
            n.append(f"NOI annualized from {int(r['fin_months'])} months")
        if pd.notna(r["fin_age_months"]) and r["fin_age_months"] > a["stale_months"]:
            n.append(f"financials {int(r['fin_age_months'])} months old")
        if r.get("partial_financials", False):
            n.append(f"financials for only {int(r['props_with_financials'])} of {int(r['num_properties_reported'])} properties")
        if r["months_to_maturity"] < 0:
            n.append(f"already past maturity ({r['maturity_date']:%b %Y})")
        if pd.notna(r["income_used"]) and r["income_used"] <= 0:
            n.append("negative income")
        if r["trust_share"] < 0.999:
            n.append(f"pari passu, trust holds ~{r['trust_share']:.0%} of loan")
        if r["payment_status_code"] not in ("0", None) and pd.notna(r["payment_status_code"]):
            n.append(str(r["payment_status"]).lower())
        if r["in_special_servicing"]:
            n.append("in special servicing" + (f" ({str(r['workout']).lower()})" if pd.notna(r["workout"]) else ""))
        if r["maturity_extended"]:
            n.append(f"maturity extended from {r['original_maturity']:%b %Y}")
        elif r["modified"]:
            n.append("modified" + (f" ({str(r['modification']).lower()})" if pd.notna(r["modification"]) else ""))
        if pd.notna(r["occupancy"]) and r["occupancy"] < 0.80:
            n.append(f"occupancy {r['occupancy']:.0%}")
        return "; ".join(n)

    out["notes"] = out.apply(notes, axis=1)
    return out


def summarize(res: pd.DataFrame) -> dict:
    w = res[res["in_window"] & ~res["is_defeased"]]
    fails = w[w["result"] == "Fail"]
    marg = w[w["result"] == "Marginal"]
    return {
        "loans_in_window": int(len(w)),
        "balance_in_window": float(w["balance_at_maturity"].sum()),
        "fail_count": int(len(fails)),
        "fail_balance": float(fails["balance_at_maturity"].sum()),
        "fail_gap": float(fails["refi_gap"].sum()),
        "marginal_count": int(len(marg)),
        "marginal_balance": float(marg["balance_at_maturity"].sum()),
        "total_gap": float(w.loc[w["result"].isin(["Fail", "Marginal"]), "refi_gap"].sum()),
        "partial_count": int((w["result"] == "Partial data").sum()),
        "no_data_count": int((w["result"] == "No data").sum()),
        "matured_count": int((w["months_to_maturity"] < 0).sum()),
        "binding_mix": w.loc[w["result"].isin(["Fail", "Marginal"]), "binding_constraint"].value_counts().to_dict(),
        "binding_mix_all": w["binding_constraint"].value_counts().to_dict(),
    }

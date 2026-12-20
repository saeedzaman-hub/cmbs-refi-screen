"""From "can this loan refinance?" to "what happens to it, and what does the trust lose?"

For each loan maturing in the window, after the refinance test in refi.py:

  1. Value today = income / cap rate. If the servicer has a fresh appraisal (dated more than a
     year after origination, which usually means a special servicing reappraisal), use the
     lower of the two by default (switchable).
  2. Exposure at resolution = balance at maturity + advances already outstanding + carry
     (months of unpaid interest the servicer advances while the loan is worked out).
  3. Recovery = trust's share of value x (1 - liquidation and workout costs).
  4. Loss if resolved = max(0, exposure - recovery).

Loans already in foreclosure, REO or similar are included even if they mature after the window.

Outcome, in this order:
  Liquidation          already in foreclosure, REO, bankruptcy, note sale or DPO, or 90+ days late
  Pays off             passes the refi test
  Extends / pays down  marginal: a small paydown or short extension closes the gap
  Extends / modifies   fails the refi test, but value still covers the balance: the sponsor has
                       equity to protect, so the servicer extends and the trust is repaid later
  Stuck, loss likely   fails the refi test and value is below the balance: the loan sits past
                       maturity with the special servicer and is resolved at a loss
  Not modeled          no usable value (negative or missing income, no fresh appraisal), or
                       financials for only some properties in a portfolio: value it by hand

These are rules of thumb, not a default model. They are meant to be read and argued with.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

OUTCOME_DEFAULTS = {
    "liq_cost": 0.08,          # sale costs, special servicer fees, legal: share of value
    "carry_months": 12,        # months of interest advanced before a workout loan is resolved
    "value_method": "lower",   # "lower": lower of income value and a fresh servicer appraisal
                               # "appraisal": fresh appraisal first, else income value
                               # "income": income / cap rate only
    "rollover_months": 12,     # flag largest tenant leases ending within this many months after maturity
}

LIQUIDATION_WORKOUTS = {"2", "3", "5", "6", "7"}   # foreclosure, bankruptcy, note sale, DPO, REO
LIQUIDATION_STATUS = {"3", "6"}                    # 90+ days delinquent
ROLLOVER_TYPES = {"OF", "RT", "IN", "MU"}           # tenant-driven property types

OUTCOME_ORDER = ["Pays off", "Extends / pays down", "Extends / modifies", "Stuck, loss likely",
                 "Liquidation", "Not modeled"]


def _value(r, o):
    """Whole-property value and where it came from."""
    inc_val = r["income_used"] / r["cap_rate"] if pd.notna(r["income_used"]) and r["income_used"] > 0 else np.nan
    appr, appr_date = r.get("latest_appraisal"), r.get("latest_appraisal_date")
    fresh = (o["value_method"] != "income" and pd.notna(appr) and pd.notna(appr_date)
             and pd.notna(r["origination_date"]) and appr_date > r["origination_date"] + pd.DateOffset(months=12))
    if fresh and (o["value_method"] == "appraisal" or pd.isna(inc_val) or appr < inc_val):
        return appr, f"servicer appraisal {appr_date:%b %Y}"
    if pd.notna(inc_val):
        return inc_val, "income / cap rate"
    return np.nan, "no value basis"


def _drivers(r, o):
    d = []
    if pd.notna(r.get("uw_noi")) and r["uw_noi"] > 0 and pd.notna(r["noi_annual"]):
        chg = r["noi_annual"] / r["uw_noi"] - 1
        if abs(chg) >= 0.10:
            d.append(f"NOI {chg:+.0%} vs underwriting")
    if pd.notna(r.get("occupancy")) and pd.notna(r.get("occupancy_at_issuance")):
        chg = r["occupancy"] - r["occupancy_at_issuance"]
        if chg <= -0.10:
            d.append(f"occupancy down {abs(chg):.0%} pts to {r['occupancy']:.0%}")
    exp = r.get("largest_tenant_lease_exp")
    if (r["property_type_code"] in ROLLOVER_TYPES and pd.notna(exp) and pd.notna(r["maturity_date"])
            and exp <= r["maturity_date"] + pd.DateOffset(months=o["rollover_months"])):
        who = r.get("largest_tenant")
        who = who.title() if isinstance(who, str) and who.isupper() else who
        d.append(f"largest tenant{f' ({who})' if isinstance(who, str) else ''} lease ends {exp:%b %Y}")
    if r["in_special_servicing"]:
        d.append("with special servicer")
    if r["payment_status_code"] not in ("0", "A", "B", None) and pd.notna(r["payment_status_code"]):
        d.append(str(r["payment_status"]).lower())
    if r["maturity_extended"]:
        d.append("maturity already extended")
    if r["months_to_maturity"] < 0:
        d.append("past maturity")
    return "; ".join(d)


def project_outcomes(res: pd.DataFrame, o: dict | None = None) -> pd.DataFrame:
    """res: output of refi.run_screen. Returns loans in the window with outcome and loss columns."""
    o = dict(OUTCOME_DEFAULTS, **(o or {}))
    # Loans already headed for liquidation count wherever their maturity falls
    liq = res["workout_code"].isin(LIQUIDATION_WORKOUTS) | res["payment_status_code"].isin(LIQUIDATION_STATUS)
    w = res[(res["in_window"] | liq) & ~res["is_defeased"]].copy()
    share = w["trust_share"].fillna(1.0)
    vals = w.apply(lambda r: _value(r, o), axis=1, result_type="expand")
    w["value_whole"], w["value_basis"] = vals[0], vals[1]
    w["value_trust"] = w["value_whole"].fillna(0) * share
    w["carry"] = w["balance_at_maturity"] * w["rate"] * o["carry_months"] / 12
    w["advances"] = w.get("advances_outstanding", pd.Series(0, index=w.index)).fillna(0)
    w["exposure"] = w["balance_at_maturity"] + w["advances"] + w["carry"]
    w["recovery"] = w["value_trust"] * (1 - o["liq_cost"])
    w["loss_if_resolved"] = (w["exposure"] - w["recovery"]).clip(lower=0).clip(upper=w["exposure"])
    w["value_ltv"] = w["balance_at_maturity"] / w["value_trust"].replace(0, np.nan)

    def outcome(r):
        t = r["test_result"]
        if pd.isna(r["value_whole"]) and t not in ("Pass", "Marginal"):
            return "Not modeled"   # no income and no fresh appraisal: needs a manual value
        if r["workout_code"] in LIQUIDATION_WORKOUTS or r["payment_status_code"] in LIQUIDATION_STATUS:
            return "Liquidation"
        if t == "Pass":
            return "Pays off"
        if t == "Marginal":
            return "Extends / pays down"
        if t == "Fail":
            # Equity left in the property: the sponsor has a reason to extend and pay down
            return "Extends / modifies" if r["value_trust"] >= r["balance_at_maturity"] else "Stuck, loss likely"
        return "Not modeled"

    w["outcome"] = w.apply(outcome, axis=1)
    loses = w["outcome"].isin(["Stuck, loss likely", "Liquidation"])
    w["projected_loss"] = w["loss_if_resolved"].where(loses, 0.0)
    w["loss_severity"] = w["projected_loss"] / w["balance_at_maturity"]
    w["drivers"] = w.apply(lambda r: _drivers(r, o), axis=1)
    return w


def outcome_summary(w: pd.DataFrame) -> pd.DataFrame:
    g = w.groupby("outcome").agg(loans=("loan_id", "size"), balance=("balance_at_maturity", "sum"),
                                 projected_loss=("projected_loss", "sum"))
    g = g.reindex([x for x in OUTCOME_ORDER if x in g.index])
    g["share_of_balance"] = g["balance"] / g["balance"].sum()
    return g.reset_index()

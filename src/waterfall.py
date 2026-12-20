"""Push projected loan losses through the deal's capital stack.

Rules (standard for 2017-2018 conduits; check each deal's pooling and servicing agreement):
  * Losses on a loan with its own loan-specific ("rake") classes hit those first.
  * A vertical risk retention interest (VRR / RR Interest) takes its pro rata share of every loss.
  * The rest is written off from the bottom up: the unrated class first, then each class above it.
  * The senior A classes share any loss that reaches them pro rata.

Simplifications: losses are taken at once (no timing), interest shortfalls and appraisal
reduction effects on interest are ignored, and principal paydowns before the loss are ignored.
"""
from __future__ import annotations

import pandas as pd

# Loan-specific classes and the loan they belong to (CSAIL 2017-CX10: STN = The Standard Highline)
RAKE_LOANS = {"csail2017cx10": {"STN-": "7"}}


def _parent(loan_id: str) -> str:
    return str(loan_id).split(" ")[0].rstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def run_waterfall(classes: pd.DataFrame, loan_losses: pd.DataFrame, slug: str | None = None):
    """classes: trustee.class_table(). loan_losses: rows with loan_id and projected_loss.
    Returns (class table with losses, summary dict)."""
    t = classes.copy()
    t["projected_loss"] = 0.0
    rakes = RAKE_LOANS.get(slug, {})

    # 1. Loan-specific classes absorb their own loan's loss first
    pool_loss = 0.0
    for _, r in loan_losses.iterrows():
        loss = float(r["projected_loss"] or 0)
        for prefix, loan in rakes.items():
            if _parent(r["loan_id"]) == loan and loss > 0:
                rk = t[(t["kind"] == "rake") & t["cls"].str.startswith(prefix)].sort_values("order", ascending=False)
                for i, c in rk.iterrows():
                    take = min(loss, c["current"] - t.at[i, "projected_loss"])
                    t.at[i, "projected_loss"] += take
                    loss -= take
        pool_loss += loss

    pool = t[t["kind"].isin(["senior", "sub", "vrr"])]
    pool_bal = pool["current"].sum()
    vrr_bal = pool.loc[pool["kind"] == "vrr", "current"].sum()
    vrr_share = vrr_bal / pool_bal if pool_bal else 0.0

    # 2. Vertical interest: pro rata
    vrr_loss = min(pool_loss * vrr_share, vrr_bal)
    for i in t.index[t["kind"] == "vrr"]:
        t.at[i, "projected_loss"] = vrr_loss * t.at[i, "current"] / vrr_bal
    horizontal = pool_loss - vrr_loss

    # 3. Bottom up through the subordinate classes
    for i in t[t["kind"] == "sub"].sort_values("order", ascending=False).index:
        take = min(horizontal, t.at[i, "current"])
        t.at[i, "projected_loss"] = take
        horizontal -= take
    # 4. Seniors pro rata
    sen = t["kind"] == "senior"
    sen_bal = t.loc[sen, "current"].sum()
    if horizontal > 0 and sen_bal > 0:
        t.loc[sen, "projected_loss"] = (horizontal * t.loc[sen, "current"] / sen_bal).clip(upper=t.loc[sen, "current"])

    t["balance_after"] = t["current"] - t["projected_loss"]
    t["pct_written_down"] = (t["projected_loss"] / t["current"]).where(t["current"] > 0)
    # Write-downs already taken: subordinate classes get no principal until the seniors are
    # repaid, so a drop below original balance is past losses
    t["writedowns_to_date"] = (t["original"] - t["current"]).where(t["kind"] == "sub", 0.0).clip(lower=0)

    # Credit support: horizontal classes below each class / horizontal total
    hz = t[t["kind"].isin(["senior", "sub"])].sort_values("order")
    hz_now, hz_after = hz["current"].sum(), hz["balance_after"].sum()
    for i in hz.index:
        below = hz[(hz["order"] > hz.at[i, "order"]) & (hz["kind"] == "sub")]
        if hz.at[i, "kind"] == "senior":
            below = hz[hz["kind"] == "sub"]
        t.at[i, "support_now"] = below["current"].sum() / hz_now if hz_now else None
        t.at[i, "support_after"] = below["balance_after"].sum() / hz_after if hz_after else None
        # Pool loss the deal can take before this class loses its first dollar
        t.at[i, "pool_loss_to_first_hit"] = below["current"].sum() / (1 - vrr_share) if vrr_share < 1 else None

    first_hit = t[(t["kind"].isin(["senior", "sub"])) & (t["projected_loss"] > 0)].sort_values("order")
    wiped = t[(t["kind"] == "sub") & (t["balance_after"] <= 0.5) & (t["current"] > 0)]
    summary = {
        "pool_balance": float(pool_bal),
        "total_projected_loss": float(t["projected_loss"].sum()),
        "pool_loss": float(pool_loss),
        "rake_loss": float(t.loc[t["kind"] == "rake", "projected_loss"].sum()),
        "loss_pct_of_pool": float(pool_loss / pool_bal) if pool_bal else 0.0,
        "vrr_share": float(vrr_share),
        "highest_class_hit": first_hit.iloc[0]["cls"] if len(first_hit) else None,
        "classes_wiped_out": wiped["cls"].tolist(),
    }
    return t, summary

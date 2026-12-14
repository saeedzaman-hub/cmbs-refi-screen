"""Run the pipeline for one deal (default BANK 2017-BNK9) or compare all bundled deals."""
import json
import sys

import pandas as pd

from config import PROCESSED_DIR, OUTPUT_DIR
from deals import DEALS
from fetch import latest_dgs10
from tape_parser import build_loan_table
from refi import DEFAULT_ASSUMPTIONS, STRESS, prepare, run_screen, summarize

DEFAULT_DEAL = "bank2017bnk9"


def load_screen_input(source=None, trustee=None):
    """source: a bundled deal slug, a file path, or raw XML bytes."""
    if source is None or (isinstance(source, str) and source in DEALS):
        d = DEALS[source or DEFAULT_DEAL]
        source, trustee = d["path"], d.get("trustee")
    loans, notes, props, recon = build_loan_table(source, trustee)
    return prepare(loans), recon


def compare_deals(assumptions=None, stress=None, deals=None):
    rows = []
    for slug, d in (deals or DEALS).items():
        df, recon = load_screen_input(slug)
        s = summarize(run_screen(df, assumptions, stress))
        rows.append({
            "Deal": d["name"], "Active loans": recon["loans_after_combining_notes"],
            "Pool balance": recon["actual_balance"], "Defeased": recon["defeased_balance"],
            "Loans in window": s["loans_in_window"], "Balance in window": s["balance_in_window"],
            "Fail loans": s["fail_count"], "Fail balance": s["fail_balance"],
            "Fail % of window": s["fail_balance"] / s["balance_in_window"] if s["balance_in_window"] else None,
            "Marginal loans": s["marginal_count"], "Total gap": s["total_gap"],
            "Mostly binds": max(s["binding_mix"], key=s["binding_mix"].get) if s["binding_mix"] else "",
        })
    return pd.DataFrame(rows)


def main(slug=DEFAULT_DEAL):
    df, recon = load_screen_input(slug)
    date, ty = latest_dgs10()
    a = dict(DEFAULT_ASSUMPTIONS, treasury_10y=ty)
    base = run_screen(df, a)
    stressed = run_screen(df, a, STRESS)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED_DIR / f"loans_clean_{slug}.csv", index=False)
    base.to_csv(OUTPUT_DIR / f"refi_results_base_{slug}.csv", index=False)
    stressed.to_csv(OUTPUT_DIR / f"refi_results_stress_{slug}.csv", index=False)
    summary = {"deal": DEALS[slug]["name"], "treasury_10y_date": date, "treasury_10y": ty,
               "reconciliation": recon, "base": summarize(base), "stress": summarize(stressed)}
    (OUTPUT_DIR / f"summary_{slug}.json").write_text(json.dumps(summary, indent=2, default=str))
    return base, stressed, summary


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    if len(sys.argv) > 1 and sys.argv[1] == "compare":
        _, ty = latest_dgs10()
        print(compare_deals(dict(DEFAULT_ASSUMPTIONS, treasury_10y=ty)).to_string())
    else:
        base, stressed, summary = main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DEAL)
        print(json.dumps(summary, indent=2, default=str))

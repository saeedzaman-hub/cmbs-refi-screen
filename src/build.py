"""Run the full pipeline: parse the tape, run base and stress screens, write CSVs."""
import json

import pandas as pd

from config import PROCESSED_DIR, OUTPUT_DIR, DEAL_NAME
from fetch import latest_dgs10
from parse import build as parse_tape, combine_split_notes, estimate_trust_share
from refi import DEFAULT_ASSUMPTIONS, STRESS, prepare, run_screen, summarize


def load_screen_input():
    loans, props, recon = parse_tape()
    loans = combine_split_notes(loans)
    loans = estimate_trust_share(loans)
    return prepare(loans), recon


def main():
    df, recon = load_screen_input()
    date, ty = latest_dgs10()
    a = dict(DEFAULT_ASSUMPTIONS, treasury_10y=ty)

    base = run_screen(df, a)
    stressed = run_screen(df, a, STRESS)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED_DIR / "loans_clean.csv", index=False)
    base.to_csv(OUTPUT_DIR / "refi_results_base.csv", index=False)
    stressed.to_csv(OUTPUT_DIR / "refi_results_stress.csv", index=False)

    summary = {"deal": DEAL_NAME, "treasury_10y_date": date, "treasury_10y": ty,
               "reconciliation": recon, "base": summarize(base), "stress": summarize(stressed)}
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return base, stressed, summary


if __name__ == "__main__":
    base, stressed, summary = main()
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    cols = ["loan_id", "property_name", "property_type_code", "balance_at_maturity", "maturity_date",
            "income_used", "trust_share", "max_loan_dscr", "max_loan_dy", "max_loan_ltv",
            "binding_constraint", "refi_gap", "gap_pct", "result", "notes"]
    print(base[cols].to_string())
    print(json.dumps(summary, indent=2, default=str))

"""CMBS Refinance-Risk Screen: Streamlit app.

Run locally:  streamlit run app/streamlit_app.py
"""
import sys
from copy import deepcopy
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from build import load_screen_input  # noqa: E402
from config import DEAL_NAME, ACCESSION, CIK, edgar_url  # noqa: E402
from fetch import latest_dgs10  # noqa: E402
from refi import DEFAULT_ASSUMPTIONS, STRESS, TYPE_LABELS, run_screen, summarize  # noqa: E402

st.set_page_config(page_title="CMBS Refi-Risk Screen", layout="wide")

COLORS = {"Pass": "#2E7D32", "Marginal": "#F9A825", "Fail": "#C62828",
          "No data": "#9E9E9E", "Excluded: defeased": "#90A4AE", "Outside window": "#B0BEC5"}


@st.cache_data
def load():
    df, recon = load_screen_input()
    return df, recon


def money(x, d=1):
    return f"${x / 1e6:,.{d}f}M"


df, recon = load()
ty_date, ty = latest_dgs10()
asof = df["reporting_date"].max()

# ---------------- Sidebar: assumptions ----------------
st.sidebar.header("Assumptions")
st.sidebar.caption("All inputs are the analyst's assumptions, not market quotes.")
a = deepcopy(DEFAULT_ASSUMPTIONS)
a["treasury_10y"] = st.sidebar.number_input(
    f"10Y Treasury (FRED DGS10, {ty_date})", value=round(ty * 100, 2), step=0.05, format="%.2f") / 100
amort_choice = st.sidebar.radio("New loan amortization", ["30-year", "Interest only"], horizontal=True)
a["amort_years"] = 30 if amort_choice == "30-year" else 0
a["income_basis"] = st.sidebar.radio("Size on", ["NOI", "NCF"], horizontal=True,
                                     help="NCF deducts reserves and leasing costs, so it is more conservative.")
a["marginal_band"] = st.sidebar.slider("Marginal band (gap as % of balance)", 0, 25, 10) / 100
a["window_months"] = st.sidebar.slider("Maturity window (months)", 6, 48, 24, step=6)

st.sidebar.subheader("Stress")
stress_on = st.sidebar.toggle("Apply stress case", value=False)
c1, c2, c3 = st.sidebar.columns(3)
rate_bp = c1.number_input("Rate +bp", value=STRESS["rate_bp"], step=25)
noi_pct = c2.number_input("NOI %", value=int(STRESS["noi_pct"] * 100), step=5)
cap_bp = c3.number_input("Cap +bp", value=STRESS["cap_bp"], step=25)
stress = {"rate_bp": rate_bp, "noi_pct": noi_pct / 100, "cap_bp": cap_bp} if stress_on else None

st.sidebar.subheader("Terms by property type")
terms_df = pd.DataFrame(a["terms"]).T
terms_df.insert(0, "type", terms_df.index.map(TYPE_LABELS))
show = terms_df.copy()
for c in ["spread", "debt_yield", "cap_rate", "ltv"]:
    show[c] = (show[c] * 100).round(2)
edited = st.sidebar.data_editor(
    show, width="stretch", disabled=["type"],
    column_config={
        "spread": st.column_config.NumberColumn("Spread %", format="%.2f"),
        "dscr": st.column_config.NumberColumn("Min DSCR", format="%.2fx"),
        "debt_yield": st.column_config.NumberColumn("Min DY %", format="%.1f"),
        "cap_rate": st.column_config.NumberColumn("Cap %", format="%.2f"),
        "ltv": st.column_config.NumberColumn("Max LTV %", format="%.0f"),
    })
for code, row in edited.iterrows():
    a["terms"][code] = dict(spread=row["spread"] / 100, dscr=row["dscr"], debt_yield=row["debt_yield"] / 100,
                            cap_rate=row["cap_rate"] / 100, ltv=row["ltv"] / 100)

res = run_screen(df, a, stress)
s = summarize(res)

# ---------------- Header ----------------
st.title(f"CMBS Refinance-Risk Screen: {DEAL_NAME}")
st.markdown(
    f"Which loans mature in the next {a['window_months']} months, and which cannot refinance at today's rates "
    f"and lending standards? Source: SEC EDGAR Form ABS-EE, Exhibit 102 "
    f"([filing {ACCESSION}]({edgar_url()})), reporting period ending {asof:%b %d, %Y}."
    + ("  \n**Stress case on:** " + f"rates +{rate_bp} bp, NOI {noi_pct:+d}%, cap rates +{cap_bp} bp." if stress_on else ""))

k = st.columns(5)
k[0].metric("Loans in window", s["loans_in_window"], help="Excludes defeased loans")
k[1].metric("Balance at maturity", money(s["balance_in_window"]))
k[2].metric("Fail", f"{s['fail_count']} loans", money(s["fail_balance"]) + " balance", delta_color="off")
k[3].metric("Marginal", f"{s['marginal_count']} loans", money(s["marginal_balance"]) + " balance", delta_color="off")
k[4].metric("Total refinance gap", money(s["total_gap"]),
            help="Sum of positive gaps: new equity needed to refinance at par")

# ---------------- Charts ----------------
left, right = st.columns([3, 2])
with left:
    st.subheader("Maturity wall")
    wall = res[~res["is_defeased"]].copy()
    wall["year"] = wall["maturity_date"].dt.year.astype(str)
    wall["status"] = wall["test_result"]
    defe = res[res["is_defeased"]].assign(year=lambda d: d["maturity_date"].dt.year.astype(str),
                                         status="Excluded: defeased")
    wall = pd.concat([wall, defe])
    g = wall.groupby(["year", "status"], as_index=False)["balance_at_maturity"].sum()
    g["Balance ($M)"] = g["balance_at_maturity"] / 1e6
    fig = px.bar(g, x="year", y="Balance ($M)", color="status", color_discrete_map=COLORS,
                 category_orders={"status": ["Fail", "Marginal", "Pass", "No data", "Excluded: defeased"]})
    fig.update_layout(height=360, legend_title=None, xaxis_title="Maturity year", margin=dict(t=10))
    st.plotly_chart(fig, width="stretch")
    st.caption("Bars show projected balance at maturity for every loan, colored by its refi test result. "
               "Loans after the window are tested for reference only.")
with right:
    st.subheader("Which test binds?")
    w = res[res["in_window"] & ~res["is_defeased"] & res["binding_constraint"].notna()]
    b = w.groupby(["binding_constraint", "result"], as_index=False)["balance_at_maturity"].sum()
    b["Balance ($M)"] = b["balance_at_maturity"] / 1e6
    fig2 = px.bar(b, x="binding_constraint", y="Balance ($M)", color="result", color_discrete_map=COLORS)
    fig2.update_layout(height=360, legend_title=None, xaxis_title="Binding constraint", margin=dict(t=10))
    st.plotly_chart(fig2, width="stretch")

# ---------------- Flagged loans ----------------
st.subheader("Flagged loans")
flag = res[res["result"].isin(["Fail", "Marginal"])].sort_values("refi_gap", ascending=False)
if flag.empty:
    st.success("No loans fail or are marginal under these assumptions.")
for _, r in flag.iterrows():
    icon = "🔴" if r["result"] == "Fail" else "🟡"
    st.markdown(
        f"{icon} **{r['property_name']}** (loan {r['loan_id']}, {r['property_type']}, {r['state']}): "
        f"{money(r['balance_at_maturity'])} due {r['maturity_date']:%b %Y}, max new loan "
        f"{money(r['max_new_loan'])}, gap **{money(r['refi_gap'])} ({r['gap_pct']:.0%})**. "
        f"Debt yield at maturity {r['maturity_debt_yield']:.1%}, {r['binding_constraint']} binds."
        + (f" _{r['notes']}_" if r["notes"] else ""))

# ---------------- Results table ----------------
st.subheader("Refinance test results")
only_window = st.checkbox("Show only loans in the window", value=True)
tbl = res if not only_window else res[res["in_window"] & ~res["is_defeased"]]
cols = {
    "loan_id": "Loan", "property_name": "Property", "property_type": "Type", "state": "State",
    "maturity_date": "Maturity", "current_balance": "Current bal", "balance_at_maturity": "Bal at maturity",
    "income_used": f"{a['income_basis']} (annual, whole loan)", "trust_share": "Trust share",
    "maturity_debt_yield": "DY at maturity", "maturity_dscr_new_terms": "DSCR at new terms",
    "maturity_ltv": "LTV at maturity", "new_rate": "New rate", "max_loan_dscr": "Max: DSCR",
    "max_loan_dy": "Max: DY", "max_loan_ltv": "Max: LTV", "max_new_loan": "Max new loan",
    "binding_constraint": "Binds", "refi_gap": "Gap", "gap_pct": "Gap %", "result": "Result",
    "payment_status": "Payment status", "notes": "Notes",
}
view = tbl[list(cols)].rename(columns=cols).sort_values("Gap", ascending=False)
st.dataframe(
    view, width="stretch", hide_index=True, height=520,
    column_config={
        "Maturity": st.column_config.DateColumn(format="MMM YYYY"),
        **{c: st.column_config.NumberColumn(format="dollar") for c in
           ["Current bal", "Bal at maturity", cols["income_used"], "Max: DSCR", "Max: DY", "Max: LTV",
            "Max new loan", "Gap"]},
        **{c: st.column_config.NumberColumn(format="percent") for c in
           ["Trust share", "DY at maturity", "LTV at maturity", "New rate", "Gap %"]},
        "DSCR at new terms": st.column_config.NumberColumn(format="%.2fx"),
    })
st.download_button("Download results (CSV)", res.to_csv(index=False), "refi_results.csv", "text/csv")

# ---------------- Method and data notes ----------------
with st.expander("Data reconciliation"):
    st.markdown(
        f"- Exhibit 102 has 93 `<assets>` blocks: {recon['tape_active_note_rows']} active loan notes, "
        f"6 loans already paid off or liquidated, and 47 property sub-rows for portfolio loans.\n"
        f"- Active notes: **{recon['tape_active_note_rows']}** vs trustee 10-D: **{recon['trustee_10d_loan_count']}**.\n"
        f"- Scheduled balance: **${recon['tape_scheduled_balance']:,.2f}** vs 10-D ending balance "
        f"**${recon['trustee_10d_scheduled_balance']:,.2f}** (difference ${recon['scheduled_balance_diff']:,.2f}).\n"
        f"- Actual balance is ${recon['actual_minus_scheduled']:,.0f} higher than scheduled because two "
        f"delinquent loans are not paying down principal.\n"
        f"- Notes 6 and 6A are two pieces of the same Colorado Center loan and are combined for the test.")
with st.expander("Method"):
    st.markdown("""
1. **Balance at maturity.** Amortizing loans roll forward at the note rate using the original level payment.
   Interest-only loans and loans 60+ days delinquent keep their current balance.
2. **New loan terms.** Rate = 10Y Treasury + spread by property type; 30-year amortization or IO.
3. **Max new loan** is the lowest of three tests on annualized income:
   DSCR (income / (min DSCR x loan constant)), debt yield (income / min debt yield),
   and LTV (income / cap rate x max LTV).
4. **Pari passu loans.** Reported NOI and debt service cover the whole mortgage loan, while the trust holds one note.
   The trust share is estimated as the trust note's scheduled P&I divided by reported whole-loan debt service,
   the whole loan is sized, and the trust's pro rata share is compared to its note balance.
5. **Gap** = balance at maturity minus max new loan. Pass if no gap, Marginal if the gap is under the band,
   Fail otherwise.
""")
with st.expander("Limitations"):
    st.markdown("""
- Most recent NOI is often a 6 or 9 month year-to-date figure. It is annualized, which overstates or understates
  seasonal assets such as hotels.
- Lowe's Oxnard is a ground lease, so a cap rate on ground rent is a rough proxy for value.
- Cap rates, spreads and sizing limits are assumptions. LTV binds most often, so the result is most sensitive to cap rates.
- Pro rata allocation ignores seniority within split loans (A notes are senior to B notes).
- Defeased loans are excluded because their collateral is Treasuries.
- No servicer watchlist field exists in Exhibit 102. Special servicing status uses the transfer and return dates.
- Not investment advice. Built from public SEC filings for educational purposes.
""")
st.caption("Built by Saeed Zaman. Data: SEC EDGAR (Form ABS-EE, Exhibit 102), FRED (DGS10).")

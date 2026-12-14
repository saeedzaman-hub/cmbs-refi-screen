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

from pipeline import compare_deals, load_screen_input  # noqa: E402
from deals import DEALS  # noqa: E402
from fetch import latest_dgs10  # noqa: E402
from refi import DEFAULT_ASSUMPTIONS, STRESS, TYPE_LABELS, run_screen, summarize  # noqa: E402

st.set_page_config(page_title="CMBS Refi-Risk Screen", layout="wide")

COLORS = {"Pass": "#2E7D32", "Marginal": "#F9A825", "Fail": "#C62828", "Partial data": "#8D6E63",
          "No data": "#9E9E9E", "Excluded: defeased": "#90A4AE", "Outside window": "#B0BEC5"}
ORDER = ["Fail", "Marginal", "Pass", "Partial data", "No data", "Excluded: defeased"]


@st.cache_data(show_spinner="Parsing loan tape...")
def load_bundled(slug):
    return load_screen_input(slug)


@st.cache_data(show_spinner="Parsing loan tape...")
def load_bytes(xml: bytes):
    return load_screen_input(xml)


@st.cache_data(show_spinner="Searching EDGAR...", ttl=3600)
def edgar_search(q):
    from edgar import search_trusts
    return search_trusts(q)


@st.cache_data(show_spinner="Downloading the latest loan tape from EDGAR...", ttl=3600)
def edgar_tape(cik):
    from edgar import download_latest_tape
    return download_latest_tape(cik)


@st.cache_data(show_spinner="Screening all bundled deals...")
def cached_compare(a_key, stress_key, _a, _stress):
    return compare_deals(_a, _stress)


def money(x, d=1):
    return f"${x / 1e6:,.{d}f}M"


def comp_row(name, recon, s):
    return {
        "Deal": name, "Active loans": recon["loans_after_combining_notes"],
        "Pool balance": recon["actual_balance"], "Defeased": recon["defeased_balance"],
        "Loans in window": s["loans_in_window"], "Balance in window": s["balance_in_window"],
        "Fail loans": s["fail_count"], "Fail balance": s["fail_balance"],
        "Fail % of window": s["fail_balance"] / s["balance_in_window"] if s["balance_in_window"] else None,
        "Marginal loans": s["marginal_count"], "Total gap": s["total_gap"],
        "Mostly binds": max(s["binding_mix"], key=s["binding_mix"].get) if s["binding_mix"] else "",
    }


# ---------------- Sidebar: deal ----------------
st.sidebar.header("Deal")
mode = st.sidebar.radio("Source", ["Bundled deals", "Search EDGAR", "Upload Exhibit 102"],
                        help="Bundled deals load instantly. Search pulls any CMBS trust's latest tape live from EDGAR.")
deal_name, deal_link, df, recon = None, None, None, None

if mode == "Bundled deals":
    names = {d["name"]: slug for slug, d in DEALS.items()}
    pick = st.sidebar.selectbox("Deal", list(names))
    d = DEALS[names[pick]]
    df, recon = load_bundled(d["slug"])
    deal_name = d["name"]
    deal_link = (f"https://www.sec.gov/Archives/edgar/data/{d['cik']}/"
                 f"{d['accession'].replace('-', '')}/{d['file']}")
elif mode == "Search EDGAR":
    q = st.sidebar.text_input("Trust name", placeholder="e.g. Benchmark 2018-B3, COMM 2017-COR2")
    if q:
        try:
            hits = edgar_search(q)
        except Exception as e:  # network or missing User-Agent
            hits = []
            st.sidebar.error(f"EDGAR search failed: {e}")
        if hits:
            choice = st.sidebar.selectbox("Matching trusts", hits,
                                          format_func=lambda h: f"{h['name']} (CIK {h['cik']})")
            if st.sidebar.button("Load latest loan tape", type="primary"):
                st.session_state["live_cik"] = choice["cik"]
        else:
            st.sidebar.info("No ABS-EE filers match. Try the shelf and series, like 'WFCM 2017-C38' or 'BANK 2018-BNK10'.")
    if st.session_state.get("live_cik"):
        try:
            xml, meta = edgar_tape(st.session_state["live_cik"])
            df, recon = load_bytes(xml)
            deal_name = meta["name"]
            deal_link = meta["url"]
            st.sidebar.caption(f"ABS-EE filed {meta['filed']}, accession {meta['accession']}")
        except Exception as e:
            st.sidebar.error(f"Could not load this trust's tape: {e}")
else:
    up = st.sidebar.file_uploader("Exhibit 102 XML (from any CMBS ABS-EE filing)", type=["xml"])
    if up:
        try:
            df, recon = load_bytes(up.getvalue())
            deal_name = up.name
        except Exception as e:
            st.sidebar.error(f"Could not parse this file as a CMBS Exhibit 102: {e}")

# ---------------- Sidebar: assumptions ----------------
ty_date, ty = latest_dgs10()
st.sidebar.header("Assumptions")
st.sidebar.caption("All inputs are the analyst's assumptions, not market quotes.")
a = deepcopy(DEFAULT_ASSUMPTIONS)
a["treasury_10y"] = st.sidebar.number_input(
    f"10Y Treasury % (FRED DGS10, {ty_date})", value=round(ty * 100, 2), step=0.05, format="%.2f") / 100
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
st.sidebar.caption("Property types not listed (health care, warehouse, other) use the 'Other' row.")

# ---------------- Header ----------------
st.title("CMBS Refinance-Risk Screen")
st.markdown(
    "Which loans in a CMBS deal mature soon, and which cannot refinance at today's rates and lending standards? "
    "Built on the monthly loan tape every public CMBS trust files with the SEC (Form ABS-EE, Exhibit 102)."
    + (f"  \n**Stress case on:** rates +{rate_bp} bp, NOI {noi_pct:+d}%, cap rates +{cap_bp} bp." if stress_on else ""))

tab_deal, tab_compare, tab_method = st.tabs(["Deal screen", "Compare deals", "Method and data"])

# ---------------- Deal screen ----------------
with tab_deal:
    if df is None:
        st.info("Pick a deal in the sidebar: a bundled deal, any trust on EDGAR, or an uploaded Exhibit 102 file.")
    else:
        res = run_screen(df, a, stress)
        s = summarize(res)
        asof = recon["reporting_date"]
        st.subheader(deal_name)
        src = f"[Exhibit 102]({deal_link})" if deal_link else "uploaded Exhibit 102"
        st.caption(f"Source: {src}, reporting period ending {pd.Timestamp(asof):%b %d, %Y}. "
                   f"{recon['loans_after_combining_notes']} active loans, {money(recon['actual_balance'])} outstanding.")

        k = st.columns(5)
        k[0].metric(f"Maturing in {a['window_months']} mo", s["loans_in_window"],
                    help="Excludes defeased loans; includes loans already past maturity")
        k[1].metric("Balance at maturity", money(s["balance_in_window"]))
        k[2].metric("Fail", f"{s['fail_count']} loans", money(s["fail_balance"]) + " balance", delta_color="off")
        k[3].metric("Marginal", f"{s['marginal_count']} loans", money(s["marginal_balance"]) + " balance",
                    delta_color="off")
        k[4].metric("Refinance gap", money(s["total_gap"]),
                    help="New equity needed to refinance the Fail and Marginal loans at par")
        extra = []
        if s["matured_count"]:
            extra.append(f"{s['matured_count']} loan(s) are already past maturity and still outstanding")
        if s["partial_count"]:
            extra.append(f"{s['partial_count']} portfolio loan(s) report financials for only some properties "
                         "(shown as Partial data)")
        if s["no_data_count"]:
            extra.append(f"{s['no_data_count']} loan(s) have no income reported")
        if extra:
            st.caption("Note: " + "; ".join(extra) + ".")

        left, right = st.columns([3, 2])
        with left:
            st.markdown("**Maturity wall**")
            wall = res.copy()
            wall["year"] = wall["maturity_date"].dt.year.astype("Int64").astype(str)
            wall["status"] = wall["test_result"]
            g = wall.groupby(["year", "status"], as_index=False)["balance_at_maturity"].sum()
            g["Balance ($M)"] = g["balance_at_maturity"] / 1e6
            fig = px.bar(g, x="year", y="Balance ($M)", color="status", color_discrete_map=COLORS,
                         category_orders={"status": ORDER})
            fig.update_layout(height=360, legend_title=None, xaxis_title="Maturity year", margin=dict(t=10))
            st.plotly_chart(fig, width="stretch")
            st.caption("Projected balance at maturity for every loan, colored by its refi test result.")
        with right:
            st.markdown("**Which test binds?**")
            w = res[res["in_window"] & ~res["is_defeased"] & res["binding_constraint"].notna()]
            b = w.groupby(["binding_constraint", "result"], as_index=False)["balance_at_maturity"].sum()
            b["Balance ($M)"] = b["balance_at_maturity"] / 1e6
            fig2 = px.bar(b, x="binding_constraint", y="Balance ($M)", color="result", color_discrete_map=COLORS,
                          category_orders={"result": ORDER})
            fig2.update_layout(height=360, legend_title=None, xaxis_title="Binding constraint", margin=dict(t=10))
            st.plotly_chart(fig2, width="stretch")

        st.markdown("**Flagged loans**")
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

        st.markdown("**Refinance test results**")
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

        with st.expander("Data checks for this deal"):
            lines = [
                f"- Loan blocks in the tape: **{recon['loan_blocks']}**. Active notes: **{recon['active_notes']}**; "
                f"paid off or liquidated: {recon['paid_off_or_liquidated']}.",
                f"- Split notes combined into one loan: {recon['split_notes_combined']}, leaving "
                f"**{recon['loans_after_combining_notes']}** loans.",
                f"- Scheduled balance **${recon['scheduled_balance']:,.2f}**; actual balance "
                f"${recon['actual_balance']:,.2f}. Actual exceeds scheduled when delinquent loans stop paying principal.",
                "- Balance roll check (beginning minus principal equals ending): "
                + ("passes for every loan." if recon["balance_roll_breaks"] == 0
                   else f"**{recon['balance_roll_breaks']} loan(s) do not roll**, review them."),
                f"- Defeased loans excluded: {recon['defeased_loans']} ({money(recon['defeased_balance'])}).",
                f"- Loans with no income reported: {recon['missing_income']}.",
            ]
            if "trustee_loan_count" in recon:
                lines.append(
                    f"- Trustee 10-D: {recon['trustee_loan_count']} loans, ${recon['trustee_scheduled_balance']:,.2f}. "
                    f"Difference ${recon['balance_diff_vs_trustee']:,.2f}.")
            else:
                lines.append("- To tie out fully, compare the scheduled balance above with the ending pool balance "
                             "in the trust's 10-D for the same month.")
            st.markdown("\n".join(lines))

# ---------------- Compare deals ----------------
with tab_compare:
    st.markdown("Same assumptions applied to every bundled deal. Change the sidebar inputs and the table updates.")
    comp = cached_compare(str(a), str(stress), a, stress)
    if df is not None and mode != "Bundled deals":
        comp = pd.concat([comp, pd.DataFrame([comp_row(f"{deal_name} (loaded)", recon,
                                                        summarize(run_screen(df, a, stress)))])])
    comp = comp.sort_values("Fail % of window", ascending=False)
    fig3 = px.bar(comp, x="Deal", y="Fail % of window", text_auto=".0%", color_discrete_sequence=["#C62828"])
    fig3.update_layout(height=380, yaxis_tickformat=".0%", xaxis_title=None, margin=dict(t=10))
    st.plotly_chart(fig3, width="stretch")
    st.dataframe(comp, width="stretch", hide_index=True, column_config={
        **{c: st.column_config.NumberColumn(format="dollar") for c in
           ["Pool balance", "Defeased", "Balance in window", "Fail balance", "Total gap"]},
        "Fail % of window": st.column_config.NumberColumn(format="percent"),
    })
    st.caption("Fail % of window = balance of loans that fail divided by balance maturing in the window.")

# ---------------- Method ----------------
with tab_method:
    st.markdown("""
**Data.** Every public CMBS trust files Form ABS-EE monthly with Exhibit 102, a loan-level XML tape defined by
Regulation AB II (Schedule AL, Item 2). It carries each loan's balance, rate, maturity, amortization, most recent
NOI and debt service, occupancy, payment status, special servicing dates and defeasance status. The 10-year Treasury
comes from FRED (series DGS10).

**Method**
1. **Balance at maturity.** Amortizing loans roll forward at the note rate using the original level payment.
   Interest-only loans and loans 60+ days delinquent keep their current balance.
2. **New loan terms.** Rate = 10Y Treasury + spread by property type; 30-year amortization or IO.
3. **Max new loan** is the lowest of three tests on annualized income: DSCR (income / (min DSCR x loan constant)),
   debt yield (income / min debt yield) and LTV (income / cap rate x max LTV).
4. **Gap** = balance at maturity minus max new loan. Pass if no gap, Marginal if the gap is under the band,
   Fail otherwise.

**How messy data is handled**
- Partial-year NOI (3, 6 or 9 months) is annualized from the statement dates and flagged.
- Pari passu loans: the tape reports NOI and debt service for the whole loan but the balance for the trust's note
  only. The trust share is estimated as the note's scheduled P&I over the reported whole-loan debt service, the
  whole loan is sized, and the trust's pro rata share is compared with its note.
- Split notes held in the same trust (e.g. 6 and 6A) are combined.
- Portfolio loans: issuers report them either as a roll-up plus property sub-rows or as several properties inside
  one loan. Both layouts are read; defeased or released properties are dropped; if only some remaining properties
  report income, the loan is shown as Partial data rather than failed.
- Defeased loans are excluded. Loans past maturity and still outstanding are included.
- A blank payment status (some servicers leave it empty for current loans) is treated as current.

**Limitations**
- Annualizing partial-year NOI distorts seasonal assets such as hotels.
- Pro rata allocation ignores seniority between notes of a split loan.
- Value comes from an assumed cap rate, not an appraisal. LTV binds most often, so results are most sensitive
  to cap rates.
- Exhibit 102 has no servicer watchlist field; special servicing uses transfer and return dates.
- Servicers fill some fields differently, so a new deal deserves a quick review of the data checks.
- Not investment advice. Built from public SEC filings for educational purposes.
""")

st.caption("Built by Saeed Zaman. Independent analysis of public data: SEC EDGAR (Form ABS-EE, Exhibit 102), "
           "FRED (DGS10).")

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

from pipeline import compare_deals, deal_losses, load_screen_input  # noqa: E402
from outcomes import OUTCOME_DEFAULTS, OUTCOME_ORDER, outcome_summary  # noqa: E402
from trustee import report_url  # noqa: E402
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
def cached_compare(a_key, stress_key, o_key, _a, _stress, _o):
    return compare_deals(_a, _stress, outcome_opts=_o)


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
deal_name, deal_link, df, recon, deal_slug = None, None, None, None, None

if mode == "Bundled deals":
    names = {d["name"]: slug for slug, d in DEALS.items()}
    pick = st.sidebar.selectbox("Deal", list(names))
    d = DEALS[names[pick]]
    df, recon = load_bundled(d["slug"])
    deal_name, deal_slug = d["name"], d["slug"]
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

st.sidebar.subheader("Loss assumptions")
o = dict(OUTCOME_DEFAULTS)
c1, c2 = st.sidebar.columns(2)
o["liq_cost"] = c1.number_input("Workout costs %", value=int(OUTCOME_DEFAULTS["liq_cost"] * 100), step=1,
                                help="Sale costs, special servicer fees and legal, as % of value") / 100
o["carry_months"] = c2.number_input("Months to resolve", value=OUTCOME_DEFAULTS["carry_months"], step=6,
                                    help="Months of interest the servicer advances before a bad loan is resolved")
o["value_method"] = st.sidebar.selectbox(
    "Property value", ["lower", "appraisal", "income"],
    format_func={"lower": "Lower of income value and fresh appraisal", "appraisal": "Fresh appraisal first",
                 "income": "Income / cap rate only"}.get,
    help="A fresh appraisal is a servicer appraisal dated more than a year after origination.")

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

tab_deal, tab_loss, tab_compare, tab_method = st.tabs(
    ["Deal screen", "Outcomes and bond losses", "Compare deals", "Method and data"])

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
            if deal_slug:
                from trustee import class_table
                ct = class_table(deal_slug)
                if ct is not None:
                    cb = ct[ct["kind"].isin(["senior", "sub", "vrr", "rake"])]["current"].sum()
                    lines.append(f"- Bond classes in the 10-D sum to ${cb:,.2f} vs scheduled loan balance "
                                 f"${recon['scheduled_balance']:,.2f} (difference ${cb - recon['scheduled_balance']:,.2f}).")
            st.markdown("\n".join(lines))

# ---------------- Outcomes and bond losses ----------------
OUT_COLORS = {"Pays off": "#2E7D32", "Extends / pays down": "#9CCC65", "Extends / modifies": "#F9A825",
              "Stuck, loss likely": "#EF6C00", "Liquidation": "#C62828", "Not modeled": "#9E9E9E"}

with tab_loss:
    if df is None:
        st.info("Pick a deal in the sidebar.")
    else:
        res = run_screen(df, a, stress)
        w, bonds, ws = deal_losses(res, deal_slug, o)
        st.subheader(f"{deal_name}: what happens at maturity, and who takes the loss")
        st.markdown(
            "The refi test says which loans cannot refinance. This tab takes the next step: the likely outcome "
            "for each loan (pay off, extend, stuck with the special servicer, or liquidated), the loss when it "
            "is resolved, and which bond classes absorb that loss.")

        loss_total = w["projected_loss"].sum()
        losers = w[w["projected_loss"] > 0]
        k = st.columns(4)
        k[0].metric("Projected loss", money(loss_total),
                    f"{ws['loss_pct_of_pool']:.1%} of pool" if ws else None, delta_color="off")
        k[1].metric("Loans taking a loss", len(losers), money(losers["balance_at_maturity"].sum()) + " balance",
                    delta_color="off")
        if ws:
            k[2].metric("Highest class hit", ws["highest_class_hit"] or "None")
            k[3].metric("Classes wiped out", ", ".join(ws["classes_wiped_out"]) or "None")
        nm = w[w["outcome"] == "Not modeled"]
        if len(nm):
            st.caption(f"{len(nm)} loan(s) ({money(nm['balance_at_maturity'].sum())}) are not modeled: partial "
                       "portfolio financials, or no income and no fresh appraisal. Value these by hand.")

        left, right = st.columns([2, 3])
        with left:
            st.markdown("**Likely outcome at maturity**")
            osum = outcome_summary(w)
            osum["Balance ($M)"] = osum["balance"] / 1e6
            fig = px.bar(osum, x="Balance ($M)", y="outcome", orientation="h", color="outcome",
                         color_discrete_map=OUT_COLORS, category_orders={"outcome": OUTCOME_ORDER})
            fig.update_layout(height=320, showlegend=False, yaxis_title=None, margin=dict(t=10))
            st.plotly_chart(fig, width="stretch")
            st.dataframe(osum[["outcome", "loans", "balance", "projected_loss", "share_of_balance"]].rename(columns={
                "outcome": "Outcome", "loans": "Loans", "balance": "Balance", "projected_loss": "Loss",
                "share_of_balance": "Share"}), hide_index=True, width="stretch", column_config={
                "Balance": st.column_config.NumberColumn(format="dollar"),
                "Loss": st.column_config.NumberColumn(format="dollar"),
                "Share": st.column_config.NumberColumn(format="percent")})
        with right:
            st.markdown("**Capital stack after projected losses**")
            if bonds is None:
                st.info("The bond waterfall needs the trust's class balances from its monthly 10-D trustee report. "
                        "It is on file for the bundled deals; pick one of them to see it.")
            else:
                stack = bonds[bonds["kind"].isin(["senior", "sub", "vrr"]) & (bonds["current"] > 0)].copy()
                stack = stack.sort_values("order", ascending=False)
                long = pd.concat([
                    stack.assign(part="Remaining", amt=stack["balance_after"] / 1e6),
                    stack.assign(part="Projected loss", amt=stack["projected_loss"] / 1e6)])
                fig2 = px.bar(long, x="amt", y="cls", color="part", orientation="h",
                              color_discrete_map={"Remaining": "#90A4AE", "Projected loss": "#C62828"},
                              category_orders={"cls": stack["cls"].tolist()[::-1]})
                fig2.update_layout(height=420, legend_title=None, yaxis_title=None, xaxis_title="Balance ($M)",
                                   margin=dict(t=10), xaxis_type="log")
                st.plotly_chart(fig2, width="stretch")
                st.caption("Log scale so the small bottom classes are visible. Losses run from the bottom class up; "
                           "a vertical risk retention interest (RR / VRR), if any, takes its pro rata share.")

        if bonds is not None:
            st.markdown("**Bond classes**")
            bt = bonds[bonds["current"] > 0].copy()
            bt["kind"] = bt["kind"].map({"senior": "Senior", "sub": "Subordinate", "vrr": "Vertical risk retention",
                                         "rake": "Loan-specific"})
            st.dataframe(bt[["cls", "kind", "original", "current", "writedowns_to_date", "support_now",
                             "pool_loss_to_first_hit", "projected_loss", "pct_written_down", "support_after"]].rename(
                columns={"cls": "Class", "kind": "Type", "original": "Original", "current": "Current",
                         "writedowns_to_date": "Losses to date", "support_now": "Credit support now",
                         "pool_loss_to_first_hit": "Pool loss before first hit", "projected_loss": "Projected loss",
                         "pct_written_down": "% written down", "support_after": "Credit support after"}),
                hide_index=True, width="stretch", column_config={
                    **{c: st.column_config.NumberColumn(format="dollar") for c in
                       ["Original", "Current", "Losses to date", "Pool loss before first hit", "Projected loss"]},
                    **{c: st.column_config.NumberColumn(format="percent") for c in
                       ["Credit support now", "% written down", "Credit support after"]}})
            url = report_url(deal_slug)
            st.caption(f"Class balances from the [November 2026 trustee report (10-D, Exhibit 99.1)]({url}). "
                       "Losses to date: drop below original balance on subordinate classes, which receive no "
                       "principal until the seniors are repaid. Interest-only (X) classes carry no principal and "
                       "are left out.")
            if ws["rake_loss"] > 0:
                st.caption(f"{money(ws['rake_loss'])} of loss is absorbed by loan-specific classes before it reaches "
                           "the pool.")

        st.markdown("**Loans taking a loss, and why**")
        if losers.empty:
            st.success("No projected losses under these assumptions.")
        for _, r in losers.sort_values("projected_loss", ascending=False).iterrows():
            st.markdown(
                f"**{r['property_name']}** (loan {r['loan_id']}, {r['property_type']}): {r['outcome'].lower()}. "
                f"Balance {money(r['balance_at_maturity'])}, trust's share of value {money(r['value_trust'])} "
                f"({r['value_basis']}), loss **{money(r['projected_loss'])} ({r['loss_severity']:.0%})**."
                + (f" _{r['drivers']}_" if r["drivers"] else ""))

        with st.expander("All loans in the window: outcome detail"):
            cols = {"loan_id": "Loan", "property_name": "Property", "property_type": "Type",
                    "maturity_date": "Maturity", "test_result": "Refi test", "outcome": "Outcome",
                    "balance_at_maturity": "Bal at maturity", "value_trust": "Value (trust share)",
                    "value_basis": "Value basis", "value_ltv": "LTV on value", "advances": "Advances",
                    "carry": "Carry", "exposure": "Exposure", "recovery": "Recovery",
                    "projected_loss": "Loss", "loss_severity": "Severity", "drivers": "Drivers"}
            ov = w.copy()
            ov["outcome"] = pd.Categorical(ov["outcome"], OUTCOME_ORDER[::-1], ordered=True)
            ov = ov.sort_values(["outcome", "projected_loss"], ascending=False)[list(cols)].rename(columns=cols)
            st.dataframe(ov, hide_index=True, width="stretch", height=480, column_config={
                "Maturity": st.column_config.DateColumn(format="MMM YYYY"),
                **{c: st.column_config.NumberColumn(format="dollar") for c in
                   ["Bal at maturity", "Value (trust share)", "Advances", "Carry", "Exposure", "Recovery", "Loss"]},
                **{c: st.column_config.NumberColumn(format="percent") for c in ["LTV on value", "Severity"]}})
            st.download_button("Download outcomes (CSV)", w.to_csv(index=False), "loan_outcomes.csv", "text/csv")

# ---------------- Compare deals ----------------
with tab_compare:
    st.markdown("Same assumptions applied to every bundled deal. Change the sidebar inputs and the table updates.")
    comp = cached_compare(str(a), str(stress), str(o), a, stress, o)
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
        "Projected loss": st.column_config.NumberColumn(format="dollar"),
        "Loss % of pool": st.column_config.NumberColumn(format="percent"),
    })
    st.caption("Fail % of window = balance of loans that fail divided by balance maturing in the window. "
               "Projected loss and highest class hit come from the Outcomes and bond losses tab.")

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

5. **Likely outcome.** Value today = income / cap rate, or the lower of that and a fresh servicer appraisal
   (dated more than a year after origination). Loans already in foreclosure, REO, bankruptcy, note sale or DPO,
   or 90+ days late, are Liquidation. Pass = Pays off. Marginal = Extends / pays down. A Fail with value still
   above the balance = Extends / modifies (the sponsor has equity to protect). A Fail with value below the
   balance = Stuck, loss likely.
6. **Loss** = balance at maturity + advances outstanding + months of carry at the note rate, minus the trust's
   share of value after workout costs. Only Stuck and Liquidation loans take a loss.
7. **Bond waterfall.** Class balances come from the same month's trustee report (10-D, Exhibit 99.1). A vertical
   risk retention interest takes its pro rata share; the rest is written off from the bottom class up, and the
   senior A classes share pro rata. Loan-specific (rake) classes absorb their own loan's loss first.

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
- Outcome rules are rules of thumb, not a default model. Losses are taken at once: no timing, no interest
  shortfalls, no appraisal reduction effects on interest, and no paydown of the seniors before the loss.
- Value from income understates lightly leased properties with lease-up upside; switch the value basis to
  test that.
- Servicers fill some fields differently, so a new deal deserves a quick review of the data checks.
- Not investment advice. Built from public SEC filings for educational purposes.
""")

st.caption("Built by Saeed Zaman. Independent analysis of public data: SEC EDGAR (Form ABS-EE, Exhibit 102), "
           "FRED (DGS10).")

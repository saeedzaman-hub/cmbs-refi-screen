"""Build the one-page PDF credit note from the latest results."""
import json

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import OUTPUT_DIR

NAVY = colors.HexColor("#1F3A5F")
GREY = colors.HexColor("#555555")


def m(x, d=1):
    return f"${x / 1e6:,.{d}f}M"


def build_pdf(path=OUTPUT_DIR / "credit_note_BANK2017-BNK9.pdf"):
    s = json.loads((OUTPUT_DIR / "summary_bank2017bnk9.json").read_text())
    base = pd.read_csv(OUTPUT_DIR / "refi_results_base_bank2017bnk9.csv", parse_dates=["maturity_date"])
    b, st = s["base"], s["stress"]
    w = base[base["in_window"] & ~base["is_defeased"]]
    fails = w[w["result"] == "Fail"]
    ss = fails[fails["in_special_servicing"]]
    perf = fails[~fails["in_special_servicing"]]
    ltv_fails = int((fails["binding_constraint"] == "LTV").sum())
    hack = base[base["loan_id"] == "5"].iloc[0]

    body = ParagraphStyle("b", fontName="Helvetica", fontSize=8.6, leading=11.2, alignment=TA_LEFT)
    small = ParagraphStyle("s", parent=body, fontSize=7.6, leading=9.6, textColor=GREY)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=14.5, leading=17, textColor=NAVY)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=9.6, leading=12, textColor=NAVY, spaceBefore=5, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=body, textColor=GREY, fontSize=8.2)

    el = [
        Paragraph("BANK 2017-BNK9: Can the 2027 maturities refinance?", h1),
        Paragraph("CMBS refinance-risk screen | Saeed Zaman | December 2026 | "
                  "Data: SEC EDGAR Form ABS-EE, November 2026 remittance", sub),
        Spacer(1, 4),
        Paragraph("Bottom line", h2),
        Paragraph(
            f"<b>{b['loans_in_window']} non-defeased loans with {m(b['balance_in_window'])} of projected balance mature "
            f"by November 2028</b>, almost all between August and December 2027. At a {s['treasury_10y']:.2%} 10Y Treasury "
            f"plus property-type spreads, <b>{b['fail_count']} loans with {m(b['fail_balance'])} of balance "
            f"({b['fail_balance'] / b['balance_in_window']:.0%}) fail the refinance test, with a combined gap of "
            f"{m(b['fail_gap'])}</b>. Another {b['marginal_count']} loans ({m(b['marginal_balance'])}) are marginal. "
            f"<b>LTV is the binding constraint for {ltv_fails} of {b['fail_count']} failures</b>: income still covers "
            f"debt service at today's rates more often than it supports value, so cap rate assumptions drive the result. "
            f"Two failures ({m(ss['balance_at_maturity'].sum())}) are already REO in special servicing. The useful signal is the "
            f"other {len(perf)} loans ({m(perf['balance_at_maturity'].sum())}) that pay today but cannot refinance at par. "
            f"Under stress (+100 bp rates, -10% NOI, +50 bp cap rates) failures rise to {st['fail_count']} loans and "
            f"{m(st['fail_balance'])}, and the total gap to {m(st['total_gap'])}.", body),
        Paragraph("Top three flagged loans", h2),
        Paragraph(
            "<b>1. Park Square, Boston office ($60.0M trust note of a ~$155M loan).</b> Occupancy is 40% against 96% at "
            "issuance and whole-loan NOI is down 72% from underwriting. The loan is 90+ days delinquent and REO. Debt yield "
            "at maturity is 2.4%, and the October 2024 appraisal of $125M is below the whole-loan balance. Gap $48.8M (81%).", body),
        Spacer(1, 2),
        Paragraph(
            "<b>2. BWI Airport Marriott, Maryland hotel ($42.4M).</b> 90+ days delinquent and REO. FY2025 NOI of $4.2M is a 9.9% "
            "debt yield against 10.5% required for lodging, and the May 2026 appraisal of $34.9M is below the balance. "
            "Gap $12.0M (28%).", body),
        Spacer(1, 2),
        Paragraph(
            "<b>3. 1151 Third Avenue, Manhattan retail ($17.75M, interest only).</b> Current and 100% occupied, yet annualized "
            "NOI of $0.91M is 36% below underwriting, a 5.1% debt yield. At a 7.25% cap rate the property supports about "
            "$8.2M of new debt. Gap $9.6M (54%). The NOI is a six-month figure, so I would confirm it with the servicer.", body),
        Paragraph("Also worth watching", h2),
        Paragraph(
            "<b>Colorado Center</b> (Santa Monica office; trust holds ~11% of a ~$538M loan) has an 11.0% debt yield but a 77% "
            "LTV at an 8.5% cap rate: gap 16%. <b>Lowe's ground lease, Oxnard</b> was IO at 4.33%; at 6.93% its DSCR on new terms "
            f"is 1.04x: gap 17%. <b>Hackensack Commons</b> ({m(hack['balance_at_maturity'])}, March 2028) passes by "
            f"{abs(hack['gap_pct']):.1%} and fails under stress.", body),
        Paragraph("Key assumptions (all adjustable in the app)", h2),
        Paragraph(
            f"10Y Treasury {s['treasury_10y']:.2%} (FRED DGS10, {s['treasury_10y_date']}). Spreads 160 to 275 bp by property type. "
            "Minimum DSCR 1.25x to 1.40x, minimum debt yield 8.0% to 10.5%, cap rates 5.75% to 9.0%, maximum LTV 65% to 75%. "
            "30-year amortization. Sized on most recent NOI, annualized. Pass: no gap; Marginal: gap under 10% of balance; "
            "Fail: gap of 10% or more.", body),
    ]

    # Flagged-loan table
    flag = w[w["result"].isin(["Fail", "Marginal"])].sort_values("refi_gap", ascending=False)
    rows = [["Loan", "Property", "Type", "Bal. at maturity", "Max new loan", "Gap", "DY at mat.", "Binds", "Result"]]
    for _, r in flag.iterrows():
        rows.append([r["loan_id"], r["property_name"][:32], r["property_type"][:12],
                     m(r["balance_at_maturity"]), m(r["max_new_loan"]), m(r["refi_gap"]),
                     f"{r['maturity_debt_yield']:.1%}", r["binding_constraint"], r["result"]])
    t = Table(rows, colWidths=[0.45 * inch, 1.95 * inch, 0.8 * inch, 0.95 * inch, 0.85 * inch, 0.65 * inch,
                               0.65 * inch, 0.55 * inch, 0.6 * inch])
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.3),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.3),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ALIGN", (3, 0), (6, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F2F4F7")]),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
    ]
    for i, r in enumerate(flag.itertuples(), start=1):
        c = colors.HexColor("#C62828") if r.result == "Fail" else colors.HexColor("#B8860B")
        style.append(("TEXTCOLOR", (8, i), (8, i), c))
    t.setStyle(TableStyle(style))
    el += [Paragraph("Flagged loans, base case", h2), t]

    el += [
        Paragraph("Limitations", h2),
        Paragraph(
            "Most recent NOI is often a 6 or 9 month figure and is annualized, which distorts seasonal assets such as hotels. "
            "Pari passu loans are sized at the whole-loan level and allocated pro rata, ignoring seniority between notes. "
            "Six defeased loans ($65.4M) are excluded. Exhibit 102 has no watchlist field. Values come from assumed cap rates, "
            "not appraisals. This is a screen to prioritize review, not a credit decision.", small),
        Spacer(1, 3),
        Paragraph(
            "Reconciliation: 40 active notes and $772,455,936.71 of scheduled balance, matching the trustee's 10-D to the cent. "
            "Source: Form ABS-EE filed Nov 30, 2026, accession 0001888524-26-021446.", small),
    ]

    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.5 * inch, bottomMargin=0.45 * inch,
                            title="BANK 2017-BNK9 Refinance Risk Credit Note", author="Saeed Zaman")
    doc.build(el)
    return path


if __name__ == "__main__":
    print(build_pdf())

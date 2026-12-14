"""Write an Excel workbook that re-does the refi test for 5 loans with live formulas,
so each number can be traced by hand and compared to the Python output."""
import json

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from config import OUTPUT_DIR

LOANS = ["16", "17", "14", "12", "6 + 6A"]  # amortizing pass, IO fail, DSCR fail, marginal, pari passu
BLUE = Font(color="0000FF")
BOLD = Font(bold=True)
HEAD = PatternFill("solid", fgColor="1F3A5F")


def months_between(a, b):
    return (b.year - a.year) * 12 + (b.month - a.month)


TY = None


def main():
    global TY
    TY = json.loads((OUTPUT_DIR / "summary_bank2017bnk9.json").read_text())["treasury_10y"]
    res = pd.read_csv(OUTPUT_DIR / "refi_results_base_bank2017bnk9.csv",
                      parse_dates=["maturity_date", "paid_through", "first_payment_date"])
    res = res.set_index("loan_id").loc[LOANS].reset_index()

    wb = Workbook()
    ws = wb.active
    ws.title = "Hand check"
    ws["A1"] = "Refinance test, 5 loans recomputed with Excel formulas (blue = input from tape or assumption)"
    ws["A1"].font = BOLD

    # label, kind, value-or-formula (formula uses {c} for this column letter, rows by name)
    rows = [
        ("Loan ID", "in", lambda r: r["loan_id"]),
        ("Property", "in", lambda r: r["property_name"]),
        ("Property type", "in", lambda r: r["property_type"]),
        ("Current balance (trust)", "in", lambda r: r["current_balance"]),
        ("Note rate", "in", lambda r: r["rate"]),
        ("Original balance (trust)", "in", lambda r: r["original_balance"]),
        ("Amortization term, months (0 = IO)", "in",
         lambda r: 0 if pd.isna(r["amort_term_months"]) else int(r["amort_term_months"])),
        ("Payments remaining to maturity", "in",
         lambda r: months_between(r["paid_through"], r["maturity_date"])),
        ("Monthly P&I", "f", "=IF({c}9=0,0,PMT({c}7/12,{c}9,-{c}8))"),
        ("Balance at maturity", "f", "=IF({c}9=0,{c}6,FV({c}7/12,{c}10,{c}11,-{c}6))"),
        ("Most recent NOI (period, whole loan)", "in", lambda r: r["noi_period"]),
        ("Months in financial period", "in", lambda r: int(r["fin_months"])),
        ("Annualized NOI", "f", "={c}13*12/{c}14"),
        ("Trust share of whole loan", "in", lambda r: r["trust_share"]),
        ("10Y Treasury", "in", lambda r: TY),
        ("Spread", "in", lambda r: round(r["new_rate"] - TY, 6)),
        ("New loan rate", "f", "={c}17+{c}18"),
        ("Annual loan constant (30-yr)", "f", "=12*PMT({c}19/12,360,-1)"),
        ("Min DSCR", "in", lambda r: r["req_dscr"]),
        ("Min debt yield", "in", lambda r: r["min_debt_yield"]),
        ("Cap rate", "in", lambda r: r["cap_rate"]),
        ("Max LTV", "in", lambda r: r["max_ltv"]),
        ("Max loan: DSCR test", "f", "={c}15/({c}21*{c}20)*{c}16"),
        ("Max loan: debt yield test", "f", "={c}15/{c}22*{c}16"),
        ("Max loan: LTV test", "f", "={c}15/{c}23*{c}24*{c}16"),
        ("Max new loan", "f", "=MIN({c}25:{c}27)"),
        ("Binding constraint", "f", '=INDEX({{"DSCR","Debt yield","LTV"}},MATCH({c}28,{c}25:{c}27,0))'),
        ("Refinance gap", "f", "={c}12-{c}28"),
        ("Gap % of balance", "f", "={c}30/{c}12"),
        ("Result", "f", '=IF({c}30<=0,"Pass",IF({c}31<0.1,"Marginal","Fail"))'),
        ("Python: refinance gap", "in", lambda r: r["refi_gap"]),
        ("Difference (Excel minus Python)", "f", "={c}30-{c}33"),
        ("Python: result", "in", lambda r: r["result"]),
    ]
    start = 3
    for i, (label, kind, val) in enumerate(rows):
        row = start + i
        ws.cell(row=row, column=1, value=label).font = BOLD if i == 0 else Font()
        for j, (_, r) in enumerate(res.iterrows()):
            col = get_column_letter(j + 2)
            cell = ws.cell(row=row, column=j + 2)
            if kind == "in":
                cell.value = val(r)
                cell.font = BLUE
            else:
                cell.value = val.format(c=col)
            if i == 0:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = HEAD
    ws.cell(row=start, column=1).fill = HEAD
    ws.cell(row=start, column=1).font = Font(bold=True, color="FFFFFF")

    money = '#,##0;(#,##0)'
    pct = '0.00%'
    fmt = {6: money, 7: '0.000%', 8: money, 11: money, 12: money, 13: money, 15: money, 16: pct,
           17: pct, 18: pct, 19: pct, 20: '0.0000%', 21: '0.00"x"', 22: pct, 23: pct, 24: pct,
           25: money, 26: money, 27: money, 28: money, 30: money, 31: pct, 33: money, 34: money}
    for row, f in fmt.items():
        for j in range(len(res)):
            ws.cell(row=row, column=j + 2).number_format = f
    ws.column_dimensions["A"].width = 38
    for j in range(len(res)):
        ws.column_dimensions[get_column_letter(j + 2)].width = 22
        for row in range(start, start + len(rows)):
            ws.cell(row=row, column=j + 2).alignment = Alignment(horizontal="right")

    note = start + len(rows) + 1
    ws.cell(row=note, column=1, value=(
        "Both use a 30/360 level payment and the same assumptions, so Excel and Python should agree to the cent. "
        "Real loans accrue Actual/360, so true balances at maturity differ slightly."))
    out = OUTPUT_DIR / "hand_check_5_loans.xlsx"
    wb.save(out)
    return out


if __name__ == "__main__":
    print(main())

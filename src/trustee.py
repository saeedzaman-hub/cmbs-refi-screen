"""Bond class structure from each deal's monthly trustee report (Form 10-D, Exhibit 99.1).

Two report layouts are handled:
  Computershare / Wells Fargo style (BANK, WFCM, JPMDB, CSAIL, UBS): "Certificate Distribution
    Detail" table with Original, Beginning, Principal, Interest, Penalties, Losses, Total, Ending,
    Current and Original Credit Support.
  Citi Agency style (CGCMT): "Distribution Detail" table with Original, Prior, Rate, Day count,
    Interest, Other, Principal, Total, Realized Loss, Balance change, Current balance.

The raw reports (as markdown) are saved in data/raw/10d so the app works offline.

Class kinds:
  senior  A-1 ... A-5, A-SB, A-AB, A-BP: share losses pro rata, last in line
  sub     A-S down to the unrated bottom class, in report order (most senior first)
  vrr     vertical risk retention interest: takes its pro rata share of every loss
  io      interest-only (X) classes: no principal, no loss allocation
  rake    loan-specific classes backed by one loan's subordinate note (CSAIL UES/STN): outside the pool
"""
from __future__ import annotations

import re

import pandas as pd

from config import ROOT

TEN_D_DIR = ROOT / "data" / "raw" / "10d"
CLASS_DIR = ROOT / "data" / "processed" / "classes"

# Trustee report accession and file for each bundled deal (November 2026 distribution)
REPORTS = {
    "bank2017bnk9": ("0001888524-26-021444", "bal17bk9_ex991-202611.htm"),
    "wfcm2017c42": ("0001888524-26-021829", "wcm17c42_ex991-202611.htm"),
    "jpmdb2017c7": ("0001888524-26-021140", "jpc17c07_ex991-202611.htm"),
    "csail2017cx10": ("0001888524-26-021350", "csc17x10_ex991-202611.htm"),
    "cgcmt2017p8": ("0001628297-26-001031", "ex99_1.htm"),
    "ubs2018c8": ("0001888524-26-021254", "ubs18c08_ex991-202611.htm"),
}


def _num(s: str) -> float:
    s = s.replace("*", "").replace("\\", "").strip()
    if s in ("", "-", "N/A"):
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace(",", "").replace("%", "")
    try:
        v = float(s)
    except ValueError:
        return float("nan")
    return -v if neg else v


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _kind(name: str) -> str:
    n = name.upper()
    if n.startswith("X-"):
        return "io"
    if "RR INTEREST" in n or n.startswith("V-") or n == "VRR":
        return "vrr"
    if n.startswith(("UES-", "STN-")):
        return "rake"
    if n.startswith("A-") and n != "A-S":
        return "senior"
    return "sub"


def _clean_name(s: str) -> str:
    return s.replace("\\*", "").replace("*", "").strip()


def parse_computershare(md: str) -> pd.DataFrame:
    lines = md.splitlines()
    hits = [i for i, l in enumerate(lines) if "Certificate<br>Distribution Detail" in l]
    start = hits[1] if len(hits) > 1 else hits[0]
    rows = []
    for l in lines[start:start + 60]:
        if "SubTotal" in l and "Regular" in l:
            break
        c = _cells(l)
        if len(c) >= 13 and re.match(r"^[A-Z][A-Za-z0-9\- ]*\\?\*?$", c[0]) and "%" in c[2]:
            rows.append(dict(cls=_clean_name(c[0]), original=_num(c[3]), current=_num(c[10]),
                             realized_loss_month=_num(c[7])))
    return pd.DataFrame(rows)


def parse_citi(md: str) -> pd.DataFrame:
    lines = md.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("| Class | Balance | Balance | Rate"))
    rows = []
    for l in lines[start + 1:start + 60]:
        c = _cells(l)
        if c and c[0] == "Total":
            break
        if len(c) >= 12 and c[0] and "%" in c[3]:
            rows.append(dict(cls=_clean_name(c[0]), original=_num(c[1]), current=_num(c[11]),
                             realized_loss_month=_num(c[9])))
    return pd.DataFrame(rows)


def parse_report(md: str) -> pd.DataFrame:
    df = parse_citi(md) if "citidirect" in md.lower() else parse_computershare(md)
    df = df[(df["original"] > 0) | (df["current"] > 0)].copy()
    df["kind"] = df["cls"].map(_kind)
    # Citi splits its vertical interest into V-1, V-2A ...: fold them into one line
    v = df[df["kind"] == "vrr"]
    if len(v) > 1:
        merged = dict(cls="VRR Interest", original=v["original"].sum(), current=v["current"].sum(),
                      realized_loss_month=v["realized_loss_month"].sum(), kind="vrr")
        df = pd.concat([df[df["kind"] != "vrr"], pd.DataFrame([merged])], ignore_index=True)
    df = df[df["kind"] != "io"].reset_index(drop=True)
    df["order"] = range(len(df))
    return df


def class_table(slug: str) -> pd.DataFrame | None:
    """Saved class table for a bundled deal, or None when the deal has no trustee report on file."""
    csv = CLASS_DIR / f"{slug}.csv"
    if csv.exists():
        return pd.read_csv(csv)
    md = TEN_D_DIR / f"{slug}_2026-11_ex991.md"
    if not md.exists():
        return None
    df = parse_report(md.read_text())
    CLASS_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv, index=False)
    return df


def report_url(slug: str) -> str | None:
    from deals import DEALS
    if slug not in REPORTS:
        return None
    acc, f = REPORTS[slug]
    return f"https://www.sec.gov/Archives/edgar/data/{DEALS[slug]['cik']}/{acc.replace('-', '')}/{f}"


if __name__ == "__main__":
    for s in REPORTS:
        t = class_table(s)
        pool = t[t["kind"] != "rake"]["current"].sum()
        print(f"{s:15s} classes={len(t):2d} pool=${pool:,.2f}  kinds={t['kind'].value_counts().to_dict()}")

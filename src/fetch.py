"""Download the Exhibit 102 loan tape from EDGAR and the 10Y Treasury from FRED.

EDGAR asks automated clients to identify themselves. Set your own contact:
    export SEC_USER_AGENT="Your Name your.email@example.com"
"""
import io
import os
import sys
import time

import pandas as pd
import requests

from config import CIK, ACCESSION, EXHIBIT_102, RAW_XML, DGS10_CSV, FRED_SERIES, edgar_url


def _sec_headers() -> dict:
    ua = os.environ.get("SEC_USER_AGENT")
    if not ua:
        sys.exit("Set SEC_USER_AGENT to 'Your Name your.email@example.com' before calling EDGAR.")
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def fetch_exhibit_102(cik: str = CIK, accession: str = ACCESSION, out=RAW_XML) -> None:
    url = edgar_url(cik, accession, EXHIBIT_102)
    resp = requests.get(url, headers=_sec_headers(), timeout=60)
    resp.raise_for_status()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(resp.content)
    print(f"Saved {len(resp.content):,} bytes to {out}")
    time.sleep(0.2)  # stay far below SEC's 10 requests/second limit


def fetch_dgs10(out=DGS10_CSV, start: str = "2026-01-01") -> pd.Series:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={FRED_SERIES}&cosd={start}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    df = pd.read_csv(io.StringIO(resp.text))
    df = df[pd.to_numeric(df[FRED_SERIES], errors="coerce").notna()]
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} DGS10 observations to {out}; latest {df.iloc[-1].tolist()}")
    return df


def latest_dgs10(path=DGS10_CSV) -> tuple[str, float]:
    """Latest 10Y yield in decimal form, from the cached CSV."""
    df = pd.read_csv(path)
    df = df[pd.to_numeric(df[FRED_SERIES], errors="coerce").notna()]
    last = df.iloc[-1]
    return str(last["observation_date"]), float(last[FRED_SERIES]) / 100


if __name__ == "__main__":
    fetch_exhibit_102()
    fetch_dgs10()

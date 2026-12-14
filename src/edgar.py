"""Find any CMBS trust on EDGAR and download its latest Exhibit 102 loan tape.

EDGAR asks automated clients to identify themselves and to stay under 10 requests
per second. Set SEC_USER_AGENT="Your Name your.email@example.com" (environment
variable, or Streamlit secret of the same name).
"""
from __future__ import annotations

import os
import time
import urllib.parse

import requests

_last_call = [0.0]


def _user_agent() -> str:
    ua = os.environ.get("SEC_USER_AGENT")
    if not ua:
        try:
            import streamlit as st
            ua = st.secrets.get("SEC_USER_AGENT")
        except Exception:
            ua = None
    if not ua:
        raise RuntimeError("Set SEC_USER_AGENT to 'Your Name your.email@example.com' to query EDGAR.")
    return ua


def _get(url: str, **kw) -> requests.Response:
    wait = 0.15 - (time.time() - _last_call[0])  # about 6 requests a second at most
    if wait > 0:
        time.sleep(wait)
    r = requests.get(url, headers={"User-Agent": _user_agent(), "Accept-Encoding": "gzip, deflate"},
                     timeout=60, **kw)
    _last_call[0] = time.time()
    r.raise_for_status()
    return r


def search_trusts(query: str, limit: int = 15) -> list[dict]:
    """Full-text search of ABS-EE filings; returns [{name, cik}] for matching trusts."""
    q = urllib.parse.quote(f'"{query}"')
    data = _get(f"https://efts.sec.gov/LATEST/search-index?q={q}&forms=ABS-EE").json()
    out, seen = [], set()
    for b in data.get("aggregations", {}).get("entity_filter", {}).get("buckets", []):
        label = b["key"]  # e.g. "BANK 2017-BNK9  (CIK 0001721373)"
        if "(CIK " not in label:
            continue
        name, cik = label.rsplit("(CIK ", 1)
        cik = cik.strip(") ").lstrip("0")
        if cik not in seen:
            seen.add(cik)
            out.append({"name": name.strip(), "cik": cik})
    return out[:limit]


def latest_absee(cik: str) -> dict:
    """Most recently filed original ABS-EE for a trust. Amendments (ABS-EE/A) usually
    restate older periods, and reportDate is sometimes mistyped by filers, so the
    latest original filing by filing date is the safest pick."""
    j = _get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json").json()
    r = j["filings"]["recent"]
    rows = [dict(form=f, accession=a, filed=fd, period=rd)
            for f, a, fd, rd in zip(r["form"], r["accessionNumber"], r["filingDate"], r["reportDate"])
            if f in ("ABS-EE", "ABS-EE/A")]
    if not rows:
        raise ValueError(f"No ABS-EE filings found for CIK {cik}")
    originals = [x for x in rows if x["form"] == "ABS-EE"] or rows
    best = max(originals, key=lambda x: x["filed"])
    best.update(cik=str(int(cik)), name=j.get("name", ""))
    return best


def exhibit_102_url(cik: str, accession: str) -> str:
    folder = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
    items = _get(f"{folder}/index.json").json()["directory"]["item"]
    names = [i["name"] for i in items if i["name"].lower().endswith(".xml") and "102" in i["name"]]
    if not names:
        raise ValueError("No Exhibit 102 XML found in this filing")
    return f"{folder}/{names[0]}"


def download_latest_tape(cik: str) -> tuple[bytes, dict]:
    meta = latest_absee(cik)
    meta["url"] = exhibit_102_url(cik, meta["accession"])
    return _get(meta["url"]).content, meta


if __name__ == "__main__":
    import sys
    term = " ".join(sys.argv[1:]) or "BANK 2017-BNK9"
    hits = search_trusts(term)
    print(hits)
    if hits:
        xml, meta = download_latest_tape(hits[0]["cik"])
        print(meta, f"{len(xml):,} bytes")

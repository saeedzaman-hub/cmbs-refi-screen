"""Project settings: which deal and filing to pull, and where files live."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
EXT_DIR = ROOT / "data" / "external"
PROCESSED_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = ROOT / "output"

# Default deal for the command-line fetch. Other deals: see deals.py and edgar.py.
# BANK 2017-BNK9 (conduit, 45 loans at issuance)
DEAL_NAME = "BANK 2017-BNK9"
CIK = "1721373"
# Latest ABS-EE at time of build: filed 2026-11-30, November 2026 remittance
ACCESSION = "0001888524-26-021446"
EXHIBIT_102 = "exh_102.xml"
RAW_XML = RAW_DIR / "deals" / "bank2017bnk9_2026-11_exh102.xml"

FRED_SERIES = "DGS10"
DGS10_CSV = EXT_DIR / "DGS10.csv"

# Screening window: loans maturing within this many months of the reporting date
WINDOW_MONTHS = 24


def edgar_url(cik: str = CIK, accession: str = ACCESSION, filename: str = EXHIBIT_102) -> str:
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{folder}/{filename}"

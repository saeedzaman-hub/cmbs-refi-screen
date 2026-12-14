"""Deals bundled with the app (loan tapes saved in data/raw/deals) so it works offline.
Any other deal can be pulled live from EDGAR in the app or with edgar.py."""
from config import ROOT

DEAL_DIR = ROOT / "data" / "raw" / "deals"

DEALS = {
    "bank2017bnk9": dict(name="BANK 2017-BNK9", cik="1721373", accession="0001888524-26-021446", file="exh_102.xml",
                         trustee=dict(loan_count=40, ending_scheduled_balance=772_455_936.71,
                                      accession="0001888524-26-021444")),
    "wfcm2017c42": dict(name="Wells Fargo Commercial Mortgage Trust 2017-C42", cik="1723291",
                        accession="0001888524-26-021830", file="exh_102.xml"),
    "jpmdb2017c7": dict(name="JPMDB Commercial Mortgage Securities Trust 2017-C7", cik="1716186",
                        accession="0001888524-26-021141", file="exh_102.xml"),
    "csail2017cx10": dict(name="CSAIL 2017-CX10 Commercial Mortgage Trust", cik="1720474",
                          accession="0001888524-26-021352", file="exh_102.xml"),
    "cgcmt2017p8": dict(name="Citigroup Commercial Mortgage Trust 2017-P8", cik="1715824",
                        accession="0001628297-26-001032", file="ex102.xml"),
    "ubs2018c8": dict(name="UBS Commercial Mortgage Trust 2018-C8", cik="1727836",
                      accession="0001888524-26-021255", file="exh_102.xml"),
}
for slug, d in DEALS.items():
    d["slug"] = slug
    d["path"] = DEAL_DIR / f"{slug}_2026-11_exh102.xml"

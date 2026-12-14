"""Code lists used in Exhibit 102. Schedule AL follows the CREFC Investor Reporting
Package legends (source: CREFC IRP v8.4, Section III legend). Values are defined
in SEC's eis_ABS_CMBSAssetData.xsd (EDGAR ABS XML Technical Specification)."""

PAYMENT_STATUS = {
    "A": "In grace period / not yet due",
    "B": "Late, under 30 days",
    "0": "Current",
    "1": "30-59 days delinquent",
    "2": "60-89 days delinquent",
    "3": "90-120 days delinquent",
    "4": "Performing matured balloon",
    "5": "Non-performing matured balloon",
    "6": "121+ days delinquent",
}
SERIOUSLY_DELINQUENT = {"2", "3", "5", "6"}

PROPERTY_TYPE = {
    "MF": "Multifamily", "RT": "Retail", "HC": "Health Care", "IN": "Industrial",
    "MH": "Mobile Home Park", "OF": "Office", "MU": "Mixed Use", "LO": "Lodging",
    "SS": "Self Storage", "98": "Other", "SE": "Securities", "CH": "Cooperative Housing",
    "WH": "Warehouse", "ZZ": "Missing", "SF": "Single Family",
}

DEFEASANCE = {
    "P": "Partially defeased", "F": "Fully defeased",
    "N": "Not defeased", "X": "Defeasance not allowed",
}

LIQUIDATION = {
    "1": "Partial liquidation (curtailment)", "2": "Payoff prior to maturity",
    "3": "Disposition / liquidation", "4": "Repurchase / substitution",
    "5": "Full payoff at maturity", "6": "DPO", "7": "Liquidated (pre 7/2006)",
    "8": "Payoff with penalty", "9": "Payoff with yield maintenance",
    "10": "Curtailment with penalty", "11": "Curtailment with yield maintenance",
}

WORKOUT = {
    "1": "Modification", "2": "Foreclosure", "3": "Bankruptcy", "4": "Extension",
    "5": "Note sale", "6": "DPO", "7": "REO", "8": "Resolved",
    "9": "Pending return to master servicer", "10": "Deed in lieu",
    "11": "Full payoff", "12": "Reps and warranties", "13": "TBD", "98": "Other",
}

MODIFICATION = {
    "1": "Maturity extension", "2": "Amortization change", "3": "Principal write-off",
    "5": "Temporary rate reduction", "6": "Capitalized interest", "7": "Capitalized taxes",
    "8": "Other", "9": "Combination", "10": "Forbearance",
}

LOAN_STRUCTURE = {
    "WL": "Whole loan", "PP": "Pari passu note (rest of loan outside trust)",
    "A1": "A note, A/B structure", "B1": "B note, A/B structure",
    "A2": "A note, A/B/C structure", "B2": "B note, A/B/C structure",
    "C2": "C note, A/B/C structure", "MZ": "Mezzanine",
}

PAYMENT_TYPE = {
    "1": "Fully amortizing", "2": "Amortizing balloon", "3": "Interest only / balloon",
    "4": "IO then amortizing", "5": "IO then amortizing / balloon",
    "6": "Principal only", "7": "Hyper-amortization", "98": "Other",
}

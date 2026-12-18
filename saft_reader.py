"""
saft_reader.py - reads a Norwegian SAF-T Financial XML file into tables (pandas DataFrames).

read_saft(source) returns a dictionary:
    company, orgnr, period_start, period_end
    header_totals  {"entries", "total_debit", "total_credit"} (None if the file has no value)
    accounts       account, name, opening, closing      (debit = +, credit = -)
    customers      id, name, orgnr, account, opening, closing
    suppliers      id, name, orgnr, bank, account, opening, closing
    tax_codes      code, description, percent
    postings       one row per posting line (see the column list in _read_postings)

source can be a file name, the file's bytes, or an uploaded file object.
"""
import io
import xml.etree.ElementTree as ET

import pandas as pd


def _num(text):
    return float(text) if text not in (None, "") else None


def _balance(el, find, prefix):
    """Debit-positive balance from <PrefixDebitBalance>/<PrefixCreditBalance>, or None if missing."""
    debit, credit = _num(find(el, f"{prefix}DebitBalance")), _num(find(el, f"{prefix}CreditBalance"))
    if debit is None and credit is None:
        return None
    return round((debit or 0.0) - (credit or 0.0), 2)


def read_saft(source):
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    root = ET.parse(source).getroot()
    uri = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    ns = {"n": uri}

    def find(el, path, default=None):
        path = "/".join(f"n:{p}" for p in path.split("/"))
        return el.findtext(path, default=default, namespaces=ns)

    def all_of(el, path):
        return el.iterfind(".//" + "/".join(f"n:{p}" for p in path.split("/")), ns)

    header = root.find("n:Header", ns)
    if header is None:
        raise ValueError("This does not look like a SAF-T file (no <Header>).")

    # ----- period
    start = find(header, "SelectionCriteria/SelectionStartDate")
    end = find(header, "SelectionCriteria/SelectionEndDate")
    if end is None and find(header, "SelectionCriteria/PeriodEnd"):
        y, m = int(find(header, "SelectionCriteria/PeriodEndYear")), int(find(header, "SelectionCriteria/PeriodEnd"))
        end = str((pd.Timestamp(y, m, 1) + pd.offsets.MonthEnd(0)).date())
        sy = int(find(header, "SelectionCriteria/PeriodStartYear", str(y)))
        start = f"{sy}-{int(find(header, 'SelectionCriteria/PeriodStart', '1')):02d}-01"
    if end is None:
        raise ValueError("Could not find the period end date in the file header.")
    period_end = pd.Timestamp(end)
    period_start = pd.Timestamp(start) if start else pd.Timestamp(period_end.year, 1, 1)

    # ----- master files
    accounts = pd.DataFrame([{
        "account": find(a, "AccountID"), "name": find(a, "AccountDescription", ""),
        "opening": _balance(a, find, "Opening"), "closing": _balance(a, find, "Closing"),
    } for a in all_of(root, "GeneralLedgerAccounts/Account")],
        columns=["account", "name", "opening", "closing"])

    customers = pd.DataFrame([{
        "id": find(c, "CustomerID"), "name": find(c, "Name", ""), "orgnr": find(c, "RegistrationNumber"),
        "account": find(c, "AccountID"),
        "opening": _balance(c, find, "Opening"), "closing": _balance(c, find, "Closing"),
    } for c in all_of(root, "Customers/Customer")],
        columns=["id", "name", "orgnr", "account", "opening", "closing"])

    suppliers = pd.DataFrame([{
        "id": find(s, "SupplierID"), "name": find(s, "Name", ""), "orgnr": find(s, "RegistrationNumber"),
        "bank": find(s, "BankAccount/BankAccountNumber") or find(s, "BankAccount/IBANNumber"),
        "account": find(s, "AccountID"),
        "opening": _balance(s, find, "Opening"), "closing": _balance(s, find, "Closing"),
    } for s in all_of(root, "Suppliers/Supplier")],
        columns=["id", "name", "orgnr", "bank", "account", "opening", "closing"])

    tax_codes = pd.DataFrame([{
        "code": find(t, "TaxCode"), "description": find(t, "Description", ""),
        "percent": _num(find(t, "TaxPercentage")),
    } for t in all_of(root, "TaxTable/TaxTableEntry/TaxCodeDetails")],
        columns=["code", "description", "percent"])

    # ----- header totals (stored under GeneralLedgerEntries)
    gle = root.find("n:GeneralLedgerEntries", ns)
    if gle is None:
        raise ValueError("No <GeneralLedgerEntries> found. Is this a SAF-T Financial file?")
    entries = find(gle, "NumberOfEntries")
    header_totals = {"entries": int(entries) if entries else None,
                     "total_debit": _num(find(gle, "TotalDebit")),
                     "total_credit": _num(find(gle, "TotalCredit"))}

    postings = _read_postings(gle, find, ns)
    postings["account_name"] = postings["account"].map(dict(zip(accounts["account"], accounts["name"])))
    postings["customer_name"] = postings["customer"].map(dict(zip(customers["id"], customers["name"])))
    postings["supplier_name"] = postings["supplier"].map(dict(zip(suppliers["id"], suppliers["name"])))

    return {
        "company": find(header, "Company/Name", "(unknown company)"),
        "orgnr": find(header, "Company/RegistrationNumber"),
        "period_start": period_start, "period_end": period_end,
        "header_totals": header_totals,
        "accounts": accounts, "customers": customers, "suppliers": suppliers, "tax_codes": tax_codes,
        "postings": postings,
    }


def _read_postings(gle, find, ns):
    rows = []
    for journal in gle.iterfind("n:Journal", ns):
        journal_id, journal_type = find(journal, "JournalID"), find(journal, "Type")
        for tx in journal.iterfind("n:Transaction", ns):
            tx_id = find(tx, "TransactionID")
            for line in tx.iterfind("n:Line", ns):
                debit = _num(find(line, "DebitAmount/Amount")) or 0.0
                credit = _num(find(line, "CreditAmount/Amount")) or 0.0
                rows.append({
                    "journal": journal_id, "journal_type": journal_type, "tx_id": tx_id,
                    "date": find(tx, "TransactionDate"),
                    "entered": find(tx, "SystemEntryDate"),
                    "entry_time": find(line, "SystemEntryTime") or find(tx, "SystemEntryTime"),
                    "user": find(tx, "SourceID"),
                    "description": find(line, "Description") or find(tx, "Description") or "",
                    "account": find(line, "AccountID"),
                    "amount": round(debit - credit, 2),
                    "customer": find(line, "CustomerID") or find(tx, "CustomerID"),
                    "supplier": find(line, "SupplierID") or find(tx, "SupplierID"),
                    "doc_id": find(line, "SourceDocumentID"),
                    "tax_code": find(line, "TaxInformation/TaxCode"),
                    "tax_amount": _num(find(line, "TaxInformation/TaxAmount/Amount")),
                })
    if not rows:
        raise ValueError("No transactions found in the file.")

    df = pd.DataFrame(rows)
    # A voucher number must identify one voucher. If the same number is used in two journals,
    # add the journal ID in front so they are not mixed up.
    per_id = df.groupby("tx_id")["journal"].nunique()
    if (per_id > 1).any():
        df["voucher"] = df["journal"] + "-" + df["tx_id"]
    else:
        df["voucher"] = df["tx_id"]
    df["date"] = pd.to_datetime(df["date"])
    df["entered"] = pd.to_datetime(df["entered"])
    df["entry_time"] = pd.to_datetime(df["entry_time"], errors="coerce")
    return df


def account_group(account):
    """Groups based on the Norwegian standard chart of accounts (NS 4102)."""
    a = str(account)
    if a[:1] == "1":
        return "Assets"
    if a[:2] in ("20", "21"):
        return "Equity"
    if a[:1] == "2":
        return "Liabilities"
    if a[:1] == "3":
        return "Revenue"
    if a[:1] == "4":
        return "Cost of goods"
    if a[:1] == "5":
        return "Payroll"
    if a[:2] in ("60",):
        return "Depreciation"
    if a[:1] in ("6", "7"):
        return "Other operating costs"
    if a[:2] == "83":
        return "Tax"
    if a[:1] == "8":
        return "Finance"
    return "Other"


def is_balance_sheet(account):
    return str(account)[:1] in ("1", "2")


def in_range(accounts, lo, hi):
    """True for accounts between lo and hi (as 4-digit text, e.g. '3000'-'3999')."""
    a = accounts.astype(str).str[:4]
    return (a >= lo) & (a <= hi)

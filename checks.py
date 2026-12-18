"""
checks.py - step 1 and step 3 of the audit story.

data_check(data)              Step 1 (ISA 500): is the SAF-T file the client's complete ledger, and does it add up?
account_reconciliation(data)  opening balance + postings = closing balance, per account
completeness_signs(data, pm)  Step 3: indirect signs INSIDE the ledger that something may be missing
read_delivery_list(...)       reads the client's delivery list (CSV or Excel)
match_deliveries(...)         Step 3: matches outside evidence (deliveries) against the ledger

Result words used everywhere: "Pass", "Fail", "Not checked" (data check) and
"Indicator found", "No indicator", "Not checked" (completeness signs).
"""
import io
import re

import pandas as pd

from saft_reader import in_range

MONTHS_NO = ["januar", "februar", "mars", "april", "mai", "juni", "juli", "august", "september", "oktober",
             "november", "desember"]
PASS, FAIL, NOT_CHECKED = "Pass", "Fail", "Not checked"
FOUND, NONE_FOUND = "Indicator found", "No indicator"


def _nok(x):
    return f"{x:,.2f}".replace(",", " ")


# =====================================================================  STEP 1: DATA CHECK
def account_reconciliation(data):
    acc = data["accounts"].copy()
    movement = data["postings"].groupby("account")["amount"].sum().round(2)
    # accounts that have postings but are missing from the chart of accounts
    missing = [a for a in movement.index if a not in set(acc["account"])]
    if missing:
        acc = pd.concat([acc, pd.DataFrame({"account": missing, "name": "(not in chart of accounts)"})],
                        ignore_index=True)
    acc["movement"] = acc["account"].map(movement).fillna(0.0)
    acc["expected closing"] = (acc["opening"].fillna(0.0) + acc["movement"]).round(2)
    acc["difference"] = (acc["closing"] - acc["expected closing"]).round(2)
    has_balances = acc["opening"].notna() | acc["closing"].notna()
    acc["result"] = NOT_CHECKED
    acc.loc[has_balances & (acc["difference"].abs() <= 0.01), "result"] = PASS
    acc.loc[has_balances & (acc["difference"].abs() > 0.01), "result"] = FAIL
    return acc[["account", "name", "opening", "movement", "expected closing", "closing", "difference", "result"]]


def opening_balance_check(data, prior):
    """ISA 510: this year's opening balances must equal last year's closing balances.
    Profit and loss accounts start at zero each year: last year's result moves into equity (2050).
    Returns a table per balance sheet account."""
    cur = data["accounts"].set_index("account")
    old = prior["accounts"].set_index("account")
    bs = [a for a in cur.index.union(old.index) if str(a)[:1] in ("1", "2")]
    result_py = old.loc[[a for a in old.index if str(a)[:1] not in ("1", "2")], "closing"].fillna(0).sum()
    rows = []
    for a in bs:
        expected = old["closing"].get(a, 0.0)
        expected = 0.0 if pd.isna(expected) else expected
        note = ""
        if a == "2050":
            expected += result_py
            note = "incl. last year's result"
        opening = cur["opening"].get(a, 0.0)
        opening = 0.0 if pd.isna(opening) else opening
        name = cur["name"].get(a) if a in cur.index else old["name"].get(a)
        diff = round(opening - expected, 2)
        rows.append({"account": a, "name": name, "last year's closing": round(expected, 2),
                     "this year's opening": opening, "difference": diff, "note": note,
                     "result": PASS if abs(diff) <= 0.01 else FAIL})
    return pd.DataFrame(rows)


def data_check(data, prior=None):
    """prior: last year's read_saft() result (optional) for the ISA 510 opening balance check."""
    p, h = data["postings"], data["header_totals"]
    rows = []

    def add(check, why, result, detail):
        rows.append({"check": check, "why it matters": why, "result": result, "detail": detail})

    total = round(p["amount"].sum(), 2)
    per_voucher = p.groupby("voucher")["amount"].sum().round(2)
    unbalanced = per_voucher[per_voucher.abs() > 0.01]
    add("Debits equal credits", "Basic integrity: every voucher and the whole ledger must balance.",
        PASS if abs(total) <= 0.01 and unbalanced.empty else FAIL,
        f"Debit - credit = {_nok(total)}. Vouchers that don't balance: {len(unbalanced)}"
        + (f" ({', '.join(unbalanced.index[:5])})" if len(unbalanced) else ""))

    n = p["voucher"].nunique()
    if h["entries"] is None:
        add("Voucher count agrees to file header", "Shows no vouchers were lost when the file was made or read.",
            NOT_CHECKED, "The file has no NumberOfEntries.")
    else:
        add("Voucher count agrees to file header", "Shows no vouchers were lost when the file was made or read.",
            PASS if n == h["entries"] else FAIL, f"Read {n:,} vouchers; header says {h['entries']:,}.")

    debit = round(p.loc[p["amount"] > 0, "amount"].sum(), 2)
    credit = round(-p.loc[p["amount"] < 0, "amount"].sum(), 2)
    if h["total_debit"] is None:
        add("Total debit/credit agree to file header", "Shows no amounts were lost or changed.",
            NOT_CHECKED, "The file has no TotalDebit/TotalCredit.")
    else:
        ok = abs(debit - h["total_debit"]) <= 0.01 and (h["total_credit"] is None or abs(credit - h["total_credit"]) <= 0.01)
        add("Total debit/credit agree to file header", "Shows no amounts were lost or changed.",
            PASS if ok else FAIL, f"Read debit {_nok(debit)} / credit {_nok(credit)}; header says "
                                  f"{_nok(h['total_debit'])} / {_nok(h['total_credit'] or 0)}.")

    known = set(data["accounts"]["account"])
    unknown = sorted(set(p["account"]) - known)
    add("All posted accounts are in the chart of accounts", "Postings to unknown accounts could be left out of the accounts.",
        PASS if not unknown else FAIL, "All accounts found." if not unknown else f"Unknown accounts: {', '.join(unknown)}")

    recon = account_reconciliation(data)
    checked = recon[recon["result"] != NOT_CHECKED]
    failed = checked[checked["result"] == FAIL]
    if checked.empty:
        add("Opening balance + postings = closing balance", "Proves the postings explain every balance, so none are missing.",
            NOT_CHECKED, "The file has no opening/closing balances.")
    else:
        add("Opening balance + postings = closing balance", "Proves the postings explain every balance, so none are missing.",
            PASS if failed.empty else FAIL,
            f"{len(checked) - len(failed)} of {len(checked)} accounts reconcile."
            + (f" Differences on: {', '.join(failed['account'])}" if len(failed) else ""))

    acc = data["accounts"]
    if acc["opening"].notna().any():
        o, c = round(acc["opening"].fillna(0).sum(), 2), round(acc["closing"].fillna(0).sum(), 2)
        add("Opening and closing balances each sum to zero", "A complete trial balance always balances.",
            PASS if abs(o) <= 0.01 and abs(c) <= 0.01 else FAIL, f"Openings sum to {_nok(o)}, closings to {_nok(c)}.")
    else:
        add("Opening and closing balances each sum to zero", "A complete trial balance always balances.",
            NOT_CHECKED, "No balances in the file.")

    for kind, key, ctrl_name in [("Customer", "customers", "receivables"), ("Supplier", "suppliers", "payables")]:
        sub = data[key]
        if sub.empty or sub["closing"].isna().all():
            add(f"{kind} sub-ledger agrees to the general ledger", f"The {ctrl_name} list must explain the GL balance.",
                NOT_CHECKED, f"No {kind.lower()} balances in the file.")
            continue
        ctrl = sub["account"].dropna().unique()
        gl = round(acc.loc[acc["account"].isin(ctrl), "closing"].fillna(0).sum(), 2)
        sl = round(sub["closing"].fillna(0).sum(), 2)
        add(f"{kind} sub-ledger agrees to the general ledger", f"The {ctrl_name} list must explain the GL balance.",
            PASS if abs(gl - sl) <= 0.01 else FAIL,
            f"Sub-ledger {_nok(sl)} vs GL account {', '.join(ctrl)} {_nok(gl)}.")

    outside = p[(p["date"] < data["period_start"]) | (p["date"] > data["period_end"])]
    add("All vouchers are dated inside the period", "Vouchers from another year would distort this year's figures.",
        PASS if outside.empty else FAIL, f"{outside['voucher'].nunique()} vouchers dated outside "
                                         f"{data['period_start']:%d.%m.%Y}-{data['period_end']:%d.%m.%Y}.")

    why = "ISA 510: the year must start where last year ended, or balances were changed after the last audit."
    if prior is None:
        add("Opening balances agree to last year's closing balances", why, NOT_CHECKED,
            "Load last year's SAF-T file to check this.")
    else:
        ob = opening_balance_check(data, prior)
        bad = ob[ob["result"] == FAIL]
        add("Opening balances agree to last year's closing balances", why, PASS if bad.empty else FAIL,
            f"{len(ob) - len(bad)} of {len(ob)} balance sheet accounts agree to {prior['period_end']:%d.%m.%Y}"
            + (f". Differences on: {', '.join(bad['account'])}" if len(bad) else " (equity incl. last year's result)."))

    checks = pd.DataFrame(rows)
    results = set(checks["result"])
    core = set(checks.loc[~checks["check"].str.startswith("Opening balances agree"), "result"])
    overall = FAIL if FAIL in results else (PASS if core == {PASS} else "Partly checked")
    return checks, overall


# =====================================================================  STEP 3: COMPLETENESS SIGNS
def _gaps(numbers, max_jump=10):
    """Missing numbers inside a number series. A jump of more than max_jump is treated as a new series."""
    nums = sorted(set(numbers))
    missing = []
    for a, b in zip(nums, nums[1:]):
        if 1 < b - a <= max_jump:
            missing.extend(range(a + 1, b))
    return missing


def completeness_signs(data, pm=None, aga_rate=0.141, holiday_rate=0.102):
    """Indirect signs inside the ledger that transactions may be missing (completeness assertion).
    Each sign: sign, area, result, detail, follow_up, request (Norwegian text for the client email)."""
    p = data["postings"]
    year = data["period_end"].year
    signs = []

    def add(sign, area, result, detail, follow_up, request=None, items=None):
        signs.append({"sign": sign, "area": area, "result": result, "detail": detail,
                      "follow_up": follow_up, "request": request if result == FOUND else None,
                      "items": items if items is not None else pd.DataFrame()})

    # 1. Recurring monthly costs with a missing month
    pl = p[in_range(p["account"], "3000", "8999")].copy()
    pl["month"] = pl["date"].dt.month
    found = []
    for acc, g in pl.groupby("account"):
        per_month = g.groupby("month")["voucher"].nunique()
        if len(per_month) >= 9 and per_month.max() <= 2:     # posted ~once a month = a recurring entry
            missing = [m for m in range(1, 13) if m not in per_month.index]
            if missing:
                found.append({"account": acc, "name": g["account_name"].iloc[0],
                              "months with postings": len(per_month),
                              "missing months": ", ".join(pd.Timestamp(year, m, 1).strftime("%b") for m in missing),
                              "missing_no": ", ".join(MONTHS_NO[m - 1] for m in missing),
                              "normal monthly amount": round(g.groupby("month")["amount"].sum().median(), 2)})
    found = pd.DataFrame(found)
    if len(found):
        txt = "; ".join(f"{r['account']} {r['name']}: missing {r['missing months']}" for _, r in found.iterrows())
        req = "; ".join(f"konto {r['account']} {r['name']} for {r['missing_no']} {year}" for _, r in found.iterrows())
        found = found.drop(columns="missing_no")
        add("Recurring monthly cost with a missing month", "Costs / liabilities", FOUND, txt,
            "Ask for the missing invoice(s); check invoices received after year end (unrecorded liabilities).",
            f"Faktura eller forklaring for månedlige kostnader som mangler i regnskapet: {req}.", found)
    else:
        add("Recurring monthly cost with a missing month", "Costs / liabilities", NONE_FOUND,
            "All accounts that are posted about once a month have entries in all 12 months.", "-")

    # 2. Gaps in sales invoice numbers
    rev = p[in_range(p["account"], "3000", "3999") & p["doc_id"].notna()]
    nums = pd.to_numeric(rev["doc_id"], errors="coerce").dropna().astype(int)
    if nums.empty:
        add("Gaps in sales invoice numbers", "Revenue", "Not checked",
            "The file has no invoice numbers (SourceDocumentID) on revenue postings.", "-")
    else:
        gaps = _gaps(nums)
        if gaps:
            add("Gaps in sales invoice numbers", "Revenue", FOUND,
                f"Invoice number(s) missing from the series {nums.min()}-{nums.max()}: {', '.join(map(str, gaps[:20]))}",
                "Ask what happened to the missing invoice(s): cancelled, credited, or never posted?",
                f"Forklaring på manglende fakturanummer i salgsserien ({', '.join(map(str, gaps[:20]))}), "
                "med kopi av fakturaen eller dokumentasjon på at den er kansellert.",
                pd.DataFrame({"missing invoice number": gaps}))
        else:
            add("Gaps in sales invoice numbers", "Revenue", NONE_FOUND,
                f"Invoice numbers {nums.min()}-{nums.max()} are continuous.", "-")

    # 3. Gaps in voucher numbers
    vnums = pd.to_numeric(pd.Series(p["tx_id"].unique()), errors="coerce").dropna().astype(int)
    vgaps = _gaps(vnums)
    if vgaps:
        add("Gaps in voucher numbers", "Whole ledger", FOUND,
            f"{len(vgaps)} voucher number(s) missing: {', '.join(map(str, vgaps[:20]))}",
            "Ask why the voucher(s) are missing (deleted, or numbering setting in the system).",
            f"Forklaring på manglende bilagsnummer ({', '.join(map(str, vgaps[:20]))}).",
            pd.DataFrame({"missing voucher number": vgaps}))
    else:
        add("Gaps in voucher numbers", "Whole ledger", NONE_FOUND,
            "No holes found in the voucher number series (jumps over 10 are treated as a new series).", "-")

    # 4. Revenue vs output VAT (25 %)
    sales_vouchers = set(p.loc[in_range(p["account"], "3000", "3999") & (p["journal"] != "GL"), "voucher"])
    sales = p[p["voucher"].isin(sales_vouchers)]
    net_rev = -sales.loc[in_range(sales["account"], "3000", "3999"), "amount"].sum()
    out_vat = -sales.loc[sales["account"] == "2700", "amount"].sum()
    if net_rev and out_vat:
        expected = net_rev * 0.25
        diff = expected - out_vat
        no_vat = sales.groupby("voucher").filter(lambda g: not (g["account"] == "2700").any())
        no_vat = no_vat[in_range(no_vat["account"], "3000", "3999")]
        items = no_vat[["voucher", "date", "description", "customer_name", "amount", "tax_code"]].assign(
            amount=lambda x: -x["amount"])
        if abs(diff) > max(1_000, 0.001 * expected):
            add("Revenue vs output VAT", "Revenue / VAT", FOUND,
                f"Sales {_nok(net_rev)} x 25% = {_nok(expected)} expected VAT, but output VAT is {_nok(out_vat)}. "
                f"Difference {_nok(diff)} = revenue of about {_nok(diff / 0.25)} without VAT. "
                f"{len(items)} sales voucher(s) have no output VAT.",
                "Check whether these sales are really VAT-exempt; risk of wrong VAT return and misstated revenue.",
                "Dokumentasjon på hvorfor følgende salg er registrert uten utgående merverdiavgift: "
                + ", ".join(f"bilag {v}" for v in items["voucher"].head(10)) + ".", items)
        else:
            add("Revenue vs output VAT", "Revenue / VAT", NONE_FOUND,
                f"Sales x 25% = {_nok(expected)}; output VAT {_nok(out_vat)}. They agree.", "-")
    else:
        add("Revenue vs output VAT", "Revenue / VAT", "Not checked", "No sales with VAT found.", "-")

    # 5. Payroll relationships: employer's tax (AGA) and holiday pay
    wages = p.loc[p["account"].astype(str).str[:3].isin(["500", "501", "502"]), "amount"].sum()
    holiday = p.loc[p["account"].astype(str).str[:3] == "518", "amount"].sum()
    aga = p.loc[p["account"].astype(str).str[:3] == "540", "amount"].sum()
    if wages:
        aga_pct, hol_pct = aga / (wages + holiday) if aga else 0, holiday / wages
        problems = []
        if abs(aga_pct - aga_rate) > 0.01:
            problems.append(f"AGA is {aga_pct:.1%} of wages + holiday pay (expected {aga_rate:.1%})")
        if abs(hol_pct - holiday_rate) > 0.01:
            problems.append(f"holiday pay is {hol_pct:.1%} of wages (expected {holiday_rate:.1%})")
        detail = (f"Wages {_nok(wages)}; holiday pay {_nok(holiday)} ({hol_pct:.1%}); "
                  f"employer's tax {_nok(aga)} ({aga_pct:.1%}).")
        if problems:
            add("Payroll: employer's tax and holiday pay vs wages", "Payroll", FOUND, detail + " " + "; ".join(problems),
                "Compare with the A-melding (payroll reports) for the year.",
                "Avstemming av lønn, feriepenger og arbeidsgiveravgift mot innsendte a-meldinger for året.")
        else:
            add("Payroll: employer's tax and holiday pay vs wages", "Payroll", NONE_FOUND,
                detail + " Both are as expected.", "-")
    else:
        add("Payroll: employer's tax and holiday pay vs wages", "Payroll", "Not checked", "No wages found.", "-")

    # 6. Unrecorded liabilities - not possible inside one year of SAF-T
    add("Invoices and payments after year end (unrecorded liabilities)", "Costs / liabilities", "Not checked",
        "SAF-T covers one year only, so payments and invoices in January-February next year are not in the file.",
        "Phase 3: upload next year's SAF-T file. Until then: ask the client for invoices received after year end.",
        None)
    signs[-1]["request"] = ("Oversikt over inngående fakturaer mottatt etter årsskiftet (fakturadato, leverandør, "
                            "beløp og hvilken periode de gjelder).")

    return signs


# =====================================================================  STEP 3: OUTSIDE EVIDENCE
COLUMN_HINTS = {
    "invoice": ["fakturanr", "faktura", "invoice"],
    "delivery_date": ["leveringsdato", "levert", "delivery", "dato", "date"],
    "amount": ["belop", "beløp", "amount", "sum"],
    "customer": ["kunde_id", "kunde", "customer"],
}


def read_delivery_list(source, filename=""):
    """Reads a CSV (; or ,) or Excel file into a DataFrame (all columns as text)."""
    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    if filename.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(source, dtype=str)
    raw = source.read()
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    sep = ";" if text.splitlines()[0].count(";") >= text.splitlines()[0].count(",") else ","
    return pd.read_csv(io.StringIO(text), sep=sep, dtype=str)


def guess_columns(df):
    """Best guess of which column is which, from the column names."""
    guess = {}
    for key, hints in COLUMN_HINTS.items():
        for h in hints:
            match = [c for c in df.columns if h in c.lower() and c not in guess.values()]
            if match:
                guess[key] = match[0]
                break
    return guess


def _to_number(s):
    s = s.astype(str).str.replace(r"[\s\u00a0]", "", regex=True)
    s = s.where(~s.str.contains(","), s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    return pd.to_numeric(s, errors="coerce")


def match_deliveries(data, deliveries, cols, tolerance=1.0):
    """Matches the client's delivery list (outside the ledger) against revenue in the ledger.
    Tracing (delivery -> ledger) tests COMPLETENESS; vouching (ledger -> delivery) tests OCCURRENCE."""
    p, end = data["postings"], data["period_end"]
    d = pd.DataFrame({
        "invoice": deliveries[cols["invoice"]].astype(str).str.strip(),
        "delivery date": pd.to_datetime(deliveries[cols["delivery_date"]], dayfirst=True, errors="coerce"),
        "delivered amount": _to_number(deliveries[cols["amount"]]),
    })
    if cols.get("customer"):
        d["customer"] = deliveries[cols["customer"]]

    rev = p[in_range(p["account"], "3000", "3999")]
    with_doc = rev[rev["doc_id"].notna()]
    ledger = with_doc.groupby("doc_id").agg(voucher=("voucher", "first"), date=("date", "first"),
                                             recorded_amount=("amount", lambda a: -a.sum()),
                                             customer_name=("customer_name", "first")).reset_index()
    ledger = ledger.rename(columns={"doc_id": "invoice", "date": "invoice date",
                                    "recorded_amount": "recorded amount", "customer_name": "customer name"})
    ledger["customer name"] = ledger["voucher"].map(p.groupby("voucher")["customer_name"].first())
    m = d.merge(ledger, on="invoice", how="outer", indicator=True)

    def classify(r):
        if r["_merge"] == "left_only":
            if pd.notna(r["delivery date"]) and r["delivery date"] <= end:
                return "Delivered, not in ledger"
            return "Delivered after year end, not in ledger (OK)"
        if r["_merge"] == "right_only":
            return "Revenue with no delivery"
        if pd.notna(r["delivery date"]) and r["delivery date"] > end:
            return "Delivered after year end, recorded as revenue"
        if abs((r["delivered amount"] or 0) - (r["recorded amount"] or 0)) > tolerance:
            return "Amount differs"
        return "Matched"

    m["outcome"] = m.apply(classify, axis=1)
    m["difference"] = (m["delivered amount"] - m["recorded amount"]).round(2)
    m = m.drop(columns="_merge")

    # revenue postings without any invoice number (e.g. manual entries) can't be matched at all
    manual = rev[rev["doc_id"].isna()].groupby("voucher").agg(
        **{"invoice date": ("date", "first"), "recorded amount": ("amount", lambda a: -a.sum()),
           "description": ("description", "first")}).reset_index()
    manual["outcome"] = "Revenue with no invoice number"
    m = pd.concat([m, manual], ignore_index=True)
    return m


OUTCOMES = {
    # outcome: (assertion, meaning, follow-up)
    "Matched": ("-", "Delivery and revenue agree.", "-"),
    "Delivered, not in ledger": ("Completeness", "Goods delivered in the year but no revenue recorded: possible unrecorded sale.",
                                 "Ask for the invoice and why it is not posted."),
    "Delivered after year end, recorded as revenue": ("Cut-off", "Revenue recorded in this year for goods delivered next year.",
                                                      "Ask for delivery documentation; propose to move the revenue to next year if confirmed."),
    "Amount differs": ("Accuracy", "Delivered amount and invoiced amount are different.",
                       "Ask for the order and price agreement to see which amount is right."),
    "Revenue with no delivery": ("Occurrence", "Revenue recorded but no delivery found.",
                                 "Ask for documentation that the sale happened (contract, delivery proof, payment)."),
    "Revenue with no invoice number": ("Occurrence", "Revenue posted without an invoice number (often manual entries).",
                                       "Ask for the documentation and explanation behind the posting."),
    "Delivered after year end, not in ledger (OK)": ("-", "Delivered and invoiced next year: correct cut-off.", "-"),
}

"""
procedures.py - further audit procedures (ISA 330), one or more for every assertion the SAF-T data can say
something about. Each procedure states which (area, assertion) pairs it gives evidence for, so the app can show
which ones the risk assessment REQUIRES (relevant assertions) and which are only extra.

Kinds of procedure:
  Test of details                       - looks at individual entries/balances (vouching, tracing, recalculation)
  Substantive analytical procedure      - compares a recorded amount with a precise expectation (ISA 520.5)
  Outside evidence (not in SAF-T)       - the data cannot answer it; the tool drafts the request instead
  Sampling (step 8)                     - monetary unit sampling, done on its own step

Result words: "Indicator found", "No indicator", "Not checked", "Items to vouch".
"""
import pandas as pd

from checks import FOUND, NONE_FOUND, NOT_CHECKED, completeness_signs
from saft_reader import in_range

TO_VOUCH = "Items to vouch"
TD, SAP, OUT, SAMPLE = ("Test of details", "Substantive analytical procedure (ISA 520.5)",
                        "Outside evidence (not in SAF-T)", "Sampling (step 8)")
REV, PUR, PAY, AR, AP, FA, DUT, PRV, BANK = ("Revenue", "Purchases and operating costs", "Payroll", "Trade receivables",
                                             "Trade payables", "Fixed assets and depreciation",
                                             "Public duties (VAT, tax, AGA, holiday pay)",
                                             "Provisions and other liabilities", "Bank")


def _nok(x):
    return f"{x:,.0f}".replace(",", " ")


def _proc(pid, title, covers, kind, isa, result, detail, follow_up="-", request=None, items=None,
          voucher_assertion=None, email_area=None):
    return {"id": pid, "title": title, "covers": covers, "kind": kind, "isa": isa, "result": result,
            "detail": detail, "follow_up": follow_up, "request": request if result != NONE_FOUND else None,
            "items": items if items is not None else pd.DataFrame(), "voucher_assertion": voucher_assertion,
            "email_area": email_area}


def _vouchers(p, mask, sign=1):
    """One row per voucher for the postings in mask."""
    x = p[mask]
    if x.empty:
        return pd.DataFrame(columns=["voucher", "date", "user", "description", "amount"])
    g = x.groupby("voucher").agg(date=("date", "first"), user=("user", "first"), description=("description", "first"),
                                 amount=("amount", "sum"), entered=("entered", "first"))
    g["amount"] = (g["amount"] * sign).round(2)
    return g.reset_index().sort_values("amount", ascending=False)


def run_procedures(data, materiality, prior=None, match=None):
    """All procedures. match = delivery list matching result (or None if not loaded)."""
    p = data["postings"]
    pm, trivial = materiality["performance"], materiality["trivial"]
    end, year = data["period_end"], data["period_end"].year
    signs = {s["sign"]: s for s in completeness_signs(data)}
    out = []

    def from_sign(pid, sign, covers, kind, isa, email_area, voucher_assertion=None):
        s = signs[sign]
        out.append(_proc(pid, sign, covers, kind, isa, s["result"], s["detail"], s["follow_up"], s["request"],
                         s["items"], voucher_assertion, email_area))

    # ---------------------------------------------------------------- REVENUE
    gl = p["journal_type"].astype(str).str.upper() == "GL"
    man = _vouchers(p, gl & in_range(p["account"], "3000", "3999"), -1)
    out.append(_proc("REV-1", "Manual entries posted directly to revenue", [(REV, "forekomst")], TD, "ISA 240.32, ISA 500",
                     FOUND if len(man) else NONE_FOUND,
                     f"{len(man)} manual voucher(s) in the general journal post to revenue accounts. Normal sales come "
                     "from the invoicing system (journal AR) with an invoice number." if len(man)
                     else "All revenue comes from the invoicing system.",
                     "Vouch each entry to documentation and approval.", None, man, "journalpost", "Salg"))
    if match is None:
        out.append(_proc("REV-2", "Match the client's delivery list to revenue (both directions)",
                         [(REV, "forekomst"), (REV, "fullstendighet"), (REV, "noyaktighet"), (REV, "periodisering")],
                         TD, "ISA 500 A31 (outside evidence), ISA 315 A190", NOT_CHECKED,
                         "Load the client's delivery list below to trace deliveries into the ledger (completeness) and "
                         "vouch revenue back to deliveries (occurrence, accuracy, cut-off).", "Load the delivery list.",
                         "Uttrekk fra ordre- eller lagersystemet over alle leveranser i perioden (leveringsdato, kunde, "
                         "fakturanummer og beløp).", None, None, "Salg"))
    else:
        for pid, outcome, cov, va in [
                ("REV-2", "Revenue with no delivery", [(REV, "forekomst")], "forekomst"),
                ("REV-3", "Revenue with no invoice number", [(REV, "forekomst")], "forekomst"),
                ("REV-4", "Delivered, not in ledger", [(REV, "fullstendighet")], None),
                ("REV-5", "Amount differs", [(REV, "noyaktighet")], "noyaktighet"),
                ("REV-6", "Delivered after year end, recorded as revenue", [(REV, "periodisering")], "periodisering")]:
            items = match[match["outcome"] == outcome]
            label = {"REV-2": "Vouch revenue to deliveries: revenue with no delivery",
                     "REV-3": "Vouch revenue to deliveries: revenue with no invoice number",
                     "REV-4": "Trace deliveries into the ledger: delivered but not recorded",
                     "REV-5": "Compare amounts: delivered amount differs from invoiced amount",
                     "REV-6": "Cut-off: delivered after year end but recorded as revenue this year"}[pid]
            req = None
            if pid == "REV-4" and len(items):
                req = ("Vi finner ikke følgende fakturaer i regnskapet: " + ", ".join(
                    f"{r['invoice']} (levert {r['delivery date']:%d.%m.%Y})" for _, r in items.iterrows())
                       + ". Vi ber om kopi av fakturaene og en kort forklaring.")
            cols = [c for c in ["voucher", "invoice", "delivery date", "invoice date", "delivered amount",
                                "recorded amount", "difference", "customer name", "description"] if c in items]
            out.append(_proc(pid, label, cov, TD, "ISA 500, ISA 315 A190", FOUND if len(items) else NONE_FOUND,
                             f"{len(items)} item(s)." if len(items) else "None found.",
                             "Ask for documentation for each item.", req, items[cols], va, "Salg"))
    from_sign("REV-7", "Gaps in sales invoice numbers", [(REV, "fullstendighet")], TD, "ISA 500", "Salg")
    from_sign("REV-8", "Revenue vs output VAT", [(REV, "klassifisering"), (DUT, "noyaktighet"), (DUT, "fullstendighet")],
              SAP, "ISA 520.5", "Salg", "klassifisering")
    last = end - pd.Timedelta(days=10)
    near = _vouchers(p, in_range(p["account"], "3000", "3999") & (p["date"] > last), -1)
    near = near[near["amount"].abs() > pm]
    out.append(_proc("REV-9", "Large revenue entries in the last 10 days of the year", [(REV, "periodisering")], TD,
                     "ISA 330 A11 (cut-off)", TO_VOUCH if len(near) else NONE_FOUND,
                     f"{len(near)} revenue voucher(s) above performance materiality (NOK {_nok(pm)}) dated after "
                     f"{last:%d.%m.%Y}. Check the delivery date for each." if len(near)
                     else "No large revenue entries just before year end.",
                     "Vouch to delivery documentation (date of delivery).", None, near, "periodisering", "Salg"))
    rev_lines = p[in_range(p["account"], "3000", "3999") & p["tax_code"].notna()]
    code_mismatch = rev_lines[rev_lines["account_name"].str.contains("avgiftspliktig", case=False, na=False)
                              & ~rev_lines["tax_code"].astype(str).isin(["3", "31", "32", "33"])]
    cm = _vouchers(p, p["voucher"].isin(code_mismatch["voucher"]) & in_range(p["account"], "3000", "3999"), -1)
    out.append(_proc("REV-10", "Revenue on a VAT-liable account posted with a non-VAT code",
                     [(REV, "klassifisering"), (DUT, "noyaktighet")], TD, "ISA 500", FOUND if len(cm) else NONE_FOUND,
                     f"{len(cm)} voucher(s): the account is for VAT-liable sales, but the VAT code says no VAT. "
                     "Either the account or the VAT code is wrong." if len(cm) else "VAT codes agree with the revenue accounts.",
                     "Ask what was sold; correct the account or the VAT return.", None, cm, "klassifisering", "Salg"))

    # ---------------------------------------------------------------- PURCHASES AND COSTS
    ap = p[p["supplier"].notna() & (p["amount"] < 0) & p["doc_id"].notna()]
    dup = ap.groupby(["supplier", "doc_id"]).filter(lambda g: g["voucher"].nunique() > 1)
    dup_v = dup.groupby(["supplier_name", "doc_id"]).agg(vouchers=("voucher", lambda v: ", ".join(sorted(set(v)))),
                                                         amount=("amount", lambda a: -a.sum())).reset_index()
    out.append(_proc("PUR-1", "Same supplier invoice number booked more than once", [(PUR, "forekomst")], TD, "ISA 500",
                     FOUND if len(dup_v) else NONE_FOUND,
                     f"{len(dup_v)} supplier invoice number(s) are booked on more than one voucher." if len(dup_v)
                     else "No supplier invoice is booked twice.",
                     "Check whether the invoice was also paid twice; ask the supplier for a credit note.", None,
                     dup_v.assign(voucher=dup_v["vouchers"].str.split(", ").str[-1]) if len(dup_v) else dup_v,
                     "forekomst", "Kostnader"))
    sup = data["suppliers"].copy()
    paid = p[p["supplier"].notna() & (p["amount"] < 0)].groupby("supplier")["amount"].sum().mul(-1)
    sup["booked this year"] = sup["id"].map(paid).fillna(0).round(2)
    no_org = sup[sup["orgnr"].isna() & (sup["booked this year"] > 0)]
    out.append(_proc("PUR-2", "Suppliers without an organisation number", [(PUR, "forekomst")], TD,
                     "ISA 240 A1 (misappropriation), Appendix 2", FOUND if len(no_org) else NONE_FOUND,
                     f"{len(no_org)} supplier(s) with invoices this year have no organisation number. A real Norwegian "
                     "business supplier is registered in Brønnøysundregistrene." if len(no_org)
                     else "All suppliers used this year have an organisation number.",
                     "Check the supplier in Brønnøysundregistrene; ask for the contract and proof of what was delivered.",
                     "Dokumentasjon for kjøp fra følgende leverandør(er): " + ", ".join(no_org["name"]) +
                     ". Vi ber om avtale, organisasjonsnummer og dokumentasjon på hva som er levert." if len(no_org) else None,
                     no_org[["id", "name", "bank", "booked this year"]], None, "Kostnader"))
    shared = sup[sup["bank"].notna() & sup["bank"].duplicated(keep=False)].sort_values("bank")
    out.append(_proc("PUR-3", "Different suppliers paid to the same bank account", [(PUR, "forekomst")], TD,
                     "ISA 240 A1 (misappropriation)", FOUND if len(shared) else NONE_FOUND,
                     f"{len(shared)} suppliers share {shared['bank'].nunique()} bank account(s). This is a classic sign of "
                     "a fictitious supplier." if len(shared) else "Every supplier has its own bank account.",
                     "Find out who owns the bank account and who created the supplier in the system.",
                     "Vi ber om dokumentasjon på bankkontonummer og kontaktperson for følgende leverandører: " +
                     ", ".join(shared["name"]) + "." if len(shared) else None,
                     shared[["id", "name", "orgnr", "bank", "booked this year"]], None, "Kostnader"))
    from_sign("PUR-4", "Recurring monthly cost with a missing month", [(PUR, "fullstendighet")], SAP, "ISA 520.5",
              "Kostnader")
    late = p[(p["date"] <= end) & (p["entered"] > end)]
    late_v = _vouchers(p, p["voucher"].isin(late["voucher"]) & (p["amount"] > 0))
    late_v = late_v[late_v["amount"] > trivial]
    out.append(_proc("PUR-5", "Entries dated in the year but registered after year end",
                     [(PUR, "periodisering"), (REV, "periodisering"), (PRV, "eksistens")], TD, "ISA 330 A11, ISA 560",
                     TO_VOUCH if len(late_v) else NONE_FOUND,
                     f"{len(late_v)} voucher(s) above clearly trivial were registered after {end:%d.%m.%Y} but dated in the "
                     "year. Year-end entries are normal, but each must belong to this year." if len(late_v)
                     else "No entries registered after year end.",
                     "Check that each entry belongs to this year (documents dated in the year).", None, late_v,
                     "periodisering", "Kostnader"))
    big = p[(in_range(p["account"], "6100", "7999") | in_range(p["account"], "4000", "4999"))
            & ~p["account"].astype(str).str.startswith("43") & (p["amount"] > pm)]
    sup_of = p.dropna(subset=["supplier_name"]).groupby("voucher")["supplier_name"].first()
    big_v = big[["voucher", "date", "account", "account_name", "description", "amount"]].assign(
        supplier=big["voucher"].map(sup_of))
    out.append(_proc("PUR-6", "Single costs above performance materiality: expense or asset?",
                     [(PUR, "klassifisering"), (FA, "klassifisering")], TD, "ISA 500; NRS/IAS 16 (capitalisation)",
                     TO_VOUCH if len(big_v) else NONE_FOUND,
                     f"{len(big_v)} cost posting(s) above NOK {_nok(pm)}. Large repairs and rebuilding may be "
                     "improvements that should be capitalised, and large 'other costs' must be documented." if len(big_v)
                     else "No single cost postings above performance materiality.",
                     "Read the invoice: maintenance (expense) or improvement (asset)?", None, big_v, "klassifisering",
                     "Kostnader"))
    out.append(_proc("PUR-7", "Invoices received and payments made after year end (unrecorded liabilities)",
                     [(PUR, "fullstendighet"), (AP, "fullstendighet"), (AP, "eksistens"), (PRV, "fullstendighet")],
                     OUT, "ISA 330 A11, ISA 501", NOT_CHECKED,
                     "SAF-T covers one year only, so invoices and payments in January-February are not in the file. "
                     "Search the next period for liabilities that belong to this year.",
                     "Ask for the list; compare with payables at year end.",
                     signs["Invoices and payments after year end (unrecorded liabilities)"]["request"]
                     + " Kontoutdrag fra de største leverandørene per 31.12.", None, None, "Leverandørgjeld"))

    # ---------------------------------------------------------------- VAT (lines)
    vat_lines = p[p["tax_amount"].notna() & p["tax_code"].astype(str).isin(["1", "3"]) & (p["amount"] != 0)].copy()
    vat_lines["expected VAT"] = (vat_lines["amount"].abs() * 0.25).round(2)
    vat_lines["difference"] = (vat_lines["tax_amount"].abs() - vat_lines["expected VAT"]).round(2)
    wrong = vat_lines[vat_lines["difference"].abs() > 1][["voucher", "date", "account", "description", "amount",
                                                         "tax_code", "tax_amount", "expected VAT", "difference"]]
    out.append(_proc("VAT-1", "Recalculate VAT on every line (25%)", [(DUT, "noyaktighet"), (PUR, "noyaktighet"),
                                                                      (REV, "noyaktighet")], TD, "ISA 500 A14 (recalculation)",
                     FOUND if len(wrong) else NONE_FOUND,
                     f"{len(wrong)} line(s) where the VAT amount is not 25% of the base." if len(wrong)
                     else f"VAT recalculated on {len(vat_lines):,} lines: all agree.",
                     "Check the invoice and the VAT code.", None, wrong, "noyaktighet", "Offentlige avgifter"))

    # ---------------------------------------------------------------- PAYROLL
    from_sign("PAY-1", "Payroll: employer's tax and holiday pay vs wages",
              [(PAY, "noyaktighet"), (PAY, "fullstendighet"), (DUT, "fullstendighet")], SAP, "ISA 520.5", "Lønn")
    out.append(_proc("PAY-2", "Reconcile wages to the A-melding (payroll reports to the authorities)",
                     [(PAY, "forekomst"), (PAY, "fullstendighet")], OUT, "ISA 500", NOT_CHECKED,
                     "SAF-T has no data per employee. The A-melding shows who was paid and how much, month by month.",
                     "Reconcile total wages to the A-melding; check employees against contracts.",
                     "Avstemming av lønn, feriepenger og arbeidsgiveravgift mot innsendte a-meldinger for året, "
                     "og ansattliste med arbeidsavtaler.", None, None, "Lønn"))

    # ---------------------------------------------------------------- TRADE RECEIVABLES
    cust = data["customers"]
    ar = p[in_range(p["account"], "1500", "1599") & p["customer"].notna()]
    # Invoices raised this year (a debit on the receivable). Credits to other invoice numbers are payments of
    # last year's invoices, so they reduce the opening balance.
    new_docs = set(ar.loc[ar["amount"] > 0, "doc_id"].dropna())
    this_year = ar[ar["doc_id"].isin(new_docs)]
    open_inv = this_year.groupby(["customer", "doc_id"]).agg(amount=("amount", "sum"), date=("date", "min")).reset_index()
    open_inv = open_inv[open_inv["amount"].abs() > 0.5]
    settled_old = ar[~ar["doc_id"].isin(new_docs)].groupby("customer")["amount"].sum()
    rows = []
    for _, c in cust.iterrows():
        for _, r in open_inv[open_inv["customer"] == c["id"]].iterrows():
            rows.append({"customer": c["name"], "invoice": r["doc_id"], "date": r["date"], "amount": round(r["amount"], 2),
                         "days old at year end": (end - r["date"]).days})
        older = round((c["opening"] or 0) + settled_old.get(c["id"], 0.0), 2)
        if abs(older) > 0.5:
            rows.append({"customer": c["name"], "invoice": "unpaid from last year (opening balance)",
                         "date": data["period_start"], "amount": older,
                         "days old at year end": (end - data["period_start"]).days + 1})
    ageing = pd.DataFrame(rows)
    if len(ageing):
        ageing["age"] = pd.cut(ageing["days old at year end"], [-1, 30, 60, 90, 100_000],
                               labels=["0-30 days", "31-60 days", "61-90 days", "over 90 days"])
        old = ageing[(ageing["days old at year end"] > 90) & (ageing["amount"] > 0)]
        summary = ageing.groupby("age", observed=False)["amount"].sum().round(2)
        out.append(_proc("AR-1", "Ageing of customer receivables (bad-debt risk)", [(AR, "verdsettelse")], TD,
                         "ISA 540, ISA 500", FOUND if len(old) else NONE_FOUND,
                         "Open items by age: " + "; ".join(f"{k}: NOK {_nok(v)}" for k, v in summary.items()) + ". "
                         + (f"{len(old)} item(s) older than 90 days (NOK {_nok(old['amount'].sum())}) - is a write-down "
                            "needed?" if len(old) else "Nothing older than 90 days."),
                         "Ask for payments after year end and management's assessment of old items.",
                         "Aldersfordelt kundereskontro per 31.12, oversikt over innbetalinger etter årsskiftet og ledelsens "
                         "vurdering av tapsrisiko for følgende eldre fordringer: " +
                         ", ".join(f"{r['customer']} (NOK {_nok(r['amount'])})" for _, r in old.iterrows()) + "."
                         if len(old) else None, ageing.sort_values("days old at year end", ascending=False), None,
                         "Kundefordringer"))
    credit = cust[cust["closing"] < -0.5][["id", "name", "closing"]]
    out.append(_proc("AR-2", "Customers with a credit balance", [(AR, "klassifisering")], TD, "ISA 500",
                     FOUND if len(credit) else NONE_FOUND,
                     f"{len(credit)} customer(s) owe us a negative amount: this is really a liability." if len(credit)
                     else "No customers with a credit balance.", "Reclassify to liabilities if material.", None, credit,
                     None, "Kundefordringer"))
    out.append(_proc("AR-3", "Confirm customer balances (ISA 505) - MUS sample", [(AR, "eksistens")], SAMPLE,
                     "ISA 505, ISA 530", NOT_CHECKED, "Select balances by monetary unit sampling in step 8 and send "
                     "confirmation requests; alternatively vouch to payments after year end.", "Step 8.", None, None,
                     None, "Kundefordringer"))
    out.append(_proc("AR-4", "Receivables pledged or sold (factoring)", [(AR, "rettigheter")], OUT, "ISA 500, ISA 505",
                     NOT_CHECKED, "Pledges and factoring agreements are not in the ledger.",
                     "Ask; check the bank confirmation and the Løsøreregisteret.",
                     "Opplysning om kundefordringene er pantsatt eller solgt (factoring), med eventuelle avtaler.",
                     None, None, "Kundefordringer"))

    # ---------------------------------------------------------------- TRADE PAYABLES
    debit = data["suppliers"][data["suppliers"]["closing"] > 0.5][["id", "name", "closing"]]
    out.append(_proc("AP-1", "Suppliers with a debit balance", [(AP, "klassifisering")], TD, "ISA 500",
                     FOUND if len(debit) else NONE_FOUND,
                     f"{len(debit)} supplier(s) with a debit balance (we have paid too much, or an invoice is missing)."
                     if len(debit) else "No suppliers with a debit balance.", "Ask why; reclassify to receivables.",
                     None, debit, None, "Leverandørgjeld"))

    # ---------------------------------------------------------------- FIXED ASSETS
    adds = _vouchers(p, p["voucher"].isin(p.loc[in_range(p["account"], "1000", "1299") & (p["amount"] > 0), "voucher"])
                     & in_range(p["account"], "1000", "1299"))
    out.append(_proc("FA-1", "Vouch additions to fixed assets", [(FA, "eksistens"), (FA, "klassifisering")], TD,
                     "ISA 500", TO_VOUCH if len(adds) else NONE_FOUND,
                     f"{len(adds)} addition(s), NOK {_nok(adds['amount'].sum())} in total." if len(adds)
                     else "No additions this year.", "Vouch to invoice; confirm the asset is in use.", None, adds,
                     "eksistens", "Anleggsmidler"))
    dep = p.loc[in_range(p["account"], "6000", "6099"), "amount"].sum()
    if prior is not None:
        pp = prior["postings"]
        dep_py = pp.loc[in_range(pp["account"], "6000", "6099"), "amount"].sum()
        open_py = prior["accounts"].loc[in_range(prior["accounts"]["account"], "1000", "1299"), "opening"].fillna(0).sum()
        open_cy = data["accounts"].loc[in_range(data["accounts"]["account"], "1000", "1299"), "opening"].fillna(0).sum()
        rate = dep_py / open_py if open_py else 0
        add_rows = p[in_range(p["account"], "1000", "1299") & (p["amount"] > 0)]
        weighted = sum(r["amount"] * (12 - r["date"].month + 0.5) / 12 for _, r in add_rows.iterrows())
        expected = rate * (open_cy + weighted)
        diff = dep - expected
        out.append(_proc("FA-2", "Depreciation: recalculate an expectation from last year's rate",
                         [(FA, "verdsettelse")], SAP, "ISA 520.5", FOUND if abs(diff) > pm else NONE_FOUND,
                         f"Last year: depreciation NOK {_nok(dep_py)} = {rate:.1%} of opening book value. Expected this "
                         f"year: {rate:.1%} x (opening {_nok(open_cy)} + additions weighted for months in use "
                         f"{_nok(weighted)}) = NOK {_nok(expected)}. Recorded: NOK {_nok(dep)}. Difference NOK {_nok(diff)} "
                         f"({'above' if abs(diff) > pm else 'below'} performance materiality).",
                         "Ask for the fixed asset register if the difference is above the threshold.",
                         "Anleggsregister (avskrivningsplan) per 31.12 med kostpris, levetid og årets avskrivning."
                         if abs(diff) > pm else None, None, None, "Anleggsmidler"))
    else:
        out.append(_proc("FA-2", "Depreciation: recalculate an expectation from last year's rate",
                         [(FA, "verdsettelse")], SAP, "ISA 520.5", NOT_CHECKED,
                         "Needs last year's SAF-T file (load it on the Start page).", "-",
                         "Anleggsregister (avskrivningsplan) per 31.12 med kostpris, levetid og årets avskrivning.",
                         None, None, "Anleggsmidler"))
    out.append(_proc("FA-3", "Ownership of fixed assets", [(FA, "rettigheter")], OUT, "ISA 500", NOT_CHECKED,
                     "Ownership, leasing and pledges are not in the ledger.", "Inspect invoices, leasing contracts, "
                     "Løsøreregisteret.", "Opplysning om eventuelle leieavtaler (leasing) og pantsettelser av driftsmidler.",
                     None, None, "Anleggsmidler"))

    # ---------------------------------------------------------------- PROVISIONS
    prv = _vouchers(p, p["voucher"].isin(p.loc[(in_range(p["account"], "2900", "2939") | in_range(p["account"], "2950", "2999"))
                                               & (p["amount"] < 0), "voucher"]) & (p["amount"] > 0))
    out.append(_proc("PRV-1", "Provisions and accruals booked during the year (estimates, ISA 540)",
                     [(PRV, "verdsettelse"), (PRV, "eksistens")], TD, "ISA 540, ISA 240.32b (bias in estimates)",
                     TO_VOUCH if len(prv) else NONE_FOUND,
                     f"{len(prv)} provision/accrual voucher(s), NOK {_nok(prv['amount'].sum())}. Each is an estimate: ask "
                     "for the calculation and the basis, and look for management bias." if len(prv)
                     else "No provisions booked this year.", "Ask for the calculation and basis; test it against "
                     "events after year end.", None, prv, "verdsettelse", "Annen gjeld"))

    # ---------------------------------------------------------------- BANK
    out.append(_proc("BANK-1", "Bank confirmation (ISA 505)", [(BANK, "eksistens"), (BANK, "rettigheter")], OUT,
                     "ISA 505", NOT_CHECKED, "Bank statements are not in SAF-T. The bank confirms balances, loans, "
                     "pledges and who can sign directly to the auditor.", "Send a bank confirmation request.",
                     "Kontoutskrift per 31.12 for alle bankkontoer. Vi sender også en bankbekreftelse direkte til banken.",
                     None, None, "Bank"))

    # ---------------------------------------------------------------- sampling references
    out.append(_proc("MUS-REV", "Vouch a sample of revenue to invoices and deliveries (MUS)", [(REV, "forekomst")],
                     SAMPLE, "ISA 530", NOT_CHECKED, "Monetary unit sampling in step 8.", "Step 8.", None, None, None, "Salg"))
    out.append(_proc("MUS-PUR", "Vouch a sample of purchases to invoices (MUS)", [(PUR, "forekomst")], SAMPLE, "ISA 530",
                     NOT_CHECKED, "Monetary unit sampling in step 8.", "Step 8.", None, None, None, "Kostnader"))
    return out


def coverage(register, procedures):
    """For every area and assertion: which procedures give evidence for it."""
    rows = []
    for _, r in register.iterrows():
        procs = [x for x in procedures if (r["area"], r["assertion"]) in x["covers"]]
        rows.append({"area": r["area"], "assertion": r["assertion label"], "RMM": r["RMM"],
                     "significant risk": r["significant risk"], "relevant": r["relevant"],
                     "procedures": ", ".join(x["id"] for x in procs) or "-",
                     "findings": sum(x["result"] == FOUND for x in procs)})
    return pd.DataFrame(rows)

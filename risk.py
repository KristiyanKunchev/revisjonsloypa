"""
risk.py - risk assessment (ISA 315 / ISA 240) and risk response (ISA 330).

The order follows the audit process (revisorloven § 9-4 (3) a, c, d, e):
  1. Understanding of the entity and its internal control  -> risk factors (questionnaire)       ISA 315.19-27
  2. Risk assessment procedures on the data (analytical review, balance changes, ratios)        ISA 315.14
  3. For each class of transactions / account balance and each assertion:
       likelihood  (base for the area + every risk factor that points to it)
       magnitude   (size of the area compared with materiality)
       -> inherent risk (IR) on a spectrum                                                       ISA 315.31, A208-A209
       fraud risk?  -> always a significant risk                                                  ISA 240.27-28
       relevant assertion (an identified risk of material misstatement)                         ISA 315.12(h)
       significant class/balance (has at least one relevant assertion)                          ISA 315.12(k)
  4. Control risk (CR): only assessed if we plan to rely on controls; otherwise RMM = IR          ISA 315.34, ISA 330.8
  5. RMM (risk of material misstatement) = IR combined with CR                                    ISA 200.13(n)
  6. Response: nature, timing and extent of further procedures follow the RMM                    ISA 330.6-7, 18, 21
"""
import pandas as pd

from saft_reader import in_range

LEVELS = ["Low", "Moderate", "High"]

# ------------------------------------------------------------------ classes of transactions and account balances
# assertions: {assertion key: base likelihood 1-3}. The base reflects the nature of the area before anything
# client-specific is known (e.g. estimates are subjective, liabilities are more likely to be understated).
AREAS = {
    "Revenue": {"kind": "Class of transactions", "ranges": [("3000", "3999")], "email": "Salg",
                "assertions": {"forekomst": 2, "fullstendighet": 1, "noyaktighet": 1, "periodisering": 2,
                               "klassifisering": 1},
                "base_why": {"forekomst": "ISA 240.26: presumed fraud risk in revenue recognition",
                             "periodisering": "Sales around year end are easily recorded in the wrong year"}},
    "Purchases and operating costs": {"kind": "Class of transactions", "ranges": [("4000", "4999"), ("6100", "7999")],
                                      "email": "Kostnader",
                                      "assertions": {"forekomst": 1, "fullstendighet": 1, "noyaktighet": 1,
                                                     "periodisering": 1, "klassifisering": 1}, "base_why": {}},
    "Payroll": {"kind": "Class of transactions", "ranges": [("5000", "5999")], "email": "Lønn",
                "assertions": {"forekomst": 1, "fullstendighet": 1, "noyaktighet": 1}, "base_why": {}},
    "Trade receivables": {"kind": "Account balance", "ranges": [("1500", "1599")], "email": "Kundefordringer",
                          "assertions": {"eksistens": 1, "verdsettelse": 2, "rettigheter": 1, "klassifisering": 1},
                          "base_why": {"verdsettelse": "Bad-debt allowance is an estimate (ISA 540)"}},
    "Trade payables": {"kind": "Account balance", "ranges": [("2400", "2499")], "email": "Leverandørgjeld",
                       "assertions": {"fullstendighet": 2, "eksistens": 1, "klassifisering": 1},
                       "base_why": {"fullstendighet": "Liabilities are more often understated than overstated"}},
    "Fixed assets and depreciation": {"kind": "Account balance", "ranges": [("1000", "1299"), ("6000", "6099")],
                                      "email": "Anleggsmidler",
                                      "assertions": {"eksistens": 1, "verdsettelse": 1, "klassifisering": 1,
                                                     "rettigheter": 1}, "base_why": {}},
    "Public duties (VAT, tax, AGA, holiday pay)": {"kind": "Account balance",
                                                   "ranges": [("2600", "2799"), ("2940", "2949")],
                                                   "email": "Offentlige avgifter",
                                                   "assertions": {"fullstendighet": 1, "noyaktighet": 1},
                                                   "base_why": {}},
    "Provisions and other liabilities": {"kind": "Account balance", "ranges": [("2900", "2939"), ("2950", "2999")],
                                         "email": "Annen gjeld",
                                         "assertions": {"verdsettelse": 2, "eksistens": 1, "fullstendighet": 1},
                                         "base_why": {"verdsettelse": "Provisions are estimates: subjective and uncertain (ISA 540)"}},
    "Bank": {"kind": "Account balance", "ranges": [("1900", "1999")], "email": "Bank",
             "assertions": {"eksistens": 1, "rettigheter": 1}, "base_why": {}},
}

ASSERTION_EN = {"forekomst": "Occurrence", "fullstendighet": "Completeness", "noyaktighet": "Accuracy",
                "periodisering": "Cut-off", "klassifisering": "Classification", "eksistens": "Existence",
                "verdsettelse": "Valuation", "rettigheter": "Rights and obligations",
                "presentasjon": "Presentation and disclosure"}
ASSERTION_NO = {"forekomst": "Forekomst / gyldighet", "fullstendighet": "Fullstendighet", "noyaktighet": "Nøyaktighet",
                "periodisering": "Periodisering", "klassifisering": "Klassifisering", "eksistens": "Eksistens",
                "verdsettelse": "Verdsettelse", "rettigheter": "Rettigheter og forpliktelser",
                "presentasjon": "Presentasjon"}


def assertion_label(a):
    return f"{ASSERTION_EN[a]} ({ASSERTION_NO[a].lower()})"


def area_of_account(account):
    a = str(account)
    for name, info in AREAS.items():
        if any(lo <= a <= hi for lo, hi in info["ranges"]):
            return name
    return None


# ------------------------------------------------------------------ understanding of the entity (questionnaire)
# Each answer is a risk factor. Fraud factors follow the fraud triangle (ISA 240 A1); error factors follow
# the inherent risk factors in ISA 315.12(f): complexity, subjectivity, change, uncertainty.
# effects: the (area, assertion) pairs the factor makes more likely to be misstated.
UNDERSTANDING = {
    "commission": {
        "question": "Sales staff or managers earn commission or a bonus based on sales",
        "type": "Fraud: incentive / pressure", "isa": "ISA 240 A1, Appendix 1",
        "effects": [("Revenue", "forekomst"), ("Revenue", "periodisering")], "fraud": True, "fs_level": False,
        "why": "Higher sales give higher pay, so there is an incentive to record sales that did not happen, "
               "or to record them too early."},
    "profit_pressure": {
        "question": "Management bonus, loan covenants or a planned sale of the company depend on reported profit",
        "type": "Fraud: incentive / pressure", "isa": "ISA 240 A1, Appendix 1",
        "effects": [("Revenue", "forekomst"), ("Trade payables", "fullstendighet"),
                    ("Provisions and other liabilities", "fullstendighet"), ("Trade receivables", "verdsettelse")],
        "fraud": True, "fs_level": True,
        "why": "Pressure to show a good result: overstate revenue, leave out costs and liabilities, avoid write-downs."},
    "tax_motive": {
        "question": "Owner-managed company where the owner benefits from a lower taxable profit",
        "type": "Fraud: incentive / pressure", "isa": "ISA 240 A1",
        "effects": [("Revenue", "fullstendighet"), ("Purchases and operating costs", "forekomst")],
        "fraud": True, "fs_level": False,
        "why": "Incentive to leave out sales or record private costs in the company."},
    "segregation": {
        "question": "Small accounting team: the same person can register, approve and pay (weak segregation of duties)",
        "type": "Fraud: opportunity", "isa": "ISA 240 A1 (opportunity), ISA 315.21-26 (control environment)",
        "effects": [("Purchases and operating costs", "forekomst")],
        "fraud": True, "fs_level": True,
        "why": "One person can create a supplier, book an invoice and pay it without anyone else seeing it."},
    "override_history": {
        "question": "Management has overridden controls before, or the company is dominated by one person",
        "type": "Fraud: attitude / rationalisation", "isa": "ISA 240 A1, ISA 240.31",
        "effects": [("Provisions and other liabilities", "verdsettelse")], "fraud": True, "fs_level": True,
        "why": "An attitude that rules do not apply raises the risk of management override across the accounts."},
    "new_system": {
        "question": "New accounting system, new chart of accounts or new accounting staff this year",
        "type": "Error: change", "isa": "ISA 315.12(f), Appendix 2",
        "effects": [("Revenue", "noyaktighet"), ("Purchases and operating costs", "klassifisering"),
                    ("Payroll", "noyaktighet"), ("Public duties (VAT, tax, AGA, holiday pay)", "noyaktighet")],
        "fraud": False, "fs_level": False,
        "why": "Changes cause errors: wrong VAT codes, wrong accounts, wrong set-up of payroll."},
    "complex_revenue": {
        "question": "Complex sales terms (discounts, returns, projects, deliveries around year end)",
        "type": "Error: complexity", "isa": "ISA 315.12(f), Appendix 2",
        "effects": [("Revenue", "noyaktighet"), ("Revenue", "periodisering")], "fraud": False, "fs_level": False,
        "why": "Complex terms make it harder to record the right amount in the right period."},
    "estimates": {
        "question": "Significant accounting estimates (provisions, bad-debt allowance, warranties)",
        "type": "Error: subjectivity / uncertainty", "isa": "ISA 315.12(f), ISA 540",
        "effects": [("Provisions and other liabilities", "verdsettelse"), ("Trade receivables", "verdsettelse")],
        "fraud": False, "fs_level": False,
        "why": "Estimates depend on judgement and on the future, so they can easily be wrong or biased."},
    "investments": {
        "question": "Large investments, rebuilding or repairs this year",
        "type": "Error: change / subjectivity", "isa": "ISA 315.12(f), Appendix 2",
        "effects": [("Fixed assets and depreciation", "klassifisering"), ("Fixed assets and depreciation", "eksistens"),
                    ("Purchases and operating costs", "klassifisering")], "fraud": False, "fs_level": False,
        "why": "It takes judgement to decide what is an asset (capitalise) and what is a cost (repair)."},
}

# The fictional demo client's case description and the answers that follow from it
DEMO_CASE = ("Demo Revisjonskunde AS sells building materials to businesses. The **sales staff earn commission** on "
             "what they sell. The accounting team is small: Anne invoices customers, Bjørn and Lars book and pay "
             "supplier invoices, Kari runs payroll, and the general manager **Ole has full access to everything** "
             "(no one approves his entries). This year the company **rebuilt its warehouse and bought a new packing "
             "machine**. Management says there are no significant estimates. We do **not** plan to test controls.")
DEMO_ANSWERS = ["commission", "segregation", "investments"]

# ------------------------------------------------------------------ what analytical review findings point to
FLAG_EFFECTS = {
    ("Revenue", True): [("Revenue", "forekomst"), ("Revenue", "periodisering")],
    ("Revenue", False): [("Revenue", "fullstendighet")],
    ("Gross margin %", True): [("Revenue", "periodisering"), ("Purchases and operating costs", "fullstendighet")],
    ("Gross margin %", False): [("Revenue", "fullstendighet"), ("Purchases and operating costs", "forekomst")],
    ("Cost of goods", True): [("Purchases and operating costs", "forekomst"), ("Purchases and operating costs", "periodisering")],
    ("Cost of goods", False): [("Purchases and operating costs", "fullstendighet")],
    ("Other operating costs", True): [("Purchases and operating costs", "forekomst"),
                                      ("Purchases and operating costs", "klassifisering")],
    ("Other operating costs", False): [("Purchases and operating costs", "fullstendighet")],
    ("Payroll", True): [("Payroll", "forekomst")],
    ("Payroll", False): [("Payroll", "fullstendighet")],
    ("Depreciation", True): [("Fixed assets and depreciation", "verdsettelse")],
    ("Depreciation", False): [("Fixed assets and depreciation", "verdsettelse")],
}


def data_indicators(data, materiality, flags, balance_changes, ratios):
    """Risk indicators found by the risk assessment procedures on the data (ISA 315.14).
    Returns a list of {source, text, effects}."""
    pm = materiality["performance"]
    out = []
    for _, f in flags[flags["status"] == "To investigate"].iterrows():
        up = f["difference"] > 0
        effects = FLAG_EFFECTS.get((f["area"], up), [])
        if effects:
            sign = f"+{f['difference %']:.0f}%" if pd.notna(f["difference %"]) else f"{f['difference']:+.1f} pts"
            out.append({"source": "Analytical review",
                        "text": f"{f['area']} in {f['month']} {'higher' if up else 'lower'} than expected ({sign})",
                        "effects": effects})
    for _, b in balance_changes[balance_changes["above PM"]].iterrows():
        area = area_of_account(b["account"])
        if area is None:
            continue
        asset = str(b["account"])[0] == "1"
        grows = (b["change"] > 0) if asset else (b["change"] < 0)   # liabilities are negative (credit)
        if asset and grows:
            effects = [(area, a) for a in ("eksistens", "verdsettelse") if a in AREAS[area]["assertions"]]
        elif not asset and grows:
            effects = [(area, a) for a in ("verdsettelse", "eksistens", "noyaktighet") if a in AREAS[area]["assertions"]][:2]
        else:
            effects = [(area, a) for a in ("fullstendighet",) if a in AREAS[area]["assertions"]]
        if effects:
            out.append({"source": "Balance sheet changes",
                        "text": f"{b['account']} {b['name']} changed by NOK {b['change']:,.0f}".replace(",", " "),
                        "effects": effects})
    r = ratios.set_index("ratio")
    if "Days sales outstanding (DSO)" in r.index:
        o, c = r.loc["Days sales outstanding (DSO)", "opening"], r.loc["Days sales outstanding (DSO)", "closing"]
        if pd.notna(o) and pd.notna(c) and o and c > o * 1.25:
            out.append({"source": "Key ratios", "text": f"Customers pay slower: DSO {o:.0f} -> {c:.0f} days",
                        "effects": [("Trade receivables", "verdsettelse"), ("Trade receivables", "eksistens")]})
    p = data["postings"]
    gl = p[p["journal_type"].astype(str).str.upper().isin(["GL"])]
    rev = gl[in_range(gl["account"], "3000", "3999")]
    if len(rev):
        out.append({"source": "Ledger facts",
                    "text": f"{rev['voucher'].nunique()} manual (GL) voucher(s) post directly to revenue",
                    "effects": [("Revenue", "forekomst")]})
    prov = gl[(in_range(gl["account"], "2900", "2939") | in_range(gl["account"], "2950", "2999")) & (gl["amount"] < 0)]
    if prov["amount"].abs().sum() > pm:
        out.append({"source": "Ledger facts",
                    "text": f"Manual provisions/accruals booked: NOK {prov['amount'].abs().sum():,.0f}".replace(",", " "),
                    "effects": [("Provisions and other liabilities", "verdsettelse"),
                                ("Provisions and other liabilities", "eksistens")]})
    add = p[in_range(p["account"], "1000", "1299") & (p["amount"] > 0)]
    if add["amount"].sum() > pm:
        out.append({"source": "Ledger facts",
                    "text": f"Fixed asset additions: NOK {add['amount'].sum():,.0f}".replace(",", " "),
                    "effects": [("Fixed assets and depreciation", "eksistens"),
                                ("Fixed assets and depreciation", "klassifisering")]})
    return out


def area_size(data, area):
    """How big the area is: the year's movement for classes of transactions, the largest of opening and
    closing balance for account balances."""
    p, acc = data["postings"], data["accounts"]
    info = AREAS[area]
    mask_p = pd.Series(False, index=p.index)
    mask_a = pd.Series(False, index=acc.index)
    for lo, hi in info["ranges"]:
        mask_p |= in_range(p["account"], lo, hi)
        mask_a |= in_range(acc["account"], lo, hi)
    if info["kind"] == "Class of transactions":
        return abs(p.loc[mask_p, "amount"].sum())
    bal = acc[mask_a]
    pl_part = 0.0
    if area == "Fixed assets and depreciation":
        pl_part = 0.0  # depreciation is part of the valuation, the balance decides the size
    return max(abs(bal["opening"].fillna(0).sum()), abs(bal["closing"].fillna(0).sum())) + pl_part


def magnitude(size, materiality):
    """Consequence: how big a misstatement in this area could be, measured against materiality."""
    if size < materiality["performance"]:
        return 1, "Low (area below performance materiality)"
    if size < 10 * materiality["overall"]:
        return 2, f"Moderate ({size / materiality['overall']:.1f} x materiality)"
    return 3, f"High ({size / materiality['overall']:.0f} x materiality)"


# IR = likelihood x magnitude, on a spectrum (ISA 315 A209). Rows: likelihood 1-3, columns: magnitude 1-3.
IR_MATRIX = {1: ["Low", "Low", "Low"], 2: ["Low", "Moderate", "Moderate"], 3: ["Moderate", "High", "High"]}


# ------------------------------------------------------------------ control risk: preliminary (ISA 315) -> tested (ISA 330)
# ISA 315.26/34: at the risk assessment stage the auditor evaluates design and implementation of the relevant
# controls and makes a PRELIMINARY assessment of control risk - only if he plans to test operating effectiveness.
# ISA 330.8-17: the tests of controls are a further audit procedure. Their result confirms or revises CR.
CONTROL_PLAN = ["Not relying (CR max)", "Plan to rely: design and implementation OK",
                "Design or implementation not OK (CR max)"]
CONTROL_TEST = ["Not tested yet", "Operating effectively", "Not operating effectively"]

CR_TEXT = {
    "none": "Maximum (not relying on controls: RMM = IR, ISA 315.34)",
    "di_not_ok": "Maximum (design or implementation not OK, ISA 315.26; report the deficiency, ISA 265)",
    "planned": "Preliminary: reduced (we plan to rely; must be confirmed by tests of controls, ISA 330.8)",
    "effective": "Reduced (tests of controls: operating effectively, ISA 330.8)",
    "not_effective": "Maximum (tests of controls: NOT operating effectively; assessment revised, ISA 330.17, ISA 315.37)",
}

# The key control the auditor would typically test in each area (suggestion shown in the tests of controls).
KEY_CONTROLS = {
    "Revenue": "Invoices are only created from an approved order and a registered delivery. Test: pick invoices and "
               "check that each has an approved order and a delivery note before the invoice date.",
    "Purchases and operating costs": "Supplier invoices are approved (attestert) by someone other than the person who "
               "books and pays them. Test: check approval evidence on a sample of supplier invoices; check in the "
               "ledger which users post supplier invoices and payments.",
    "Payroll": "Changes in salary and new employees are approved by the manager; payroll is reconciled to the "
               "A-melding every month. Test: inspect approvals and the monthly reconciliations.",
    "Trade receivables": "The customer ledger is reconciled to the general ledger every month, and overdue items are "
               "followed up. Test: inspect reconciliations and follow-up for a sample of months.",
    "Trade payables": "Supplier statements are reconciled to the supplier ledger. Test: inspect the reconciliations "
               "for a sample of suppliers and months.",
    "Fixed assets and depreciation": "Investments are approved by the board / general manager, and the fixed asset "
               "register is reconciled to the ledger. Test: inspect approvals for the additions.",
    "Public duties (VAT, tax, AGA, holiday pay)": "The VAT return is reconciled to the ledger and reviewed before it is "
               "filed. Test: inspect the reconciliation and review for a sample of terms.",
    "Provisions and other liabilities": "Estimates are prepared with documentation and approved by management. Test: "
               "inspect the documentation and approval of the provisions.",
    "Bank": "Bank reconciliations are prepared monthly and reviewed by another person. Test: inspect the "
            "reconciliations and evidence of review for a sample of months.",
}


def control_status(plan, test):
    """Combine the preliminary assessment (step 2, ISA 315) with the test result (step 6, ISA 330)."""
    if plan == CONTROL_PLAN[2]:
        return "di_not_ok"
    if plan != CONTROL_PLAN[1]:
        return "none"
    return {CONTROL_TEST[1]: "effective", CONTROL_TEST[2]: "not_effective"}.get(test, "planned")


def build_register(data, materiality, answers, indicators, controls=None, overrides=None, rebut_revenue=None):
    """The risk register: one row per area and assertion.
    answers:   list of UNDERSTANDING keys the auditor ticked
    indicators: data_indicators(...)
    controls:  {area: control_status(...)}: 'none' | 'di_not_ok' | 'planned' | 'effective' | 'not_effective'
    overrides: {(area, assertion): (likelihood 1-3, comment)} - the auditor's own judgement
    rebut_revenue: reason text if the presumed revenue fraud risk is rebutted (ISA 240.47), else None
    """
    controls, overrides = controls or {}, overrides or {}
    rows = []
    for area, info in AREAS.items():
        size = area_size(data, area)
        mag, mag_text = magnitude(size, materiality)
        ctrl = controls.get(area, "none")
        for a, base in info["assertions"].items():
            reasons, fraud_reasons = [], []
            if base > 1:
                reasons.append(f"Nature of the area: {info['base_why'].get(a, 'higher inherent risk')}")
            n_understanding = 0
            for k in answers:
                q = UNDERSTANDING[k]
                if (area, a) in q["effects"]:
                    n_understanding += 1
                    reasons.append(f"Understanding: {q['question'].lower()} ({q['type'].lower()})")
                    if q["fraud"]:
                        fraud_reasons.append(q["type"])
            data_hits = [ind for ind in indicators if (area, a) in ind["effects"]]
            for ind in data_hits:
                reasons.append(f"{ind['source']}: {ind['text']}")
            # Each risk factor from the understanding adds one step. The data adds ONE step however many
            # indicators point here (they are signs of the same thing, not independent risks).
            raw = base + n_understanding + (1 if data_hits else 0)
            likelihood = min(3, raw)
            presumed = area == "Revenue" and a == "forekomst"
            if presumed and not rebut_revenue:
                fraud_reasons.insert(0, "presumed risk in revenue recognition (ISA 240.26-27)")
            comment = ""
            if (area, a) in overrides:
                likelihood, comment = overrides[(area, a)]
            ir = IR_MATRIX[likelihood][mag - 1]
            fraud = bool(fraud_reasons) and mag >= 2
            # Upper end of the spectrum: more reasons than needed for "high" (raw score 4+) AND high magnitude
            upper_end = raw >= 4 and mag == 3 and (area, a) not in overrides
            significant = fraud or upper_end
            relevant = significant or ir != "Low"
            if significant:
                ir = "High"
            cr = CR_TEXT[ctrl]
            if ctrl in ("planned", "effective") and not significant:
                rmm = LEVELS[max(0, LEVELS.index(ir) - 1)]
            else:
                rmm = ir
                if ctrl in ("planned", "effective"):
                    cr += ". Significant risk: RMM stays high, tests of details still required (ISA 330.15, 330.21)"
            sig_why = []
            if fraud:
                sig_why.append("fraud risk: " + "; ".join(dict.fromkeys(fraud_reasons)) + " (ISA 240.28)")
            if upper_end:
                sig_why.append("upper end of the spectrum: high likelihood and high magnitude (ISA 315.12(l))")
            rows.append({
                "area": area, "kind": info["kind"], "assertion": a, "assertion label": assertion_label(a),
                "size": round(size, 2), "likelihood": LEVELS[likelihood - 1], "magnitude": mag_text,
                "inherent risk": ir, "fraud risk": "Yes" if fraud else "No",
                "significant risk": "Yes" if significant else "No", "relevant": "Yes" if relevant else "No",
                "control risk": cr, "controls": ctrl, "RMM": rmm, "why": " | ".join(reasons) or "No risk factors identified",
                "significant because": "; ".join(sig_why), "auditor comment": comment,
                "material area": "Yes" if mag >= 2 else "No", "lik_n": likelihood, "mag_n": mag})
    return pd.DataFrame(rows)


def fs_level_risks(answers):
    """Risks at the financial statement level (ISA 315.28(a)): they affect many assertions at once."""
    out = [{"risk": "Management override of controls", "why": "Present in every entity (ISA 240.31): management can "
            "override controls through journal entries, estimates and unusual transactions.",
            "response": "Journal entry testing (ISA 240.32a), review of estimates for bias (32b), "
                        "unusual transactions (32c). Step 7."}]
    for k in answers:
        q = UNDERSTANDING[k]
        if q["fs_level"]:
            out.append({"risk": q["question"], "why": q["why"],
                        "response": "Overall response (ISA 330.5): more professional scepticism, experienced staff "
                                    "on the engagement, an element of unpredictability in the procedures."})
    return pd.DataFrame(out)


# ------------------------------------------------------------------ ISA 330: response to the assessed risk
CONFIDENCE_FOR = {"Low": 63, "Moderate": 86, "High": 90, "Significant": 95}


def risk_grade(row):
    return "Significant" if row["significant risk"] == "Yes" else row["RMM"]


def response_for(row):
    """Nature, timing and extent of the further audit procedures for one area/assertion (ISA 330.7)."""
    grade = risk_grade(row)
    if row["material area"] == "No":
        return {"grade": "Not material", "nature": "No further procedures needed: the area is below performance materiality.",
                "timing": "-", "extent": "-", "confidence": None}
    resp = _response(grade)
    if row.get("controls") in ("planned", "effective"):
        resp["nature"] = ("Combined approach: tests of controls (ISA 330.8-10) to confirm the reduced control risk, "
                          "then " + resp["nature"][0].lower() + resp["nature"][1:])
    return resp


def _response(grade):
    if grade == "Low":
        return {"grade": "Low",
                "nature": "Substantive analytical procedures (ISA 520.5). Every material area gets some substantive work, "
                          "even when the risk is low (ISA 330.18).",
                "timing": "Interim or year end.", "extent": "Analytics; no sample needed.", "confidence": 63}
    if grade == "Moderate":
        return {"grade": "Moderate",
                "nature": "Substantive analytical procedures + tests of details on targeted items.",
                "timing": "At year end.", "extent": "MUS sample at 86% confidence (moderate assurance from the sample).",
                "confidence": 86}
    if grade == "High":
        return {"grade": "High",
                "nature": "Tests of details (vouching or tracing) + analytics. More persuasive evidence (ISA 330.7b).",
                "timing": "At and after the balance sheet date.",
                "extent": "MUS sample at 90% confidence + all items above performance materiality.", "confidence": 90}
    return {"grade": "Significant",
            "nature": "Tests of details are required (ISA 330.21). Use the most reliable evidence: external "
                      "documents and confirmations (ISA 505), not only explanations from the client (ISA 500 A31).",
            "timing": "At and after the balance sheet date (not at an interim date).",
            "extent": "MUS sample at 95% confidence + all items above performance materiality + targeted testing "
                      "of every item flagged by the procedures.", "confidence": 95}


def response_plan(register):
    rows = []
    for _, r in register.iterrows():
        resp = response_for(r)
        rows.append({"area": r["area"], "assertion": r["assertion"], "assertion label": r["assertion label"],
                     "RMM": r["RMM"], "significant risk": r["significant risk"], "response level": resp["grade"],
                     "nature": resp["nature"], "timing": resp["timing"], "extent": resp["extent"],
                     "confidence": resp["confidence"]})
    return pd.DataFrame(rows)


GRADE_ORDER = {"Significant": 0, "High": 1, "Moderate": 2, "Low": 3, "Not material": 4}


def area_grade(plan, area):
    """The highest response level of any assertion in the area (used to order the work)."""
    grades = plan.loc[plan["area"] == area, "response level"]
    return min(grades, key=lambda g: GRADE_ORDER[g]) if len(grades) else "Not material"

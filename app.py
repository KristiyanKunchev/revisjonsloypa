"""
app.py - Revisjonsløypa (risk-based audit analytics on SAF-T). The web interface that follows the audit process step by step.
Start it with:  streamlit run app.py

The order follows revisorloven § 9-4 (3) and the ISAs. Each step uses the results of the step before:
  1 Data (ISA 500)                       can we trust the population?
  2 Understanding + materiality          risk factors (ISA 315.19-27, ISA 240 A1), control approach, ISA 320
  3 Analytical review (ISA 315.14)       where in the accounts do the numbers point to risk?
  4 Risk assessment (ISA 315.28-34)      IR = likelihood x magnitude, CR, RMM, significant risks
  5 Response (ISA 330)                   nature, timing and extent follow the RMM
  6 Substantive procedures               every assertion the data can test; planned vs extra
  7 Journal entries (ISA 240.32)         scope set by the fraud risk factors
  8 Sampling (ISA 530)                   confidence level set by the RMM
  9 Evaluation and summary               was the risk confirmed? revise (ISA 315.37), request email, working paper
"""
import datetime as dt
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from checks import (FAIL, FOUND, NONE_FOUND, NOT_CHECKED, PASS, account_reconciliation, data_check, guess_columns,
                    match_deliveries, opening_balance_check, read_delivery_list)
from emails import ASSERTIONS, available_assertions, build_email, eml_file, mailto_link, main_area
from engine import DEFAULT_SETTINGS, RULES, explain_voucher, run_tests
from planning import (BENCHMARKS, balance_changes, benchmarks, calculate_materiality, expectations, key_ratios,
                      monthly_fluctuations, monthly_pl, trial_balance)
from procedures import OUT, SAMPLE, TO_VOUCH, coverage, run_procedures
from report import working_paper
from risk import (AREAS, CONFIDENCE_FOR, DEMO_ANSWERS, DEMO_CASE, GRADE_ORDER, IR_MATRIX, LEVELS, UNDERSTANDING,
                  CONTROL_PLAN, CONTROL_TEST, CR_TEXT, KEY_CONTROLS, area_grade, area_of_account, build_register,
                  control_status, data_indicators, fs_level_risks, response_plan)
from sampling import CONFIDENCE_LEVELS, POPULATIONS, build_population, evaluate_mus, sample_size, select_mus
from saft_reader import read_saft

st.set_page_config(page_title="Revisjonsløypa", page_icon="📒", layout="wide")

HERE = Path(__file__).parent
DEMO_SAFT, DEMO_DELIVERIES, DEMO_PRIOR = HERE / "saft.xml", HERE / "demo_leveranseliste.csv", HERE / "saft_2024.xml"
METHOD_AVG, METHOD_PY = "Average of the other months", "Same month in prior year(s), adjusted for growth"
BLUE, ORANGE = "#257de0", "#f47230"
N_STEPS = 9
ICON = {PASS: "✅", FAIL: "❌", NOT_CHECKED: "⚪", "Partly checked": "🟡", FOUND: "⚠️", NONE_FOUND: "✅", TO_VOUCH: "🔍"}
GRADE_ICON = {"Significant": "🔴", "High": "🟠", "Moderate": "🟡", "Low": "🟢", "Not material": "⚪"}
# Which risk (area, assertion) each sampling population answers
SAMPLE_LINK = dict(zip(POPULATIONS, [("Revenue", "forekomst"), ("Purchases and operating costs", "forekomst"),
                                     ("Trade receivables", "eksistens")]))

# ======================================================================  "?" help texts: what each feature fixes
HELP = {
    "step1": "FIXES: testing a population that is incomplete. If vouchers were lost or changed when the file was "
             "exported, every later test would be built on wrong data (ISA 500: reliability of client data).",
    "step2": "FIXES: risk assessment without a basis. Before we can say where the risk is, we must understand the "
             "business, its incentives and its controls (revisorloven § 9-4 (3) a, ISA 315.19-27), and decide how "
             "big an error must be to matter (ISA 320).",
    "step3": "FIXES: looking for risk blindly. Comparing the numbers with an expectation shows WHERE in the accounts "
             "something is unusual. It is a risk assessment procedure (ISA 315.14), not evidence.",
    "step4": "FIXES: 'audit everything the same way'. Each class of transactions and balance is scored per assertion: "
             "inherent risk (likelihood x magnitude), control risk, and the risk of material misstatement (RMM).",
    "step5": "FIXES: procedures that don't match the risk. ISA 330 says the nature, timing and extent of the work must "
             "respond to the assessed RMM. Higher risk = more reliable evidence, later timing, bigger samples.",
    "step6": "FIXES: assertions nobody tests. Every assertion the SAF-T data can say something about has a procedure, "
             "and the risk assessment decides which ones are REQUIRED. Where the data can't answer, a request is drafted.",
    "step7": "FIXES: manual filtering in Excel, one criterion at a time. All vouchers are scored on all ISA 240 "
             "fraud characteristics at once, and the scope follows the fraud risk factors from step 2.",
    "step8": "FIXES: picking items by gut feeling, and the same sample size whatever the risk. The confidence level "
             "comes from the RMM in step 4, so a higher risk gives a bigger sample.",
    "step9": "FIXES: a risk assessment that is never revisited. Results are compared with the planned risk: findings "
             "in a low-risk area mean the assessment must be revised (ISA 315.37, ISA 330.25). Then one request "
             "email and one working paper.",
    "demo": "Loads a fictional company (2025) with problems planted on purpose, and a short case description.",
    "upload": "Any Norwegian SAF-T Financial XML file (v1.30). Demo only: never upload real client data here.",
    "prior": "AIMED AT: two problems. 1) Seasonality: a busy summer looks 'unusual' when compared with the average of "
             "the year, but not when compared with last summer. 2) Opening balances (ISA 510): this year must "
             "start exactly where last year ended. It also allows the depreciation recalculation in step 6.",
    "materiality": "AIMED AT: deciding how big a misstatement must be to change a user's decision (ISA 320). It sets "
                   "the magnitude scale in the risk assessment and the thresholds in every later step.",
    "pct": "The % of the benchmark. Lower % = lower materiality = more work. Firms set ranges in their methodology.",
    "om": "Overall materiality: misstatements above this (alone or together) would make the financial statements "
          "materially wrong.",
    "pm": "Performance materiality: a lower working limit, so that undetected and uncorrected small errors together "
          "do not add up to overall materiality.",
    "ct": "Clearly trivial: errors below this are not even collected (ISA 450).",
    "understanding": "AIMED AT: identifying risk factors. Fraud factors follow the fraud triangle (ISA 240 A1: "
                     "incentive/pressure, opportunity, attitude). Error factors follow ISA 315.12(f): complexity, "
                     "subjectivity, change, uncertainty. Every ticked factor raises the likelihood for the assertions "
                     "it points to in step 4.",
    "controls": "AIMED AT: a PRELIMINARY assessment of control risk, which is all the risk assessment stage can give. "
                "ISA 315.26: we evaluate whether the relevant controls are designed well and actually implemented "
                "(e.g. by inquiry + observation or a walkthrough). Only if we then plan to test whether they work all "
                "year (ISA 330.8) can CR be set below maximum (ISA 315.34). The test itself is a further audit "
                "procedure under ISA 330 and is recorded in step 6; if it fails, CR goes back to maximum.",
    "toc": "AIMED AT: confirming the preliminary control risk from step 2. Tests of controls (ISA 330.8-10) give "
           "evidence that a control operated effectively THROUGH THE YEAR - not only that it exists. If the test "
           "shows deviations, CR goes back to maximum, RMM rises and the substantive work in step 5 grows "
           "(ISA 330.16-17, ISA 315.37). A control deficiency is reported to management (ISA 265).",
    "analytics": "AIMED AT: finding where the risk is (ISA 315.14). It compares each month with an expectation. "
                 "Every unexplained difference becomes a risk indicator in step 4.",
    "method": "Average of the other months ignores seasonality. Same month last year (scaled to this year's size) "
              "removes normal seasonal peaks, so only the truly unusual months remain.",
    "threshold": "A month is flagged when it differs by more than this % AND by more than performance materiality.",
    "compare": "Months where actual differs too much from the expectation. 'Possible risk' says which assertion it "
               "points to; 'status' shows whether the auditor has explained it.",
    "explain": "AIMED AT: known one-offs distorting the expectation. The month is left out when the expectation for "
               "the OTHER months is calculated, it stays visible as 'Explained', it is NOT sent to the risk "
               "assessment, and the reason goes into the working paper (ISA 230).",
    "balance": "Balance sheet accounts that moved by more than performance materiality. Each becomes a risk "
               "indicator for its area in step 4.",
    "ratios": "Key ratios at opening and closing. A big change in days sales outstanding becomes a valuation risk "
              "indicator for receivables.",
    "matrix": "Inherent risk = likelihood x magnitude (ISA 315 A208). Each square counts the assertions with that "
              "combination. Top right is the upper end of the spectrum.",
    "register": "One row per class of transactions/account balance and assertion. 'Why' lists every risk factor "
                "behind the likelihood, so the assessment can be explained and documented.",
    "override": "AIMED AT: the auditor's own judgement. The tool scores; the auditor decides. Change the likelihood "
                "with a written reason (ISA 230), and everything after this step follows your judgement.",
    "rebut": "ISA 240.27 presumes a fraud risk in revenue recognition. It can be rebutted (e.g. one simple type of "
             "revenue), but the reason must be documented (ISA 240.47).",
    "response": "Nature = what kind of procedure; timing = when; extent = how much. All three follow the RMM "
                "(ISA 330.7). Significant risks need tests of details (ISA 330.21).",
    "extent": "The same population at different risk levels. This is the consequence of the risk assessment: "
              "the sample size depends on the RMM.",
    "procedures": "Planned = gives evidence for an assertion with an identified risk (relevant). Extra = the data is "
                  "free to test, so it is run anyway; a finding there means the risk assessment must be revised.",
    "deliveries": "AIMED AT: proving completeness and cut-off with evidence from OUTSIDE the ledger. Deliveries are "
                  "traced into the ledger (completeness) and revenue is vouched back to deliveries (occurrence).",
    "je_auto": "The number of vouchers to test and the points for some rules follow the fraud risk factors from "
               "step 2. Turn off to set everything by hand.",
    "rules": "Turn off rules that don't fit and give more points to the risks you assessed as high.",
    "top": "The vouchers with the highest risk scores: the ones to test first. A high score means 'look here', "
           "not 'fraud'.",
    "drill": "Every point is explained in plain language, so you can document why the voucher was selected.",
    "assertion": "The assertion decides WHAT evidence to ask for: occurrence needs proof the transaction happened, "
                 "cut-off needs proof of WHEN, accuracy needs proof of the amount.",
    "add_request": "Adds this voucher to ONE combined request to the client (step 9) instead of a separate email.",
    "population": "What to sample from. The population decides which assertion the sample gives evidence for.",
    "confidence": "How much assurance you need from this sample. Set from the RMM in step 4 unless you override it.",
    "tm": "Tolerable misstatement: the most error you can accept in this population. Usually performance materiality.",
    "expected": "Error you expect to find (e.g. from last year). More expected error = bigger sample.",
    "evaluate": "Errors found are projected to the population and an allowance for sampling risk is added "
                "(upper misstatement limit).",
    "evaluation": "AIMED AT: closing the loop. For each assertion: what did we plan, what did we find, and does the "
                  "risk assessment still hold? (ISA 330.25-26, ISA 315.37)",
    "connected": "A voucher found by several independent steps is the strongest lead and should be followed up first.",
    "email": "One neutral Norwegian email, grouped by area and assertion. Nothing is sent: you review the draft and "
             "send it yourself.",
    "excel": "AIMED AT: documentation (ISA 230). Understanding, risk register, response plan, procedures, results and "
             "requests in one file for the audit file.",
}

# ======================================================================  session state
DEFAULTS = {
    "w_exp_method": METHOD_PY, "w_benchmark": "Profit before tax", "w_pct": 5.0, "w_pm_pct": 75, "w_trivial_pct": 5,
    "w_fluct_pct": 50, "w_days_end": DEFAULT_SETTINGS["days_before_period_end"],
    "w_backdate": DEFAULT_SETTINGS["backdating_days"], "w_reversal": DEFAULT_SETTINGS["reversal_days"],
    "w_dup": DEFAULT_SETTINGS["duplicate_days"], "w_top_n": 25, "w_manual": ", ".join(DEFAULT_SETTINGS["manual_journals"]),
    "w_weak": ", ".join(DEFAULT_SETTINGS["weak_words"]), "w_je_auto": True, "w_sample_auto": True,
    "w_pop": list(POPULATIONS)[0], "w_conf": 86, "w_use_pm": True, "w_tm": 100_000, "w_expected": 0, "w_seed": 2025,
    "w_recipient": "", "w_to": "", "w_auditor": "", "w_deadline": dt.date.today() + dt.timedelta(days=14),
    "w_rebut": False, "w_rebut_reason": "", "w_only_relevant": True,
}
for r, (pts, _, _) in RULES.items():
    DEFAULTS[f"w_on_{r}"], DEFAULTS[f"w_pts_{r}"] = True, float(pts)
for k in UNDERSTANDING:
    DEFAULTS[f"w_q_{k}"] = False
for i, _ in enumerate(AREAS):
    DEFAULTS[f"w_ctrl_{i}"] = CONTROL_PLAN[0]
    DEFAULTS[f"w_toc_{i}"] = CONTROL_TEST[0]
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)
# Streamlit forgets a widget's value when its page is not shown. Re-saving the values here keeps
# every setting when the user moves between steps.
for k in [k for k in st.session_state if k.startswith("w_")]:
    st.session_state[k] = st.session_state[k]
for k, v in {"file_bytes": None, "file_name": None, "deliv_bytes": None, "deliv_name": None, "is_demo": False,
             "requests": [], "general_requests": [], "audited": {}, "prior_files": [], "exclusions": [],
             "risk_overrides": {}}.items():
    st.session_state.setdefault(k, v)
S = st.session_state


# ======================================================================  cached calculations
@st.cache_data(show_spinner="Reading the SAF-T file...")
def load(b):
    return read_saft(b)


@st.cache_data(show_spinner=False)
def c_data_check(b, prior_b=None):
    prior = load(prior_b) if prior_b else None
    return data_check(load(b), prior), account_reconciliation(load(b))


@st.cache_data(show_spinner=False)
def c_opening(b, prior_b):
    return opening_balance_check(load(b), load(prior_b))


@st.cache_data(show_spinner=False)
def c_monthly(b):
    return monthly_pl(load(b))


@st.cache_data(show_spinner=False)
def c_benchmarks(b):
    return benchmarks(load(b))


@st.cache_data(show_spinner=False)
def c_planning(b, pm):
    d = load(b)
    return balance_changes(trial_balance(d), pm), key_ratios(d)


@st.cache_data(show_spinner="Running the journal entry tests...")
def c_je(b, settings, points, enabled):
    return run_tests(load(b), settings, points, enabled)


@st.cache_data(show_spinner=False)
def c_match(b, deliv_bytes, deliv_name, cols):
    return match_deliveries(load(b), read_delivery_list(deliv_bytes, deliv_name), cols)


@st.cache_data(show_spinner="Running the substantive procedures...")
def c_procs(b, m, prior_b, deliv_bytes, deliv_name, cols):
    match = c_match(b, deliv_bytes, deliv_name, cols) if deliv_bytes is not None else None
    return run_procedures(load(b), m, load(prior_b) if prior_b else None, match)


@st.cache_data(show_spinner=False)
def c_sample(b, pop_name, tm, expected, conf, seed):
    lo, hi, side, _, _ = POPULATIONS[pop_name]
    pop, excluded = build_population(load(b), lo, hi, side)
    n = sample_size(pop["book_value"].sum(), tm, expected, conf)
    sample, info = select_mus(pop, n, seed)
    return pop, excluded, n, sample, info


# ======================================================================  helpers
def data():
    return load(S.file_bytes)


def nok(x, dec=0):
    return f"{x:,.{dec}f}".replace(",", " ")


def show(df, height=None, key=None, **kw):
    """st.dataframe with Norwegian-style dates and thousand separators."""
    cfg = {}
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            cfg[c] = st.column_config.DateColumn(c, format="DD.MM.YYYY")
        elif pd.api.types.is_float_dtype(df[c]):
            cfg[c] = st.column_config.NumberColumn(c, format="localized")
    return st.dataframe(df, column_config=cfg, width="stretch", height=height or "auto", key=key, **kw)


def step_header(n, title, question, isa, help=None):
    st.caption(f"STEP {n} OF {N_STEPS}  ·  {isa}")
    st.title(title, help=help)
    st.markdown(f"#### ❓ {question}")


def came_from(text):
    """Shows what this step takes from the earlier steps."""
    st.markdown(f"<div style='border-left:4px solid {BLUE};padding:6px 12px;margin:4px 0 12px 0'>"
                f"⬅️ <b>From earlier steps:</b> {text}</div>", unsafe_allow_html=True)


def conclusion(status, text):
    box = {"good": st.success, "warn": st.warning, "bad": st.error}[status]
    box(f"**Conclusion**\n\n{text}")


def next_step(page, text):
    st.divider()
    c1, c2 = st.columns([3, 1])
    c1.markdown(f"**Next:** {text}")
    if c2.button(f"Go to {page.title} →", type="primary", width="stretch", key=f"next_{page.url_path}"):
        st.switch_page(page)


def load_demo():
    S.file_bytes, S.file_name, S.is_demo = DEMO_SAFT.read_bytes(), DEMO_SAFT.name, True
    S.requests, S.general_requests, S.audited, S.exclusions, S.risk_overrides = [], [], {}, [], {}
    S.deliv_bytes = S.deliv_name = None
    for k in UNDERSTANDING:
        S[f"w_q_{k}"] = k in DEMO_ANSWERS


def require_data():
    if S.file_bytes is None:
        st.info("No SAF-T file loaded yet.")
        if st.button("▶ Use the fictional demo client", type="primary"):
            load_demo()
            st.rerun()
        st.stop()


def prior_files():
    """Prior-year files that belong to the same company and an earlier period, newest first."""
    d, ok, problems = data(), [], []
    for f in S.prior_files:
        try:
            pd_ = load(f["bytes"])
        except Exception as e:  # noqa: BLE001
            problems.append(f"{f['name']}: could not be read ({e}).")
            continue
        if pd_["orgnr"] != d["orgnr"]:
            problems.append(f"{f['name']}: different company (org. number {pd_['orgnr']}), not used.")
        elif pd_["period_end"] >= d["period_start"]:
            problems.append(f"{f['name']}: not an earlier year ({pd_['period_end']:%d.%m.%Y}), not used.")
        else:
            ok.append({**f, "year": pd_["period_end"].year, "end": pd_["period_end"]})
    return sorted(ok, key=lambda x: x["end"], reverse=True), problems


def latest_prior_bytes():
    """The prior year that ends right before this year starts (for ISA 510), or None."""
    if S.file_bytes is None:
        return None
    ok, _ = prior_files()
    if ok and (data()["period_start"] - ok[0]["end"]).days <= 1:
        return ok[0]["bytes"]
    return None


def add_demo_prior():
    if all(f["name"] != DEMO_PRIOR.name for f in S.prior_files):
        S.prior_files.append({"name": DEMO_PRIOR.name, "bytes": DEMO_PRIOR.read_bytes()})


def use_prior():
    return S.w_exp_method == METHOD_PY and bool(prior_files()[0])


def excluded_months():
    return {(x["area"], x["month_no"]): x["reason"] for x in S.exclusions}


def materiality():
    b = c_benchmarks(S.file_bytes)
    value = b[S.w_benchmark]
    m = calculate_materiality(value, S.w_pct, S.w_pm_pct, S.w_trivial_pct)
    return {**m, "benchmark": S.w_benchmark, "benchmark_value": value, "pct": S.w_pct}


def analytics():
    """Monthly P&L, expectations and flagged months with the current settings."""
    m = materiality()
    monthly = c_monthly(S.file_bytes)
    prior = [c_monthly(f["bytes"]) for f in prior_files()[0]] if use_prior() else None
    exp, basis = expectations(monthly, prior, excluded_months())
    flags = monthly_fluctuations(monthly, m["performance"], S.w_fluct_pct, prior=prior, excluded=excluded_months())
    return monthly, exp, basis, flags


# ----- the chain: understanding -> indicators -> register -> response
def answers():
    return [k for k in UNDERSTANDING if S[f"w_q_{k}"]]


def controls():
    """Control status per area: the preliminary plan (step 2, ISA 315) combined with the test result (step 6, ISA 330)."""
    return {a: control_status(S[f"w_ctrl_{i}"], S[f"w_toc_{i}"]) for i, a in enumerate(AREAS)}


def relying_areas():
    return [(i, a) for i, a in enumerate(AREAS) if S[f"w_ctrl_{i}"] == CONTROL_PLAN[1]]


def indicators():
    m = materiality()
    bal, ratios = c_planning(S.file_bytes, m["performance"])
    return data_indicators(data(), m, analytics()[3], bal, ratios)


def register():
    rebut = S.w_rebut_reason.strip() if S.w_rebut and S.w_rebut_reason.strip() else None
    return build_register(data(), materiality(), answers(), indicators(), controls(),
                          {k: (v[0], v[1]) for k, v in S.risk_overrides.items()}, rebut)


def plan():
    return response_plan(register())


def deliveries_cols():
    if S.deliv_bytes is None:
        return None
    raw = read_delivery_list(S.deliv_bytes, S.deliv_name)
    return raw, guess_columns(raw)


def procs():
    m = materiality()
    cols = deliveries_cols()[1] if S.deliv_bytes is not None else None
    if cols is not None and not all(k in cols for k in ("invoice", "delivery_date", "amount")):
        S.deliv_bytes, cols = None, None
    return c_procs(S.file_bytes, {"performance": m["performance"], "trivial": m["trivial"]}, latest_prior_bytes(),
                   S.deliv_bytes, S.deliv_name, cols)


def planned(proc, reg):
    """A procedure is planned when it gives evidence for at least one relevant assertion."""
    rel = set(zip(reg.loc[reg["relevant"] == "Yes", "area"], reg.loc[reg["relevant"] == "Yes", "assertion"]))
    return any(c in rel for c in proc["covers"])


# ----- risk-driven scope for journal entries and sampling
def je_scope():
    """Top N and extra points that follow from the fraud risk factors (ISA 240.32: scope responds to risk)."""
    a = answers()
    n_fraud = sum(UNDERSTANDING[k]["fraud"] for k in a)
    top_n = min(50, 15 + 10 * n_fraud)
    boosts, why = {}, []
    if "commission" in a or "profit_pressure" in a:
        boosts.update({"Manual revenue entry": 2, "Near period end": 1})
        why.append("incentive to overstate revenue -> more points for manual revenue entries and entries near year end")
    if "segregation" in a:
        boosts.update({"Unusual user": boosts.get("Unusual user", 0) + 1, "Manual journal": 1})
        why.append("weak segregation of duties -> more points for manual journals and unusual users")
    if "override_history" in a:
        boosts.update({"Entered after period end": 1, "Backdated": 1})
        why.append("history of override -> more points for late and backdated entries")
    return top_n, boosts, why, n_fraud


def je_inputs():
    auto = S.w_je_auto
    top_n, boosts, _, _ = je_scope()
    settings = {"performance_materiality": materiality()["performance"],
                "days_before_period_end": int(S.w_days_end), "backdating_days": int(S.w_backdate),
                "reversal_days": int(S.w_reversal), "duplicate_days": int(S.w_dup),
                "top_n": top_n if auto else int(S.w_top_n),
                "manual_journals": [x.strip() for x in S.w_manual.split(",") if x.strip()],
                "weak_words": [x.strip() for x in S.w_weak.split(",") if x.strip()]}
    points = {r: float(S[f"w_pts_{r}"]) + (boosts.get(r, 0) if auto else 0) for r in RULES}
    enabled = {r: bool(S[f"w_on_{r}"]) for r in RULES}
    return settings, points, enabled


def je_results():
    return c_je(S.file_bytes, *je_inputs())


def top_n():
    return je_inputs()[0]["top_n"]


def sample_confidence(pop_name=None):
    """Confidence from the RMM of the assertion the population answers."""
    pop_name = pop_name or S.w_pop
    area, assertion = SAMPLE_LINK[pop_name]
    row = plan().set_index(["area", "assertion"]).loc[(area, assertion)]
    conf = row["confidence"]
    return (63 if pd.isna(conf) else int(conf)), row["response level"]


def sample_inputs():
    tm = materiality()["performance"] if S.w_use_pm else S.w_tm
    conf = sample_confidence()[0] if S.w_sample_auto else int(S.w_conf)
    return S.w_pop, float(tm), float(S.w_expected), conf, int(S.w_seed)


def voucher_item(voucher, assertion=None, area=None, kind="voucher"):
    p = data()["postings"]
    lines = p[p["voucher"] == voucher]
    area = area or main_area(lines["account"])
    acc = next((a for a in lines["account"] if main_area([a]) == area), lines["account"].iloc[0])
    cp = lines["customer_name"].dropna()
    cp = cp.iloc[0] if len(cp) else (lines["supplier_name"].dropna().iloc[0] if lines["supplier_name"].notna().any() else "")
    return {"voucher": voucher, "date": lines["date"].iloc[0], "amount": float(lines.loc[lines["amount"] > 0, "amount"].sum()),
            "account": acc, "counterparty": cp, "description": lines["description"].iloc[0],
            "area": area, "assertion": assertion or ("journalpost" if lines["journal"].iloc[0] == "GL" else "forekomst"),
            "kind": kind, "source": ""}


def add_requests(items, source):
    keys = {(r["voucher"], r["assertion"]) for r in S.requests}
    added = 0
    for it in items:
        if (it["voucher"], it["assertion"]) not in keys:
            S.requests.append({**it, "source": source})
            keys.add((it["voucher"], it["assertion"]))
            added += 1
    st.toast(f"Added {added} item(s) to the client request (step 9)." if added else "Already in the client request.")


def add_general(text):
    if text and text not in S.general_requests:
        S.general_requests.append(text)
        st.toast("Added to the client request (step 9).")
    else:
        st.toast("Already in the client request.")


# ======================================================================  step conclusions (used on pages + summary)
def concl_data():
    (checks, overall), recon = c_data_check(S.file_bytes, latest_prior_bytes())
    d = data()
    n_acc = int((recon["result"] == PASS).sum())
    if overall == PASS:
        return "good", (f"The SAF-T file is complete and consistent with the accounting system: all "
                        f"{d['postings']['voucher'].nunique():,} vouchers are read, totals agree to the file header and "
                        f"all {n_acc} accounts reconcile from opening to closing balance. "
                        "We can use it as the population for the following steps.")
    if overall == FAIL:
        failed = ", ".join(checks.loc[checks["result"] == FAIL, "check"])
        return "bad", (f"The file does NOT reconcile ({failed}). Do not rely on the later steps until the client has "
                       "explained the differences or sent a new SAF-T export.")
    return "warn", ("All checks that could be done passed, but some could not be done because the file lacks the data. "
                    "Ask the client for a full export, or document why the population is still reliable.")


def concl_understanding():
    m = materiality()
    a = answers()
    base = (f"Overall materiality NOK {nok(m['overall'])} ({m['pct']}% of {m['benchmark'].lower()}), "
            f"performance materiality NOK {nok(m['performance'])}, clearly trivial NOK {nok(m['trivial'])}. ")
    fraud = [UNDERSTANDING[k]["question"].lower() for k in a if UNDERSTANDING[k]["fraud"]]
    error = [UNDERSTANDING[k]["question"].lower() for k in a if not UNDERSTANDING[k]["fraud"]]
    base += (f"Fraud risk factors: {'; '.join(fraud)}. " if fraud else "No fraud risk factors identified beyond the "
             "presumed ones (revenue recognition and management override). ")
    base += f"Risk factors for error: {'; '.join(error)}. " if error else "No specific risk factors for error. "
    relying = [a for _, a in relying_areas()]
    weak = [a for i, a in enumerate(AREAS) if S[f"w_ctrl_{i}"] == CONTROL_PLAN[2]]
    base += (f"We plan to rely on controls in: {', '.join(relying)} (preliminary CR reduced; to be confirmed by tests "
             "of controls in step 6, ISA 330.8). " if relying else
             "We do not plan to rely on controls: control risk is maximum and RMM = inherent risk (ISA 315.34). ")
    base += (f"Design or implementation not OK in: {', '.join(weak)} (report to management, ISA 265)." if weak else "")
    return ("warn" if fraud else "good"), base


def concl_analytics():
    _, _, basis, flags = analytics()
    explained = flags[flags["status"] != "To investigate"]
    open_ = flags[flags["status"] == "To investigate"]
    ind = indicators()
    text = f"Expectation: {basis.get('Revenue', METHOD_AVG).lower()}. "
    if len(explained):
        text += (f"{len(explained)} fluctuation(s) explained by the auditor: "
                 + "; ".join(f"{r['area']} in {r['month']} ({r['status'][11:]})" for _, r in explained.iterrows()) + ". ")
    text += (f"{len(open_)} unexplained fluctuation(s). " if len(open_) else "No unexplained fluctuations. ")
    text += (f"In total {len(ind)} risk indicator(s) from the data (fluctuations, balance changes, ratios and ledger "
             "facts) go to the risk assessment in step 4.")
    return ("warn" if len(ind) else "good"), text


def concl_risk():
    reg = register()
    rel = reg[reg["relevant"] == "Yes"]
    sig = reg[reg["significant risk"] == "Yes"]
    areas = list(dict.fromkeys(rel["area"]))
    text = (f"{len(rel)} relevant assertion(s) in {len(areas)} significant class(es)/balance(s): {', '.join(areas)}. "
            f"{len(sig)} significant risk(s): "
            + "; ".join(f"{r['area']} – {r['assertion label'].split(' (')[0].lower()} ({r['significant because']})"
                        for _, r in sig.iterrows()) + ".")
    return ("warn" if len(sig) else "good"), text


def concl_response():
    pl = plan()
    counts = pl["response level"].value_counts()
    return "good", ("Response planned for every material area (ISA 330.18). "
                    + ", ".join(f"{counts.get(g, 0)} assertion(s) at {g.lower()} level" for g in
                                ["Significant", "High", "Moderate", "Low"]) +
                    ". Significant risks get tests of details at year end with the most reliable evidence (ISA 330.21); "
                    "low risks get substantive analytical procedures.")


def concl_procedures():
    reg = register()
    pr = procs()
    plan_f = [x for x in pr if planned(x, reg) and x["result"] == FOUND]
    extra_f = [x for x in pr if not planned(x, reg) and x["result"] == FOUND]
    vouch = [x for x in pr if x["result"] == TO_VOUCH]
    outside = [x for x in pr if x["result"] == NOT_CHECKED and x["kind"] == OUT]
    text = (f"{len(plan_f)} planned procedure(s) found something: {'; '.join(x['title'].lower() for x in plan_f)}. "
            if plan_f else "No findings in the planned procedures. ")
    if extra_f:
        text += (f"{len(extra_f)} finding(s) in assertions assessed as LOW risk ({'; '.join(x['title'].lower() for x in extra_f)}): "
                 "the risk assessment must be revised (ISA 315.37). ")
    text += (f"{len(vouch)} procedure(s) selected items to vouch, and {len(outside)} need evidence from outside the "
             "SAF-T file (in the client request).")
    st_ = controls()
    untested = [a for a, v in st_.items() if v == "planned"]
    failed = [a for a, v in st_.items() if v == "not_effective"]
    if failed:
        text += (f" Tests of controls failed in {', '.join(failed)}: control risk is back to maximum and the "
                 "substantive work has been increased (ISA 330.17).")
    if untested:
        text += (f" Reliance on controls in {', '.join(untested)} is still only preliminary: record the tests of "
                 "controls (ISA 330.8), or the reduced control risk is not supported.")
    return ("warn" if plan_f or extra_f or failed or untested else "good"), text


def concl_je():
    r = je_results()
    top = r["vouchers"].head(5)
    tops = ", ".join(f"{v} ({row['score']:.0f} pts)" for v, row in top.iterrows())
    return "warn", (f"{r['summary']['flagged']:,} of {r['summary']['vouchers']:,} vouchers have at least one risk "
                    f"characteristic. Highest scores: {tops}. The top {top_n()} are selected for testing "
                    "together with the auditor's judgement (ISA 240.32).")


def concl_sampling():
    pop, excluded, n, sample, info = c_sample(S.file_bytes, *sample_inputs())
    conf = sample_inputs()[3]
    return "good", (f"{S.w_pop}: {len(sample)} items selected by monetary unit sampling at {conf}% confidence "
                    f"(calculated sample size {n}, interval NOK {nok(info['interval'])}, random start "
                    f"{nok(info['start'])}, seed {S.w_seed}). Items larger than the interval are always tested.")


# ======================================================================  START
def page_start():
    st.title("📒 Revisjonsløypa")
    st.markdown("##### From one SAF-T file to a risk-based audit: understanding, risk assessment (IR, CR, RMM), "
                "a response that follows the risk, and tests of every assertion the data can reach.")
    st.warning("**Demo only.** Use the fictional demo client. Never upload real client data to this public demo.")

    c1, c2 = st.columns([1, 1])
    with c1:
        if st.button("▶ Use the fictional demo client", type="primary", width="stretch", help=HELP["demo"]):
            load_demo()
            st.rerun()
    with c2:
        up = st.file_uploader("…or upload a SAF-T Financial XML file", type=["xml"], help=HELP["upload"])
        if up is not None and up.name != S.file_name:
            S.file_bytes, S.file_name, S.is_demo = up.getvalue(), up.name, False
            S.requests, S.general_requests, S.audited, S.exclusions, S.risk_overrides = [], [], {}, [], {}
            S.deliv_bytes = S.deliv_name = None
            S.prior_files = []
            for k in UNDERSTANDING:
                S[f"w_q_{k}"] = False
            st.rerun()

    if S.file_bytes is None:
        st.stop()
    try:
        d = data()
    except Exception as e:  # noqa: BLE001 - show any reading problem to the user
        st.error(f"Could not read the file: {e}")
        S.file_bytes = None
        st.stop()

    p = d["postings"]
    st.subheader(f"Client: {d['company']}")
    c = st.columns(5)
    c[0].metric("Org. number", d["orgnr"] or "-")
    c[1].metric("Year end", f"{d['period_end']:%d.%m.%Y}")
    c[2].metric("Vouchers", f"{p['voucher'].nunique():,}")
    c[3].metric("Postings", f"{len(p):,}")
    c[4].metric("Customers / suppliers", f"{len(d['customers'])} / {len(d['suppliers'])}")
    with st.container(border=True):
        st.markdown("**Last year's SAF-T file (optional)** – for seasonality (step 3), the opening balance check "
                    "(ISA 510, step 1) and the depreciation recalculation (step 6)", help=HELP["prior"])
        c1, c2 = st.columns(2)
        if c1.button("Use the demo client's 2024 file", width="stretch"):
            add_demo_prior()
            st.rerun()
        ups = c2.file_uploader("…or upload prior-year SAF-T file(s)", type=["xml"], accept_multiple_files=True,
                               key="prior_upload")
        for u in ups or []:
            if all(f["name"] != u.name for f in S.prior_files):
                S.prior_files.append({"name": u.name, "bytes": u.getvalue()})
        ok, problems = prior_files()
        for f in ok:
            c = st.columns([6, 1])
            c[0].markdown(f"✅ {f['name']} – year {f['year']}")
            if c[1].button("✕", key=f"rm_prior_{f['name']}"):
                S.prior_files = [x for x in S.prior_files if x["name"] != f["name"]]
                st.rerun()
        for msg in problems:
            st.warning(msg)

    with st.expander("What is SAF-T, and what is inside this file?"):
        st.markdown(
            "**SAF-T** (Standard Audit File – Tax) is the standard format every Norwegian accounting system must be "
            "able to export for Skatteetaten. One file holds a whole year: the chart of accounts with opening and "
            "closing balances, customers, suppliers, VAT codes and every voucher with its postings.\n\n"
            "**What it does not contain:** other years (only one year per file), bank statements, payroll per "
            "employee (that is the A-melding) and documents such as invoices and contracts.")
        journals = p.groupby("journal").agg(vouchers=("voucher", "nunique"), users=("user", lambda u: ", ".join(sorted(set(u)))))
        show(journals.reset_index())

    st.subheader("The audit process in this tool")
    st.markdown("Each step uses the results of the step before, as in revisorloven § 9-4 (3): **a)** understand the "
                "entity, **c)** assess the risk, **d-e)** plan and perform procedures that respond to it.")
    for pg, q in [(P_DATA, "Can we trust the data?"),
                  (P_UNDER, "What do we know about the business, its incentives and controls? How much may be wrong?"),
                  (P_ANALYTIC, "Where do the numbers look unusual?"),
                  (P_RISK, "What is the inherent risk, control risk and RMM per assertion? Which risks are significant?"),
                  (P_RESP, "What nature, timing and extent of work does each risk need?"),
                  (P_PROC, "What do the procedures for each assertion find?"),
                  (P_JE, "Which entries could be management override?"),
                  (P_SAMPLE, "Which items do we test in detail, and how many?"),
                  (P_SUM, "Did the results confirm the risk assessment? What do we ask the client for?")]:
        st.markdown(f"**{pg.title}** – {q}")
    next_step(P_DATA, "check that the SAF-T file is complete and adds up before we test anything.")


# ======================================================================  1 DATA
def page_data():
    require_data()
    step_header(1, "Can we trust the data?", "Is this SAF-T file the client's complete ledger, and does it add up?",
                "ISA 500 – reliability of information produced by the entity", help=HELP["step1"])
    st.markdown("Every later test uses this file as its **population**. If vouchers were lost when the file was "
                "made, every conclusion would be built on sand. So we prove the file is complete *first*.")
    (checks, overall), recon = c_data_check(S.file_bytes, latest_prior_bytes())
    st.metric("Overall result", f"{ICON.get(overall, '')} {overall}",
              help="Pass = all checks that could be done passed. 'Not checked' rows are shown honestly, never as a pass.")
    view = checks.copy()
    view["result"] = view["result"].map(lambda r: f"{ICON.get(r, '')} {r}")
    show(view, hide_index=True)
    with st.expander(f"Account reconciliation: opening balance + postings = closing balance ({len(recon)} accounts)"):
        show(recon, hide_index=True)
    pb = latest_prior_bytes()
    if pb:
        with st.expander("Opening balances vs last year's closing balances (ISA 510)"):
            st.caption("Profit and loss accounts start at zero each year; last year's result moves into equity (2050).")
            show(c_opening(S.file_bytes, pb), hide_index=True)
    else:
        st.caption("The opening balance check (ISA 510) needs last year's SAF-T file – load it on the Start page.")
    st.info("**What this does *not* prove.** These checks show the file contains everything that is in the "
            "accounting system (*completeness of the data*). They cannot show that every real transaction was "
            "recorded in the first place (*the completeness assertion*). That is tested in step 6.")
    conclusion(*concl_data())
    next_step(P_UNDER, "understand the business and set materiality.")


# ======================================================================  2 UNDERSTANDING AND MATERIALITY
def page_understanding():
    require_data()
    step_header(2, "Understanding the entity and materiality",
                "What could make the accounts wrong – by error or by fraud – and how much would matter?",
                "Revisorloven § 9-4 (3) a · ISA 315.19-27 · ISA 240 A1 · ISA 320", help=HELP["step2"])
    came_from("the population is reliable (step 1), so its figures can be used as the basis for materiality.")
    b = c_benchmarks(S.file_bytes)

    st.subheader("A. Materiality", help=HELP["materiality"])
    st.caption("Percentages are common rules of thumb. Each firm sets its own in its methodology.")
    c1, c2, c3, c4 = st.columns(4)

    def reset_pct():
        S.w_pct = BENCHMARKS[S.w_benchmark][0]

    c1.selectbox("Benchmark", list(BENCHMARKS), key="w_benchmark", on_change=reset_pct,
                 help="What users of the financial statements focus on.")
    default, lo, hi, when = BENCHMARKS[S.w_benchmark]
    if not lo <= S.w_pct <= hi:
        S.w_pct = default
    c2.number_input(f"% of benchmark ({lo}–{hi}%)", min_value=lo, max_value=hi, step=0.25, key="w_pct", help=HELP["pct"])
    c3.slider("Performance materiality, % of overall", 50, 75, key="w_pm_pct",
              help="Lower (closer to 50%) when risk is higher or many misstatements were found last year.")
    c4.slider("Clearly trivial, % of overall", 3, 5, key="w_trivial_pct",
              help="Misstatements below this are not collected (ISA 450).")
    st.caption(f"**When {S.w_benchmark.lower()} is used:** {when}")
    m = materiality()
    k = st.columns(4)
    k[0].metric(f"{S.w_benchmark} (NOK)", nok(m["benchmark_value"]))
    k[1].metric("Overall materiality (NOK)", nok(m["overall"]), help=HELP["om"])
    k[2].metric("Performance mat. (NOK)", nok(m["performance"]), help=HELP["pm"])
    k[3].metric("Clearly trivial (NOK)", nok(m["trivial"]), help=HELP["ct"])
    with st.expander("All benchmarks for this client"):
        show(pd.DataFrame([{"benchmark": k_, "value": v, "default %": BENCHMARKS[k_][0],
                            "overall materiality at default %": calculate_materiality(v, BENCHMARKS[k_][0], 75, 5)["overall"]}
                           for k_, v in b.items()]), hide_index=True)

    st.subheader("B. Understanding of the entity: risk factors", help=HELP["understanding"])
    st.markdown("ISA 315.11: risks of material misstatement come from **error** or **fraud**. The understanding of "
                "the business (ISA 315.19) is where we find the risk factors for each. Tick what applies to this client.")
    if S.is_demo:
        st.info(f"**Demo case.** {DEMO_CASE}")
    groups = {"Fraud risk factors (ISA 240 A1 – the fraud triangle)": [k for k, q in UNDERSTANDING.items() if q["fraud"]],
              "Inherent risk factors for error (ISA 315.12(f))": [k for k, q in UNDERSTANDING.items() if not q["fraud"]]}
    for title, keys in groups.items():
        st.markdown(f"**{title}**")
        for k in keys:
            q = UNDERSTANDING[k]
            st.checkbox(f"{q['question']}  ·  *{q['type']}*", key=f"w_q_{k}", help=f"{q['why']} ({q['isa']})")

    st.subheader("C. Internal control: preliminary assessment of control risk", help=HELP["controls"])
    st.markdown("At the risk assessment stage we can only make a **preliminary** assessment (ISA 315.26, 315.34). We "
                "evaluate whether the relevant controls are **designed and implemented** (inquiry, observation, "
                "walkthrough). If they are, and we **plan to rely** on them, CR is set below maximum for now. Whether "
                "they actually **worked through the year** is a test of controls under **ISA 330.8**, done in "
                "**step 6**. If we don't plan to rely on them, CR is maximum and **RMM = inherent risk**.")
    cols = st.columns(3)
    for i, area in enumerate(AREAS):
        cols[i % 3].selectbox(area, CONTROL_PLAN, key=f"w_ctrl_{i}", help=KEY_CONTROLS[area])
    conclusion(*concl_understanding())
    next_step(P_ANALYTIC, "use analytical procedures to see where the numbers look unusual.")


# ======================================================================  3 ANALYTICAL REVIEW
def page_analytics():
    require_data()
    step_header(3, "Analytical review", "Where in the accounts do the numbers look unusual?",
                "ISA 315.14(b) risk assessment procedures · structure borrowed from ISA 520", help=HELP["step3"])
    m = materiality()
    came_from(f"performance materiality NOK {nok(m['performance'])} (step 2) is the amount threshold for what is "
              "'unusual'.")
    st.markdown("This is a **risk assessment procedure (ISA 315)**: it shows where to look, it is not evidence. "
                "**1)** expectation, **2)** threshold, **3)** compare, **4)** investigate. Every unexplained "
                "difference becomes a **risk indicator** in step 4.")
    ok, _ = prior_files()
    c1, c2 = st.columns([3, 2])
    with c1:
        if ok:
            st.radio("1) Expectation", [METHOD_PY, METHOD_AVG], key="w_exp_method", help=HELP["method"])
            st.caption("Prior year(s) loaded: " + ", ".join(str(f["year"]) for f in ok))
        else:
            st.markdown(f"**1) Expectation:** {METHOD_AVG.lower()} (ignores seasonality).")
            if st.button("Load the demo client's 2024 file to handle seasonality", help=HELP["prior"]):
                add_demo_prior()
                st.rerun()
    with c2:
        st.slider("2) Threshold: difference from expectation (%)", 20, 100, step=5, key="w_fluct_pct",
                  help=HELP["threshold"])
    monthly, exp, basis, flags = analytics()
    bal, ratios = c_planning(S.file_bytes, m["performance"])

    long = monthly.reset_index().melt(id_vars="month", value_vars=["Revenue", "Cost of goods"],
                                      var_name="series", value_name="NOK")
    expected = exp[["Revenue"]].reset_index().rename(columns={"index": "month", "Revenue": "NOK"})
    expected["series"] = "Expected revenue"
    long = pd.concat([long, expected[["month", "series", "NOK"]]], ignore_index=True)
    long["month name"] = long["month"].map(lambda x: dt.date(2000, x, 1).strftime("%b"))
    order = [dt.date(2000, x, 1).strftime("%b") for x in range(1, 13)]
    series = ["Revenue", "Expected revenue", "Cost of goods"]
    chart = alt.Chart(long).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60, filled=True)).encode(
        x=alt.X("month name:O", sort=order, title=None),
        y=alt.Y("NOK:Q", title="NOK", axis=alt.Axis(format=",.0f", grid=True, gridOpacity=0.3)),
        color=alt.Color("series:N", scale=alt.Scale(domain=series, range=[BLUE, "#8a8a8a", ORANGE]),
                        legend=alt.Legend(orient="top", title=None)),
        strokeDash=alt.StrokeDash("series:N", scale=alt.Scale(domain=series, range=[[1, 0], [6, 4], [1, 0]]), legend=None),
        tooltip=[alt.Tooltip("month name:O", title="Month"), alt.Tooltip("series:N", title="Series"),
                 alt.Tooltip("NOK:Q", format=",.0f")]).properties(
        height=300, title=f"Revenue vs expectation ({basis['Revenue'].lower()}) and cost of goods")
    st.altair_chart(chart, width="stretch")

    st.markdown(f"**3) Compare: months above the threshold ({len(flags)})**", help=HELP["compare"])
    if flags.empty:
        st.write("None.")
    else:
        risk = {("Revenue", True): "Occurrence, cut-off: fictitious sales or sales recorded too early (ISA 240).",
                ("Revenue", False): "Completeness: unrecorded sales?",
                ("Gross margin %", True): "Cut-off of revenue, completeness of costs: revenue without matching cost.",
                ("Gross margin %", False): "Completeness of revenue, occurrence of costs.",
                ("Cost of goods", True): "Occurrence and cut-off of purchases.",
                ("Cost of goods", False): "Completeness of purchases: missing invoices?",
                ("Other operating costs", True): "Occurrence and classification of costs (large or manual entries?).",
                ("Other operating costs", False): "Completeness of costs: unrecorded liabilities?"}
        f = flags.drop(columns=["month_no", "expectation basis"]).copy()
        f["points to"] = [risk.get((a, d > 0), "Investigate.") for a, d in zip(flags["area"], flags["difference"])]
        f = f[["area", "month", "status", "points to"] + [c for c in f.columns if c not in ("area", "month", "status", "points to")]]
        show(f, hide_index=True)

    st.markdown("**4) Investigate: mark a month as explained**", help=HELP["explain"])
    open_flags = flags[flags["status"] == "To investigate"]
    if open_flags.empty:
        st.caption("No unexplained months left.")
    else:
        options = [f"{r['area']} – {r['month']}" for _, r in open_flags.iterrows()]
        c = st.columns([3, 4, 2])
        pick = c[0].selectbox("Flagged month", options, key="ex_pick")
        reason = c[1].text_input("Explanation and evidence (required)", key="ex_reason",
                                 placeholder="e.g. Warehouse rebuild, invoice 2025-311 checked")
        c[2].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
        if c[2].button("Mark as explained", width="stretch", disabled=not reason.strip()):
            r = open_flags.iloc[options.index(pick)]
            S.exclusions.append({"area": r["area"], "month": r["month"], "month_no": int(r["month_no"]),
                                 "reason": reason.strip()})
            del S["ex_reason"]
            st.rerun()
    for i, x in enumerate(S.exclusions):
        c = st.columns([10, 1])
        c[0].markdown(f"✔️ **{x['area']}, {x['month']}** – left out of the expectation. *{x['reason']}*")
        if c[1].button("✕", key=f"rm_ex_{i}", help="Undo: use this month in the expectation again"):
            S.exclusions.pop(i)
            st.rerun()

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Balance sheet: changes above performance materiality**", help=HELP["balance"])
        show(bal[bal["above PM"]].drop(columns="above PM"), hide_index=True)
    with c2:
        st.markdown("**Key ratios**", help=HELP["ratios"])
        show(ratios, hide_index=True)
    with st.expander("Monthly profit and loss (table view)"):
        show(monthly.reset_index())

    st.markdown("**Risk indicators sent to step 4**")
    ind = indicators()
    show(pd.DataFrame([{"source": i["source"], "indicator": i["text"],
                        "points to": "; ".join(f"{a} – {ASSERTIONS[s][1].lower()}" for a, s in i["effects"])}
                       for i in ind]), hide_index=True)
    conclusion(*concl_analytics())
    next_step(P_RISK, "combine the risk factors and indicators into a risk assessment per assertion.")


# ======================================================================  4 RISK ASSESSMENT
def page_risk():
    require_data()
    step_header(4, "Risk assessment: IR, CR and RMM",
                "For each class of transactions and balance: which assertions are at risk, and how much?",
                "Revisorloven § 9-4 (3) c · ISA 315.28-34 · ISA 200.13(n) · ISA 240.26-28", help=HELP["step4"])
    a = answers()
    came_from(f"{len(a)} risk factor(s) from the understanding (step 2), {len(indicators())} risk indicator(s) from "
              f"the analytical review (step 3), materiality NOK {nok(materiality()['overall'])} for the magnitude, and "
              f"the control approach (step 2 C).")
    with st.expander("How the assessment is built (the method)", expanded=False):
        st.markdown(
            "1. **Level** (ISA 315.28): risks at the *financial statement level* affect many assertions (e.g. management "
            "override); risks at the *assertion level* belong to one class of transactions or balance.\n"
            "2. **Inherent risk (IR)** = the chance that an assertion is materially misstated *before* controls "
            "(ISA 200.13(n)). It is placed on a **spectrum** (ISA 315 A209) from two parts (A208):\n"
            "   * **Likelihood** – base for the type of area + one step for each risk factor from the understanding + "
            "one step if the data (step 3) points here.\n"
            "   * **Magnitude** – the size of the area compared with materiality.\n"
            "3. **Relevant assertion** (ISA 315.12(h)): an assertion with an identified risk of material misstatement "
            "(IR moderate or higher). A class/balance with at least one relevant assertion is **significant** (12(k)).\n"
            "4. **Significant risk** (ISA 315.12(l)): the upper end of the spectrum, and **every fraud risk** "
            "(ISA 240.28). Revenue recognition is a presumed fraud risk (ISA 240.26).\n"
            "5. **Control risk (CR)**: a **preliminary** assessment. Below maximum only if the controls are designed "
            "and implemented (ISA 315.26) and we plan to test them (ISA 330.8); then RMM is one level lower than IR. "
            "Otherwise CR is maximum and **RMM = IR** (ISA 315.34). The tests of controls in step 6 confirm or revise it.")

    st.subheader("A. Risks at the financial statement level")
    show(fs_level_risks(a), hide_index=True)

    st.subheader("B. Risks at the assertion level")
    st.checkbox("Rebut the presumed fraud risk in revenue recognition (ISA 240.27)", key="w_rebut", help=HELP["rebut"])
    if S.w_rebut:
        st.text_input("Why is the presumption rebutted? (ISA 240.47 – required)", key="w_rebut_reason")
        if not S.w_rebut_reason.strip():
            st.warning("Write the reason, or the presumption still applies.")
    reg = register()

    # heat map: likelihood x magnitude
    cells = reg.groupby(["lik_n", "mag_n"]).size().reset_index(name="assertions")
    grid = pd.DataFrame([(lk, mg) for lk in (1, 2, 3) for mg in (1, 2, 3)], columns=["lik_n", "mag_n"])
    grid = grid.merge(cells, how="left").fillna({"assertions": 0})
    grid["likelihood"] = grid["lik_n"].map(lambda x: LEVELS[x - 1])
    grid["magnitude"] = grid["mag_n"].map(lambda x: LEVELS[x - 1])
    grid["inherent risk"] = [IR_MATRIX[lk][mg - 1] for lk, mg in zip(grid["lik_n"], grid["mag_n"])]
    grid["label"] = grid["assertions"].astype(int).astype(str)
    shade = alt.Scale(domain=["Low", "Moderate", "High"], range=["#d6e6f9", "#86b5ee", "#1d5fb0"])
    base = alt.Chart(grid).encode(x=alt.X("magnitude:O", sort=LEVELS, title="Magnitude (size vs materiality) →", axis=alt.Axis(labelAngle=0)),
                                  y=alt.Y("likelihood:O", sort=list(reversed(LEVELS)), title="Likelihood →"))
    heat = base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=4).encode(
        color=alt.Color("inherent risk:N", scale=shade, legend=alt.Legend(orient="top", title="Inherent risk")),
        tooltip=["likelihood", "magnitude", "inherent risk", alt.Tooltip("assertions:Q", format=".0f")])
    text = base.mark_text(fontSize=18, fontWeight="bold").encode(
        text="label:N", color=alt.condition("datum.lik_n == 3 && datum.mag_n >= 2", alt.value("white"), alt.value("#1a1a1a")))
    st.markdown("**The spectrum of inherent risk: number of assertions per square**", help=HELP["matrix"])
    st.altair_chart((heat + text).properties(height=300), width="stretch")
    sig = reg[reg["significant risk"] == "Yes"]
    st.markdown("**Significant risks (særskilte risikoer)**")
    for _, r in sig.iterrows():
        st.markdown(f"🔴 **{r['area']} – {r['assertion label']}**  \n<small>{r['significant because']}</small>",
                    unsafe_allow_html=True)
    if sig.empty:
        st.write("None.")

    st.markdown("**Risk register**", help=HELP["register"])
    st.checkbox("Show only relevant assertions", key="w_only_relevant")
    view = reg[reg["relevant"] == "Yes"] if S.w_only_relevant else reg
    view = view[["area", "assertion label", "likelihood", "magnitude", "inherent risk", "fraud risk",
                 "significant risk", "control risk", "RMM", "why", "auditor comment"]].rename(
        columns={"assertion label": "assertion"})
    show(view, hide_index=True)

    st.markdown("**Auditor's judgement: change a likelihood**", help=HELP["override"])
    keys = [f"{r['area']} – {r['assertion label']}" for _, r in reg.iterrows()]
    c = st.columns([3, 1.3, 3, 1.5])
    pick = c[0].selectbox("Area and assertion", keys, key="ov_pick")
    row = reg.iloc[keys.index(pick)]
    new = c[1].selectbox("Likelihood", LEVELS, index=LEVELS.index(row["likelihood"]), key=f"ov_lik_{pick}")
    reason = c[2].text_input("Reason (required)", key="ov_reason")
    c[3].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c[3].button("Save judgement", width="stretch", disabled=not reason.strip()):
        S.risk_overrides[(row["area"], row["assertion"])] = (LEVELS.index(new) + 1, reason.strip())
        del S["ov_reason"]
        st.rerun()
    for (ar, asr), (lv, why) in list(S.risk_overrides.items()):
        c = st.columns([10, 1])
        c[0].markdown(f"✍️ **{ar} – {ASSERTIONS[asr][1]}**: likelihood set to **{LEVELS[lv - 1]}**. *{why}*")
        if c[1].button("✕", key=f"rm_ov_{ar}_{asr}"):
            S.risk_overrides.pop((ar, asr))
            st.rerun()
    conclusion(*concl_risk())
    next_step(P_RESP, "plan the nature, timing and extent of the work for each risk (ISA 330).")


# ======================================================================  5 RESPONSE
def page_response():
    require_data()
    step_header(5, "Response to the assessed risks", "What kind of work, when, and how much – for each risk?",
                "Revisorloven § 9-4 (3) d-e · ISA 330.5-7, 18, 21 · ISA 240.29-33", help=HELP["step5"])
    reg, pl = register(), plan()
    came_from(f"the RMM for {len(reg)} assertions and {int((reg['significant risk'] == 'Yes').sum())} significant "
              "risk(s) from step 4.")
    st.markdown("ISA 330.7: the higher the RMM, the **more persuasive** the evidence must be. That changes the "
                "**nature** (what kind of procedure), the **timing** (when) and the **extent** (how much).",
                help=HELP["response"])

    st.subheader("A. Overall responses (financial statement level, ISA 330.5)")
    st.markdown("- Professional scepticism throughout (ISA 200.15), more so because of the fraud risk factors.\n"
                "- Journal entry testing for management override (ISA 240.32a) – **step 7**, scope set by the fraud "
                "risk factors.\n- An element of unpredictability in the procedures (ISA 240.30c).")

    st.subheader("B. Responses at the assertion level")
    pr = procs()
    for area in sorted(AREAS, key=lambda a: GRADE_ORDER[area_grade(pl, a)]):
        g = area_grade(pl, area)
        rows = pl[pl["area"] == area]
        with st.expander(f"{GRADE_ICON[g]} **{area}** – {g if g == 'Not material' else g + ' risk'}",
                         expanded=g in ("Significant", "High")):
            for _, r in rows.sort_values("response level", key=lambda s: s.map(GRADE_ORDER)).iterrows():
                ids = [x for x in pr if (area, r["assertion"]) in x["covers"]]
                st.markdown(f"{GRADE_ICON[r['response level']]} **{r['assertion label']}** – {r['response level']}  \n"
                            f"**Nature:** {r['nature']}  \n**Timing:** {r['timing']}  \n**Extent:** {r['extent']}  \n"
                            f"**Procedures (step 6–8):** " + ("; ".join(f"`{x['id']}` {x['title']}" for x in ids) or "-"))

    st.subheader("C. The consequence: the same population at different risk levels", help=HELP["extent"])
    m = materiality()
    rows = []
    for pop_name, (area, asr) in SAMPLE_LINK.items():
        grade = pl.set_index(["area", "assertion"]).loc[(area, asr), "response level"]
        for g, conf in CONFIDENCE_FOR.items():
            try:
                n = c_sample(S.file_bytes, pop_name, float(m["performance"]), 0.0, conf, 1)[2]
            except ValueError:
                n = None
            rows.append({"population": pop_name.split(" - ")[0], "risk level": g, "confidence": f"{conf}%",
                         "sample size": n, "this client": "◀ assessed" if g == grade else ""})
    show(pd.DataFrame(rows), hide_index=True)
    conclusion(*concl_response())
    next_step(P_PROC, "perform the substantive procedures, starting with the highest risks.")


# ======================================================================  6 SUBSTANTIVE PROCEDURES
def proc_box(x, key):
    covers = ", ".join(f"{a} – {ASSERTIONS[s][1].lower()}" for a, s in x["covers"])
    with st.expander(f"{ICON.get(x['result'], '')} `{x['id']}` {x['title']}  ·  {x['result']}",
                     expanded=x["result"] in (FOUND, TO_VOUCH)):
        st.caption(f"{x['kind']} · {x['isa']} · evidence for: {covers}")
        st.write(x["detail"])
        if x["follow_up"] not in ("-", ""):
            st.markdown(f"**Follow-up:** {x['follow_up']}")
        if len(x["items"]):
            show(x["items"], hide_index=True)
        c = st.columns(2)
        if x["request"]:
            st.caption(f"Request to the client: *{x['request']}*")
            if c[0].button("Add request to the client email", key=f"req_{key}"):
                add_general(x["request"])
        if len(x["items"]) and "voucher" in x["items"] and x["voucher_assertion"]:
            vs = [v for v in x["items"]["voucher"].dropna().astype(str).unique() if v in set(data()["postings"]["voucher"])]
            if vs and c[1].button(f"Request documentation for {len(vs)} voucher(s)", key=f"vreq_{key}"):
                add_requests([voucher_item(v, x["voucher_assertion"], x["email_area"]) for v in vs],
                             f"Step 6: {x['id']}")


def page_procedures():
    require_data()
    step_header(6, "Tests of controls and substantive procedures",
                "What do the procedures find – and do the findings match the risk we expected?",
                "ISA 330.8-21 · ISA 500 · ISA 520.5 · ISA 540 · ISA 505", help=HELP["step6"])
    reg, pl = register(), plan()
    came_from("the response plan (step 5). Areas are in order of risk. **Planned** procedures answer a relevant "
              "assertion; **extra** procedures cover low-risk assertions (the data is free to test).")
    with st.container(border=True):
        st.markdown("**Testing direction.** *Occurrence/existence*: from the ledger to documents (**vouching**). "
                    "*Completeness*: from outside evidence into the ledger (**tracing**) – something never recorded is "
                    "not in the SAF-T file, so we look for indirect signs inside the ledger and bring in outside "
                    "evidence (the delivery list).", help=HELP["procedures"])
    rel_areas = relying_areas()
    if rel_areas:
        st.subheader("A. Tests of controls (ISA 330.8-17)", help=HELP["toc"])
        st.markdown("In step 2 we planned to rely on these controls, so control risk was set lower **for now**. The "
                    "test of controls decides whether that holds. Record the result – the risk register (step 4), "
                    "the response (step 5) and the sample sizes (step 8) follow it straight away.")
        for i, area in rel_areas:
            with st.container(border=True):
                st.markdown(f"**{area}**  \n{KEY_CONTROLS[area]}")
                st.radio("Result of the test of controls", CONTROL_TEST, key=f"w_toc_{i}", horizontal=True)
                res = S[f"w_toc_{i}"]
                if res == CONTROL_TEST[0]:
                    st.warning("Not tested yet: the reduced control risk is only preliminary. If we do not test, we "
                               "cannot rely on the control (ISA 330.8), and CR must go back to maximum.")
                elif res == CONTROL_TEST[1]:
                    st.success("Control operated effectively: the reduced control risk is confirmed. The substantive "
                               "work can stay at the planned (lower) level.")
                else:
                    st.error("Control did not operate effectively: CR is back to maximum and the RMM for this area "
                             "has risen (ISA 330.17, ISA 315.37). The response in step 5 and the sample size in step 8 "
                             "have been updated. Report the deficiency to management (ISA 265).")
        st.subheader("B. Substantive procedures")
    pr = procs()
    first_area = {x["id"]: x["covers"][0][0] for x in pr}
    for area in sorted(AREAS, key=lambda a: GRADE_ORDER[area_grade(pl, a)]):
        g = area_grade(pl, area)
        mine = [x for x in pr if first_area[x["id"]] == area]
        if not mine:
            continue
        st.subheader(f"{GRADE_ICON[g]} {area} – {g if g == 'Not material' else g + ' risk'}")
        rel = reg[(reg["area"] == area) & (reg["relevant"] == "Yes")]
        st.caption("Relevant assertions: " + (", ".join(f"{r['assertion label']} ({r['RMM'].lower()}"
                                                         f"{', significant' if r['significant risk'] == 'Yes' else ''})"
                                                         for _, r in rel.iterrows()) or "none – only extra procedures"))
        if area == "Revenue":
            with st.container(border=True):
                st.markdown("**Outside evidence: the client's delivery list**", help=HELP["deliveries"])
                c1, c2 = st.columns(2)
                with c1:
                    if st.button("Use the demo client's delivery list", width="stretch"):
                        S.deliv_bytes, S.deliv_name = DEMO_DELIVERIES.read_bytes(), DEMO_DELIVERIES.name
                        st.rerun()
                    st.download_button("Download the demo delivery list (to see the format)",
                                       DEMO_DELIVERIES.read_bytes(), DEMO_DELIVERIES.name, "text/csv", width="stretch")
                with c2:
                    up = st.file_uploader("…or upload a delivery list (CSV or Excel)", type=["csv", "xlsx"])
                    if up is not None and up.name != S.deliv_name:
                        S.deliv_bytes, S.deliv_name = up.getvalue(), up.name
                        st.rerun()
                if S.deliv_bytes is not None:
                    raw, cols = deliveries_cols()
                    if not all(k in cols for k in ("invoice", "delivery_date", "amount")):
                        st.error(f"Could not find invoice number, delivery date and amount columns in {S.deliv_name}.")
                        S.deliv_bytes = None
                    else:
                        st.caption(f"Loaded {S.deliv_name}: {len(raw)} deliveries.")
        plan_x = [x for x in mine if planned(x, reg)]
        extra = [x for x in mine if not planned(x, reg)]
        for x in plan_x:
            proc_box(x, x["id"])
        if extra:
            n_f = sum(x["result"] == FOUND for x in extra)
            with st.expander(f"Extra procedures for low-risk assertions ({len(extra)})"
                             + (f" – ⚠️ {n_f} finding(s): revise the risk assessment" if n_f else "")):
                for x in extra:
                    proc_box(x, x["id"])
    conclusion(*concl_procedures())
    next_step(P_JE, "test journal entries for management override (ISA 240.32).")


# ======================================================================  7 JOURNAL ENTRIES
def page_je():
    require_data()
    step_header(7, "Journal entry testing", "Which entries could be management override of controls?",
                "ISA 240.31-32 – management override is a significant risk in every audit", help=HELP["step7"])
    m = materiality()
    n_auto, boosts, why, n_fraud = je_scope()
    came_from(f"{n_fraud} fraud risk factor(s) from step 2 and performance materiality NOK {nok(m['performance'])}.")
    st.toggle("Let the risk assessment set the scope (recommended)", key="w_je_auto", help=HELP["je_auto"])
    if S.w_je_auto:
        st.markdown(f"**Scope from the risk assessment:** test the top **{n_auto}** vouchers (15 + 10 per fraud risk "
                    f"factor)." + ("  \n**Extra points:** " + "; ".join(why) + "." if why else ""))
    with st.expander("⚙️ Rules, points and thresholds"):
        c = st.columns(4)
        c[0].number_input("Days before year end", 0, 60, key="w_days_end")
        c[1].number_input("Backdated if entered more than X days later", 1, 365, key="w_backdate")
        c[2].number_input("Quick reversal within X days", 1, 60, key="w_reversal")
        c[3].number_input("Duplicate within X days", 0, 60, key="w_dup")
        c = st.columns([1, 2, 2])
        c[0].number_input("Vouchers to select (manual scope)", 5, 200, step=5, key="w_top_n", disabled=S.w_je_auto)
        c[1].text_input("Manual journal IDs (comma separated)", key="w_manual")
        c[2].text_input("Vague description words", key="w_weak")
        st.markdown("**Rules** (base points; the risk assessment adds the extra points shown above)", help=HELP["rules"])
        for r, (_, what, why_) in RULES.items():
            c = st.columns([0.6, 0.8, 4])
            c[0].toggle(r, key=f"w_on_{r}")
            c[1].number_input("points", 0.0, 10.0, step=0.5, key=f"w_pts_{r}", label_visibility="collapsed")
            c[2].caption(f"{what} *{why_}*" + (f" **+{boosts[r]} from risk assessment**" if S.w_je_auto and r in boosts else ""))

    r = je_results()
    s = r["summary"]
    k = st.columns(4)
    k[0].metric("Vouchers tested", f"{s['vouchers']:,}", help="100% of the population, not a sample.")
    k[1].metric("With at least one flag", f"{s['flagged']:,}")
    k[2].metric("Selected for testing", top_n())
    k[3].metric("Benford", s["benford_conformity"], help=f"MAD {s['benford_mad']} on {s['benford_n']:,} amounts")

    st.subheader(f"Top {top_n()} risk vouchers", help=HELP["top"])
    st.caption("Click a row to see why it was flagged.")
    top = r["vouchers"].head(top_n()).reset_index()
    event = show(top, key="je_top", on_select="rerun", selection_mode="single-row", hide_index=True)
    rows = list(event.selection.rows) if event and event.selection else []
    if rows != S.get("je_last_rows", []):
        S.je_last_rows = rows
        if rows:
            S.je_selected = top.iloc[rows[0]]["voucher"]
    S.setdefault("je_selected", top.iloc[0]["voucher"])

    st.subheader("Drill-down: why was this voucher flagged?", help=HELP["drill"])
    all_v = list(r["vouchers"].index)
    if S.je_selected not in all_v:
        S.je_selected = all_v[0]
    voucher = st.selectbox("Voucher", all_v, index=all_v.index(S.je_selected),
                           format_func=lambda v: f"{v}  (rank {r['vouchers'].loc[v, 'rank']}, "
                                                 f"score {r['vouchers'].loc[v, 'score']:.1f})")
    S.je_selected = voucher
    lines, reasons = explain_voucher(r, voucher)
    row = r["vouchers"].loc[voucher]
    with st.container(border=True):
        c = st.columns(5)
        c[0].metric("Score", f"{row['score']:.1f}")
        c[1].metric("Date", f"{row['date']:%d.%m.%Y}")
        c[2].metric("Entered", f"{row['entered']:%d.%m.%Y}")
        c[3].metric("User", row["user"])
        c[4].metric("Amount (NOK)", nok(row["amount"]))
        st.markdown(f"**Description:** {row['description']}  ·  **Journal:** {row['journal']}"
                    + (f"  ·  **Counterparty:** {row['counterparty']}" if pd.notna(row["counterparty"]) else ""))
        if reasons:
            for x in reasons:
                st.markdown(f"- **+{x['points']:g}  {x['rule']}:** {x['reason']}")
        else:
            st.write("No risk characteristics.")
        show(lines[["account", "account_name", "description", "amount", "customer_name", "supplier_name",
                    "doc_id", "tax_code"]].fillna(""), hide_index=True)
        partners = sorted({p for rr, p, _ in r["context"]["partners"].get(voucher, [])})
        if partners:
            pc = st.columns([1] * len(partners) + [max(1, 4 - len(partners))])
            for i, p in enumerate(partners):
                if pc[i].button(f"Open voucher {p}", key=f"partner_{p}"):
                    S.je_selected = p
                    st.rerun()

    st.markdown("**Request documentation for this voucher**")
    area = main_area(lines["account"])
    opts = available_assertions(area)
    default = "journalpost" if row["journal"] in je_inputs()[0]["manual_journals"] else opts[0]
    c = st.columns([2, 1])
    assertion = c[0].selectbox("What are we testing? (assertion)", opts, index=opts.index(default),
                               format_func=lambda a: f"{ASSERTIONS[a][0]} – {ASSERTIONS[a][1]}: {ASSERTIONS[a][2]}",
                               key=f"je_assert_{voucher}", help=HELP["assertion"])
    c[1].write("")
    if c[1].button("Add to client request", type="primary", width="stretch", help=HELP["add_request"]):
        add_requests([voucher_item(voucher, assertion, area)], "Step 7: journal entry testing")
    st.caption(f"Testing direction: {ASSERTIONS[assertion][3]}")

    with st.expander("Rule statistics and Benford's law"):
        c1, c2 = st.columns(2)
        with c1:
            show(r["rule_counts"][["rule", "on", "points", "vouchers flagged", "note"]], hide_index=True)
        with c2:
            bf = r["benford"].melt(id_vars="digit", value_vars=["actual %", "expected %"], var_name="series", value_name="%")
            scale = alt.Scale(domain=["actual %", "expected %"], range=[BLUE, ORANGE])
            bars = alt.Chart(bf[bf["series"] == "actual %"]).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, size=22).encode(
                x=alt.X("digit:O", title="First digit"), y=alt.Y("%:Q", title="% of amounts"),
                color=alt.Color("series:N", scale=scale, legend=alt.Legend(orient="top", title=None)),
                tooltip=["digit", "series", alt.Tooltip("%:Q", format=".1f")])
            line = alt.Chart(bf[bf["series"] == "expected %"]).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60, filled=True)).encode(
                x="digit:O", y="%:Q", color=alt.Color("series:N", scale=scale),
                tooltip=["digit", "series", alt.Tooltip("%:Q", format=".1f")])
            st.altair_chart((bars + line).properties(height=280, title=f"Benford: {s['benford_conformity']} "
                                                                       f"(MAD {s['benford_mad']}, N {s['benford_n']:,})"),
                            width="stretch")
    conclusion(*concl_je())
    next_step(P_SAMPLE, "select items for detailed testing; the sample size follows the RMM.")


# ======================================================================  8 SAMPLING
def page_sampling():
    require_data()
    step_header(8, "Sampling", "Which items do we test in detail, how many, and what can we conclude?",
                "ISA 530 audit sampling · ISA 330.7 extent · monetary unit sampling (MUS)", help=HELP["step8"])
    m = materiality()
    c = st.columns([3, 2])
    c[0].selectbox("Population", list(POPULATIONS), key="w_pop", help=HELP["population"])
    conf_auto, grade = sample_confidence()
    area, asr = SAMPLE_LINK[S.w_pop]
    came_from(f"the RMM for **{area} – {ASSERTIONS[asr][1].lower()}** is **{grade}** (step 4), so the sample needs "
              f"**{conf_auto}%** confidence (step 5). Tolerable misstatement = performance materiality (step 2).")
    with c[1]:
        st.toggle("Confidence from the risk assessment (recommended)", key="w_sample_auto", help=HELP["confidence"])
        if not S.w_sample_auto:
            st.selectbox("Assurance needed from this sample", list(CONFIDENCE_LEVELS), key="w_conf",
                         format_func=lambda x: f"{x}% – {CONFIDENCE_LEVELS[x]}")
    c = st.columns(4)
    c[0].checkbox(f"Tolerable misstatement = performance materiality (NOK {nok(m['performance'])})", key="w_use_pm",
                  help=HELP["tm"])
    if not S.w_use_pm:
        c[1].number_input("Tolerable misstatement (NOK)", 1_000, 100_000_000, step=10_000, key="w_tm", help=HELP["tm"])
    c[2].number_input("Expected misstatement (NOK)", 0, 100_000_000, step=5_000, key="w_expected", help=HELP["expected"])
    c[3].number_input("Random seed (write it in the working paper)", 0, 999_999, key="w_seed",
                      help="The same seed gives the same sample, so a reviewer can re-perform the selection.")
    try:
        pop, excluded, n, sample, info = c_sample(S.file_bytes, *sample_inputs())
    except ValueError as e:
        st.error(str(e))
        return
    lo, hi, side, assertion, email_area = POPULATIONS[S.w_pop]
    conf = sample_inputs()[3]
    k = st.columns(5)
    k[0].metric("Items in population", f"{len(pop):,}")
    k[1].metric("Book value (NOK)", nok(info["total"]))
    k[2].metric(f"Sample size at {conf}%", n, help="Book value x reliability factor / (tolerable - expected x expansion factor)")
    k[3].metric("Interval (NOK)", nok(info["interval"]))
    k[4].metric("Items selected", len(sample), help="Fewer than the sample size when large items are hit more than once.")
    if len(excluded):
        st.caption(f"{len(excluded)} item(s) with zero or negative value (credit notes, reversals) cannot be selected "
                   "by MUS. Review them separately, e.g. voucher(s) " + ", ".join(map(str, excluded["voucher"].head(5))) + ".")
    show(sample[["voucher", "date", "description", "counterparty", "book_value", "hits", "reason"]], hide_index=True, height=300)
    if st.button(f"Add the {len(sample)} items to the client request ({ASSERTIONS[assertion][0].lower()})", type="primary"):
        if side == "customers":
            items = [{"voucher": f"Saldo {r['counterparty']}", "date": r["date"], "amount": r["book_value"],
                      "account": "1500", "counterparty": "", "description": "", "area": email_area,
                      "assertion": assertion, "kind": "balance"} for _, r in sample.iterrows()]
        else:
            items = [voucher_item(v, assertion, email_area) for v in sample["voucher"]]
        add_requests(items, "Step 8: MUS sample")

    st.subheader("Evaluate the sample after testing", help=HELP["evaluate"])
    st.markdown("Enter the **audited value** for each item (what the documents support). Leave it equal to the "
                "book value when there is no error.")
    key = (S.w_pop, n, S.w_seed)
    audited = S.audited.get(key, {})
    ed = sample[["voucher", "description", "book_value"]].copy()
    ed["audited_value"] = [audited.get(v, b) for v, b in zip(ed["voucher"], ed["book_value"])]
    edited = st.data_editor(ed, disabled=["voucher", "description", "book_value"], hide_index=True, width="stretch",
                            height=260, key=f"editor_{key}",
                            column_config={"book_value": st.column_config.NumberColumn(format="localized"),
                                           "audited_value": st.column_config.NumberColumn(format="localized")})
    S.audited[key] = dict(zip(edited["voucher"], edited["audited_value"]))
    tm = sample_inputs()[1]
    _, res = evaluate_mus(sample, edited["audited_value"].tolist(), info["interval"], conf, tm)
    k = st.columns(4)
    k[0].metric("Misstatements found", res["misstatements found"])
    k[1].metric("Projected (NOK)", nok(res["projected misstatement"]))
    k[2].metric("Upper limit (NOK)", nok(res["upper misstatement limit"]),
                help="Projected misstatement + basic precision + incremental allowance")
    k[3].metric("Tolerable (NOK)", nok(tm))
    if res["conclusion"]:
        conclusion("good", f"Upper misstatement limit NOK {nok(res['upper misstatement limit'])} is below tolerable "
                           f"misstatement NOK {nok(tm)}: the population can be accepted at {conf}% confidence. "
                   + concl_sampling()[1])
    else:
        conclusion("bad", f"Upper misstatement limit NOK {nok(res['upper misstatement limit'])} is above tolerable "
                          f"misstatement NOK {nok(tm)}: we cannot conclude the population is fairly stated. "
                          "Revise the risk assessment (ISA 330.25), extend testing or ask the client to correct.")
    next_step(P_SUM, "evaluate the results against the risk assessment and send one request to the client.")


# ======================================================================  9 EVALUATION AND SUMMARY
def evaluation():
    """For every area and assertion: planned level, what the procedures found, and what that means."""
    reg, pl, pr = register(), plan(), procs()
    jer = je_results()["vouchers"].head(top_n())
    je_areas = {}
    p = data()["postings"]
    for v in jer.index:
        for acc in p.loc[p["voucher"] == v, "account"]:
            ar = area_of_account(acc)
            if ar:
                je_areas.setdefault(ar, set()).add(v)
    rows = []
    for _, r in reg.iterrows():
        resp = pl[(pl["area"] == r["area"]) & (pl["assertion"] == r["assertion"])].iloc[0]
        mine = [x for x in pr if (r["area"], r["assertion"]) in x["covers"]]
        found = [x["id"] for x in mine if x["result"] == FOUND]
        vouch = [x["id"] for x in mine if x["result"] == TO_VOUCH]
        waiting = [x["id"] for x in mine if x["result"] == NOT_CHECKED]
        if r["relevant"] == "Yes" and found:
            ev = "⚠️ Risk confirmed: follow up the findings; misstatements above clearly trivial go to the ISA 450 summary."
        elif r["relevant"] == "Yes" and (vouch or waiting):
            ev = "🔍 No exceptions in the data so far; conclude when the vouched items and client documents are received."
        elif r["relevant"] == "Yes":
            ev = "✅ No exceptions: the planned procedures support the assertion."
        elif found:
            ev = ("❗ Finding in an assertion assessed as LOW risk: revise the risk assessment (ISA 315.37) and plan more "
                  "work (ISA 330.25).")
        else:
            ev = "✅ Low risk confirmed: substantive analytics only."
        rows.append({"area": r["area"], "key": r["assertion"], "assertion": r["assertion label"],
                     "planned level": resp["response level"],
                     "findings": ", ".join(found) or "-", "to vouch / waiting": ", ".join(vouch + waiting) or "-",
                     "evaluation": ev})
    return pd.DataFrame(rows)


def connected_findings():
    """Vouchers that show up in more than one step: the strongest audit evidence trail."""
    d = data()
    p = d["postings"]
    m = materiality()
    tags = {}

    def tag(v, text):
        tags.setdefault(v, []).append(text)

    r = je_results()
    for v, row in r["vouchers"].head(top_n()).iterrows():
        tag(v, f"Step 7: journal entry risk score {row['score']:.0f} (rank {row['rank']})")
    flags = analytics()[3]
    flags = flags[flags["status"] == "To investigate"]
    rev_months = set(flags.loc[flags["area"].isin(["Revenue", "Gross margin %"]) & (flags["difference"] > 0), "month_no"])
    rev = p[p["account"].astype(str).str.startswith("3") & p["date"].dt.month.isin(rev_months) & (p["amount"].abs() > m["performance"])]
    for v, mo in rev.groupby("voucher")["date"].first().items():
        tag(v, f"Step 3: large revenue entry in a month with an unexpected spike ({mo:%B})")
    for x in procs():
        if x["result"] in (FOUND, TO_VOUCH) and len(x["items"]) and "voucher" in x["items"]:
            for v in x["items"]["voucher"].dropna().astype(str).unique():
                tag(v, f"Step 6: {x['id']} {x['title'].lower()}")
    pop, excluded, n, sample, info = c_sample(S.file_bytes, *sample_inputs())
    for _, x in sample.iterrows():
        if x["reason"].startswith("Key"):
            tag(x["voucher"], "Step 8: key item in the MUS sample")
    rows = []
    vinfo = r["vouchers"]
    for v, t in tags.items():
        steps = {x.split(":")[0] for x in t}
        if len(steps) >= 2 and v in vinfo.index:
            rows.append({"voucher": v, "date": vinfo.loc[v, "date"], "description": vinfo.loc[v, "description"],
                         "amount": vinfo.loc[v, "amount"], "steps": len(steps), "found in": " | ".join(dict.fromkeys(t))})
    out = pd.DataFrame(rows, columns=["voucher", "date", "description", "amount", "steps", "found in"])
    return out.sort_values(["steps", "amount"], ascending=False)


def page_summary():
    require_data()
    d = data()
    step_header(9, "Evaluation and summary", "Did the results confirm the risk assessment, and what do we need from the client?",
                "ISA 330.25-27 · ISA 315.37 · ISA 450 · ISA 230 · ISA 240 neutral wording", help=HELP["step9"])
    came_from("the planned risk level (steps 4-5) and the results of the procedures (steps 6-8).")
    st.subheader("A. Evaluation per assertion", help=HELP["evaluation"])
    st.markdown("Audit is **iterative**: if the results do not match what we expected, the risk assessment is revised "
                "and more work is planned (ISA 315.37, ISA 330.25).")
    ev = evaluation()
    revise = ev[ev["evaluation"].str.startswith("❗")]
    if len(revise):
        st.error(f"**Revise the risk assessment for {len(revise)} assertion(s):** "
                 + "; ".join(f"{r['area']} – {r['assertion']}" for _, r in revise.iterrows())
                 + ". Go back to step 4, raise the likelihood with the finding as the reason, and the response, "
                   "procedures and sample size follow.")
        if st.button("Revise now: raise the likelihood to High, with the finding as the reason", type="primary"):
            for _, r in revise.iterrows():
                S.risk_overrides[(r["area"], r["key"])] = (3, f"Revised after step 6: finding in {r['findings']} "
                                                              "(ISA 315.37)")
            st.toast("Risk assessment revised. Steps 4, 5, 6 and 8 now follow the new assessment.")
            st.rerun()
    show(ev.drop(columns="key"), hide_index=True)

    st.subheader("B. Conclusions per step")
    steps = [("1. Data", concl_data), ("2. Understanding and materiality", concl_understanding),
             ("3. Analytical review", concl_analytics), ("4. Risk assessment", concl_risk),
             ("5. Response", concl_response), ("6. Substantive procedures", concl_procedures),
             ("7. Journal entries", concl_je), ("8. Sampling", concl_sampling)]
    conclusions = []
    for title, fn in steps:
        status, text = fn()
        conclusions.append((title, text))
        with st.container(border=True):
            st.markdown(f"**{ {'good': '✅', 'warn': '⚠️', 'bad': '❌'}[status]} {title}**")
            st.write(text)

    st.subheader("🔗 C. Connected findings", help=HELP["connected"])
    st.markdown("Vouchers that turn up in **two or more steps**. When different tests point to the same entry, "
                "the risk is real and the follow-up should come first.")
    cf = connected_findings()
    show(cf, hide_index=True)
    if len(cf) and st.button("Add all connected findings to the client request"):
        add_requests([voucher_item(v) for v in cf["voucher"]], "Summary: connected findings")

    st.subheader("✉️ D. Request for documentation (Norwegian)", help=HELP["email"])
    if not S.requests and not S.general_requests:
        st.info("The request is empty. Add items with the request buttons in steps 6, 7 and 8.")
    else:
        st.markdown("One combined email, grouped by area and assertion. The wording is neutral on purpose: the client "
                    "is never told an entry was flagged as a fraud risk (ISA 240).")
        req = pd.DataFrame(S.requests)
        if len(req):
            view = req[["voucher", "date", "amount", "counterparty", "area", "assertion", "source"]].copy()
            view["assertion"] = view["assertion"].map(lambda a: ASSERTIONS[a][0])
            view.insert(0, "remove", False)
            edited = st.data_editor(view, hide_index=True, width="stretch", disabled=list(view.columns[1:]),
                                    column_config={"date": st.column_config.DateColumn(format="DD.MM.YYYY"),
                                                   "amount": st.column_config.NumberColumn(format="localized")})
            if edited["remove"].any() and st.button("Remove ticked items"):
                S.requests = [x for x, rm in zip(S.requests, edited["remove"]) if not rm]
                st.rerun()
        if S.general_requests:
            st.markdown("**General requests:**")
            for i, g in enumerate(S.general_requests):
                c = st.columns([12, 1])
                c[0].markdown(f"- {g}")
                if c[1].button("✕", key=f"rm_gen_{i}"):
                    S.general_requests.pop(i)
                    st.rerun()
        c = st.columns(4)
        c[0].text_input("Client contact (first name)", key="w_recipient")
        c[1].text_input("Client email address", key="w_to", help="Only used in the draft on your own computer.")
        c[2].text_input("Your name (signature)", key="w_auditor")
        c[3].date_input("Deadline", key="w_deadline", format="DD.MM.YYYY")
        subject, body = build_email(d["company"], d["period_end"].year, S.requests, S.general_requests,
                                    S.w_recipient, S.w_auditor, S.w_deadline)
        st.code(f"Emne: {subject}\n\n{body}", language=None, wrap_lines=True)
        c = st.columns(3)
        link = mailto_link(S.w_to, subject, body)
        c[0].link_button("Open as draft in my email program", link, width="stretch",
                         disabled=len(link) > 1900, help="Long emails don't fit in a mailto link: use the .eml file.")
        c[1].download_button("Download as Outlook draft (.eml)", eml_file(S.w_to, subject, body),
                             "foresporsel_revisjonsbevis.eml", "message/rfc822", width="stretch")
        c[2].caption("Nothing is sent by this tool. You review the draft and send it yourself.")

    st.subheader("📄 E. Excel working paper", help=HELP["excel"])
    m = materiality()
    settings, points, enabled = je_inputs()
    r = je_results()
    (checks, overall), recon = c_data_check(S.file_bytes, latest_prior_bytes())
    monthly = c_monthly(S.file_bytes)
    bal, ratios = c_planning(S.file_bytes, m["performance"])
    pop, excluded, n, sample, info = c_sample(S.file_bytes, *sample_inputs())
    pr = procs()
    front = [("Client", d["company"]), ("Org. number", d["orgnr"]),
             ("Period", f"{d['period_start']:%d.%m.%Y} - {d['period_end']:%d.%m.%Y}"),
             ("Source file", S.file_name), ("Prepared", f"{dt.date.today():%d.%m.%Y}"),
             ("Prepared by", S.w_auditor or "-"), ("", ""), ("Materiality", ""),
             ("Benchmark", f"{m['benchmark']} NOK {nok(m['benchmark_value'])} x {m['pct']}%"),
             ("Overall / performance / clearly trivial", f"NOK {nok(m['overall'])} / {nok(m['performance'])} / {nok(m['trivial'])}"),
             ("Risk factors (understanding)", "; ".join(UNDERSTANDING[k]["question"] for k in answers()) or "-"),
             ("Control approach", "; ".join(f"{a}: {CR_TEXT[v]}" for a, v in controls().items() if v != "none")
              or "No reliance on controls (RMM = IR)"),
             ("Revenue fraud presumption", f"Rebutted: {S.w_rebut_reason}" if S.w_rebut and S.w_rebut_reason.strip()
              else "Applies (ISA 240.26)"),
             ("Auditor overrides", "; ".join(f"{a} {ASSERTIONS[s][1]}: {LEVELS[v[0] - 1]} ({v[1]})"
                                             for (a, s), v in S.risk_overrides.items()) or "-"),
             ("Analytical review expectation", analytics()[2].get("Revenue", METHOD_AVG)),
             ("Explained fluctuations", "; ".join(f"{x['area']} {x['month']}: {x['reason']}" for x in S.exclusions) or "-"),
             ("", ""), ("Conclusions per step", "")]
    front += conclusions
    front += [("", ""), ("Selection rationale", ""),
              ("Journal entries", f"Top {top_n()} vouchers by risk score"
                                  + (" (scope set by the risk assessment)" if S.w_je_auto else "") + ". Rules: "
                                  + ", ".join(f"{k_} ({points[k_]:g})" for k_ in RULES if enabled[k_])),
              ("Sample", f"{S.w_pop}; {sample_inputs()[3]}% confidence; seed {S.w_seed}; interval NOK "
                         f"{nok(info['interval'])}; random start {nok(info['start'])}"),
              ("", ""), ("Note", "Generated by Revisjonsløypa (student project). Supports the auditor's judgement; does not replace it.")]
    proc_table = pd.DataFrame([{"id": x["id"], "procedure": x["title"], "kind": x["kind"], "isa": x["isa"],
                                "covers": "; ".join(f"{a} - {ASSERTIONS[s][1]}" for a, s in x["covers"]),
                                "planned": "Yes" if planned(x, register()) else "Extra", "result": x["result"],
                                "detail": x["detail"]} for x in pr])
    sheets = {"Data check": checks, "Account reconciliation": recon, "Risk register": register(),
              "Response plan": plan(), "Procedures": proc_table, "Evaluation": ev,
              "Coverage": coverage(register(), pr), "Analytical review": monthly.reset_index(),
              "Fluctuations": analytics()[3], "Balance changes": bal, "Key ratios": ratios,
              "JE top risk": r["vouchers"].head(top_n()).reset_index(), "JE rules": r["rule_counts"],
              "Benford": r["benford"], "MUS sample": sample, "Connected findings": cf,
              "Client requests": pd.DataFrame(S.requests)}
    for x in pr:
        if len(x["items"]):
            sheets[f"{x['id']} items"] = x["items"]
    if latest_prior_bytes():
        sheets["Opening balances ISA 510"] = c_opening(S.file_bytes, latest_prior_bytes())
    st.download_button("Download the Excel working paper", working_paper(front, sheets), "arbeidspapir_saft.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")


# ======================================================================  METHODOLOGY
def page_methodology():
    st.markdown((HERE / "METHODOLOGY.md").read_text(encoding="utf-8"))


# ======================================================================  navigation
P_START = st.Page(page_start, title="Start", icon="🏁", url_path="start", default=True)
P_DATA = st.Page(page_data, title="1 · Data", icon="🗂️", url_path="data")
P_UNDER = st.Page(page_understanding, title="2 · Understanding", icon="🏢", url_path="understanding")
P_ANALYTIC = st.Page(page_analytics, title="3 · Analytical review", icon="📈", url_path="analytical-review")
P_RISK = st.Page(page_risk, title="4 · Risk assessment", icon="⚖️", url_path="risk-assessment")
P_RESP = st.Page(page_response, title="5 · Response", icon="🧭", url_path="response")
P_PROC = st.Page(page_procedures, title="6 · Procedures", icon="🧪", url_path="procedures")
P_JE = st.Page(page_je, title="7 · Journal entries", icon="🔎", url_path="journal-entries")
P_SAMPLE = st.Page(page_sampling, title="8 · Sampling", icon="🎯", url_path="sampling")
P_SUM = st.Page(page_summary, title="9 · Evaluation", icon="📋", url_path="evaluation")
P_METHOD = st.Page(page_methodology, title="Methodology", icon="📖", url_path="methodology")

nav = st.navigation({"Plan (ISA 315)": [P_START, P_DATA, P_UNDER, P_ANALYTIC, P_RISK],
                     "Respond (ISA 330)": [P_RESP, P_PROC, P_JE, P_SAMPLE],
                     "Conclude": [P_SUM], "Reference": [P_METHOD]})

nav.run()

# The sidebar is drawn after the page, so it shows what the page just changed (e.g. request count).
with st.sidebar:
    if S.file_bytes is not None:
        try:
            d = data()
            m = materiality()
            st.markdown(f"**{d['company']}**  \n{d['period_start']:%d.%m.%Y} – {d['period_end']:%d.%m.%Y}")
            st.caption(f"Materiality NOK {nok(m['overall'])} · PM NOK {nok(m['performance'])} · "
                       f"Trivial NOK {nok(m['trivial'])}")
            overall = c_data_check(S.file_bytes, latest_prior_bytes())[0][1]
            st.caption(f"Data check: {ICON.get(overall, '')} {overall}")
            reg = register()
            st.caption(f"Risk: {int((reg['significant risk'] == 'Yes').sum())} significant · "
                       f"{int((reg['relevant'] == 'Yes').sum())} relevant assertions")
            st.caption(f"Client request: {len(S.requests)} item(s), {len(S.general_requests)} general")
        except Exception:  # noqa: BLE001 - the start page shows the error
            pass
    st.caption("Demo with fictional data. Student project – not a replacement for a firm's approved audit tools.")

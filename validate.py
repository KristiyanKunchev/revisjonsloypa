"""
validate.py - checks that the tool finds everything planted in the demo data (see CLAUDE.md),
and that the data check FAILS when one voucher is deleted from the file.
Run it with:  python validate.py
"""
import re
from pathlib import Path

from checks import (FAIL, FOUND, PASS, completeness_signs, data_check, guess_columns, match_deliveries,
                    opening_balance_check, read_delivery_list)
from emails import build_email
from engine import explain_voucher, run_tests
from planning import benchmarks, calculate_materiality, monthly_fluctuations, monthly_pl
from sampling import POPULATIONS, build_population, evaluate_mus, sample_size, select_mus
from saft_reader import read_saft

results = []


def check(name, ok):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name)


d = read_saft("saft.xml")
prior = read_saft("saft_2024.xml")

# Step 1
checks, overall = data_check(d)
check("Data check passes on the demo file", overall == PASS)
check("Data check passes on the 2024 file", data_check(prior)[1] == PASS)
checks_py, overall_py = data_check(d, prior)
check("ISA 510: opening balances agree to 2024 closing balances",
      overall_py == PASS and (opening_balance_check(d, prior)["result"] == PASS).all())

# Step 2
b = benchmarks(d)
m = calculate_materiality(b["Profit before tax"], 5, 75, 5)
check(f"Materiality calculated (OM {m['overall']:,}, PM {m['performance']:,})", m["overall"] > 0)
flags = monthly_fluctuations(monthly_pl(d), m["performance"])
check("December revenue spike flagged", ((flags["area"] == "Revenue") & (flags["month_no"] == 12)).any())
check("December gross margin flagged", ((flags["area"] == "Gross margin %") & (flags["month_no"] == 12)).any())
check("September other costs flagged (provision 9006)", ((flags["area"] == "Other operating costs") & (flags["month_no"] == 9)).any())
check("Average method: normal summer peak (August revenue) flagged as unusual",
      ((flags["area"] == "Revenue") & (flags["month_no"] == 8)).any())
seasonal = monthly_fluctuations(monthly_pl(d), m["performance"], prior=[monthly_pl(prior)])
check("Prior-year method: August no longer flagged, December still flagged",
      not ((seasonal["area"] == "Revenue") & (seasonal["month_no"] == 8)).any()
      and ((seasonal["area"] == "Revenue") & (seasonal["month_no"] == 12)).any())
excl = {("Other operating costs", 3): "Ombygging lager, faktura kontrollert"}
explained = monthly_fluctuations(monthly_pl(d), m["performance"], prior=[monthly_pl(prior)], excluded=excl)
row = explained[(explained["area"] == "Other operating costs") & (explained["month_no"] == 3)]
check("Explained month shown as 'Explained' with the reason", len(row) == 1 and row["status"].iloc[0].startswith("Explained"))
sep = lambda f: f.loc[(f["area"] == "Other operating costs") & (f["month_no"] == 9), "expected"].iloc[0]
check("Explained month is left out of other months' expectation", sep(explained) < sep(seasonal))

# Step 3
signs = {s["sign"]: s for s in completeness_signs(d)}
check("Missing December electricity found", "Dec" in signs["Recurring monthly cost with a missing month"]["detail"])
check("Invoice number gap found", signs["Gaps in sales invoice numbers"]["result"] == FOUND)
check("Sale without VAT found", signs["Revenue vs output VAT"]["result"] == FOUND)
check("Payroll relationships OK", signs["Payroll: employer's tax and holiday pay vs wages"]["result"] != FOUND)
dl = read_delivery_list(Path("demo_leveranseliste.csv").read_bytes(), "demo_leveranseliste.csv")
mt = match_deliveries(d, dl, guess_columns(dl))
counts = mt["outcome"].value_counts()
check("3 cut-off sales found", counts.get("Delivered after year end, recorded as revenue", 0) == 3)
check("1 unrecorded sale found", counts.get("Delivered, not in ledger", 0) == 1)
check("1 amount difference found", counts.get("Amount differs", 0) == 1)
check("9001/9002 found as revenue without invoice number",
      set(mt.loc[mt["outcome"] == "Revenue with no invoice number", "voucher"]) == {"9001", "9002"})

# Step 4
r = run_tests(d, {"performance_materiality": m["performance"]})
top = list(r["vouchers"].index[:4])
check(f"9001 and 9002 are the top 2 (top 4: {top})", set(top[:2]) == {"9001", "9002"})
check("9003 and 9006 in the top 4", {"9003", "9006"} <= set(top))
partners = r["context"]["partners"]
check("9001 reversed by 9002", ("Quick reversal", "9002") in [(x[0], x[1]) for x in partners.get("9001", [])])
check("9004/9005 are duplicates", ("Possible duplicate", "9005") in [(x[0], x[1]) for x in partners.get("9004", [])])
_, reasons = explain_voucher(r, "9003")
check("9003 explained as holiday (17 May)", any("Grunnlovsdag" in x["reason"] for x in reasons))
normal_pairs = sum(1 for v, lst in partners.items() if not v.startswith("900") for x in lst if x[0] == "Quick reversal")
check("No normal invoice/payment pairs flagged as reversals", normal_pairs == 0)

# Step 5
lo, hi, side, _, _ = POPULATIONS["Revenue (3000-3999) - occurrence"]
pop, _ = build_population(d, lo, hi, side)
n = sample_size(pop["book_value"].sum(), m["performance"], 0, 95)
s1, info = select_mus(pop, n, 2025)
s2, _ = select_mus(pop, n, 2025)
check("Same seed gives the same sample", list(s1["voucher"]) == list(s2["voucher"]))
check("Items above the interval are all selected",
      set(pop.loc[pop["book_value"] >= info["interval"], "voucher"]) <= set(s1["voucher"]))
_, res = evaluate_mus(s1, s1["book_value"].tolist(), info["interval"], 95, m["performance"])
check("No errors -> upper limit = basic precision <= tolerable", res["conclusion"] and res["projected misstatement"] == 0)

# Step 6
subject, body = build_email(d["company"], 2025, [{"voucher": "9003", "date": d["postings"]["date"].iloc[0],
                                                  "amount": 120000, "account": "7790", "counterparty": "",
                                                  "description": "diverse", "area": "Kostnader",
                                                  "assertion": "journalpost"}])
check("Email is neutral (no fraud/risk words)", not re.search(r"svindel|risiko|mistanke|flagget|ISA", body, re.I))

# Risk assessment chain (ISA 315 -> ISA 330)
from planning import balance_changes, key_ratios, trial_balance
from procedures import coverage, run_procedures
from risk import DEMO_ANSWERS, build_register, data_indicators, response_plan

m = calculate_materiality(benchmarks(d)["Profit before tax"], 5, 75, 5)
fl = monthly_fluctuations(monthly_pl(d), m["performance"], prior=[monthly_pl(prior)])
ind = data_indicators(d, m, fl, balance_changes(trial_balance(d), m["performance"]), key_ratios(d))
sig = lambda reg: set(zip(reg.loc[reg["significant risk"] == "Yes", "area"], reg.loc[reg["significant risk"] == "Yes", "assertion"]))
reg0 = build_register(d, m, [], ind)
check("No risk factors: only the presumed revenue fraud risk is significant", sig(reg0) == {("Revenue", "forekomst")})
reg_demo = build_register(d, m, DEMO_ANSWERS, ind)
check("Demo case: commission + weak segregation give 3 significant risks",
      sig(reg_demo) == {("Revenue", "forekomst"), ("Revenue", "periodisering"), ("Purchases and operating costs", "forekomst")})
check("Rebutting the revenue presumption (with a reason) removes it", sig(build_register(d, m, [], ind, rebut_revenue="x")) == set())
ap = lambda reg: reg.set_index(["area", "assertion"]).loc[("Trade payables", "fullstendighet"), "RMM"]
from risk import CONTROL_PLAN, CONTROL_TEST, control_status
st_ = lambda plan, test: {"Trade payables": control_status(plan, test)}
reg_pre = build_register(d, m, DEMO_ANSWERS, ind, controls=st_(CONTROL_PLAN[1], CONTROL_TEST[0]))
reg_eff = build_register(d, m, DEMO_ANSWERS, ind, controls=st_(CONTROL_PLAN[1], CONTROL_TEST[1]))
reg_bad = build_register(d, m, DEMO_ANSWERS, ind, controls=st_(CONTROL_PLAN[1], CONTROL_TEST[2]))
reg_di = build_register(d, m, DEMO_ANSWERS, ind, controls=st_(CONTROL_PLAN[2], CONTROL_TEST[1]))
check("Preliminary CR (plan to rely) lowers RMM below IR", ap(reg_demo) == "Moderate" and ap(reg_pre) == "Low")
check("Test of controls: effective keeps the lower RMM", ap(reg_eff) == "Low")
check("Test of controls: not effective puts RMM back to IR", ap(reg_bad) == "Moderate")
check("Design/implementation not OK: CR max even if a test is recorded", ap(reg_di) == "Moderate")
check("Relying on controls adds tests of controls to the response",
      response_plan(reg_pre).set_index(["area", "assertion"]).loc[("Trade payables", "fullstendighet"), "nature"]
      .startswith("Combined approach"))
pl = response_plan(reg_demo).set_index(["area", "assertion"])
check("Response follows RMM: significant -> 95%, low -> 63%",
      pl.loc[("Revenue", "forekomst"), "confidence"] == 95 and pl.loc[("Payroll", "forekomst"), "confidence"] == 63)
reg_ov = build_register(d, m, DEMO_ANSWERS, ind, overrides={("Payroll", "forekomst"): (3, "test")})
check("Auditor override changes the RMM", reg_ov.set_index(["area", "assertion"]).loc[("Payroll", "forekomst"), "RMM"] != "Low")
raw = read_delivery_list(Path("demo_leveranseliste.csv").read_bytes(), "x.csv")
procs = {x["id"]: x for x in run_procedures(d, m, prior, match_deliveries(d, raw, guess_columns(raw)))}
check("Every assertion in the register has at least one procedure", (coverage(reg_demo, list(procs.values()))["procedures"] != "-").all())
check("Fake supplier found: no org number and shared bank account",
      "Nordisk Rådgivning AS" in set(procs["PUR-2"]["items"]["name"]) and "Nordisk Rådgivning AS" in set(procs["PUR-3"]["items"]["name"]))
check("Duplicate supplier invoice found (9004/9005)", procs["PUR-1"]["result"] == FOUND)
check("Old unpaid receivable found in ageing", procs["AR-1"]["result"] == FOUND
      and (procs["AR-1"]["items"]["invoice"] == "unpaid from last year (opening balance)").sum() == 1)
check("Ageing adds up to the receivables balance",
      abs(procs["AR-1"]["items"]["amount"].sum() - d["customers"]["closing"].sum()) < 1)
check("Warehouse rebuild flagged as expense-or-asset question", "290" in set(procs["PUR-6"]["items"]["voucher"]))
check("Provision 9006 selected for ISA 540 testing", "9006" in set(procs["PRV-1"]["items"]["voucher"]))
check("Sale without VAT found on a VAT-liable account", procs["REV-10"]["result"] == FOUND)
check("Depreciation substantive analytics: no difference above PM", procs["FA-2"]["result"] == "No indicator")
check("VAT recalculated on every line: no errors", procs["VAT-1"]["result"] == "No indicator")

# Negative test: delete one voucher from a copy of the file
xml = Path("saft.xml").read_text(encoding="utf-8")
start = xml.index("<Transaction><TransactionID>500</TransactionID>")
end = xml.index("</Transaction>", start) + len("</Transaction>")
d2 = read_saft(xml[:start].encode("utf-8") + xml[end:].encode("utf-8"))
checks2, overall2 = data_check(d2)
failed = set(checks2.loc[checks2["result"] == FAIL, "check"])
check("Deleted voucher: overall data check fails", overall2 == FAIL)
check("Deleted voucher: count fails", "Voucher count agrees to file header" in failed)
check("Deleted voucher: account reconciliation fails", "Opening balance + postings = closing balance" in failed)
check("Deleted voucher: voucher number gap found",
      any(s["sign"] == "Gaps in voucher numbers" and "500" in s["detail"] for s in completeness_signs(d2)))

print(f"\n{sum(results)} of {len(results)} checks passed.")

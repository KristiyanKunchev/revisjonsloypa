"""
planning.py - step 2 of the audit story: materiality (ISA 320) and analytical review (ISA 315 / 520).

benchmarks(data)                      the figures materiality can be based on
calculate_materiality(...)            overall materiality, performance materiality, clearly trivial
trial_balance(data)                   opening, movement and closing per account
monthly_pl(data)                      P&L per account group per month
monthly_fluctuations(monthly, ...)    months that differ a lot from the expectation (average of the other months)
balance_changes(tb, pm)               balance sheet accounts that changed by more than performance materiality
key_ratios(data)                      gross margin, DSO, current ratio ...
"""
import math

import pandas as pd

from saft_reader import account_group, in_range, is_balance_sheet

# benchmark: (default %, lowest %, highest %, when it is used). Common rules of thumb - each firm sets its own.
BENCHMARKS = {
    "Profit before tax": (5.0, 3.0, 10.0, "Profit-oriented company with stable profits."),
    "Revenue": (1.0, 0.5, 2.0, "Low or volatile profit, or users focus on activity/size."),
    "Total assets": (1.0, 0.5, 2.0, "Asset-heavy companies (property, investment)."),
    "Equity": (2.0, 1.0, 5.0, "Users focus on the company's net assets / solidity."),
}


def trial_balance(data):
    acc = data["accounts"].copy()
    movement = data["postings"].groupby("account")["amount"].sum()
    acc["movement"] = acc["account"].map(movement).fillna(0.0).round(2)
    acc["opening"] = acc["opening"].fillna(0.0)
    acc["closing"] = acc["closing"].fillna(acc["opening"] + acc["movement"])
    acc["group"] = acc["account"].map(account_group)
    acc["statement"] = acc["account"].map(lambda a: "Balance sheet" if is_balance_sheet(a) else "Profit and loss")
    return acc[["account", "name", "group", "statement", "opening", "movement", "closing"]]


def benchmarks(data):
    tb = trial_balance(data)
    pl = tb[tb["statement"] == "Profit and loss"]
    revenue = -pl.loc[in_range(pl["account"], "3000", "3999"), "movement"].sum()
    pbt = -pl.loc[~in_range(pl["account"], "8300", "8399"), "movement"].sum()   # 83xx = tax
    assets = tb.loc[in_range(tb["account"], "1000", "1999"), "closing"].sum()
    equity = -tb.loc[in_range(tb["account"], "2000", "2099"), "closing"].sum() + pbt  # + this year's result
    return {"Profit before tax": round(pbt, 2), "Revenue": round(revenue, 2),
            "Total assets": round(assets, 2), "Equity": round(equity, 2)}


def calculate_materiality(benchmark_value, pct, pm_pct, trivial_pct):
    """Rounded down to whole thousands, as is common in practice."""
    om = math.floor(abs(benchmark_value) * pct / 100 / 1_000) * 1_000
    pm = math.floor(om * pm_pct / 100 / 1_000) * 1_000
    ct = math.floor(om * trivial_pct / 100 / 100) * 100
    return {"overall": om, "performance": pm, "trivial": ct}


# ------------------------------------------------------------------ analytical review
PL_GROUPS = ["Revenue", "Cost of goods", "Payroll", "Depreciation", "Other operating costs", "Finance"]


def monthly_pl(data):
    p = data["postings"]
    p = p[~p["account"].map(is_balance_sheet)].copy()
    p["group"] = p["account"].map(account_group)
    p["month"] = p["date"].dt.month
    # show revenue as a positive number and costs as positive numbers
    p["value"] = p.apply(lambda r: -r["amount"] if r["group"] == "Revenue" else r["amount"], axis=1)
    table = p.pivot_table(index="month", columns="group", values="value", aggfunc="sum", fill_value=0.0)
    table = table.reindex(range(1, 13), fill_value=0.0)
    table = table[[g for g in PL_GROUPS if g in table.columns]]
    if "Revenue" in table and "Cost of goods" in table:
        table["Gross margin %"] = ((table["Revenue"] - table["Cost of goods"]) / table["Revenue"] * 100).round(1)
    return table.round(2)


def _month_name(m):
    return pd.Timestamp(2000, m, 1).strftime("%B")


def seasonal_shares(prior, group):
    """Each month's share of the year in the prior year(s), averaged over the years. None if not available."""
    shares = [t[group] / t[group].sum() for t in (prior or []) if group in t and t[group].sum()]
    if not shares:
        return None
    return pd.concat(shares, axis=1).mean(axis=1)


def expectations(monthly, prior=None, excluded=None):
    """The expected value for every month and every P&L group (plus gross margin).

    Without a prior year:  expected = average of the other months.
    With prior year(s):    expected = this month's share of the year in the prior year(s), scaled to the size
                           of this year's other months (i.e. 'same month last year, adjusted for growth').
    excluded = {(area, month_no): reason}: months the auditor has investigated and explained. They are left out
    when the expectation for the OTHER months is calculated, so a known one-off does not distort them.
    """
    excluded = excluded or {}
    exp = pd.DataFrame(index=monthly.index)
    basis = {}
    for group in [c for c in monthly.columns if c in PL_GROUPS]:
        s, shares = monthly[group], seasonal_shares(prior, group)
        values = []
        for m in s.index:
            others = [k for k in s.index if k != m and (group, k) not in excluded]
            if not others:
                values.append(float("nan"))
            elif shares is not None and shares[others].sum():
                values.append(shares[m] * s[others].sum() / shares[others].sum())
            else:
                values.append(s[others].mean())
        exp[group] = values
        basis[group] = ("Same month in prior year(s), adjusted for growth" if shares is not None
                        else "Average of the other months")
    if "Gross margin %" in monthly:
        gm = monthly["Gross margin %"]
        prior_gm = [t["Gross margin %"] for t in (prior or []) if "Gross margin %" in t]
        if prior_gm:
            exp["Gross margin %"] = pd.concat(prior_gm, axis=1).mean(axis=1)
            basis["Gross margin %"] = "Same month in prior year(s)"
        else:
            exp["Gross margin %"] = [gm[[k for k in gm.index if k != m and ("Gross margin %", k) not in excluded]].mean()
                                     for m in gm.index]
            basis["Gross margin %"] = "Average of the other months"
    return exp, basis


def monthly_fluctuations(monthly, threshold_abs, threshold_pct=50, margin_points=10, prior=None, excluded=None):
    """Compare actual with expected. A month is flagged when the difference is above BOTH the amount
    threshold and the % threshold (gross margin: more than margin_points percentage points).
    Months the auditor has explained are still shown, with status 'Explained: <reason>'."""
    excluded = excluded or {}
    exp, basis = expectations(monthly, prior, excluded)
    rows = []
    for group in exp.columns:
        for m in monthly.index:
            actual, expected = monthly.loc[m, group], exp.loc[m, group]
            if pd.isna(expected):
                continue
            diff = actual - expected
            if group == "Gross margin %":
                flagged, pct = abs(diff) > margin_points, None
            else:
                pct = diff / expected * 100 if expected else float("inf")
                flagged = abs(diff) > threshold_abs and abs(pct) > threshold_pct
            if flagged:
                reason = excluded.get((group, m))
                rows.append({"area": group, "month": _month_name(m), "month_no": m, "actual": round(actual, 2),
                             "expected": round(expected, 2), "difference": round(diff, 2),
                             "difference %": None if pct is None else round(pct, 1),
                             "expectation basis": basis[group],
                             "status": f"Explained: {reason}" if reason else "To investigate"})
    return pd.DataFrame(rows, columns=["area", "month", "month_no", "actual", "expected", "difference", "difference %",
                                       "expectation basis", "status"])


def balance_changes(tb, pm):
    bs = tb[tb["statement"] == "Balance sheet"].copy()
    bs["change"] = (bs["closing"] - bs["opening"]).round(2)
    bs["change %"] = (bs["change"] / bs["opening"].abs().where(bs["opening"] != 0) * 100).round(1)
    bs["above PM"] = bs["change"].abs() > pm
    return bs[["account", "name", "group", "opening", "closing", "change", "change %", "above PM"]]


def key_ratios(data):
    tb = trial_balance(data)
    rev = -tb.loc[in_range(tb["account"], "3000", "3999"), "movement"].sum()
    cogs = tb.loc[in_range(tb["account"], "4000", "4999"), "movement"].sum()
    payroll = tb.loc[in_range(tb["account"], "5000", "5999"), "movement"].sum()
    pbt = benchmarks(data)["Profit before tax"]

    def bal(lo, hi, col):
        return tb.loc[in_range(tb["account"], lo, hi), col].sum()

    rows = []

    def add(name, opening, closing, meaning):
        rows.append({"ratio": name, "opening": opening, "closing": closing, "what it tells you": meaning})

    add("Gross margin %", None, round((rev - cogs) / rev * 100, 1) if rev else None,
        "A change can mean errors in revenue or cost of goods (cut-off, missing invoices).")
    add("Payroll % of revenue", None, round(payroll / rev * 100, 1) if rev else None, "Payroll cost level.")
    add("Profit before tax % of revenue", None, round(pbt / rev * 100, 1) if rev else None, "Operating margin.")
    ar_o, ar_c = bal("1500", "1599", "opening"), bal("1500", "1599", "closing")
    add("Days sales outstanding (DSO)", round(ar_o / (rev * 1.25) * 365, 1) if rev else None,
        round(ar_c / (rev * 1.25) * 365, 1) if rev else None,
        "How many days customers take to pay. A jump can mean fictitious sales, cut-off errors or bad debts.")
    ca_o, ca_c = bal("1400", "1999", "opening"), bal("1400", "1999", "closing")
    cl_o, cl_c = -bal("2300", "2999", "opening"), -bal("2300", "2999", "closing")
    add("Current ratio", round(ca_o / cl_o, 2) if cl_o else None, round(ca_c / cl_c, 2) if cl_c else None,
        "Short-term liquidity (going concern, ISA 570).")
    eq_o = -bal("2000", "2099", "opening")
    eq_c = -bal("2000", "2099", "closing") + pbt
    ta_o, ta_c = bal("1000", "1999", "opening"), bal("1000", "1999", "closing")
    add("Equity ratio %", round(eq_o / ta_o * 100, 1) if ta_o else None, round(eq_c / ta_c * 100, 1) if ta_c else None,
        "Solidity.")
    return pd.DataFrame(rows)

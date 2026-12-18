"""
sampling.py - step 5 of the audit story: monetary unit sampling (MUS), ISA 530.

build_population(data, lo, hi, side)   one row per voucher with its book value on the chosen accounts
sample_size(...)                       how many items to test
select_mus(...)                        systematic selection with a random start (reproducible with a seed)
evaluate_mus(...)                      projected misstatement and upper misstatement limit after testing

Why MUS: every krone in the population has the same chance of being selected, so large items are
more likely to be picked, and items larger than the sampling interval are always picked (key items).
It is designed to find OVERSTATEMENT (testing occurrence / existence).
"""
import math

import numpy as np
import pandas as pd

from saft_reader import in_range



def poisson_factor(k, confidence):
    """Upper limit of the Poisson mean when k misstatements are found, at the given confidence
    (e.g. k=0 at 95 % gives 3.00 - the 'reliability factor' in MUS tables)."""
    def prob_k_or_less(lam):
        return sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(k + 1))
    lo, hi = 0.0, 100.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if prob_k_or_less(mid) > 1 - confidence / 100:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2, 2)


# How much assurance the auditor needs from this sample. Lower when other procedures
# (controls testing, analytical procedures) already give assurance.
CONFIDENCE_LEVELS = {63: "Low (other procedures give most of the assurance)",
                     86: "Moderate", 90: "Moderately high", 95: "High (only this test)"}
EXPANSION = {63: 1.2, 86: 1.4, 90: 1.5, 95: 1.6}   # for expected misstatement (AICPA approximations)

# name: (first account, last account, side, assertion, area for the client email)
POPULATIONS = {
    "Revenue (3000-3999) - occurrence": ("3000", "3999", "credit", "forekomst", "Salg"),
    "Purchases and operating costs (4000-7999) - occurrence": ("4000", "7999", "debit", "forekomst", "Kostnader"),
    "Customer balances at year end - existence (confirmations, ISA 505)": ("1500", "1599", "customers", "eksistens",
                                                                           "Kundefordringer"),
}


def build_population(data, lo, hi, side):
    """side 'credit' for revenue/liabilities (credit = positive book value), 'debit' for costs/assets,
    'customers' for one item per customer with its closing balance."""
    p = data["postings"]
    if side == "customers":
        c = data["customers"].rename(columns={"id": "voucher", "name": "counterparty", "closing": "book_value"})
        c["date"] = data["period_end"]
        c["description"] = "Balance at year end " + c["counterparty"]
        c["accounts"], c["journal"] = c["account"], "Customer"
        c = c[["voucher", "date", "journal", "description", "accounts", "book_value", "counterparty"]]
        return (c[c["book_value"] > 0].sort_values("voucher").reset_index(drop=True),
                c[c["book_value"].fillna(0) <= 0])
    lines = p[in_range(p["account"], lo, hi)].copy()
    lines["value"] = -lines["amount"] if side == "credit" else lines["amount"]
    pop = lines.groupby("voucher").agg(
        date=("date", "first"), journal=("journal", "first"), description=("description", "first"),
        accounts=("account", lambda a: ", ".join(sorted(set(map(str, a))))),
        book_value=("value", "sum")).reset_index()
    cp = p.groupby("voucher").agg(c=("customer_name", "first"), s=("supplier_name", "first"))
    pop["counterparty"] = pop["voucher"].map(cp["c"].fillna(cp["s"]))
    pop["book_value"] = pop["book_value"].round(2)
    excluded = pop[pop["book_value"] <= 0]           # credit notes / reversals: MUS cannot select them
    pop = pop[pop["book_value"] > 0].sort_values(["date", "voucher"]).reset_index(drop=True)
    return pop, excluded


def sample_size(book_value, tolerable, expected, confidence):
    rf = poisson_factor(0, confidence)
    room = tolerable - expected * EXPANSION[confidence]
    if room <= 0:
        raise ValueError("Expected misstatement is too high compared with tolerable misstatement.")
    return max(1, math.ceil(book_value * rf / room))


def select_mus(pop, n, seed):
    """Systematic selection: every J-th krone, starting at a random point between 0 and J."""
    total = pop["book_value"].sum()
    interval = total / n
    rng = np.random.default_rng(seed)
    start = rng.uniform(0, interval)
    hits = start + interval * np.arange(n)
    cum = pop["book_value"].cumsum().to_numpy()
    idx = np.searchsorted(cum, hits, side="left")
    selected = pop.iloc[sorted(set(idx))].copy()
    hit_count = pd.Series(idx).value_counts()
    selected["hits"] = selected.index.map(hit_count)
    selected["reason"] = np.where(selected["book_value"] >= interval, "Key item (above the interval: always selected)",
                                  "Selected by the monetary unit hit")
    return selected.reset_index(drop=True), {"interval": interval, "start": start, "total": total}


def evaluate_mus(sample, audited, interval, confidence, tolerable):
    """sample: selected items; audited: list of audited values in the same order.
    Overstatement only (book value higher than audited value)."""
    s = sample.copy()
    s["audited_value"] = audited
    s["misstatement"] = (s["book_value"] - s["audited_value"]).round(2)
    s["key item"] = s["book_value"] >= interval
    s["tainting"] = np.where(s["key item"], np.nan, s["misstatement"] / s["book_value"])
    s["projected"] = np.where(s["key item"], s["misstatement"], s["tainting"] * interval)
    over = s[(s["misstatement"] > 0)]
    taints = sorted(over.loc[~over["key item"], "tainting"].tolist(), reverse=True)
    basic = poisson_factor(0, confidence) * interval
    incremental = 0.0
    for i, t in enumerate(taints, start=1):
        step = poisson_factor(i, confidence) - poisson_factor(i - 1, confidence)
        incremental += (step - 1) * t * interval
    projected = s.loc[s["misstatement"] > 0, "projected"].sum()
    uml = projected + basic + incremental
    return s, {"misstatements found": int((s["misstatement"] != 0).sum()),
               "projected misstatement": round(projected, 2), "basic precision": round(basic, 2),
               "incremental allowance": round(incremental, 2), "upper misstatement limit": round(uml, 2),
               "tolerable misstatement": tolerable, "conclusion": uml <= tolerable,
               "understatements (not evaluated)": round(-s.loc[s["misstatement"] < 0, "misstatement"].sum(), 2)}

"""
engine.py - journal entry testing (ISA 240: risk of management override of controls).

run_tests(data, settings, points, enabled) scores every voucher against the rules below.
explain_voucher(results, voucher) gives the postings and a plain-language reason for each point.
`data` is what saft_reader.read_saft() returns.
"""
import math
from datetime import date, timedelta

import pandas as pd

DEFAULT_SETTINGS = {
    "performance_materiality": None,   # comes from step 2 (planning)
    "days_before_period_end": 5,
    "backdating_days": 30,
    "reversal_days": 7,
    "duplicate_days": 3,
    "night_start": 22,
    "night_end": 6,
    "rare_combination_max": 2,
    "unusual_user_share": 0.02,
    "weak_words": ["korr", "diverse", "div", "rettelse", "test", "xx", "?"],
    "manual_journals": ["GL", "MAN", "MANUELL"],
    "top_n": 50,
}

# rule: (default points, what it looks for, why it matters)
RULES = {
    "Weekend": (2, "Voucher dated on a Saturday or Sunday.",
                "Postings outside normal working days are less likely to be routine and reviewed."),
    "Holiday": (2, "Voucher dated on a Norwegian public holiday.",
                "Same as weekend: unusual timing for normal business."),
    "Night": (2, "Entered in the system at night (default 22:00-06:00).",
              "Entries made outside office hours may avoid normal review. Needs entry time in the file."),
    "Near period end": (2, "Dated in the last days before year end.",
                        "Fraudulent entries are often made at period end to reach a target result."),
    "Entered after period end": (3, "Dated in the year but entered after year end (post-closing entry).",
                                 "Post-closing entries with little explanation are a classic override risk."),
    "Backdated": (3, "Entered many days after its accounting date.",
                  "Backdating can move income or costs into the 'right' period."),
    "Round amount": (1, "Amount of at least 10,000 that is a whole thousand.",
                     "Estimates and made-up amounts are often round."),
    "Above PM": (3, "Amount above performance materiality (from step 2).",
                 "Large entries can on their own cause a material misstatement."),
    "Weak description": (1, "Missing or vague description ('korr', 'diverse' ...).",
                         "Entries with little or no explanation are harder to check and more risky."),
    "Rare account combination": (2, "Combination of accounts used very rarely in the year.",
                                 "Unusual account pairs can hide misclassification or fictitious entries."),
    "Manual journal": (1, "Posted in a manual journal (not from a sub-ledger).",
                       "Manual entries bypass the automatic controls in the sales and purchase systems."),
    "Manual revenue entry": (2, "Manual posting to a revenue account (3xxx).",
                             "ISA 240 presumes a risk of fraud in revenue recognition."),
    "Unusual user": (2, "Posted by a user who rarely posts (default under 2% of vouchers).",
                     "Entries by people who normally don't post may indicate override or misuse of access."),
    "Quick reversal": (3, "The whole voucher is reversed by another voucher within a few days.",
                       "Entries that are reversed soon after can be used to dress up the year-end result."),
    "Possible duplicate": (3, "Same accounts and amounts within a few days, or same supplier invoice number twice.",
                           "Duplicates can mean double payment or a fictitious invoice."),
    "Benford digit": (3, "First digit is over-represented compared with Benford's law (only when the "
                         "population as a whole does not conform).",
                      "Made-up numbers often break the natural pattern of first digits. Weighted by population size."),
}
DEFAULT_POINTS = {r: v[0] for r, v in RULES.items()}

BENFORD_MIN_N = 500       # at or below this: 0 points
BENFORD_FULL_N = 5_000    # at or above this: full points


# ---------------- Norwegian public holidays ----------------
def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def norwegian_holidays(y):
    """Returns {date: name} for the Norwegian public holidays in year y."""
    e = easter(y)
    days = {date(y, 1, 1): "Nyttårsdag", date(y, 5, 1): "Arbeidernes dag",
            date(y, 5, 17): "Grunnlovsdag (17. mai)", date(y, 12, 25): "Første juledag",
            date(y, 12, 26): "Andre juledag"}
    for shift, name in [(-3, "Skjærtorsdag"), (-2, "Langfredag"), (0, "Første påskedag"),
                        (1, "Andre påskedag"), (39, "Kristi himmelfartsdag"), (49, "Første pinsedag"),
                        (50, "Andre pinsedag")]:
        days[e + timedelta(days=shift)] = name
    return days


# ---------------- helpers ----------------
def _signatures(df):
    """Each voucher as a sorted tuple of (account, net amount) - its 'fingerprint'."""
    acc_sum = df.groupby(["voucher", "account"]).amount.sum().round(2)
    acc_sum = acc_sum[acc_sum != 0]
    sig = {}
    for (v, a), x in acc_sum.items():
        sig.setdefault(v, []).append((a, float(x)))
    return {v: tuple(sorted(lines)) for v, lines in sig.items()}


def _benford(amounts):
    pop = amounts[amounts >= 10]
    n = len(pop)
    first = pd.to_numeric(pop.map(lambda x: f"{x:e}"[0]), errors="coerce")
    actual = first.value_counts(normalize=True)
    expected = {d: math.log10(1 + 1 / d) for d in range(1, 10)}
    z = {}
    for d in range(1, 10):
        p, o = expected[d], actual.get(d, 0)
        z[d] = max(0.0, (abs(o - p) - 1 / (2 * n)) / math.sqrt(p * (1 - p) / n)) if n else 0.0
    mad = sum(abs(actual.get(d, 0) - expected[d]) for d in range(1, 10)) / 9
    conformity = ("Close conformity" if mad <= 0.006 else "Acceptable conformity" if mad <= 0.012
                  else "Marginal conformity" if mad <= 0.015 else "Nonconformity")
    # Only look at single digits if the population as a whole does not conform (Nigrini's approach).
    # Otherwise, with thousands of amounts, random noise would flag hundreds of normal vouchers.
    population_conforms = conformity in ("Close conformity", "Acceptable conformity")
    over = [] if population_conforms else [d for d in range(1, 10)
                                           if actual.get(d, 0) > expected[d] and z[d] > 1.96]
    if n <= BENFORD_MIN_N:
        weight = 0.0
    elif n >= BENFORD_FULL_N:
        weight = 1.0
    else:
        weight = (math.log10(n) - math.log10(BENFORD_MIN_N)) / (math.log10(BENFORD_FULL_N) - math.log10(BENFORD_MIN_N))
    table = pd.DataFrame({
        "digit": range(1, 10),
        "expected %": [round(expected[d] * 100, 1) for d in range(1, 10)],
        "actual %": [round(actual.get(d, 0) * 100, 1) for d in range(1, 10)],
        "z-score": [round(z[d], 2) for d in range(1, 10)],
        "over-represented": [d in over for d in range(1, 10)],
    })
    return {"table": table, "n": n, "mad": round(mad, 4), "conformity": conformity,
            "weight": weight, "first": first, "over": over}


# ---------------- the tests ----------------
def run_tests(data, settings=None, points=None, enabled=None):
    s = {**DEFAULT_SETTINGS, **(settings or {})}
    pts = {**DEFAULT_POINTS, **(points or {})}
    on = {r: True for r in RULES} | (enabled or {})
    df = data["postings"].copy()
    period_end = data["period_end"]
    not_checked = {}

    holidays = {}
    for y in df["date"].dt.year.unique():
        holidays.update(norwegian_holidays(int(y)))

    f = {}  # rule -> True/False per posting line
    f["Weekend"] = df["date"].dt.weekday >= 5
    f["Holiday"] = df["date"].dt.date.isin(list(holidays))
    if df["entry_time"].notna().any():
        hour = df["entry_time"].dt.hour
        f["Night"] = df["entry_time"].notna() & ((hour >= s["night_start"]) | (hour < s["night_end"]))
    else:
        f["Night"] = pd.Series(False, index=df.index)
        not_checked["Night"] = "The file has no entry time (SystemEntryTime)."
    f["Near period end"] = ((df["date"] > period_end - pd.Timedelta(days=s["days_before_period_end"]))
                            & (df["date"] <= period_end))
    f["Entered after period end"] = (df["entered"] > period_end) & (df["date"] <= period_end)
    f["Backdated"] = (df["entered"] - df["date"]).dt.days > s["backdating_days"]
    f["Round amount"] = (df["amount"].abs() >= 10_000) & (df["amount"].abs() % 1_000 == 0)
    pm = s["performance_materiality"]
    if pm:
        f["Above PM"] = df["amount"].abs() > pm
    else:
        f["Above PM"] = pd.Series(False, index=df.index)
        not_checked["Above PM"] = "No performance materiality set (step 2)."
    desc = df["description"].fillna("").str.strip().str.lower()
    weak = [w.lower() for w in s["weak_words"]]
    f["Weak description"] = (desc.str.len() < 4) | desc.map(lambda t: any(t == w or t.startswith(w + " ") for w in weak))
    manual = df["journal"].isin(s["manual_journals"]) | df["journal_type"].isin(s["manual_journals"])
    f["Manual journal"] = manual
    f["Manual revenue entry"] = manual & df["account"].astype(str).str.startswith("3")

    combo = df.groupby("voucher")["account"].agg(lambda a: " + ".join(sorted(set(a))))
    combo_count = combo.map(combo.value_counts())
    f["Rare account combination"] = df["voucher"].map(combo_count <= s["rare_combination_max"])

    vouchers_per_user = df.groupby("user")["voucher"].nunique()
    user_share = vouchers_per_user / df["voucher"].nunique()
    f["Unusual user"] = df["user"].map(user_share < s["unusual_user_share"]).fillna(False)

    # Whole-voucher tests: quick reversals and duplicates (remember the partner vouchers)
    sig = _signatures(df)
    vdate = df.groupby("voucher")["date"].first()
    by_sig = {}
    for v, sg in sig.items():
        by_sig.setdefault(sg, []).append(v)
    partners = {}  # voucher -> list of (rule, partner, days)

    def link(rule, a, b):
        days = abs((vdate[a] - vdate[b]).days)
        partners.setdefault(a, []).append((rule, b, days))
        partners.setdefault(b, []).append((rule, a, days))

    seen = set()
    for v, sg in sig.items():
        reverse = tuple(sorted((a, -x) for a, x in sg))
        for w in by_sig.get(reverse, []):
            key = ("rev",) + tuple(sorted((v, w)))
            if w != v and key not in seen and abs((vdate[v] - vdate[w]).days) <= s["reversal_days"]:
                seen.add(key)
                link("Quick reversal", v, w)
    for sg, vs in by_sig.items():
        if len(vs) > 1 and max(abs(x) for _, x in sg) >= 1_000:
            for i, a in enumerate(vs):
                for b in vs[i + 1:]:
                    if abs((vdate[a] - vdate[b]).days) <= s["duplicate_days"]:
                        seen.add(("dup",) + tuple(sorted((a, b))))
                        link("Possible duplicate", a, b)
    # same supplier + same invoice number + same amount on two different vouchers
    sup = df[df["supplier"].notna() & df["doc_id"].notna()]
    for _, grp in sup.groupby(["supplier", "doc_id", "amount"]):
        vs = list(grp["voucher"].unique())
        for i, a in enumerate(vs):
            for b in vs[i + 1:]:
                key = ("dup",) + tuple(sorted((a, b)))
                if key not in seen:
                    seen.add(key)
                    link("Possible duplicate", a, b)
    for rule in ("Quick reversal", "Possible duplicate"):
        hit = {v for v, lst in partners.items() if any(r == rule for r, _, _ in lst)}
        f[rule] = df["voucher"].isin(hit)

    # Benford (on posting amounts), points scaled by population size
    bf = _benford(df["amount"].abs())
    pts["Benford digit"] = round(pts["Benford digit"] * bf["weight"], 2)
    f["Benford digit"] = pd.Series(False, index=df.index)
    f["Benford digit"].loc[bf["first"].index] = bf["first"].isin(bf["over"]).values

    rules = [r for r in RULES if on.get(r, True)]
    for r in RULES:
        df[r] = f[r].fillna(False).astype(bool)

    # ----- score per voucher
    agg = {
        "journal": ("journal", "first"), "date": ("date", "first"), "entered": ("entered", "first"),
        "entry_time": ("entry_time", "first"), "user": ("user", "first"),
        "description": ("description", "first"),
        "accounts": ("account", lambda a: ", ".join(sorted(set(map(str, a))))),
        "amount": ("amount", lambda a: a[a > 0].sum()),
        "counterparty": ("customer_name", "first"),
    }
    v = df.groupby("voucher").agg(**agg, **{r: (r, "any") for r in RULES})
    v["counterparty"] = v["counterparty"].fillna(df.groupby("voucher")["supplier_name"].first())
    v["score"] = sum(v[r].astype(float) * pts[r] for r in rules).round(2) if rules else 0.0
    v["reasons"] = v[rules].apply(lambda row: "; ".join(r for r in rules if row[r]), axis=1) if rules else ""
    v = v.sort_values(["score", "amount"], ascending=False)
    v.insert(0, "rank", range(1, len(v) + 1))

    cols = ["rank", "journal", "date", "entered", "user", "description", "counterparty", "accounts",
            "amount", "score", "reasons"]
    vouchers = v[cols]
    rule_counts = pd.DataFrame({
        "rule": list(RULES),
        "on": [on.get(r, True) for r in RULES],
        "points": [pts[r] for r in RULES],
        "vouchers flagged": [int(v[r].sum()) for r in RULES],
        "what it looks for": [RULES[r][1] for r in RULES],
        "note": [not_checked.get(r, "") for r in RULES],
    })

    summary = {
        "postings": len(df), "vouchers": int(df["voucher"].nunique()),
        "flagged": int((v["score"] > 0).sum()),
        "benford_n": bf["n"], "benford_points": pts["Benford digit"], "benford_mad": bf["mad"],
        "benford_conformity": bf["conformity"],
    }
    context = {
        "settings": s, "points": pts, "enabled": on, "holidays": holidays, "period_end": period_end,
        "user_share": user_share.to_dict(), "user_vouchers": vouchers_per_user.to_dict(),
        "combo": combo.to_dict(), "combo_count": combo_count.to_dict(), "partners": partners,
        "flags": v[list(RULES)], "not_checked": not_checked,
    }
    return {"summary": summary, "vouchers": vouchers, "top": vouchers.head(s["top_n"]), "postings": df,
            "benford": bf["table"], "rule_counts": rule_counts, "context": context}


# ---------------- plain-language explanations ----------------
def explain_voucher(results, voucher):
    """Returns (postings for the voucher, list of {rule, points, reason})."""
    ctx, df = results["context"], results["postings"]
    lines = df[df["voucher"] == voucher]
    if lines.empty:
        return lines, []
    s, pts = ctx["settings"], ctx["points"]
    first = lines.iloc[0]
    d, entered = first["date"], first["entered"]
    flags = ctx["flags"].loc[voucher]
    max_amt = lines["amount"].abs().max()
    partners = ctx["partners"].get(voucher, [])

    def nok(x):
        return f"{x:,.0f}".replace(",", " ")

    texts = {
        "Weekend": lambda: f"Dated on a {d:%A} ({d:%d.%m.%Y}).",
        "Holiday": lambda: f"Dated on a Norwegian public holiday: {ctx['holidays'].get(d.date(), '')} ({d:%d.%m.%Y}).",
        "Night": lambda: f"Entered at {first['entry_time']:%H:%M}, outside office hours "
                         f"({s['night_start']:02d}:00-{s['night_end']:02d}:00).",
        "Near period end": lambda: f"Dated {d:%d.%m.%Y}, {(ctx['period_end'] - d).days} day(s) before year end.",
        "Entered after period end": lambda: f"Entered {(entered - ctx['period_end']).days} days after year end "
                                            f"({entered:%d.%m.%Y}), but dated in the year.",
        "Backdated": lambda: f"Entered {(entered - d).days} days after its accounting date "
                             f"(dated {d:%d.%m.%Y}, entered {entered:%d.%m.%Y}).",
        "Round amount": lambda: "Round amount: NOK " + ", ".join(sorted({nok(abs(x)) for x in lines["amount"]
                                                                if abs(x) >= 10_000 and abs(x) % 1_000 == 0})) + ".",
        "Above PM": lambda: f"Amount NOK {nok(max_amt)} is above performance materiality "
                            f"(NOK {nok(s['performance_materiality'] or 0)}).",
        "Weak description": lambda: f"Vague description: '{first['description']}'.",
        "Rare account combination": lambda: f"Account combination {ctx['combo'][voucher]} is used only "
                                            f"{ctx['combo_count'][voucher]} time(s) this year.",
        "Manual journal": lambda: f"Posted in manual journal '{first['journal']}'.",
        "Manual revenue entry": lambda: "Manual posting to a revenue account (ISA 240 presumed revenue fraud risk).",
        "Unusual user": lambda: f"User '{first['user']}' posted only {ctx['user_vouchers'][first['user']]} vouchers "
                                f"({ctx['user_share'][first['user']]:.1%} of all).",
        "Quick reversal": lambda: "; ".join(f"Reversed by / reverses voucher {p} ({days} day(s) apart)."
                                           for r, p, days in partners if r == "Quick reversal"),
        "Possible duplicate": lambda: "; ".join(f"Possible duplicate of voucher {p} ({days} day(s) apart)."
                                               for r, p, days in partners if r == "Possible duplicate"),
        "Benford digit": lambda: "Amount starts with a digit that is over-represented in the Benford test.",
    }
    reasons = [{"rule": r, "points": pts[r], "reason": texts[r]()}
               for r in RULES if ctx["enabled"].get(r, True) and bool(flags[r])]
    return lines, reasons


def partner_vouchers(results, voucher):
    return [(r, p) for r, p, _ in results["context"]["partners"].get(voucher, [])]

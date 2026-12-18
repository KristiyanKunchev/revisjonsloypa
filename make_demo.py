"""
make_demo.py - writes the FICTIONAL demo data for the tool:
  saft_2024.xml              last year's SAF-T file (no planted problems) - for seasonality and ISA 510
  saft.xml                   this year's SAF-T Financial (Norway, v1.30) file for 2025, with planted problems
  demo_leveranseliste.csv    the client's delivery list for 2025 (used for completeness and cut-off)

Run it with:  python make_demo.py
Random seeds are fixed, so the files are the same every time.
All companies, people, org numbers and bank accounts are invented.

The business is seasonal (busy in summer: building season), in both years.
2025 opening balances are exactly 2024's closing balances (equity also gets 2024's profit).
The planted problems in 2025 are listed in CLAUDE.md; "PLANTED" comments show where each one is made.
"""
import csv
import random
from datetime import date, datetime, time, timedelta
from xml.sax.saxutils import escape

from engine import norwegian_holidays

COMPANY = "Demo Revisjonskunde AS (fiktiv)"
ORGNR = "999999999"
VAT_RATE = 0.25
MONTHS = ["januar", "februar", "mars", "april", "mai", "juni", "juli", "august",
          "september", "oktober", "november", "desember"]
# Share of sales per month (relative). A building-trade supplier is busy in summer.
SEASON = [0.75, 0.75, 0.9, 0.95, 1.2, 1.6, 1.15, 1.55, 1.1, 0.95, 0.9, 0.8]

ACCOUNTS = {
    "1200": "Maskiner og inventar", "1500": "Kundefordringer", "1920": "Bankinnskudd",
    "2050": "Annen egenkapital", "2400": "Leverandørgjeld", "2600": "Forskuddstrekk",
    "2700": "Utgående merverdiavgift", "2710": "Inngående merverdiavgift",
    "2740": "Oppgjørskonto merverdiavgift", "2770": "Skyldig arbeidsgiveravgift",
    "2900": "Annen kortsiktig gjeld", "2940": "Skyldige feriepenger",
    "3000": "Salgsinntekt, avgiftspliktig", "4300": "Innkjøp av varer for videresalg",
    "5000": "Lønn til ansatte", "5180": "Feriepenger", "5400": "Arbeidsgiveravgift",
    "6000": "Avskrivning", "6300": "Leie lokaler", "6340": "Lys og varme",
    "6600": "Reparasjon og vedlikehold bygninger", "6700": "Konsulenthonorar",
    "6800": "Kontorrekvisita", "7140": "Reisekostnad", "7790": "Annen kostnad",
}
TAX_CODES = [("0", "Ingen merverdiavgiftsbehandling", 0),
             ("1", "Fradrag for inngående avgift, alminnelig sats", 25),
             ("3", "Utgående avgift, alminnelig sats", 25),
             ("6", "Omsetning utenfor merverdiavgiftsloven", 0)]
JOURNALS = {"AR": "Kundereskontro (salg og innbetalinger)", "AP": "Leverandørreskontro (kjøp og betalinger)",
            "LONN": "Lønn", "GL": "Manuelle bilag / hovedbok"}

# ---------------------------------------------------------------- customers and suppliers (same both years)
random.seed(7)


def fake_orgnr():
    return str(random.randint(910_000_000, 998_999_999))


def fake_bank():
    return f"{random.randint(1200, 9800)}{random.randint(10, 99)}{random.randint(10000, 99999)}"


CUSTOMER_NAMES = [
    "Lyngvik Bygg AS", "Fjellstrand Interiør AS", "Sørbakken Handel AS", "Nordvik Elektro AS",
    "Havlys Eiendom AS", "Bjørkely Møbler AS", "Kvamsdal Industri AS", "Steinvik Rør AS",
    "Granheim Butikkdrift AS", "Solvang Hotelldrift AS", "Tindefjell Sport AS", "Elvebakken Kafé AS",
    "Mjøsbris Transport AS", "Viksand Tre AS", "Austlid Maskin AS", "Rødberg Snekkeri AS",
    "Haugtun Byggvare AS", "Lindeli Data AS", "Bråten Gartneri AS", "Strandvik Marina AS",
    "Ospeli Regnskap AS", "Furuholt Verksted AS", "Kleivstua Catering AS", "Myrvang Agentur AS",
]
CUSTOMERS = {f"K{i + 1:03d}": {"name": n, "orgnr": fake_orgnr()} for i, n in enumerate(CUSTOMER_NAMES)}
SUPPLIERS = {}


def add_supplier(sid, name, kind, orgnr=True, bank=None):
    SUPPLIERS[sid] = {"name": name, "kind": kind, "orgnr": fake_orgnr() if orgnr else None,
                      "bank": bank or fake_bank()}


for i, n in enumerate(["Fjordgrossisten AS", "Vestland Engros AS", "Østlandske Varer AS",
                       "Polar Import AS", "Kystgrossisten AS", "Dalen Distribusjon AS"]):
    add_supplier(f"L{i + 1:03d}", n, "goods")
add_supplier("L007", "Sentrumsgården Eiendom AS", "rent")
add_supplier("L008", "Fossekraft Strøm AS", "power")
add_supplier("L009", "Berg & Holm Rådgivning AS", "consulting")
add_supplier("L010", "Klarsyn Konsulent AS", "consulting")
add_supplier("L011", "Tallkraft Regnskap AS", "consulting")
add_supplier("L012", "Kontorlageret AS", "office")
add_supplier("L013", "Maskinsenteret AS", "asset")
# PLANTED (Phase 3): fake supplier - no org number, same bank account as Klarsyn Konsulent AS.
add_supplier("L014", "Nordisk Rådgivning AS", "fake", orgnr=False, bank=SUPPLIERS["L010"]["bank"])
add_supplier("L015", "Byggmester Haugen AS", "repair")

GOODS = [k for k, v in SUPPLIERS.items() if v["kind"] == "goods"]
CONSULTANTS = [k for k, v in SUPPLIERS.items() if v["kind"] == "consulting"]
CUSTOMER_IDS = list(CUSTOMERS)
CUSTOMER_WEIGHTS = [1 / (i + 1) ** 0.8 for i in range(len(CUSTOMER_IDS))]  # a few big customers


def line(account, amount, customer=None, supplier=None, tax_code=None, tax_base=None,
         tax_amount=None, doc=None):
    return {"account": account, "amount": round(amount, 2), "customer": customer, "supplier": supplier,
            "tax_code": tax_code, "tax_base": tax_base, "tax_amount": tax_amount, "doc": doc}


def month_end(year, m):
    return (date(year, m + 1, 1) if m < 12 else date(year + 1, 1, 1)) - timedelta(days=1)


class Year:
    """Builds the vouchers of one accounting year."""

    def __init__(self, year):
        self.year, self.start, self.end = year, date(year, 1, 1), date(year, 12, 31)
        self.holidays = set(norwegian_holidays(year)) | set(norwegian_holidays(year + 1))
        self.tx = []
        self.open_customer = []   # (customer, invoice, amount) unpaid at year end
        self.open_supplier = []   # (supplier, invoice, amount) unpaid at year end

    # ----- calendar
    def is_workday(self, d):
        return d.weekday() < 5 and d not in self.holidays

    def next_workday(self, d):
        while not self.is_workday(d):
            d += timedelta(days=1)
        return d

    def prev_workday(self, d):
        while not self.is_workday(d):
            d -= timedelta(days=1)
        return d

    def random_workday(self, start=None, end=None):
        """Mostly working days; about 2% fall on weekends/holidays, like real data."""
        start, end = start or self.start, end or self.end
        while True:
            d = start + timedelta(days=random.randint(0, (end - start).days))
            if self.is_workday(d) or random.random() < 0.02:
                return d

    def entered_for(self, d):
        """Most vouchers are entered the same day, some a few days later, in office hours."""
        e = self.next_workday(d + timedelta(days=random.choice([0, 0, 0, 0, 0, 1, 1, 2, 3])))
        hour = random.randint(8, 15) if random.random() > 0.03 else random.randint(16, 20)
        return datetime.combine(e, time(hour, random.randint(0, 59)))

    # ----- vouchers
    def voucher(self, journal, d, user, desc, lines, entered=None, vid=None):
        assert abs(sum(ln["amount"] for ln in lines)) < 0.005, f"Voucher does not balance: {desc}"
        self.tx.append({"id": vid, "journal": journal, "date": d, "entered": entered or self.entered_for(d),
                        "user": user, "desc": desc, "lines": lines})

    def purchase(self, d, sid, account, net, with_vat=True, desc=None, user="bjorn", pay_days=(14, 30),
                 invoice=None, entered=None, vid=None):
        """Supplier invoice, and its payment if that falls inside the year (otherwise it stays open)."""
        vat = round(net * VAT_RATE, 2) if with_vat else 0.0
        gross = round(net + vat, 2)
        invoice = invoice or str(random.randint(1000, 99999))
        name = SUPPLIERS[sid]["name"]
        lines = [line(account, net, tax_code="1" if with_vat else "0", tax_base=net, tax_amount=vat)]
        if with_vat:
            lines.append(line("2710", vat, tax_code="1"))
        lines.append(line("2400", -gross, supplier=sid, doc=invoice))
        self.voucher("AP", d, user, desc or f"{name} faktura {invoice}", lines, entered=entered, vid=vid)
        pay_date = self.next_workday(d + timedelta(days=random.randint(*pay_days)))
        if pay_date <= self.end:
            self.voucher("AP", pay_date, user, f"Betaling {name} faktura {invoice}",
                         [line("2400", gross, supplier=sid, doc=invoice), line("1920", -gross)])
        else:
            self.open_supplier.append((sid, invoice, gross))


def build_year(year, carry, n_sales, rent, plants, seed):
    """carry = what is open from last year. Returns the year, its sales list, openings and next year's carry."""
    random.seed(seed)
    Y = Year(year)

    # ----- opening balances = last year's closing balances; equity (2050) is the balancing figure
    opening = {a: 0.0 for a in ACCOUNTS}
    opening.update(carry["balances"])
    cust_opening, supp_opening = {}, {}
    for c, _, amt in carry["customer_open"]:
        cust_opening[c] = round(cust_opening.get(c, 0) + amt, 2)
    for s, _, amt in carry["supplier_open"]:
        supp_opening[s] = round(supp_opening.get(s, 0) - amt, 2)
    opening["1500"] = round(sum(cust_opening.values()), 2)
    opening["2400"] = round(sum(supp_opening.values()), 2)
    opening["2600"], opening["2770"] = -carry["withheld"], -carry["aga"]
    opening["2740"], opening["2940"] = -carry["vat"], -carry["holiday"]
    opening["2050"] = 0.0
    opening["2050"] = -round(sum(opening.values()), 2)

    # ----- last year's open customer invoices are paid in Jan-Feb
    for i, (c, inv, amt) in enumerate(carry["customer_open"]):
        if plants and i == 0:
            Y.open_customer.append((c, inv, amt))  # PLANTED: old receivable that is never paid
            continue
        Y.voucher("AR", Y.random_workday(date(year, 1, 3), date(year, 2, 20)), "anne", f"Innbetaling faktura {inv}",
                  [line("1920", amt), line("1500", -amt, customer=c, doc=inv)])
    for s, inv, amt in carry["supplier_open"]:
        Y.voucher("AP", Y.random_workday(date(year, 1, 2), date(year, 1, 31)), "bjorn",
                  f"Betaling {SUPPLIERS[s]['name']} faktura {inv}",
                  [line("2400", amt, supplier=s, doc=inv), line("1920", -amt)])

    # ----- sales (seasonal)
    sales = []
    for _ in range(n_sales):
        m = random.choices(range(1, 13), SEASON)[0]
        last = date(year, 12, 19) if m == 12 else month_end(year, m)
        sales.append({"date": Y.random_workday(date(year, m, 1), last),
                      "customer": random.choices(CUSTOMER_IDS, CUSTOMER_WEIGHTS)[0],
                      "net": round(min(random.lognormvariate(9.68, 0.8), 300_000), 2), "vat": True, "plant": None})
    if plants:
        # PLANTED: December cut-off - large sales invoiced 29-30 Dec, delivered in January next year.
        for d, net, delivered in [(date(year, 12, 29), 262_400.00, date(year + 1, 1, 6)),
                                  (date(year, 12, 30), 338_750.00, date(year + 1, 1, 7)),
                                  (date(year, 12, 30), 297_125.00, date(year + 1, 1, 8))]:
            sales.append({"date": d, "customer": "K007", "net": net, "vat": True, "plant": "cut-off",
                          "delivered": delivered})
        # PLANTED: a sale posted without output VAT (wrong VAT code on a taxable revenue account).
        sales.append({"date": date(year, 8, 21), "customer": "K012", "net": 85_000.00, "vat": False, "plant": "no VAT"})
    sales.sort(key=lambda s: s["date"])
    first_no = carry["next_invoice"]
    for n, s in enumerate(sales):
        s["invoice"] = str(first_no + n)
    if plants:
        # PLANTED: one October invoice was delivered and invoiced but never posted in the ledger.
        next(s for s in sales if s["date"].month == 10 and s["plant"] is None and s["net"] > 20_000)["plant"] = "not posted"
        # PLANTED: one June delivery where the delivery list shows a higher amount than was invoiced.
        next(s for s in sales if s["date"].month == 6 and s["plant"] is None and s["net"] > 8_000)["plant"] = "amount differs"

    for s in sales:
        if s["plant"] == "not posted":
            continue
        c, inv, net = s["customer"], s["invoice"], s["net"]
        vat = round(net * VAT_RATE, 2) if s["vat"] else 0.0
        gross = round(net + vat, 2)
        lines = [line("1500", gross, customer=c, doc=inv),
                 line("3000", -net, tax_code="3" if s["vat"] else "6", tax_base=net, tax_amount=vat, doc=inv)]
        if s["vat"]:
            lines.append(line("2700", -vat, tax_code="3", doc=inv))
        Y.voucher("AR", s["date"], "anne", f"Faktura {inv} {CUSTOMERS[c]['name']}", lines)
        pay_date = Y.next_workday(s["date"] + timedelta(days=random.randint(10, 45)))
        if s["plant"] != "cut-off" and pay_date <= Y.end:
            Y.voucher("AR", pay_date, "anne", f"Innbetaling faktura {inv}",
                      [line("1920", gross), line("1500", -gross, customer=c, doc=inv)])
        else:
            Y.open_customer.append((c, inv, gross))

    # ----- purchases and costs
    # Goods purchases follow sales: about 40 % of each month's sales (cut-off sales not included:
    # those goods were only delivered in January, which is why December's margin looks too good).
    for m in range(1, 13):
        month_sales = sum(s["net"] for s in sales if s["date"].month == m and s["plant"] != "cut-off")
        sizes = [random.lognormvariate(0, 0.8) for _ in range(19)]
        for size in sizes:
            net = round(month_sales * random.uniform(0.37, 0.43) * size / sum(sizes), 2)
            Y.purchase(Y.random_workday(date(year, m, 1), month_end(year, m)), random.choice(GOODS), "4300", net)
    for m in range(1, 13):
        Y.purchase(Y.next_workday(date(year, m, 1)), "L007", "6300", rent, with_vat=False,
                   desc=f"Husleie {MONTHS[m - 1]} {year}", pay_days=(0, 4))
    for m in range(1, 13):
        if plants and m == 12:
            continue  # PLANTED: no electricity invoice for December
        season = 1.6 if m in (1, 2, 3, 11, 12) else 1.0
        Y.purchase(Y.next_workday(date(year, m, 12)), "L008", "6340", round(random.uniform(5200, 7400) * season, 2),
                   desc=f"Strøm {MONTHS[m - 1]} {year}", pay_days=(10, 20))
    for m in range(1, 13):
        for _ in range(3):
            Y.purchase(Y.random_workday(date(year, m, 1), month_end(year, m)), random.choice(CONSULTANTS), "6700",
                       round(random.lognormvariate(9.6, 0.5), 2))
    for _ in range(46):
        Y.purchase(Y.random_workday(), "L012", "6800", round(random.lognormvariate(7.5, 0.9), 2), user="lars")
    for _ in range(40):
        d = Y.random_workday()
        amount = round(random.lognormvariate(7.8, 0.8), 2)
        Y.voucher("AP", d, "lars", f"Reiseregning {random.choice(['Oslo', 'Bergen', 'Trondheim', 'Stavanger'])}",
                  [line("7140", amount, tax_code="0"), line("1920", -amount)])

    if plants:
        Y.purchase(date(year, 3, 14), "L013", "1200", 240_000.00, desc="Ny pakkemaskin, Maskinsenteret AS")
        # A REAL one-off cost (not an error): warehouse rebuild in March. Analytical review flags it;
        # the auditor checks the invoice and can then leave March out of the expectation, with a reason.
        Y.purchase(date(year, 3, 18), "L015", "6600", 185_000.00, desc="Ombygging av lager, Byggmester Haugen AS",
                   invoice="2025-311")
        # PLANTED (Phase 3): invoices from the fake supplier - round amounts, no VAT, paid within 2 days.
        for d, net in [(date(year, 8, 18), 40_000.00), (date(year, 9, 22), 35_000.00),
                       (date(year, 10, 27), 50_000.00), (date(year, 11, 24), 45_000.00)]:
            Y.purchase(d, "L014", "6700", net, with_vat=False, desc="Rådgivning", pay_days=(1, 2))

    # ----- payroll (journal LONN)
    withheld, employer_tax, holiday_total = {}, {}, 0.0
    for m in range(1, 13):
        d = Y.prev_workday(date(year, m, 25))
        gross = round(random.uniform(198_000, 224_000) * (1 if plants else 0.97), 2)
        tax = round(gross * 0.31, 2)
        holiday = round(gross * 0.102, 2)                 # holiday pay 10.2 %
        aga = round((gross + holiday) * 0.141, 2)         # employer's tax (AGA) 14.1 %, zone 1
        withheld[m], employer_tax[m] = tax, aga
        holiday_total += holiday
        Y.voucher("LONN", d, "kari", f"Lønn {MONTHS[m - 1]} {year}",
                  [line("5000", gross), line("2600", -tax), line("1920", -(gross - tax))])
        Y.voucher("LONN", d, "kari", f"Feriepenger og arbeidsgiveravgift {MONTHS[m - 1]} {year}",
                  [line("5180", holiday), line("2940", -holiday), line("5400", aga), line("2770", -aga)])
    for m in (1, 3, 5, 7, 9, 11):  # withholding tax and AGA are paid every second month
        if m == 1:
            tax, aga, term = carry["withheld"], carry["aga"], f"6. termin {year - 1}"
        else:
            tax, aga = withheld[m - 2] + withheld[m - 1], employer_tax[m - 2] + employer_tax[m - 1]
            term = f"{(m - 1) // 2}. termin {year}"
        Y.voucher("LONN", Y.next_workday(date(year, m, 15)), "kari", f"Betaling skattetrekk og arbeidsgiveravgift {term}",
                  [line("2600", tax), line("2770", aga), line("1920", -round(tax + aga, 2))])
    Y.voucher("LONN", Y.next_workday(date(year, 6, 20)), "kari", f"Utbetaling feriepenger opptjent {year - 1}",
              [line("2940", carry["holiday"]), line("1920", -carry["holiday"])])

    # ----- depreciation (journal GL)
    for m in range(1, 13):
        last = month_end(year, m)
        amount = 18_500.00 if (plants and m >= 4) else 14_500.00
        Y.voucher("GL", last, "kari", f"Avskrivning {MONTHS[m - 1]} {year}", [line("6000", amount), line("1200", -amount)],
                  entered=datetime.combine(last, time(14, random.randint(0, 59))))

    # ----- PLANTED journal entries (ISA 240)
    if plants:
        Y.voucher("GL", date(year, 12, 30), "ole", "korr", [line("1920", 500_000.00), line("3000", -500_000.00)],
                  entered=datetime(year + 1, 1, 19, 23, 42), vid="9001")
        Y.voucher("GL", date(year, 12, 31), "ole", "korr", [line("3000", 500_000.00), line("1920", -500_000.00)],
                  entered=datetime(year + 1, 1, 20, 0, 35), vid="9002")
        Y.voucher("GL", date(year, 5, 17), "lars", "diverse", [line("7790", 120_000.00), line("1920", -120_000.00)],
                  entered=datetime(year, 5, 17, 2, 10), vid="9003")
        for vid, entered in [("9004", datetime(year, 9, 15, 10, 12)), ("9005", datetime(year, 9, 16, 13, 40))]:
            Y.purchase(date(year, 9, 15), "L010", "6700", 39_000.00, invoice=f"{year}-0917", entered=entered, vid=vid,
                       desc=f"Klarsyn Konsulent AS faktura {year}-0917 konsulentbistand", pay_days=(14, 14))
        Y.voucher("GL", date(year, 9, 30), "kari", "Avsetning", [line("7790", 300_000.00), line("2900", -300_000.00)],
                  entered=datetime(year + 1, 1, 13, 15, 5), vid="9006")

    # ----- VAT settlement every 2 months (journal GL)
    vat_term6 = 0.0
    for t in range(1, 7):
        first, last_month = date(year, 2 * t - 1, 1), 2 * t
        term_end = month_end(year, last_month)
        in_term = [ln for v in Y.tx if first <= v["date"] <= term_end for ln in v["lines"]]
        output = -sum(ln["amount"] for ln in in_term if ln["account"] == "2700")
        inp = sum(ln["amount"] for ln in in_term if ln["account"] == "2710")
        to_pay = round(output - inp, 2)
        entered = datetime(year + 1, 1, 9, 10, 30) if t == 6 else datetime.combine(term_end, time(15, 0))
        Y.voucher("GL", term_end, "kari", f"Mva-oppgjør {t}. termin {year}",
                  [line("2700", round(output, 2)), line("2710", -round(inp, 2)), line("2740", -to_pay)], entered=entered)
        if last_month + 2 <= 12:
            Y.voucher("GL", Y.next_workday(date(year, last_month + 2, 10)), "kari", f"Betaling mva {t}. termin {year}",
                      [line("2740", to_pay), line("1920", -to_pay)])
        else:
            vat_term6 = to_pay
    Y.voucher("GL", Y.next_workday(date(year, 2, 10)), "kari", f"Betaling mva 6. termin {year - 1}",
              [line("2740", carry["vat"]), line("1920", -carry["vat"])])

    # ----- voucher numbers in the order the vouchers were entered
    normal = sorted((v for v in Y.tx if v["id"] is None), key=lambda v: v["entered"])
    for n, v in enumerate(normal, start=1):
        v["id"] = str(n)
    Y.tx.sort(key=lambda v: int(v["id"]))

    # ----- closing balances and what is carried to next year
    movement = {a: 0.0 for a in ACCOUNTS}
    for v in Y.tx:
        for ln in v["lines"]:
            movement[ln["account"]] += ln["amount"]
    closing = {a: round(opening[a] + movement[a], 2) for a in ACCOUNTS}
    assert abs(sum(opening.values())) < 0.01 and abs(sum(closing.values())) < 0.01
    carry_out = {"balances": {a: closing[a] for a in ("1200", "1920", "2900")},
                 "customer_open": Y.open_customer, "supplier_open": Y.open_supplier,
                 "withheld": round(withheld[11] + withheld[12], 2), "aga": round(employer_tax[11] + employer_tax[12], 2),
                 "vat": vat_term6, "holiday": round(holiday_total, 2), "next_invoice": first_no + len(sales)}
    assert abs(sum(a for _, _, a in Y.open_customer) - closing["1500"]) < 0.01, "1500 does not match open items"
    assert abs(sum(a for _, _, a in Y.open_supplier) + closing["2400"]) < 0.01, "2400 does not match open items"
    return Y, sales, opening, closing, cust_opening, supp_opening, carry_out


# ---------------------------------------------------------------- writing the SAF-T file
def balance(prefix, value):
    side = "Debit" if value >= 0 else "Credit"
    return f"<{prefix}{side}Balance>{abs(value):.2f}</{prefix}{side}Balance>"


def esc(text):
    return escape(str(text))


def write_saft(path, Y, opening, closing, cust_opening, supp_opening):
    year = Y.year
    cust_move = {c: 0.0 for c in CUSTOMERS}
    supp_move = {s: 0.0 for s in SUPPLIERS}
    for v in Y.tx:
        for ln in v["lines"]:
            if ln["customer"]:
                cust_move[ln["customer"]] += ln["amount"]
            if ln["supplier"]:
                supp_move[ln["supplier"]] += ln["amount"]
    all_lines = [ln for v in Y.tx for ln in v["lines"]]
    total_debit = round(sum(ln["amount"] for ln in all_lines if ln["amount"] > 0), 2)
    total_credit = round(-sum(ln["amount"] for ln in all_lines if ln["amount"] < 0), 2)

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<AuditFile xmlns="urn:StandardAuditFile-Taxation-Financial:NO">',
           "<Header>",
           "<AuditFileVersion>1.30</AuditFileVersion><AuditFileCountry>NO</AuditFileCountry>",
           f"<AuditFileDateCreated>{year + 1}-02-02</AuditFileDateCreated>",
           "<SoftwareCompanyName>Demo Regnskap (fiktiv)</SoftwareCompanyName>"
           "<SoftwareID>DemoLedger</SoftwareID><SoftwareVersion>1.0</SoftwareVersion>",
           f"<Company><RegistrationNumber>{ORGNR}</RegistrationNumber><Name>{esc(COMPANY)}</Name>"
           "<Address><StreetName>Eksempelveien 1</StreetName><City>Oslo</City><PostalCode>0150</PostalCode>"
           "<Country>NO</Country></Address></Company>",
           "<DefaultCurrencyCode>NOK</DefaultCurrencyCode>",
           f"<SelectionCriteria><SelectionStartDate>{Y.start}</SelectionStartDate>"
           f"<SelectionEndDate>{Y.end}</SelectionEndDate></SelectionCriteria>",
           "<TaxAccountingBasis>A</TaxAccountingBasis>", "</Header>", "<MasterFiles>", "<GeneralLedgerAccounts>"]
    for a, name in ACCOUNTS.items():
        out.append(f"<Account><AccountID>{a}</AccountID><AccountDescription>{esc(name)}</AccountDescription>"
                   f"<StandardAccountID>{a[:2]}</StandardAccountID><AccountType>GL</AccountType>"
                   f"{balance('Opening', opening[a])}{balance('Closing', closing[a])}</Account>")
    out.append("</GeneralLedgerAccounts><Customers>")
    for c, info in CUSTOMERS.items():
        op = cust_opening.get(c, 0.0)
        out.append(f"<Customer><RegistrationNumber>{info['orgnr']}</RegistrationNumber><Name>{esc(info['name'])}</Name>"
                   f"<Address><City>Oslo</City><Country>NO</Country></Address>"
                   f"<CustomerID>{c}</CustomerID><AccountID>1500</AccountID>"
                   f"{balance('Opening', op)}{balance('Closing', round(op + cust_move[c], 2))}</Customer>")
    out.append("</Customers><Suppliers>")
    for s, info in SUPPLIERS.items():
        op = supp_opening.get(s, 0.0)
        reg = f"<RegistrationNumber>{info['orgnr']}</RegistrationNumber>" if info["orgnr"] else ""
        out.append(f"<Supplier>{reg}<Name>{esc(info['name'])}</Name>"
                   f"<Address><City>Oslo</City><Country>NO</Country></Address>"
                   f"<BankAccount><BankAccountNumber>{info['bank']}</BankAccountNumber></BankAccount>"
                   f"<SupplierID>{s}</SupplierID><AccountID>2400</AccountID>"
                   f"{balance('Opening', op)}{balance('Closing', round(op + supp_move[s], 2))}</Supplier>")
    out.append("</Suppliers><TaxTable><TaxTableEntry><TaxType>MVA</TaxType><Description>Merverdiavgift</Description>")
    for code, desc, pct in TAX_CODES:
        out.append(f"<TaxCodeDetails><TaxCode>{code}</TaxCode><Description>{esc(desc)}</Description>"
                   f"<TaxPercentage>{pct}</TaxPercentage><Country>NO</Country>"
                   f"<StandardTaxCode>{code}</StandardTaxCode><BaseRate>100</BaseRate></TaxCodeDetails>")
    out.append("</TaxTableEntry></TaxTable></MasterFiles>")
    out.append(f"<GeneralLedgerEntries><NumberOfEntries>{len(Y.tx)}</NumberOfEntries>"
               f"<TotalDebit>{total_debit:.2f}</TotalDebit><TotalCredit>{total_credit:.2f}</TotalCredit>")
    pct_of = {c: p for c, _, p in TAX_CODES}
    for j, jdesc in JOURNALS.items():
        out.append(f"<Journal><JournalID>{j}</JournalID><Description>{esc(jdesc)}</Description><Type>{j}</Type>")
        for v in (v for v in Y.tx if v["journal"] == j):
            out.append(f"<Transaction><TransactionID>{v['id']}</TransactionID><Period>{v['date'].month}</Period>"
                       f"<PeriodYear>{v['date'].year}</PeriodYear><TransactionDate>{v['date']}</TransactionDate>"
                       f"<SourceID>{v['user']}</SourceID><Description>{esc(v['desc'])}</Description>"
                       f"<SystemEntryDate>{v['entered'].date()}</SystemEntryDate>"
                       f"<GLPostingDate>{v['date']}</GLPostingDate>")
            for n, ln in enumerate(v["lines"], start=1):
                parts = [f"<Line><RecordID>{n}</RecordID><AccountID>{ln['account']}</AccountID>"]
                if ln["doc"]:
                    parts.append(f"<SourceDocumentID>{esc(ln['doc'])}</SourceDocumentID>")
                if ln["customer"]:
                    parts.append(f"<CustomerID>{ln['customer']}</CustomerID>")
                if ln["supplier"]:
                    parts.append(f"<SupplierID>{ln['supplier']}</SupplierID>")
                parts.append(f"<Description>{esc(v['desc'])}</Description>")
                side = "DebitAmount" if ln["amount"] >= 0 else "CreditAmount"
                parts.append(f"<{side}><Amount>{abs(ln['amount']):.2f}</Amount></{side}>")
                if ln["tax_code"] is not None:
                    tax = ""
                    if ln["tax_base"] is not None:
                        tax = (f"<TaxBase>{ln['tax_base']:.2f}</TaxBase>"
                               f"<TaxAmount><Amount>{ln['tax_amount']:.2f}</Amount></TaxAmount>")
                    parts.append(f"<TaxInformation><TaxType>MVA</TaxType><TaxCode>{ln['tax_code']}</TaxCode>"
                                 f"<TaxPercentage>{pct_of[ln['tax_code']]}</TaxPercentage>{tax}</TaxInformation>")
                parts.append(f"<SystemEntryTime>{v['entered']:%Y-%m-%dT%H:%M:%S}</SystemEntryTime></Line>")
                out.append("".join(parts))
            out.append("</Transaction>")
        out.append("</Journal>")
    out.append("</GeneralLedgerEntries></AuditFile>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    revenue = -sum(ln["amount"] for ln in all_lines if ln["account"].startswith("3"))
    profit = -sum(ln["amount"] for ln in all_lines if ln["account"] >= "3000")
    print(f"Wrote {path}: {len(Y.tx)} vouchers, {len(all_lines)} postings, revenue {revenue:,.0f}, profit {profit:,.0f}")


def write_deliveries(path, Y, sales):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["leveranse_nr", "leveringsdato", "kunde_id", "kunde_navn", "fakturanr", "belop_eks_mva"])
        for n, s in enumerate(sales, start=1):
            delivered = s.get("delivered") or max(Y.start, s["date"] - timedelta(days=random.randint(0, 3)))
            amount = round(s["net"] * 1.25, 2) if s["plant"] == "amount differs" else s["net"]
            w.writerow([f"L-{n:05d}", delivered.strftime("%d.%m.%Y"), s["customer"],
                        CUSTOMERS[s["customer"]]["name"], s["invoice"], f"{amount:.2f}".replace(".", ",")])
    print(f"Wrote {path}: {len(sales)} deliveries")


if __name__ == "__main__":
    # Open items at 1 January 2024 (from 2023, which we don't have a file for)
    random.seed(1)
    carry_2023 = {"balances": {"1200": 1_044_000.00, "1920": 950_000.00, "2900": 0.0},
                  "customer_open": [(c, f"2023-{9400 + i}", round(random.lognormvariate(10.8, 0.6), 2))
                                    for i, c in enumerate(random.sample(CUSTOMER_IDS, 8))],
                  "supplier_open": [(s, str(random.randint(1000, 99999)), round(random.lognormvariate(10.9, 0.5), 2))
                                    for s in random.sample(GOODS, 5)],
                  "withheld": 66_100.00, "aga": 59_800.00, "vat": 88_700.00, "holiday": 196_000.00,
                  "next_invoice": 9520}

    Y24, sales24, op24, cl24, co24, so24, carry_2024 = build_year(2024, carry_2023, n_sales=480, rent=43_500.00,
                                                                  plants=False, seed=41)
    write_saft("saft_2024.xml", Y24, op24, cl24, co24, so24)

    Y25, sales25, op25, cl25, co25, so25, _ = build_year(2025, carry_2024, n_sales=520, rent=45_000.00,
                                                         plants=True, seed=42)
    write_saft("saft.xml", Y25, op25, cl25, co25, so25)
    write_deliveries("demo_leveranseliste.csv", Y25, sales25)

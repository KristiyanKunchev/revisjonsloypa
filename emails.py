"""
emails.py - drafts the request for audit evidence ("revisjonsbevis") to the client, in Norwegian.

The text is built from fixed templates (no AI, and no client data is sent anywhere).
What we ask for depends on the AREA (sales, costs, receivables ...) and the ASSERTION we are testing:
    occurrence (forekomst)   -> documents that prove the booked transaction really happened (vouching)
    completeness             -> a population from OUTSIDE the ledger that we can trace into it (tracing)
    cut-off (periodisering)  -> documents showing WHEN the goods or service were delivered
    ...
The wording is always neutral: the client must never be told that an entry was flagged as a fraud risk (ISA 240).
The tool only makes a DRAFT. The auditor reads it, changes it if needed, and sends it.
"""
from email.message import EmailMessage
from urllib.parse import quote

ASSERTIONS = {
    # key: (Norwegian, English, question it answers, testing direction)
    "forekomst": ("Forekomst / gyldighet", "Occurrence", "Did the recorded transaction really happen?",
                  "Vouching: from the ledger to the documents."),
    "fullstendighet": ("Fullstendighet", "Completeness", "Is everything that happened recorded?",
                       "Tracing: from outside documents to the ledger."),
    "noyaktighet": ("Nøyaktighet", "Accuracy", "Is the amount right?", "Recalculate and compare with agreements."),
    "periodisering": ("Periodisering", "Cut-off", "Is it recorded in the right year?",
                      "Compare delivery date with the accounting date around year end."),
    "klassifisering": ("Klassifisering", "Classification", "Is it on the right account?",
                       "Read the documents and compare with the account used."),
    "eksistens": ("Eksistens", "Existence", "Does the asset/balance exist at year end?",
                  "Confirm with a third party or see payment after year end."),
    "verdsettelse": ("Verdsettelse", "Valuation", "Is the balance valued correctly?",
                     "Ageing, payments after year end, management's assessment."),
    "rettigheter": ("Rettigheter og forpliktelser", "Rights and obligations", "Does the company own it / owe it?",
                    "Inspect contracts, registrations and confirmations from third parties."),
    "presentasjon": ("Presentasjon og opplysninger", "Presentation and disclosure",
                     "Is it shown and explained correctly in the financial statements and notes?",
                     "Read the financial statements and notes against the framework."),
    "journalpost": ("Manuell postering (ISA 240)", "Journal entry (override risk)",
                    "Is the entry appropriate, supported and approved?",
                    "Vouching: from the entry to the documents and approval."),
}

AREAS = {"Salg": "Salg", "Kostnader": "Varekjøp og andre kostnader", "Lønn": "Lønn",
         "Kundefordringer": "Kundefordringer", "Leverandørgjeld": "Leverandørgjeld", "Bank": "Bank",
         "Anleggsmidler": "Anleggsmidler", "Offentlige avgifter": "Offentlige avgifter",
         "Annen gjeld": "Avsetninger og annen kortsiktig gjeld", "Annet": "Øvrige posteringer"}

# What the client sees as the topic of each group (neutral words, no audit jargon)
TOPIC = {"forekomst": "dokumentasjon av transaksjonene", "noyaktighet": "pris og beløp",
         "periodisering": "leveringstidspunkt rundt årsskiftet", "fullstendighet": "oversikter",
         "klassifisering": "hva postene gjelder", "eksistens": "saldo per 31.12",
         "verdsettelse": "vurdering av saldo per 31.12", "rettigheter": "eierskap og pantsettelser"}

REQUESTS = {
    ("Salg", "forekomst"): ["Kopi av salgsfaktura",
                            "Ordrebekreftelse eller kontrakt med kunden",
                            "Dokumentasjon på levering (pakkseddel, fraktbrev eller kvittering fra kunden)",
                            "Dokumentasjon på innbetaling fra kunden (kontoutskrift)"],
    ("Salg", "noyaktighet"): ["Kopi av salgsfaktura",
                              "Prisliste eller avtale som viser avtalt pris",
                              "Ordrebekreftelse som viser antall og pris"],
    ("Salg", "periodisering"): ["Kopi av salgsfaktura",
                                "Dokumentasjon som viser leveringsdato (pakkseddel eller fraktbrev)",
                                "Eventuelle kreditnotaer utstedt etter årsskiftet knyttet til fakturaen"],
    ("Salg", "fullstendighet"): ["Uttrekk fra ordre- eller lagersystemet over alle leveranser i perioden "
                                 "(leveringsdato, kunde, fakturanummer og beløp)",
                                 "Oversikt over fakturanummerserien og forklaring på eventuelle hull"],
    ("Salg", "klassifisering"): ["Kopi av salgsfaktura", "Kort beskrivelse av hva salget gjelder"],
    ("Kostnader", "forekomst"): ["Kopi av inngående faktura",
                                 "Bestilling eller avtale som ligger til grunn",
                                 "Dokumentasjon på mottak av varen eller tjenesten",
                                 "Opplysning om hvem som har attestert og godkjent fakturaen"],
    ("Kostnader", "noyaktighet"): ["Kopi av inngående faktura", "Avtale eller bestilling som viser avtalt pris"],
    ("Kostnader", "periodisering"): ["Kopi av inngående faktura",
                                     "Dokumentasjon som viser når varen eller tjenesten ble levert"],
    ("Kostnader", "fullstendighet"): ["Oversikt over inngående fakturaer mottatt etter årsskiftet "
                                      "(fakturadato, leverandør, beløp og periode)",
                                      "Kontoutdrag fra de største leverandørene per 31.12"],
    ("Kostnader", "klassifisering"): ["Kopi av inngående faktura", "Kort beskrivelse av hva kostnaden gjelder"],
    ("Lønn", "forekomst"): ["Lønnsslipp eller lønnsliste for perioden",
                            "Arbeidsavtale for de ansatte det gjelder",
                            "Kvittering for innsendt a-melding for perioden"],
    ("Lønn", "noyaktighet"): ["Lønnsliste med grunnlag for beregningen", "A-melding for perioden"],
    ("Kundefordringer", "eksistens"): ["Kundereskontro per 31.12 for kunden",
                                       "Dokumentasjon på innbetaling etter årsskiftet (kontoutskrift)",
                                       "Kontaktperson og e-postadresse hos kunden, slik at vi kan sende en saldoforespørsel"],
    ("Kundefordringer", "verdsettelse"): ["Aldersfordelt kundereskontro per 31.12",
                                          "Oversikt over innbetalinger etter årsskiftet",
                                          "Ledelsens vurdering av tapsrisiko for eldre fordringer"],
    ("Leverandørgjeld", "fullstendighet"): ["Kontoutdrag fra leverandøren per 31.12",
                                            "Oversikt over inngående fakturaer mottatt etter årsskiftet"],
    ("Leverandørgjeld", "eksistens"): ["Kontoutdrag fra leverandøren per 31.12"],
    ("Bank", "eksistens"): ["Kontoutskrift fra banken per 31.12", "Bankbekreftelse per 31.12"],
    ("Anleggsmidler", "eksistens"): ["Kopi av faktura for anskaffelsen", "Bekreftelse på at eiendelen er mottatt og tatt i bruk"],
    ("Anleggsmidler", "klassifisering"): ["Kopi av faktura", "Beskrivelse av arbeidet: er det vedlikehold eller en forbedring/oppgradering?"],
    ("Annen gjeld", "verdsettelse"): ["Beregning og grunnlag for avsetningen",
                                      "Avtaler, krav eller annen dokumentasjon som avsetningen bygger på",
                                      "Opplysning om hvem som har godkjent avsetningen"],
}
JOURNAL_ENTRY_REQUEST = ["Underliggende dokumentasjon for posteringen (for eksempel faktura, avtale eller beregning)",
                         "En kort forklaring på bakgrunnen for posteringen",
                         "Opplysning om hvem som har registrert og hvem som har godkjent posteringen"]
GENERIC_REQUEST = ["Underliggende dokumentasjon for posteringen",
                   "En kort forklaring på hva posteringen gjelder"]


def area_for_account(account):
    a = str(account)
    if a.startswith("3"):
        return "Salg"
    if a.startswith("5"):
        return "Lønn"
    if a[:1] in ("4", "6", "7"):
        return "Kostnader"
    if a.startswith("15"):
        return "Kundefordringer"
    if a.startswith("24"):
        return "Leverandørgjeld"
    if a.startswith("19"):
        return "Bank"
    if a[:2] in ("10", "11", "12", "13"):
        return "Anleggsmidler"
    if a[:2] in ("26", "27") or a.startswith("294"):
        return "Offentlige avgifter"
    if a.startswith("29"):
        return "Annen gjeld"
    return "Annet"


def main_area(accounts):
    """The area of a voucher: revenue first, then costs/payroll, then the rest."""
    areas = [area_for_account(a) for a in accounts]
    for preferred in ("Salg", "Lønn", "Kostnader", "Kundefordringer", "Leverandørgjeld", "Anleggsmidler",
                      "Annen gjeld", "Offentlige avgifter", "Bank"):
        if preferred in areas:
            return preferred
    return "Annet"


def requests_for(area, assertion):
    if assertion == "journalpost":
        return JOURNAL_ENTRY_REQUEST
    return REQUESTS.get((area, assertion), GENERIC_REQUEST)


def available_assertions(area):
    keys = [a for (ar, a) in REQUESTS if ar == area]
    return keys + ["journalpost"] if keys else ["journalpost"]


def nok(x):
    """Norwegian number format: 120 000,00"""
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def item_line(item):
    """One voucher/balance in the email."""
    parts = [f"Bilag {item['voucher']}" if item.get("kind", "voucher") == "voucher" else item["voucher"],
             f"{item['date']:%d.%m.%Y}", f"kr {nok(abs(item['amount']))}"]
    if item.get("account"):
        parts.append(f"konto {item['account']}")
    if item.get("counterparty"):
        parts.append(str(item["counterparty"]))
    if item.get("description"):
        parts.append(f"«{item['description']}»")
    return " – ".join(parts)


def build_email(company, year, items, general=None, recipient="", auditor="", deadline=None):
    """items: list of dicts (voucher, date, amount, account, counterparty, description, area, assertion, kind).
    general: list of Norwegian request sentences that are not about one voucher (e.g. completeness).
    Returns (subject, body)."""
    subject = f"Revisjon {year} – forespørsel om dokumentasjon"
    out = [f"Hei{(' ' + recipient) if recipient else ''},", "",
           f"I forbindelse med revisjonen av årsregnskapet for {year} for {company} har vi gått gjennom "
           "regnskapet og valgt ut noen transaksjoner og saldoer vi ønsker å se nærmere på. "
           "Vi ber om følgende dokumentasjon:"]
    groups = {}
    for it in items:
        groups.setdefault((it["area"], it["assertion"]), []).append(it)
    n = 0
    for (area, assertion), group in groups.items():
        n += 1
        title = ("Manuelle posteringer" if assertion == "journalpost"
                 else f"{AREAS.get(area, area)} – {TOPIC.get(assertion, 'dokumentasjon')}")
        out += ["", f"{n}. {title}"]
        out += [f"   • {item_line(it)}" for it in group]
        out.append("   For " + ("hver av postene" if len(group) > 1 else "denne posten") + " ber vi om:")
        out += [f"   – {r}" for r in requests_for(area, assertion)]
    if general:
        n += 1
        out += ["", f"{n}. Generelt"]
        out += [f"   – {g}" for g in general]
    out += ["", (f"Vi setter pris på om dokumentasjonen kan sendes innen {deadline:%d.%m.%Y}. "
                 if deadline else "Vi setter pris på å motta dokumentasjonen så snart som mulig. ")
            + "Ta gjerne kontakt dersom noe er uklart.",
            "", "Med vennlig hilsen", auditor or "[Revisor]"]
    return subject, "\n".join(out)


def mailto_link(to, subject, body):
    return f"mailto:{quote(to or '')}?subject={quote(subject)}&body={quote(body)}"


def eml_file(to, subject, body):
    """An email file that Outlook opens as an unsent draft."""
    msg = EmailMessage()
    msg["To"] = to or ""
    msg["Subject"] = subject
    msg["X-Unsent"] = "1"
    msg.set_content(body)
    return msg.as_bytes()

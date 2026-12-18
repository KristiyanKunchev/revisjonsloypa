# Revisjonsløypa – client-specific, risk-based audit analytics on SAF-T

An audit tool that reads a Norwegian SAF-T Financial file and takes the auditor through the audit process in the
order the ISAs describe it: **understanding → risk assessment → response → procedures → evaluation**.
Each step is built on the client's own data and on the result of the step before, so the procedures it
recommends follow *this* client's risks rather than a generic checklist.

**Live demo:** [journalentrytestersaftisa240.streamlit.app](https://journalentrytestersaftisa240.streamlit.app)

> The public demo uses a fictional client. **Never upload real client data to a public deployment.**

![Start page](screenshots/1_start.jpg)

## The process

The steps follow revisorloven § 9-4 (3): **a)** understand the entity, **c)** assess the risk of material
misstatement, **d–e)** plan and perform procedures that respond to it.

| Step | Standard | What the auditor enters | What the tool produces for the next step |
|---|---|---|---|
| 1 Data | ISA 500, ISA 510 | The SAF-T file (and last year's, optional) | Proof that the file is complete; opening balances agree to last year |
| 2 Understanding | ISA 315.19-27, ISA 240 A1, ISA 320 | Fraud and error risk factors, materiality, **preliminary** control risk per area | Risk factors per assertion, materiality |
| 3 Analytical review | ISA 315.14 | Explanations for checked fluctuations | Risk indicators per area and assertion (seasonality from last year's SAF-T) |
| 4 Risk assessment | ISA 315.28-34, ISA 200.13(n), ISA 240.26-28 | Overrides with a written reason; rebuttal of the revenue presumption | Risk register: IR (likelihood × magnitude), CR, RMM, relevant assertions, significant risks |
| 5 Response | ISA 330.5-7, 18, 21 | – | Nature, timing and extent per assertion; sample confidence from the RMM |
| 6 Procedures | ISA 330.8-21, ISA 500, 505, 520.5, 540 | Tests of controls result; the client's delivery list | 30+ procedures on the full population, each naming the exact vouchers, suppliers and customers to follow up |
| 7 Journal entries | ISA 240.31-32 | Rule settings (scope set by the fraud risk factors) | Vouchers ranked by risk, with the reason for every point |
| 8 Sampling | ISA 530 | Audited values of the sampled items | MUS sample and upper misstatement limit |
| 9 Evaluation | ISA 330.25-27, ISA 315.37, ISA 230 | Which items to request | Evaluation per assertion, revised risk assessment, PBC list (Norwegian), Excel working paper |

![Risk assessment](screenshots/2_risk_assessment.jpg)

## Why the results are client-specific

* **Risk drives everything.** A risk factor ticked in step 2 or an unusual fluctuation in step 3 raises the
  likelihood for specific assertions. That changes the RMM, which changes the nature, timing and extent of the
  response, which changes which procedures are *planned* and how big the samples are.
* **Control risk is preliminary until tested.** At the risk assessment stage the auditor can only plan to rely on
  controls (ISA 315.26/34). If the test of controls in step 6 fails, control risk goes back to maximum and the
  substantive work grows automatically (ISA 330.17).
* **The audit is iterative.** Procedures also run on low-risk assertions. A finding there is flagged, and the
  auditor can revise the risk assessment with one click; the later steps follow (ISA 315.37).

![Procedures](screenshots/3_procedures.jpg)

## What the tool does, and what the auditor does

* **The tool performs** the data procedures on 100% of the population (CAATs): data completeness, analytics,
  VAT recalculation, invoice number gaps, duplicate invoices, suppliers without org. number or sharing a bank
  account, receivables ageing, delivery list matching, journal entry testing, MUS selection and evaluation.
* **The tool suggests** the specific entries that need attention and recommends the next action for each.
* **The auditor** obtains the evidence (documents, confirmations, tests of controls), judges the results and
  concludes. The tool supports professional judgement; it does not replace it.

## Streamlined client communication: the PBC list

The vouchers the auditor selects are collected into one **PBC list** ("Prepared by Client") in Norwegian,
grouped by area and assertion, stating the audit evidence needed for each voucher (for example invoice, order
and proof of delivery for occurrence). It is built from templates, so no client data is sent to any outside
service. The wording is neutral (ISA 240), and it is a **draft only**: the auditor reviews it and sends it from
their own email (mailto link or .eml file).

![PBC list](screenshots/4_pbc_list.jpg)

## Limits of SAF-T, stated honestly

| Not in SAF-T | Consequence | How the tool handles it |
|---|---|---|
| Other years | No prior-year comparison | Upload last year's SAF-T for seasonality, ISA 510 and depreciation |
| Bank statements | Bank cannot be reconciled | Bank confirmation request (ISA 505) |
| Payroll per employee | Payroll only testable in total | Substantive analytics + A-melding request |
| Documents | No evidence of occurrence | Request documents per assertion (PBC list) |
| Notes to the accounts | Presentation and disclosure cannot be tested | Stated as a limitation |

Completeness of the **data** (is the file the whole ledger?) is provable from SAF-T. The completeness
**assertion** (is everything that happened recorded?) is not, so the tool uses indirect signs in the ledger and
outside evidence (the client's delivery list, traced into the ledger).

See [METHODOLOGY.md](METHODOLOGY.md) for every procedure, its ISA, assertion and limitations.

## Run it locally

```
pip install -r requirements.txt
streamlit run app.py
```

Then click **Use the fictional demo client** on the start page. `python make_demo.py` rebuilds the demo files
(`saft.xml`, `saft_2024.xml`, `demo_leveranseliste.csv`), and `python validate.py` runs the automated checks
of the whole chain (data check, risk assessment, response, procedures).

## Files

| File | Purpose |
|---|---|
| `app.py` | The user interface: the nine steps |
| `saft_reader.py` | Reads SAF-T Financial XML into tables |
| `checks.py` | Data checks (ISA 500/510), completeness signs, delivery list matching |
| `planning.py` | Materiality, monthly analytics with prior-year seasonality, balance changes, ratios |
| `risk.py` | Risk factors, risk register (IR, CR, RMM, significant risks), response plan |
| `procedures.py` | The substantive procedures and the assertions each one covers |
| `engine.py` | Journal entry tests (ISA 240) |
| `sampling.py` | Monetary unit sampling (ISA 530) |
| `emails.py` | Norwegian PBC list templates by area and assertion |
| `report.py` | Excel working paper |
| `make_demo.py` | Builds the fictional demo client |
| `validate.py` | Automated checks of the results |

*Student project by Kristiyan Kunchev. I designed the audit logic and tests; AI helped write the Python;
I tested and checked every result.*

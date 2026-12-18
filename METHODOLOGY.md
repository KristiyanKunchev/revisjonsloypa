# Methodology

This page explains, for every step, **which standard it supports, which assertion it tests, how it works and
what it cannot do**. A tool like this supports the auditor's judgement. It does not replace it.

## The process: each step is a consequence of the one before

Revisorloven § 9-4 (3) describes the audit in order: **a)** understand the entity, its internal control and the
rules that apply, **c)** assess the risk of material misstatement, **d–e)** plan and perform procedures that respond
to that risk. The tool follows the same order, and every step uses the result of the step before:

| Step | Standard | Takes from earlier steps | Gives to later steps |
|---|---|---|---|
| 1 Data | ISA 500 | – | A reliable population |
| 2 Understanding + materiality | § 9-4 (3) a, ISA 315.19-27, ISA 240 A1, ISA 320 | The population | Risk factors, control approach, materiality |
| 3 Analytical review | ISA 315.14(b) | Materiality (threshold), prior year | Risk indicators per area and assertion |
| 4 Risk assessment | § 9-4 (3) c, ISA 315.28-34, ISA 200.13(n), ISA 240.26-28 | Risk factors, indicators, materiality, controls | IR, CR, RMM, relevant assertions, significant risks |
| 5 Response | § 9-4 (3) d, ISA 330.5-7, 18, 21 | RMM per assertion | Nature, timing, extent (confidence level) |
| 6 Substantive procedures | ISA 330, 500, 505, 520.5, 540 | The response plan | Findings per assertion |
| 7 Journal entries | ISA 240.31-32 | Fraud risk factors (scope and points) | Vouchers to test |
| 8 Sampling | ISA 530 | Confidence level from the RMM | Sample and its evaluation |
| 9 Evaluation | ISA 330.25-27, ISA 315.37, ISA 450, ISA 230 | Planned risk vs results | Revised assessment, request email, working paper |

## Why SAF-T?

SAF-T Financial (Standard Audit File – Tax) is the format every Norwegian bookkeeping system must be able to
export for the Norwegian Tax Administration (Skatteetaten). One file holds one year: the chart of accounts with opening and
closing balances, customers, suppliers, VAT codes and every voucher with its postings. Because the format is
the same for all clients, the same analyses can be repeated on every engagement.

**What SAF-T does not contain**, and what that means:

| Missing from SAF-T | Consequence | How the tool handles it |
|---|---|---|
| Other years (one year per file) | No prior-year P&L to compare with; no payments after year end | Upload last year's SAF-T file(s): used for seasonality (step 3), the opening balance check (ISA 510, step 1) and the depreciation recalculation (step 6). Next year's file (payments after year end) is a planned feature |
| Bank statements | Bank cannot be reconciled from the file | Bank confirmation request, ISA 505 (step 6, BANK-1) |
| Payroll per employee | Payroll can only be tested in total | Substantive analytics: employer's tax and holiday pay vs wages (PAY-1); A-melding requested (PAY-2) |
| Documents (invoices, contracts) | No evidence of occurrence in the file | Request documents by assertion (step 9) |
| Entry time (in some systems) | Night test cannot run | The rule shows "not checked" instead of a false "pass" |

## Two kinds of completeness

| | Completeness of the **data** | The completeness **assertion** |
|---|---|---|
| Question | Is the SAF-T file the whole ledger? | Is every real transaction recorded in the ledger? |
| Standard | ISA 500 (reliability of information produced by the entity) | ISA 315 / ISA 330 (assertions) |
| Provable from SAF-T? | **Yes**: step 1 | **No**: something never booked is not in the file. Step 6 uses indirect signs and outside evidence |

## Testing direction

* **Vouching** (ledger → documents) tests **occurrence**: did the booked transaction happen?
* **Tracing** (outside documents → ledger) tests **completeness**: is everything that happened booked?

Testing a sample *from the ledger* can never prove completeness, which is why step 6 brings in the client's
delivery list and matches it **into** the ledger.

---

## Step 1 · Can we trust the data? (ISA 500)

| Check | Why |
|---|---|
| Debits = credits (whole file and every voucher) | Basic integrity |
| Voucher count = NumberOfEntries in the header | No vouchers lost when the file was made or read |
| Total debit/credit = header totals | No amounts lost or changed |
| All posted accounts exist in the chart of accounts | Postings to unknown accounts could fall outside the financial statements |
| Opening + postings = closing, per account | The postings explain every balance |
| Openings and closings each sum to zero | A complete trial balance balances |
| Customer/supplier sub-ledger = GL control account | Sub-ledger and general ledger agree |
| All vouchers dated inside the period | No other year's vouchers mixed in |
| Opening balances = last year's closing balances (needs last year's file) | ISA 510: the year starts where the audited year ended. P&L accounts start at zero, and last year's result moves into equity |

Each check returns Pass, Fail or **Not checked** (when the file does not contain the data). "Not checked" is
shown honestly, never as a pass.

## Step 2 · Understanding the entity and materiality (§ 9-4 (3) a, ISA 315, ISA 240, ISA 320)

**Materiality.** Overall materiality = benchmark × %. The defaults are common rules of thumb (5% of profit
before tax, 0.5–2% of revenue or total assets); each firm sets its own. Performance materiality (50–75% of overall)
is lower when risk is higher. Clearly trivial (3–5%) is the limit for collecting misstatements (ISA 450).
Materiality is the scale for **magnitude** in step 4 and the threshold in steps 3, 6, 7 and 8.

**Risk factors.** ISA 315.11: a risk of material misstatement comes from **error** or **fraud**. The understanding
of the entity is where the risk factors for each are found. The auditor ticks the factors that apply:

| Factor | Type | Points to |
|---|---|---|
| Commission or bonus based on sales | Fraud: incentive/pressure (ISA 240 A1) | Revenue occurrence, cut-off |
| Bonus/covenants/sale depend on profit | Fraud: pressure | Revenue occurrence, completeness of payables and provisions, valuation of receivables |
| Owner benefits from lower taxable profit | Fraud: incentive | Revenue completeness, occurrence of costs |
| Weak segregation of duties | Fraud: opportunity | Occurrence of purchases (fictitious suppliers) |
| History of override / one dominant person | Fraud: attitude | Estimates; financial statement level |
| New system, chart of accounts or staff | Error: change (ISA 315.12(f)) | Accuracy and classification |
| Complex sales terms | Error: complexity | Revenue accuracy and cut-off |
| Significant estimates | Error: subjectivity/uncertainty | Valuation of provisions and receivables |
| Large investments or rebuilding | Error: change/subjectivity | Classification (asset or expense), existence of fixed assets |

**Control risk: preliminary here, tested later.** At the risk assessment stage (ISA 315) control risk can only be
assessed **preliminarily**. The auditor evaluates whether the relevant controls are **designed and implemented**
(ISA 315.26: inquiry, observation, walkthrough). Only if they are, and the auditor **plans to test** their operating
effectiveness (ISA 330.8), can CR be set below maximum (ISA 315.34). Otherwise CR is maximum and RMM = IR. Per area the
auditor chooses *not relying*, *plan to rely: design and implementation OK*, or *design or implementation not OK*
(CR maximum; a deficiency to report under ISA 265). The **test of controls** itself is a further audit procedure
under ISA 330 and is recorded in step 6.

## Step 3 · Analytical review (ISA 315.14, structure borrowed from ISA 520)

ISA 315 requires analytical procedures as a risk assessment procedure but does not prescribe how. The tool borrows
ISA 520's structure (expectation → threshold → compare → investigate). The result is a **risk indication, not
audit evidence**; the precision requirements of ISA 520.5 apply only to substantive analytical procedures (step 6).

1. **Expectation:** *average of the other months* (ignores seasonality), or *same month in prior year(s), adjusted
   for growth* (needs last year's SAF-T): the month's share of the year last year × the size of this year's other
   months. In the demo, the average method flags the normal summer peak (August); the prior-year method does not.
2. **Threshold:** above performance materiality **and** above a % limit. Gross margin: more than 10 percentage points.
3. **Compare:** each flagged month says which assertion it points to.
4. **Investigate:** a checked one-off can be **marked as explained** with a required reason. It is left out of the
   other months' expectation, is not sent to step 4, and the reason goes into the working paper (ISA 230).

Every unexplained difference, every balance sheet change above performance materiality, a jump in days sales
outstanding and a few ledger facts (manual entries to revenue, manual provisions, fixed asset additions) become
**risk indicators** for a specific area and assertion in step 4.

## Step 4 · Risk assessment: IR, CR and RMM (§ 9-4 (3) c, ISA 315.28-34)

1. **Level** (ISA 315.28): risks at the financial statement level (management override, ISA 240.31, is always
   one) and risks at the assertion level for a class of transactions or account balance.
2. **Inherent risk** = the chance an assertion is materially misstated before controls (ISA 200.13(n)), placed on
   a **spectrum** (ISA 315 A209) from **likelihood** and **magnitude** (A208):
   * Likelihood = base for the type of area (e.g. estimates and liabilities start higher) + one step per risk factor
     from step 2 + one step if the data in step 3 points here (several indicators count once: they are signs of the
     same thing). Low / Moderate / High.
   * Magnitude = size of the area vs materiality: below performance materiality = low; below 10 × overall
     materiality = moderate; above = high.
   * IR = likelihood × magnitude in a 3 × 3 matrix.
3. **Relevant assertion** (ISA 315.12(h)): IR moderate or higher. A class or balance with a relevant assertion is
   **significant** (12(k)).
4. **Significant risk** (ISA 315.12(l)): every **fraud risk** (ISA 240.28) and the upper end of the spectrum (more
   reasons than needed for "high" likelihood, and high magnitude). Revenue recognition is a **presumed** fraud risk
   (ISA 240.26); it can be rebutted only with a documented reason (ISA 240.47).
5. **Control risk and RMM:** not relying on controls → CR maximum, **RMM = IR**. Planning to rely (design and
   implementation OK) → **preliminary** RMM one level lower than IR, to be confirmed by tests of controls in step 6
   (a significant risk stays significant: ISA 330.15 requires current-year tests of controls and 330.21 tests of details).
6. **Auditor's judgement:** any likelihood can be changed with a written reason; everything afterwards follows it.

*In the demo:* with no risk factors ticked, only the presumed revenue fraud risk is significant. With the demo case
(commission, weak segregation, investments), revenue cut-off and occurrence of purchases also become significant.

## Step 5 · Response (§ 9-4 (3) d-e, ISA 330)

ISA 330.7: the higher the RMM, the more persuasive the evidence. Nature, timing and extent follow the level:

| Level | Nature | Timing | Extent (MUS confidence) |
|---|---|---|---|
| Low (material area) | Substantive analytical procedures – every material area gets some substantive work (ISA 330.18) | Interim or year end | Analytics; 63% if sampled |
| Moderate | Analytics + tests of details on targeted items | Year end | 86% |
| High | Tests of details + analytics, more persuasive evidence | At and after year end | 90% + all items above PM |
| Significant | Tests of details required (ISA 330.21), external evidence and confirmations (ISA 505) | At and after year end | 95% + all items above PM + every flagged item |

The page shows the consequence directly: the same population's sample size at each risk level.

## Step 6 · Tests of controls and substantive procedures

**A. Tests of controls (ISA 330.8-17)** – only for the areas where step 2 planned to rely on controls. The tool shows
the key control to test (e.g. purchases: invoices approved by someone other than the person who books and pays).
The auditor records the result:

| Result | Consequence |
|---|---|
| Not tested yet | The reduced CR is still only preliminary; flagged in the conclusion |
| Operating effectively | Reduced CR confirmed; response stays at the lower level (combined approach) |
| Not operating effectively | CR back to maximum, RMM rises, response and sample size grow automatically (ISA 330.17, ISA 315.37); report the deficiency (ISA 265) |

**B. Substantive procedures for every assertion**

Every assertion the SAF-T data can say something about has at least one procedure. A procedure is **planned** when
it gives evidence for a relevant assertion; the others are **extra** (the data is free to test, so they run anyway).
A finding in an extra procedure means the risk assessment was too low (step 9).

| Area | Assertion | Procedure | Kind |
|---|---|---|---|
| Revenue | Occurrence | REV-1 manual entries to revenue; REV-2/3 revenue with no delivery or no invoice number; MUS sample | Test of details |
| Revenue | Completeness | REV-4 delivered but not recorded (tracing); REV-7 invoice number gaps | Test of details |
| Revenue | Accuracy | REV-5 delivered amount ≠ invoiced amount; VAT-1 VAT recalculation | Test of details |
| Revenue | Cut-off | REV-6 delivered after year end; REV-9 large revenue in the last 10 days; PUR-5 entries registered after year end | Test of details |
| Revenue | Classification | REV-10 VAT code does not fit the account; REV-8 revenue × 25% vs output VAT | Test of details / ISA 520.5 |
| Purchases | Occurrence | PUR-1 same invoice booked twice; PUR-2 suppliers without org. number; PUR-3 suppliers sharing a bank account; MUS sample | Test of details |
| Purchases | Completeness | PUR-4 recurring monthly cost missing; PUR-7 invoices after year end (request) | ISA 520.5 / outside |
| Purchases | Classification | PUR-6 single costs above PM: expense or asset? | Test of details |
| Payroll | All | PAY-1 employer's tax and holiday pay vs wages (ISA 520.5); PAY-2 A-melding reconciliation (request) | ISA 520.5 / outside |
| Receivables | Existence / valuation / classification / rights | MUS + confirmations (ISA 505); AR-1 ageing (ISA 540); AR-2 credit balances; AR-4 pledges (request) | Mixed |
| Payables | Completeness / existence / classification | PUR-7 unrecorded liabilities (request); AP-1 debit balances | Mixed |
| Fixed assets | Existence / valuation / classification / rights | FA-1 vouch additions; FA-2 depreciation expectation from last year's rate (ISA 520.5); PUR-6; FA-3 (request) | Mixed |
| Provisions | Valuation / existence | PRV-1 provisions booked in the year (ISA 540, bias ISA 240.32b) | Test of details |
| Public duties | Completeness / accuracy | VAT-1, REV-8, REV-10, PAY-1 | Mixed |
| Bank | Existence / rights | BANK-1 bank confirmation (ISA 505) | Outside |

**Presentation and disclosure** cannot be tested from SAF-T (the notes are not in the file).

**Delivery list matching** (outside evidence) is matched by invoice number in both directions: tracing deliveries into
the ledger (completeness) and vouching revenue back to deliveries (occurrence, accuracy, cut-off). *Limitation:* the
list comes from the client, so its own reliability must be considered (ISA 500).

## Step 7 · Journal entry testing (ISA 240.31-32)

Management override is a significant risk in every audit, so journal entries are always tested (ISA 240.32(a)).
**Scope from the risk assessment:** the number of vouchers selected is 15 + 10 per fraud risk factor (max 50), and
some rules get extra points (commission/profit pressure → manual revenue entries and entries near year end; weak
segregation → manual journals and unusual users; history of override → late and backdated entries). The auditor
can switch this off and set everything by hand.

| Rule | Default points | Why |
|---|---|---|
| Weekend / public holiday | 2 / 2 | Unusual timing for normal business |
| Night (entry time) | 2 | Outside office hours, may avoid review. Needs entry time in the file |
| Near period end | 2 | Period-end entries to reach a target |
| Entered after period end | 3 | Post-closing entries |
| Backdated | 3 | Moving income or costs between periods |
| Round amount | 1 | Estimates and invented amounts are often round |
| Above performance materiality | 3 | Large enough to matter on their own |
| Vague description | 1 | Entries with little or no explanation |
| Rare account combination | 2 | Unusual pairs can hide misclassification |
| Manual journal / manual revenue entry | 1 / 2 | Bypass sub-ledger controls. Revenue has a presumed fraud risk |
| Unusual user | 2 | Entries by people who normally don't post |
| Quick reversal | 3 | The whole voucher reversed within a few days (window dressing) |
| Possible duplicate | 3 | Same accounts and amounts within a few days, or the same supplier invoice number twice |
| Benford's law | up to 3 | Only when the population as a whole does not conform (MAD), scaled by population size |

The score ranks vouchers for selection; it is **not** a fraud verdict.

## Step 8 · Sampling (ISA 530, monetary unit sampling)

* The **confidence level comes from the RMM** of the assertion the population answers (revenue → occurrence,
  purchases → occurrence, customer balances → existence): 63 / 86 / 90 / 95%. Higher risk → bigger sample.
* Sample size = book value × reliability factor ÷ (tolerable misstatement − expected misstatement × expansion factor).
  Reliability factors come from the Poisson distribution (e.g. 3.00 for 95% and zero errors).
* Systematic selection with a **random start** and a recorded **seed**. Items larger than the interval are always selected.
* Evaluation: tainting × interval for each error + basic precision + incremental allowance = **upper misstatement limit**.

*Limitations:* MUS is designed for **overstatement** (occurrence/existence). Zero and negative items cannot be
selected and understatements are not evaluated statistically.

## Step 9 · Evaluation, requests and documentation

**Evaluation per assertion (ISA 330.25-27, ISA 315.37).** For every area and assertion the tool compares the planned
level with what the procedures found:

* Relevant assertion + finding → *risk confirmed*: follow up; misstatements above clearly trivial go to the ISA 450 summary.
* Relevant assertion, no finding yet → *waiting* for vouched items and client documents.
* **Low-risk assertion + finding → revise the risk assessment.** One button raises the likelihood with the finding as
  the documented reason; steps 4, 5, 6 and 8 then follow the new assessment. This is the iterative nature of the audit.

**Request to the client.** One Norwegian email, grouped by area and assertion, built from templates (no AI, no
client data sent anywhere), with neutral wording (ISA 240), as a draft only (mailto link or .eml).

**Working paper (ISA 230).** Understanding, risk register, response plan, procedures, coverage, evaluation, results
and requests in one Excel file.

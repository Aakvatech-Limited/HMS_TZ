# Hospital Audit & Compliance — v15 backlog

Status: Planning only | Created: 2026-12-09

## Scope and governance

Implement all functionality in HMS_TZ for Frappe/ERPNext v15; no new av_tools dependency. Development base: version-15-beta (release/backport policy to be confirmed). This file is the feature's single source of truth. Customer request: last 90 days plus month-wise last 12 months across six domains. All requirements below are pending; no code, deployment or UAT is claimed. Maintain status, PR reference, exact test evidence and limitations per ID; do not mark complete without evidence. Status vocabulary: Pending, In Progress, Blocked, Implemented, Verified. Changes to scope require explicit review.

## Requirements and acceptance criteria

### HMS-AUD-01 — Foundation

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-01.01 | Version and source inventory | Verify exact v15 Frappe/ERPNext/HRMS and HMS versions, actual DocType fields, statuses and links; document missing optional apps and customer customizations. | Pending | — | Not run |
| HMS-AUD-01.02 | Settings and metric registry | Configure company/facility/department mapping, module DocTypes, applicable stages, thresholds, exclusions, reporting timezone and role conflict rules; no customer-specific constants. | Pending | — | Not run |
| HMS-AUD-01.03 | Periods and aggregation | Rolling 90 calendar days including as-of date, monthly 12 buckets including current partial month (label it); configurable as-of; zero-fill known empty months, distinguish unavailable data; daily idempotent aggregates and historical backfill with coverage dates. | Pending | — | Not run |
| HMS-AUD-01.04 | Authorization | Audit Manager and Audit Viewer; server-side company/facility/user permissions for reports, charts, exports and drilldowns; no clinical narratives or patient identifiers in summary; no writes to operational documents; test unauthorized access. | Pending | — | Not run |

### HMS-AUD-02 — Adoption and module usage

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-02.01 | Active users vs total | Count enabled human system users with qualifying login or transaction activity; separately show disabled, integration, Administrator and unmapped users; department via verified Employee mapping, role membership non-additive; report last login and weekly successful login counts with retention coverage. | Pending | — | Not run |
| HMS-AUD-02.02 | User productivity | Monthly distinct business documents created by owner, by user/department/role and module; separate drafts, submitted and cancelled; exclude child rows and automated activity where identifiable; do not equate ownership with approval or editing. | Pending | — | Not run |
| HMS-AUD-02.03 | Inactivity | List enabled human users with no qualifying activity for 30 and 90 days; distinguish never active from unknown due to retention; use login and transaction evidence. | Pending | — | Not run |
| HMS-AUD-02.04 | Module activity | Separate registration, appointments, OPD encounter, IPD/admission, lab, radiology, pharmacy, procedures, billing/insurance incl NHIF, stores, purchase, accounts, HR/payroll, fleet, quality. Show monthly document counts by DocType and module, latest creation/activity date and drilldown. | Pending | — | Not run |
| HMS-AUD-02.05 | Module classification | Configurable expected stages and thresholds; In Use, Partly Used, Not Used, Not Applicable, Insufficient Data; show rationale and distinguish no activity from unavailable sources. | Pending | — | Not run |

### HMS-AUD-03 — Clinical flow

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-03.01 | Encounter completeness | For eligible noncancelled encounters show separate percentages with diagnosis, linked vitals/triage, prescription, lab orders and radiology orders; show raw counts and applicable denominator; do not infer clinical need when no eligibility rule exists; distinguish presence from compliance. | Pending | — | Not run |
| HMS-AUD-03.02 | Orders vs results | By lab/radiology and department, reconcile eligible orders to linked result records; report entered, finalized, pending, cancelled and overdue separately; show counts and completion rate; handle one-to-many results without double counting. | Pending | — | Not run |
| HMS-AUD-03.03 | Referral completion | Recorded internal/external referrals vs confirmed completed, pending, cancelled and unknown; use explicit completion evidence, not absence of records as proof of no referral. | Pending | — | Not run |

### HMS-AUD-04 — Revenue assurance

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-04.01 | Ordered vs billed | Reconcile lab, radiology, procedures and medicines at service/order-line grain to actual invoice/claim links; show ordered, fulfilled, billed, partially billed, unbilled and exceptions; distinguish orders not performed, free/waived, package-covered, cancelled and returned services; quantities and TZS/company currency values only where defensible; separate potential leakage from confirmed billable unbilled. | Pending | — | Not run |
| HMS-AUD-04.02 | Invoice exceptions | Draft and cancelled sales invoices by date, customer/payer, department, amount and age; identify replacements/credit notes where linked; drill down. | Pending | — | Not run |
| HMS-AUD-04.03 | NHIF and other claims | Track NHIF Patient Claim, NHIF Monthly Claim and applicable insurance claims through verified statuses; pending submission, submitted/pending decision, rejected, reconciled/paid where evidence exists; count and value, aging, duplicate prevention; separate claims from invoices. | Pending | — | Not run |

### HMS-AUD-05 — Pharmacy, stores and procurement

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-05.01 | Dispensing reconciliation | Compare prescription item quantities to linked dispensing/delivery and returns; full/partial/not supplied, documented out-of-stock, other/unknown reasons; historical shortage only from trustworthy contemporaneous evidence; normalize UOM; show item/department and drilldown. | Pending | — | Not run |
| HMS-AUD-05.02 | Department consumption | Compare stock received vs recorded consumption by department/warehouse/item and stock UOM; distinguish transfer, receipt, issue, return and adjustment; show opening/closing and reconciliation gaps; no claim physical consumption is proven. | Pending | — | Not run |
| HMS-AUD-05.03 | Reorder controls | Show eligible items/warehouses with and without reorder rules, configured reorder thresholds; trace auto-generated Material Requests to Purchase Orders (LPO), partial conversions and unmatched requests; show stuck approvals by workflow state/age with configurable SLA and unknown auto-origin where not recorded. | Pending | — | Not run |
| HMS-AUD-05.04 | Batch and expiry | Show items requiring batch/expiry tracking vs configured, positive on-hand expired stock by warehouse/batch and upcoming expiry; use v15 serial/batch bundle handling where applicable; distinguish missing expiry and historical availability; quantities and valuation where verified. | Pending | — | Not run |

### HMS-AUD-06 — Data quality and controls

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-06.01 | Aged drafts | List draft/unsubmitted submittable business documents older than seven days as of date; include applicable workflow pending states separately, exclude non-submittable masters and cancelled records; show owner, age, module and source. | Pending | — | Not run |
| HMS-AUD-06.02 | Administrator activity | Count documents created under Administrator by module/month; separately identify modifications/approvals only where audit evidence exists; label automation and attribution limitations. | Pending | — | Not run |
| HMS-AUD-06.03 | Segregation of duties | Evaluate configured incompatible create/approve combinations against effective role permissions and workflow transition conditions; distinguish potential access conflict from actual self-approval; record rule and evidence, avoid automatic accusation. | Pending | — | Not run |
| HMS-AUD-06.04 | Unused masters | Items, Healthcare Practitioners and Healthcare Service Units without verified transaction references; distinguish never used from unused within period, disabled and recently created; check relevant child tables and links, no deletion. | Pending | — | Not run |

### HMS-AUD-07 — Dashboards, testing and rollout

| ID | Requirement | Acceptance criteria | Status | PR | Test evidence |
|---|---|---|---|---|---|
| HMS-AUD-07.01 | Native v15 navigation and dashboards | One Hospital Audit & Compliance Workspace, management overview plus six domain dashboards, native v15 Number Cards/Charts/Dashboard records and custom sources where required; verify discoverability, role-based links, charts, counts and drilldowns in installed v15 UI; no v16-only Dock/Sidebar schema. | Pending | — | Not run |
| HMS-AUD-07.02 | Reports | Twelve report families: User Adoption; Module Utilization; Encounter Completeness; Orders/Results; Referrals; Revenue Leakage; Claims; Dispensing; Department Consumption; Procurement/Reorder/Expiry; Pending Documents/Internal Controls; Master Utilization. Include filters, monthly and 90-day views, source drilldowns and permission-safe Excel export. | Pending | — | Not run |
| HMS-AUD-07.03 | Backfill and operations | Run resumable, idempotent background daily aggregation/backfill, bounded queries and pagination; record progress, errors, freshness, data coverage and reruns; reconcile aggregate totals to source reports; no fabricated missing historical data. | Pending | — | Not run |
| HMS-AUD-07.04 | Validation and delivery | Verify pyproject v15 dependency ranges and hooks, Python runtime, module/controllers, applicable frappe-maintenance CI, clean install and upgrade migration, permissions, multi-company isolation, date boundaries, duplicate/cancel/return and missing-app fixtures; benchmark representative site data; document onboarding from migration through first dashboard and first drilldown; attach exact SHA, tests and PR references. | Pending | — | Not run |

## Candidate source mapping (verify actual fields and relationships before coding)

Repository v15-beta contains Patient, Patient Appointment, Patient Encounter, Triage, Inpatient Record, Inpatient Consultancy, Lab Test, Radiology Examination, Healthcare Service Order, Healthcare Service Request, Drug Prescription, Dispensed Medication, Consumable Record, Patient Referral, Healthcare Referral, OT Schedule, Healthcare Insurance Claim, NHIF Patient Claim, NHIF Monthly Claim and NHIF Claim Reconciliation. Child rows are not independent transactions. ERPNext candidates: Sales Invoice, Payment Entry, Journal Entry, Stock Entry, Stock Ledger Entry, Delivery Note, Item, Batch, Material Request, Purchase Order, Purchase Receipt, Purchase Invoice, Vehicle Log, Quality Inspection/Review/Action; HRMS candidates: Employee, Attendance, Leave Application, Salary Slip, Payroll Entry. User, Role, Activity Log, Workflow and Version are Frappe candidates. Availability and semantics on customer site are unverified.

## Open decisions / limitations

- Confirm customer site versions, installed optional modules and production release branch; no site accessed yet.
- Confirm login log retention, historical user/role/department snapshots, automation attribution and reliable source links; historical gaps must display unknown rather than zero.
- Confirm clinical eligibility rules, referral closure evidence, billable service/package/waiver rules, dispensing shortage reasons, departmental warehouse mapping, workflow SLAs and segregation-of-duties matrix with hospital owners.
- Confirm retention, authorized audit roles, aggregation grain, expected performance and treatment of current partial month. Proposed defaults above are subject to review.
- Use read-only operational data access, aggregate summaries and permission-aware drilldowns; no patient data in public repo/test fixtures.

## Delivery gate

Implement batches 01–07 in order, maintaining dependencies and updating this file in every PR. Use Frappe v15-native navigation/export schemas; apply Aakvatech PR governance, prefer ORM/query builder, avoid raw SQL unless approved. Verify source, installed DB and rendered UI independently. No release-ready claim until clean install, upgrade migration, CI, security, onboarding and representative UAT evidence are available. No v16 port in this scope.

## Implementation checkpoint — draft preview

Source-only implementation: eleven permission-scoped Script Reports and a v15 Workspace; creation-date monthly/90-day counts; encounter documentation presence; referral, order billing flags, claims submission evidence, stock/dispensing/procurement status, administrator and aged draft indicators. All original acceptance criteria remain Pending until fully satisfied. Partial progress relates to HMS-AUD-02.02, 02.04, 03.01–03.03, 04.01–04.03, 05.01–05.03, 06.01–06.02, 07.01–07.02. System Manager only for this preview; dedicated roles, settings, full reconciliation, historical backfill, native charts/cards/dashboard records, user login, unused masters, role conflicts, batch/expiry and live validation remain outstanding. No test evidence yet. Do not deploy as a completed audit.

## Follow-up checkpoint

Added source code for observed login frequency/current roster, explicit order-to-service and submitted invoice reference reconciliation, prescription shortage/delivery flags, purchase request-to-order links, reorder configuration and limited master reference checks. Added audit role provisioning and report access (existing source permissions still required). Full acceptance remains pending: login retention/employee role segmentation and combined inactivity; clinical result content; alternate billing and claims links, quantities/currency; original prescription quantities overwritten in existing delivery logic; department stock balances and batch expiry; role policy; exhaustive master references; daily aggregation and tests. These are partial indicators, not certified compliance results.

## Native analytics and policy checkpoint

Committed six custom chart sources (JSON/Python/JS), six charts, six custom number cards, six domain Dashboard records and one management overview using verified Frappe v15 controller export folder; workspace collections and blocks added. Metrics are intentionally limited to observable indicators; unknown periods are null. Added settings for draft/approval thresholds and configured role-pair conflicts; added current expired batch quantities via ERPNext v15 get_batch_qty. Remaining: production validation, daily materialized aggregation, full clinical results evidence, payer reconciliation, original dispensing quantity recovery, exhaustive master use, departmental stock and complete user segmentation. Role policy/thresholds must be confirmed. No runtime claims.

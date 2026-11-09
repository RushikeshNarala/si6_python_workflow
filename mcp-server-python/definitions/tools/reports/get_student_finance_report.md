---
name: get_student_finance_report
title: Search student finance reports
description: >-
  Search, count, and summarize student fee invoices, payment collections,
  outstanding balances, overdue fees, refunds, discounts, scholarships, and
  payment receipts. Use for student finance, fee collection, dues, payment status,
  and ageing questions. Use get_application_report for application funnel or
  admission status questions.
kind: query
type: business_tool
module: reports
service: registration
schema: public
keywords:
  - student finance
  - fee report
  - fee collection
  - outstanding fees
  - pending fees
  - overdue fees
  - payment status
  - invoice
  - refund
  - scholarship
  - fee ageing
operation: read
risk: low
entities:
  - student finance
  - fee invoices
  - payments
priority: 26
table: vw_sac_student_finance_rpt
columns: auto
dynamic_filters: true
group_by: auto
default_columns:
  - fee_line_id
  - student_name
  - university_rollno
  - enrol_no
  - program_name
  - academic_year
  - fee_amount
  - paid_amount
  - outstanding_amount
  - payment_state
  - due_date
  - is_overdue
order_by: due_date.asc
limit:
  default: 25
  max: 200
params:
  epe_student_id:
    type: integer
    description: Exact student ID.
  epe_registration_number:
    type: integer
    description: Exact registration number/ID.
  fee_student_invoice_id:
    type: integer
    description: Exact student invoice ID.
  fee_line_id:
    type: integer
    description: Exact fee invoice line ID.
  university_rollno:
    type: string
    op: ilike
    match: exact
    description: Exact university roll number.
  enrol_no:
    type: string
    op: ilike
    match: exact
    description: Exact enrollment number.
  student_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on student name.
  program_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on program name.
  campus_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on campus name.
  academic_year:
    type: string
    op: ilike
    match: exact
    description: Exact academic year.
  payment_state:
    type: string
    op: ilike
    match: exact
    description: "Exact calculated payment state: Paid, Partially Paid, Unpaid, or No Charge."
  ageing_bucket:
    type: string
    op: ilike
    match: exact
    description: "Exact balance ageing bucket, e.g. 1-30 Days, 31-60 Days, 61-90 Days, or 90+ Days."
  is_overdue:
    type: boolean
    description: Whether the fee line has an outstanding balance past its due date.
  due_date_from:
    type: date
    column: due_date
    op: gte
    description: Fees due on or after this date (YYYY-MM-DD).
  due_date_to:
    type: date
    column: due_date
    op: lte
    description: Fees due on or before this date (YYYY-MM-DD).
  payment_date_from:
    type: date
    column: payment_date
    op: gte
    description: Payments dated on or after this date (YYYY-MM-DD).
  payment_date_to:
    type: date
    column: payment_date
    op: lte
    description: Payments dated on or before this date (YYYY-MM-DD).
---
Each row represents a fee invoice line item for a non-transferred student invoice.
Amounts are per line item; summing across rows gives line-item totals, not necessarily
unique-student totals. Use `include_total: true` and `limit: 1` for the number of
matching fee lines. Use `group_by` for breakdowns by payment state, ageing bucket,
program, campus, academic year, fee category/head/type, or invoice status. Filter
for `is_overdue: true` to find past-due balances. For other column filters use
`filters`.

Examples this report can answer:
- How much is outstanding for student with roll number X?
- How many students have overdue fees, grouped by ageing bucket?
- Show unpaid invoices due this month by program and campus.
- Compare fee amount, paid amount, and outstanding amount by academic year.
- List partially paid invoices for program X.
- Show fee collections by payment mode and payment date.
- Which invoices have refunds, discounts, or scholarships?

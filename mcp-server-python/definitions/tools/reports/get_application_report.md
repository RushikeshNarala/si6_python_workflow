---
name: get_application_report
title: Search application reports
description: >-
  Search, count, and summarize submitted student applications and their
  application, fee, document-verification, and registration status. Use for
  questions about applicants, programs, campuses, academic sessions, enrollment,
  payments, and application-to-registration timelines. Use get_student_registration
  when the user needs the registration-view student profile and registration records.
kind: query
type: business_tool
module: reports
service: registration
schema: public
keywords:
  - application report
  - student applications
  - applicant
  - application status
  - application stage
  - registration status
  - enrolled
  - fee payment
  - document verification
  - program applications
operation: read
risk: low
entities:
  - applications
  - registrations
priority: 25
table: vw_sac_application_rpt
columns: auto
dynamic_filters: true
group_by: auto
default_columns:
  - application_id
  - applicant_name
  - application_status
  - application_stage
  - program_name
  - academic_year
  - campus_name
  - funnel_stage
order_by: application_created_date.desc
limit:
  default: 25
  max: 200
params:
  application_id:
    type: integer
    description: Exact application ID.
  applicant_id:
    type: integer
    description: Exact applicant ID.
  application_status:
    type: string
    op: ilike
    description: Case-insensitive partial match on the readable application status.
  application_stage:
    type: string
    op: ilike
    description: Case-insensitive partial match on the readable application stage.
  registration_status:
    type: string
    op: ilike
    description: Case-insensitive partial match on the readable registration status.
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
  academic_session_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on academic session.
  funnel_stage:
    type: string
    op: ilike
    match: exact
    description: Exact funnel stage, e.g. Applied, Fee Paid, or Registered.
  application_created_from:
    type: date
    column: application_created_date
    op: gte
    description: Applications created on or after this date (YYYY-MM-DD).
  application_created_to:
    type: date
    column: application_created_date
    op: lte
    description: Applications created on or before this date (YYYY-MM-DD).
  registration_date_from:
    type: date
    column: registration_date
    op: gte
    description: Registrations dated on or after this date (YYYY-MM-DD).
  registration_date_to:
    type: date
    column: registration_date
    op: lte
    description: Registrations dated on or before this date (YYYY-MM-DD).
---
Each row represents one application, with the most recent registration record
associated to that application when present. Use `include_total: true` and
`limit: 1` for counts. Use `group_by` for breakdowns by application or registration
status, program, campus, academic year, fee status, funnel stage, or lead source.
For detailed filters not covered by named parameters, use `filters`.

Examples this report can answer:
- How many applications or registrations are there for each program?
- How many applicants paid their application fee but are not registered?
- Show application counts by status, campus, or academic session.
- List registered applicants for a given academic year and program.
- Show application-to-registration durations for recent applications.
- Which applications have a pending document-verification status?

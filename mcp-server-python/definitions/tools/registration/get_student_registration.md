---
name: get_student_registration
title: Search student and registration records
description: >-
  Search, count, and summarize student applications and registrations from
  ai_student_registration. Use for questions about student identity, application
  status, registration details, academic year, program, or campus.
kind: query
type: business_tool
module: registration
service: registration
keywords:
  - student
  - students
  - registration
  - registrations
  - application status
  - student roll number
  - registration number
  - academic year
  - enrolled students
operation: read
risk: low
entities:
  - ai_student_registration
priority: 20
table: ai_student_registration
columns:
  - student_id
  - application_reference
  - student_name
  - email
  - mobile_number
  - application_status
  - application_date
  - student_academic_year
  - preferred_program_name
  - registration_id
  - registration_number
  - student_roll_number
  - registration_status
  - registration_is_active
  - program_id
  - program_type
  - program_mode
  - registration_academic_year
  - academic_session
  - campus_institution_id
  - department_id
  - registration_date
  - start_date
  - end_date
  - enrollment_category
  - application_fee_paid
group_by:
  - application_status
  - registration_status
  - student_academic_year
  - registration_academic_year
  - preferred_program_name
  - program_id
  - campus_institution_id
  - registration_is_active
default_columns:
  - student_id
  - application_reference
  - student_name
  - application_status
  - registration_id
  - registration_number
  - registration_status
  - registration_academic_year
  - preferred_program_name
order_by: student_id.desc
limit:
  default: 25
  max: 200
params:
  student_id:
    type: integer
    description: Exact student ID.
  application_reference:
    type: string
    column: application_reference
    op: ilike
    match: exact
    description: Exact application reference.
  student_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on student name.
  email:
    type: string
    op: ilike
    description: Case-insensitive partial match on student email.
  mobile_number:
    type: string
    op: ilike
    description: Case-insensitive partial match on mobile number.
  application_status:
    type: string
    op: ilike
    match: exact
    description: Exact application status. Values may be coded in the source data.
  registration_id:
    type: integer
    description: Exact registration ID (epe_registration_number).
  registration_number:
    type: string
    op: ilike
    match: exact
    description: Exact registration number.
  student_roll_number:
    type: string
    op: ilike
    match: exact
    description: Exact student roll number.
  registration_status:
    type: string
    op: ilike
    match: exact
    description: Exact registration status. Values may be coded in the source data.
  registration_is_active:
    type: boolean
    description: Whether the registration is active.
  student_academic_year:
    type: string
    op: ilike
    match: exact
    description: Exact academic year on the student record.
  registration_academic_year:
    type: string
    op: ilike
    match: exact
    description: Exact academic year on the registration record.
  preferred_program_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on the preferred program name.
  program_id:
    type: integer
    description: Exact program ID on the registration.
  campus_institution_id:
    type: integer
    description: Exact campus institution ID.
  application_date_from:
    type: date
    column: application_date
    op: gte
    description: Applications submitted on or after this date (YYYY-MM-DD).
  application_date_to:
    type: date
    column: application_date
    op: lte
    description: Applications submitted on or before this date (YYYY-MM-DD).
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
Each row represents a student joined to a registration. Because this view uses a
left join, students without a registration can appear with registration fields
blank; a student with multiple registrations can appear more than once.

Use `include_total: true` and `limit: 1` for counts. Use `group_by` for counts
by application status, registration status, academic year, program, campus, or
active registration. Status values may be stored as codes; report the stored
value unless a verified status lookup is available.

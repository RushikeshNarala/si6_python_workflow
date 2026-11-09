---
name: get_leads
title: Get CRM leads
description: >-
  Search and list admissions leads (prospective students) for one or more
  entities. Use for questions like "show leads for program X", "leads from
  city Y", "how many leads are still open".
kind: query
type: business_tool
module: leads
keywords:
  - leads
  - source
  - source analytics
  - city
  - program interested
  - converted
  - how many leads
operation: read
risk: low
entities:
  - leads
priority: 10
table: leads
columns: auto            # every column of the table, read live from the API (sensitive ones removed)
dynamic_filters: true    # lets the model filter on ANY column, no declaration needed
group_by: auto           # breakdown counts on any column
default_columns: [id, first_name, last_name, email, name, program_interested]
order_by: id.desc
limit:
  default: 25
  max: 200
params:
  entity_id:
    type: integer[]
    description: Entity (institution) ids to restrict leads to, e.g. [532]. Omit to search all entities.
  id:
    type: integer[]
    description: Specific lead ids.
  search_name:
    type: string
    column: name
    op: ilike
    description: Case-insensitive partial match on the lead's full name.
  email:
    type: string
    op: ilike
    description: Case-insensitive partial match on email.
  program_interested:
    type: string
    op: ilike
    description: Case-insensitive partial match on the program the lead is interested in.
  lead_status:
    type: string
    op: ilike
    match: exact
    description: Lead status (case-insensitive exact match).
  lead_city:
    type: string
    op: ilike
    description: Case-insensitive partial match on city.
  source:
    type: string
    any_of: [source, subsource]
    op: ilike
    description: >-
      Where the lead came from, e.g. Google, Educart, Website, Whatsapp, Facebook,
      Social media advertisement. Matches both the source and subsource columns.
  lead_provider:
    type: string
    op: ilike
    description: Case-insensitive partial match on the lead provider / agency.
  academic_year:
    type: string
    op: ilike
    description: Academic year, e.g. 2026-27.
  campus:
    type: string
    op: ilike
    description: Case-insensitive partial match on campus.
  stream:
    type: string
    op: ilike
    description: Case-insensitive partial match on stream.
  enquiry_type:
    type: string
    op: ilike
    description: Case-insensitive partial match on enquiry type.
  application_status:
    type: string
    op: ilike
    description: Case-insensitive partial match on application status.
  campaign_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on campaign name.
  current_agent_id:
    type: integer[]
    description: Only leads currently assigned to these agent ids.
  created_from:
    type: datetime
    column: created_time
    op: gte
    description: >-
      Leads created (record creation time) on or after this date. Use for
      "created in <month>" questions.
  created_to:
    type: datetime
    column: created_time
    op: lte
    description: Leads created on or before this date (the whole day is included).
  lead_creation_date_from:
    type: date
    column: lead_creation_date
    op: gte
    description: Only when the user says "lead creation date" explicitly. On or after this date.
  lead_creation_date_to:
    type: date
    column: lead_creation_date
    op: lte
    description: Only when the user says "lead creation date" explicitly. On or before this date.
---
Each row is one lead. Filters are ANDed. Use `entity_id` to scope to an
institution when the user names one. For "how many" questions set
`include_total: true` and `limit: 1`, then report `total`. Request extra
columns with `columns` only when needed.

Breakdowns: use `group_by` instead of listing rows.
- "area wise", "city wise", "by location" -> `group_by: [lead_city]`
- "source wise", "where did leads come from", "from which source" -> `group_by: [source]`
  (`subsource` is the finer channel, e.g. Google / Whatsapp / Enquiry Form)
- "area wise and source" -> `group_by: [lead_city, source]`
- "by status" -> `lead_status`; "by program" -> `program_interested`; "by campaign" -> `campaign_name`
All filters (dates, entity, program...) still apply to a breakdown.

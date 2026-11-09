---
name: get_crm_lead_report
title: Search CRM lead reports
description: >-
  Search, count, and summarize CRM lead reporting data, including lead stages,
  funnel progress, assignments, activities, follow-ups, campaigns, and application
  conversion. Use for analytics about prospective students and CRM lead handling;
  use get_application_report for application and registration records.
kind: query
type: business_tool
module: reports
service: crm
schema: crm
keywords:
  - CRM lead report
  - lead funnel
  - lead stage
  - lead temperature
  - lead conversion
  - follow-up SLA
  - campaign performance
  - lead activity
  - assigned leads
operation: read
risk: low
entities:
  - crm leads
  - admissions funnel
priority: 15
table: vw_sac_crm_lead_rpt
columns: auto
dynamic_filters: true
group_by: auto
default_columns:
  - lead_id
  - lead_name
  - lead_status_name
  - funnel_stage
  - agent_name
  - lead_created_date
order_by: lead_created_date.desc
limit:
  default: 25
  max: 200
params:
  lead_id:
    type: integer
    description: Exact CRM lead ID.
  applicant_id:
    type: integer
    description: Exact applicant ID.
  application_reference_id:
    type: integer
    description: Exact application reference ID associated with the lead.
  agent_id:
    type: integer
    description: Exact assigned agent ID.
  entity_id:
    type: integer
    description: Exact institution/entity ID.
  lead_status_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on the readable lead status.
  funnel_stage:
    type: string
    op: ilike
    match: exact
    description: Exact funnel stage, e.g. New Lead, Contacted, Applied, Fee Paid, or Registered.
  lead_stage:
    type: string
    op: ilike
    match: exact
    description: Exact engagement stage, e.g. Interested, Follow-up Required, or Not Contacted.
  lead_temperature:
    type: string
    op: ilike
    match: exact
    description: Exact lead temperature, e.g. Hot, Warm, Cold, or Very Cold.
  source_normalized:
    type: string
    op: ilike
    description: Case-insensitive partial match on the normalized lead source.
  campaign_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on campaign name.
  program_interested:
    type: string
    op: ilike
    description: Case-insensitive partial match on the program of interest.
  agent_name:
    type: string
    op: ilike
    description: Case-insensitive partial match on assigned agent name.
  lead_created_from:
    type: date
    column: lead_created_date
    op: gte
    description: Leads created on or after this date (YYYY-MM-DD).
  lead_created_to:
    type: date
    column: lead_created_date
    op: lte
    description: Leads created on or before this date (YYYY-MM-DD).
  expected_followup_from:
    type: date
    column: expected_followup_date
    op: gte
    description: Expected follow-up date on or after this date (YYYY-MM-DD).
  expected_followup_to:
    type: date
    column: expected_followup_date
    op: lte
    description: Expected follow-up date on or before this date (YYYY-MM-DD).
---
Each row is one non-test CRM lead with its latest assignment and aggregated activity,
status-history, and application metrics. Use `include_total: true` and `limit: 1`
for counts. Use `group_by` for breakdowns such as funnel stage, lead status, source,
campaign, assigned agent, city, program, or lead temperature. For detailed,
column-specific filters not covered by named parameters, use `filters`.

Examples this report can answer:
- How many leads are registered, applied, or fee paid?
- Show lead counts by source, campaign, agent, or funnel stage.
- Which leads have a breached follow-up SLA?
- How many leads came from each campaign this academic year?
- List leads created during a date range with their agent and latest activity.

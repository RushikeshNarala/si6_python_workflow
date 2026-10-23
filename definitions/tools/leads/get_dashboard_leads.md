---
name: get_dashboard_leads
title: Search CRM leads and assignments
description: >-
  Search leads with their CRM dashboard and assignment details, including the
  assigned agent and expected follow-up date. Use this for pending lead queues
  and finding leads due to be contacted on a date.
kind: query
module: leads
type: business_tool
keywords:
  - pending leads
  - leads to contact today
  - follow-up due
  - assigned leads
  - agent leads
operation: read
risk: low
entities:
  - vw_dashboard_lead
priority: 30
table: vw_dashboard_lead
columns:
  - lead_id
  - lead_code
  - lead_name
  - email
  - mobile_number
  - lead_created_date
  - lead_creation_date
  - academic_year
  - session
  - source
  - lead_provider
  - subsource
  - program
  - stream
  - campus
  - lead_city
  - lead_state
  - lead_country
  - lead_status
  - lead_converted
  - application_status
  - campaign_name
  - publisher_id
  - publisher
  - publisher_type
  - assignment_id
  - agent_id
  - assigned_agent
  - assignment_status
  - assignment_type
  - priority
  - assignment_date
  - expected_followup_date
default_columns:
  - lead_id
  - lead_name
  - email
  - mobile_number
  - program
  - lead_status
  - agent_id
  - assigned_agent
  - assignment_status
  - expected_followup_date
order_by: expected_followup_date.asc
limit:
  default: 25
  max: 200
params:
  lead_id:
    type: integer
    description: Return a specific lead.
  agent_id:
    type: integer[]
    description: Limit results to leads assigned to these agent IDs.
  followup_from:
    type: date
    column: expected_followup_date
    op: gte
    description: Expected follow-up date on or after this date.
  followup_to:
    type: date
    column: expected_followup_date
    op: lte
    description: Expected follow-up date on or before this date.
  assignment_status:
    type: string
    column: assignment_status
    op: ilike
    match: exact
    description: Exact assignment status to filter on.
  lead_status:
    type: string
    column: lead_status
    op: ilike
    match: exact
    description: Exact lead status to filter on.
---
To find leads due today, set both `followup_from` and `followup_to` to today's
date. For an agent's pending follow-up KPI, use
`get_agent_performance_details` with `p_kpi` set to `Follow Ups Pending`;
assignment status and lead status are separate CRM concepts. Use `get_leads`
for additional lead fields, and `get_lead_activities` for the activity history.

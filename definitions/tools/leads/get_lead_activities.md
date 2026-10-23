---
name: get_lead_activities
title: Get lead activities
description: >-
  Return the activity and follow-up history for a specific lead. Use together
  with get_leads or get_dashboard_leads when the user asks for the lead's
  details along with its activity.
kind: query
module: leads
type: business_tool
keywords:
  - lead activity
  - activity history
  - lead follow-up
  - contact history
operation: read
risk: low
entities:
  - leads_activity_log
priority: 20
table: leads_activity_log
columns:
  - id
  - lead_id
  - activity
  - date
  - followup_date
  - activity_type
  - activity_category
  - lead_classification
  - lead_followup_status
  - created_user
default_columns:
  - id
  - lead_id
  - date
  - activity
  - activity_type
  - activity_category
  - followup_date
  - lead_followup_status
  - lead_classification
  - created_user
order_by: date.desc
limit:
  default: 50
  max: 200
params:
  lead_id:
    type: integer
    required: true
    description: Lead ID whose activity history should be returned.
---
Activity rows are ordered newest first. Use `get_leads` with the same lead ID
for the full lead record, or `get_dashboard_leads` for the lead and assignment
context. Use `offset` to page through older activity.

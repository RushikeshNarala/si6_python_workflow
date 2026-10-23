---
name: get_agent_assignments
title: Count active leads by agent
description: >-
  Count currently active lead assignments by agent. Use group_by [agent_id] to
  answer how many leads are assigned to each agent, then use get_agents to map
  agent IDs to names.
kind: query
module: agents
type: business_tool
keywords:
  - assigned leads per agent
  - agent lead count
  - agent workload
  - assignments by agent
operation: read
risk: low
entities:
  - lead_assignment
priority: 40
table: lead_assignment
columns:
  - assignment_id
  - lead_id
  - agent_id
  - assigned_on
  - assignment_type
  - priority
  - expected_followup_date
  - assignment_status
  - is_active
fixed_filters:
  is_active: eq.true
default_columns:
  - assignment_id
  - lead_id
  - agent_id
  - assignment_status
  - expected_followup_date
group_by:
  - agent_id
limit:
  default: 100
  max: 200
---
This count includes only rows with `is_active = true`, so prior/inactive
assignments are not counted. Use `group_by: [agent_id]` and combine each result
with `get_agents` to show agent names.

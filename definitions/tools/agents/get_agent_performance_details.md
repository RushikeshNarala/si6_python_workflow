---
name: get_agent_performance_details
title: Get agent performance details
description: >-
  Return lead-level details for a selected agent dashboard KPI. Use for an
  agent's pending follow-ups, leads to contact today, or records behind a
  performance metric.
kind: rpc
function: get_agent_dashboard_details
mutates: false
module: agents
type: business_tool
keywords:
  - pending leads
  - pending follow-ups
  - leads to contact today
  - agent KPI details
  - agent performance details
operation: read
risk: low
entities:
  - agent_mst
  - leads
  - leads_activity_log
priority: 51
limit:
  default: 50
  max: 200
params:
  p_agent_id:
    type: integer
    required: true
    description: CRM agent ID.
  p_kpi:
    type: string
    description: >-
      Dashboard KPI label to expand, for example Follow Ups Pending, Follow
      Ups, Application Started, Interested, Not Interested, or Lost / Not
      Reachable.
  p_period:
    type: string
    description: >-
      Dashboard period, such as Today, This Week, This Month, or All. Use Today
      with the Follow Ups KPI for leads to contact today.
---
Use `p_kpi` values as shown on the agent dashboard. For an agent's pending
follow-ups, use `Follow Ups Pending`; for leads to contact today, use `Follow
Ups` and the `Today` period. These are dashboard KPI results, not assignment
status filters.

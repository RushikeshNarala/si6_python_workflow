---
name: get_agent_performance
title: Get agent performance summary
description: >-
  Return the CRM dashboard performance summary for one agent. Use for an
  agent's lead, activity, contact, follow-up, and application KPIs over a
  selected period.
kind: rpc
function: get_agent_dashboard_summary
mutates: false
module: agents
type: business_tool
keywords:
  - agent performance
  - agent KPIs
  - agent activity
  - agent dashboard
operation: read
risk: low
entities:
  - agent_mst
  - leads
priority: 50
limit:
  default: 50
  max: 200
params:
  p_agent_id:
    type: integer
    required: true
    description: CRM agent ID.
  p_period:
    type: string
    description: >-
      Dashboard period, such as Today, This Week, This Month, or All.
---
This is the summary for one agent ID. Use `get_agents` to resolve an agent
name. For agent-level lead counts by the whole team, use
`get_agent_assignments` with `group_by: [agent_id]`.

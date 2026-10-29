---
name: get_agents
title: Get CRM agents
description: >-
  List CRM agents and their names, roles, managers, and active status. Use this
  to identify agents and map agent IDs from assignment or performance results
  to names.
kind: query
module: agents
type: business_tool
keywords:
  - agents
  - agent names
  - agent roster
  - sales agents
operation: read
risk: low
entities:
  - agent_mst
priority: 41
table: agent_mst
columns:
  - agent_id
  - user_id
  - agent_name
  - role
  - department
  - manager_id
  - status
  - maximum_capacity
default_columns:
  - agent_id
  - agent_name
  - role
  - department
  - manager_id
  - status
  - maximum_capacity
order_by: agent_name.asc
limit:
  default: 100
  max: 200
dynamic_filters: true
---
This CRM agent list includes the display name in `agent_name`; no lookup against
the separate public users endpoint is needed to label CRM agent IDs.

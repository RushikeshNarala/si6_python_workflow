# Tools

One md file per tool, grouped by module: `tools/<module>/<tool>.md`.
Every tool must also be listed in [`../tools_registry.yaml`](../tools_registry.yaml);
the server refuses to start if a file here is not registered.

```
tools/
  leads/
    get_leads.md
    get_lead_activities.md
    get_dashboard_leads.md
  agents/
    get_agents.md
    get_agent_assignments.md
    get_agent_performance.md
    get_agent_performance_details.md
  reports/
    get_crm_lead_report.md
    get_application_report.md
    get_student_finance_report.md
```

Front matter of a tool (see `leads/get_leads.md` for a full example):

Tools route to the `crm` service by default. Set `service: registration` for
student and registration tools; service connection definitions are in
`service.md` and `registration_service.md`. Set `schema` when a view is in a
non-default PostgREST schema; the schema is used for both column discovery and
read requests.

```yaml
---
name: get_leads            # unique tool name (a-z, 0-9, _)
type: business_tool
module: leads              # must match the folder / registry
service: registration      # optional service key; defaults to "crm"
schema: public              # optional PostgREST schema (sent as Accept-Profile)
description: ...           # what the model reads to pick the tool
keywords: [leads, source]  # routing hints
operation: read            # read | write
risk: low                  # low | medium | high
entities: [leads]
priority: 10               # lower = listed first
kind: query                # query (PostgREST table) | rpc (function)
table: leads
columns: auto              # live from the API
dynamic_filters: true      # filter any column
group_by: auto             # breakdowns / analytics on any column
---
Markdown body = extra guidance for the model.
```

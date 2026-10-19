# Tools

One md file per tool, grouped by module: `tools/<module>/<tool>.md`.
Every tool must also be listed in [`../tools_registry.yaml`](../tools_registry.yaml);
the server refuses to start if a file here is not registered.

```
tools/
  leads/
    get_leads.md
```

Front matter of a tool (see `leads/get_leads.md` for a full example):

```yaml
---
name: get_leads            # unique tool name (a-z, 0-9, _)
type: business_tool
module: leads              # must match the folder / registry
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

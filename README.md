# CRM MCP server

MCP tools are declared as **one markdown file per tool** (no Python needed). A
`tools_registry.yaml` lists the tools; each tool's detail lives in its own file.

```
crm-mcp/
  mcp-client-python/
    src/                    Ollama chat client and question argument helpers
    examples/               sample questions
    tests/                  client tests
  mcp-server-python/
    definitions/            tool registry, tool definitions, entities and services
    scripts/                new_tool.py, try_tool.py, check_token.py
    src/                    CRM MCP server, auth and framework
    tests/                  server tests
  .env.example  .gitignore  requirements.txt  deployment configs
```

Invalid files stop startup with a message naming the file and the problem. A tool
file that is not in the registry is also an error.

## Setup and run

```powershell
cd crm-mcp
copy .env.example .env          # then put a valid POSTGREST_TOKEN in .env
python mcp-server-python\scripts\check_token.py   # shows when the token expires
python mcp-client-python\src\crm_client.py        # chat (Ollama llama3.2:3b -> MCP tools)
python mcp-server-python\scripts\try_tool.py get_leads "group_by=[source]" limit=5
python -m unittest discover -s mcp-server-python\tests -t mcp-server-python
python -m unittest discover -s mcp-client-python\tests -t mcp-client-python
```

## Connect an MCP host

This project is the **MCP server**. VS Code, Cursor, and Gemini CLI act as the
MCP host/client: they start the server, discover its tools, and let the model
call those tools in chat. `mcp-client-python/src/crm_client.py` is a separate Ollama-based
terminal chat client; editor integrations do not need it.

Before connecting, install the requirements and create `.env` from
`.env.example` with the CRM and registration API URLs and a valid token. CRM
lead, campaign, agent, and activity tools use `CRM_POSTGREST_BASE_URL`;
student/registration tools use `REGISTRATION_POSTGREST_BASE_URL`. The
registration service defaults to `https://api-dev.si6tech.com/portal_dev` if
that variable is omitted. The MCP configs do not contain credentials;
`mcp-server-python/src/crm_server.py` loads them from the repository-root `.env`.

- **VS Code:** Open this `crm-mcp` folder as the workspace. VS Code reads the
  workspace-root `.mcp.json`. Start the `crm` server from the MCP Servers view
  or Command Palette, then use its tools in Copilot Chat.
- **Cursor:** Open this folder as the project. Cursor reads `.cursor/mcp.json`;
  restart/reload Cursor if the server is not listed.
- **Gemini CLI:** Open a terminal in this folder and run `gemini`. The project
  config is `.gemini/settings.json`; use `/mcp` to inspect its connection.

All three configs launch `python mcp-server-python/src/crm_server.py`, so `python` must resolve
to an interpreter with `requirements.txt` installed. If you use a virtual
environment, set `command` to that environment's Python executable. These are
local stdio servers, not public network endpoints. Google AI Studio in a
browser cannot launch this local server directly; use a local MCP-capable host
such as Gemini CLI instead.

### Bearer authentication for HTTP clients

The default `stdio` transport remains unchanged and is intended for a trusted
local MCP host. For HTTP clients, the server can run Streamable HTTP with a
separate bearer token:

1. Generate a secret, for example with
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Add the following settings to `.env`, using the generated secret as
   `MCP_AUTH_TOKEN`:

   ```dotenv
   MCP_TRANSPORT=streamable-http
   MCP_HTTP_HOST=127.0.0.1
   MCP_HTTP_PORT=8000
   MCP_AUTH_TOKEN=your-generated-secret
   ```

3. Start `python mcp-server-python\src\crm_server.py`. The MCP endpoint is
   `http://127.0.0.1:8000/mcp`. HTTP requests must include
   `Authorization: Bearer <MCP_AUTH_TOKEN>`.

Keep `MCP_AUTH_TOKEN` separate from `POSTGREST_TOKEN` and do not commit either
secret. The default bind address is localhost; use a trusted HTTPS tunnel to
connect remotely rather than exposing this HTTP listener to the internet.
This is static bearer-token authentication, not OAuth. ChatGPT connectors that
require OAuth need an OAuth authorization server and cannot use this token as
an OAuth credential.

## Add a tool

```powershell
python mcp-server-python\scripts\new_tool.py leads --list
python mcp-server-python\scripts\new_tool.py leads campaign --write
# edit the draft (description, keywords), then restart the server/client
```

Or by hand: create `mcp-server-python/definitions/tools/<module>/<tool>.md` and add it to `tools_registry.yaml`.
Set `enabled: false` in the registry to switch a tool off without deleting it.
Tool metadata (`module`, `keywords`, `operation`, `risk`, `entities`, `priority`) is described in
`mcp-server-python/definitions/tools/README.md`.

`crm_client.py` discovers tools and columns automatically, so a new tool (or a new
database column) works in chat after a restart. Small-model argument clean-up lives
in `mcp-client-python/src/question_hints.py` and is driven by the tool schema.

CRM lead and agent tools include lead activity history, dashboard lead and
assignment details, active assignment counts by agent, agent roster, and
per-agent performance/KPI details. Use `get_agent_performance_details` with the
`Follow Ups Pending` KPI for pending follow-ups, or the `Follow Ups` KPI and
`Today` period for leads due to be contacted today. The dashboard view also
supports filtering leads by expected follow-up date.

The report tools expose the CRM lead and application reporting views:
`get_crm_lead_report` answers questions about lead funnel stages, sources,
campaigns, agent assignments, activities, and follow-up SLAs.
`get_application_report` answers questions about submitted applications,
application stages, fees, programs, campuses, registrations, and timelines.
`get_student_finance_report` answers questions about fee invoices, payments,
outstanding balances, overdue fees, refunds, and ageing.
Ask for totals with "how many", or breakdowns with phrases such as "by program",
"by status", or "by campaign".

## Dynamic tools: no editing when columns change (recommended)

```markdown
---
name: get_campaign
description: When to use this tool.
kind: query
table: campaign
columns: auto             # every column, read live from the API at startup (sensitive ones removed)
exclude_columns: []       # optional: hide specific columns
dynamic_filters: true     # adds `filters`: [{column, op, value}] on ANY column
group_by: auto            # breakdown counts on any column
default_columns: [id, campaign_name]
---
```

- `columns: auto` / `group_by: auto`: new database columns appear after a server restart; nothing to edit.
- `filters` ops: `eq neq gt gte lt lte contains starts_with ends_with like ilike in is_null not_null`.
  Values are type-checked against the column type (numbers, dates, booleans). Text ops on non-text columns fall back to `eq`.
- Curated `params` still work next to it for friendly shortcuts (`source` over two columns, month ranges...).
- `python mcp-server-python\scripts\new_tool.py leads <table> --write` produces exactly this.

## Tool file – `kind: query` (PostgREST table read)

```markdown
---
name: get_leads                 # tool name: [a-z][a-z0-9_]*
title: Get CRM leads            # optional
description: When the model should use this tool (one or two sentences).
kind: query
table: leads
columns: [id, name, email, entity_id, created_time]   # whitelist; only these can be selected/filtered/sorted
default_columns: [id, name, email]                    # optional; default = all of columns
order_by: id.desc                                     # optional default sort
group_by: [lead_city, source]                         # optional; enables breakdown counts (see below)
fixed_filters:                                        # optional, always applied; "<op>.<value>"
  is_test_data: eq.false
limit: {default: 25, max: 200}
params:
  entity_id:
    type: integer[]             # string|integer|number|boolean|date|datetime, add [] for lists
    required: true
    description: Entity ids.
  search_name:
    type: string
    column: name                # target column (default: param name)
    op: ilike                   # default: eq (in for arrays)
    match: contains             # like/ilike only: contains|starts_with|ends_with|exact
    description: Partial name match.
  created_from:
    type: date
    column: created_time
    op: gte
    description: Created on or after.
  source:
    type: string
    any_of: [source, subsource]   # match if ANY of these columns matches (PostgREST or=(...))
    op: ilike
    description: Where the lead came from.
---
Markdown body = extra guidance appended to the tool description
(status values, business rules, examples).
```

Operators: `eq neq gt gte lt lte like ilike in is`. `in` needs an array type;
`is` needs `boolean`. Several params may target the same column (ranges).

**Breakdowns (`group_by`).** PostgREST aggregates are not enabled on this API,
so declaring `group_by: [columns...]` adds a `group_by` parameter (1-2 columns)
that pages through the filtered rows (1000 per request, `group_max_rows`
default 20000) and counts per value in the framework. Values are grouped
ignoring case/whitespace; blanks become `(blank)`. `limit` then caps the number
of groups. Result: `{group_by, rows_counted, group_count, truncated, groups: [{<col>: value, count}]}`.

Every query tool automatically gets `columns`, `order_by`, `descending`,
`limit`, `offset` and `include_total` (adds `total`, the full match count, for
"how many" questions). Results look like
`{success, table, postgrest_query, count, has_more, rows, total?}`; errors like
`{success: false, error}`.

## Tool file – `kind: rpc` (PostgREST function, POST `/rpc/<function>`)

```markdown
---
name: get_interested_leads
description: ...
kind: rpc
function: get_interested_leads
mutates: false        # REQUIRED. true = function writes data (tool is flagged destructive)
params:
  in_campus_ids: {type: "integer[]", required: true, description: Campus ids.}
  in_program: {type: "string[]", description: Programs.}
---
```

Params are sent as the JSON body under their own names. Results:
`{success, function, count, truncated, rows}` (list) or `{success, function, result}`.

## Built-in safety

- Columns named like `password`, `token`, `secret`, `api_key`… are rejected at
  load time and stripped from every response.
- Only whitelisted `columns` can be selected, filtered or sorted; values are
  type-checked and URL-encoded (list items quoted), `*`/`%` removed from
  `like` input.
- `limit.max` caps every request; RPC results are truncated to it.
- RPC tools must declare `mutates` explicitly; it sets the MCP
  `readOnlyHint`/`destructiveHint` annotations.

## Extending

New tool *kinds* (e.g. insert/update) are added in `mcp_framework/spec.py`
(spec fields + validation) and `mcp_framework/builder.py` (runner). Logs go to
`crm_mcp_server.log`.

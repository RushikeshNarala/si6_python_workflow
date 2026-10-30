---
# CRM connection settings live in .env (never hard-code credentials here).
# Name of the env var holding the CRM API base URL.
base_url_env: CRM_POSTGREST_BASE_URL
# Name of the env var holding the bearer token.
token_env: POSTGREST_TOKEN
timeout: 30
---
The CRM service exposes admissions leads, campaigns, agents and related data.
Tools are read-only unless their description says otherwise.
Prefer the narrowest filters and a small `limit`; page with `offset`.
CRM lead, campaign, agent, and activity questions use the `crm` service.
Student and registration questions use `get_student_registration` and its
separate registration service.
Use `get_crm_lead_report` for lead funnel, campaign, assignment, activity, and
follow-up analytics from the CRM lead report view. Use `get_application_report`
for submitted applications, application stages, fees, and registration outcomes.
Use `get_student_finance_report` for student fee invoices, payments, outstanding
balances, refunds, and overdue-fee analytics.

For a lead profile and its history, use `get_leads` or `get_dashboard_leads`
with `get_lead_activities` for the same lead ID. For team assignment counts,
group `get_agent_assignments` by `agent_id` and resolve names with `get_agents`.
Use `get_agent_performance` for one agent's summary and
`get_agent_performance_details` for KPI details, including pending follow-ups
and today's follow-ups.

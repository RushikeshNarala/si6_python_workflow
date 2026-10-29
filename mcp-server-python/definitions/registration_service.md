---
# This API base URL can be overridden with REGISTRATION_POSTGREST_BASE_URL.
base_url_env: REGISTRATION_POSTGREST_BASE_URL
base_url: https://api-dev.si6tech.com/portal_dev
token_env: POSTGREST_TOKEN
timeout: 30
---
The registration service exposes student and registration data, including
`ai_student_registration`. Use it for student, application, and registration
questions. CRM lead and agent questions belong to the separate `crm` service.

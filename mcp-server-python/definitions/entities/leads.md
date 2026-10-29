---
entity: leads
table: leads
---
# Leads

Prospective students (admissions enquiries). Table `leads`, about 54 columns.

- Key columns: `id`, `entity_id`, `name`, `first_name`, `last_name`, `email`, `source`, `subsource`,
  `lead_city`, `lead_state`, `lead_country`, `program_interested`, `lead_converted`, `created_time`.
- Timestamp: `created_time`; `lead_creation_date` is a date only.
- Data quirks: `name` is often null when `first_name`/`last_name` are filled; `source` is blank for
  about 60% of rows; "Google" appears mostly in `subsource`; `lead_state`/`lead_country` often hold numeric codes.

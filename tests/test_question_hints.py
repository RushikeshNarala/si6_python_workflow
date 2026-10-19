"""Offline tests for question_hints: python -m unittest tests.test_question_hints"""

import unittest
from datetime import date

from question_hints import (
    apply_column_hint,
    apply_count_hint,
    apply_group_hint,
    apply_month_range,
    apply_value_hints,
    drop_ungrounded,
    normalize_arguments,
    prepare_arguments,
    resolve_date_range,
    simplify_schema,
)

COLUMNS = [
    "id", "name", "email", "source", "subsource", "lead_city", "lead_state", "lead_country",
    "lead_status", "program_interested", "campaign_name", "entity_id", "created_time",
]

SCHEMA = {
    "properties": {
        "columns": {"anyOf": [{"type": "array", "items": {"enum": COLUMNS}}, {"type": "null"}]},
        "group_by": {"anyOf": [{"type": "array", "items": {"enum": COLUMNS}}, {"type": "null"}]},
        "filters": {"type": "array", "items": {"type": "object"}},
        "source": {"type": "string"},
        "email": {"type": "string"},
        "lead_city": {"type": "string"},
        "lead_status": {"type": "string"},
        "entity_id": {"type": "array", "items": {"type": "integer"}},
        "created_from": {"type": "string"},
        "created_to": {"type": "string"},
        "include_total": {"type": "boolean"},
        "limit": {"type": "integer"},
    }
}
TODAY = date(2026, 10, 19)


class MonthRangeTests(unittest.TestCase):
    def test_named_month_with_year(self):
        self.assertEqual(
            resolve_date_range("how many leads were created in September 2026", TODAY),
            (date(2026, 9, 1), date(2026, 9, 30)),
        )

    def test_month_without_year_uses_current_year(self):
        self.assertEqual(
            resolve_date_range("leads created in february", TODAY), (date(2026, 2, 1), date(2026, 2, 28))
        )

    def test_relative_months(self):
        self.assertEqual(resolve_date_range("leads this month", TODAY), (date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(
            resolve_date_range("leads last month", date(2026, 1, 5)), (date(2025, 12, 1), date(2025, 12, 31))
        )

    def test_relative_periods(self):
        cases = {
            "how many leads today": (date(2026, 10, 19), date(2026, 10, 19)),
            "leads created yesterday": (date(2026, 10, 18), date(2026, 10, 18)),
            "leads this week": (date(2026, 10, 19), date(2026, 10, 25)),
            "leads last week": (date(2026, 10, 12), date(2026, 10, 18)),
            "leads this year": (date(2026, 1, 1), date(2026, 12, 31)),
            "leads last year": (date(2025, 1, 1), date(2025, 12, 31)),
            "leads in the last 7 days": (date(2026, 10, 12), date(2026, 10, 19)),
            "leads in the past 2 weeks": (date(2026, 10, 5), date(2026, 10, 19)),
            "leads in the last 3 months": (date(2026, 7, 19), date(2026, 10, 19)),
            "leads created in 2025": (date(2025, 1, 1), date(2025, 12, 31)),
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(resolve_date_range(question, TODAY), expected)

    def test_today_fills_both_sides(self):
        result = apply_month_range(SCHEMA, {"created_from": "2026-01-01T00:00:00Z", "limit": 1}, "How many Leads today created", TODAY)
        self.assertEqual((result["created_from"], result["created_to"]), ("2026-10-19", "2026-10-19"))

    def test_other_date_columns_guessed_by_the_model_are_removed(self):
        result = apply_month_range(
            SCHEMA, {"lead_creation_date_from": "2026-10-01", "lead_creation_date_to": "2026-10-31"},
            "leads source wise this month", TODAY,
        )
        self.assertEqual(result, {"created_from": "2026-10-01", "created_to": "2026-10-31"})

    def test_ambiguous_words_are_not_months(self):
        self.assertIsNone(resolve_date_range("how many leads may exist", TODAY))
        self.assertEqual(resolve_date_range("leads in mar 2026", TODAY), (date(2026, 3, 1), date(2026, 3, 31)))

    def test_fills_both_sides_when_model_sent_one(self):
        result = apply_month_range(
            SCHEMA, {"created_from": "2026-09-01T00:00:00Z", "limit": 1},
            "how many leads were created in September 2026", TODAY,
        )
        self.assertEqual((result["created_from"], result["created_to"]), ("2026-09-01", "2026-09-30"))

    def test_open_ended_questions_are_left_alone(self):
        arguments = {"created_from": "2026-09-01"}
        self.assertEqual(apply_month_range(SCHEMA, arguments, "leads created after September 2026", TODAY), arguments)


class NormalizeTests(unittest.TestCase):
    def test_cleans_model_noise(self):
        cleaned = normalize_arguments(
            SCHEMA, {"entity_id": "[503]", "limit": "5", "created_from": "null", "bogus": 1}
        )
        self.assertEqual(cleaned, {"entity_id": [503], "limit": 5})

    def test_list_sent_for_text_param_becomes_text(self):
        self.assertEqual(normalize_arguments(SCHEMA, {"email": ["Google"]}), {"email": "Google"})
        self.assertEqual(normalize_arguments(SCHEMA, {"email": '["Google"]'}), {"email": "Google"})

    def test_filters_are_cleaned(self):
        cleaned = normalize_arguments(
            SCHEMA,
            {
                "filters": [
                    {"column": "Lead Country", "operator": "=", "value": "India"},
                    {"column": "not_a_column", "op": "eq", "value": "x"},
                    {"column": "lead_city", "op": "eq", "value": "null"},
                    {"column": "email", "op": "is_null"},
                ]
            },
        )
        self.assertEqual(
            cleaned["filters"],
            [
                {"column": "lead_country", "op": "eq", "value": "India"},
                {"column": "email", "op": "is_null"},
            ],
        )

    def test_filters_given_as_json_text(self):
        cleaned = normalize_arguments(SCHEMA, {"filters": '[{"column":"lead_state","op":"eq","value":"30"}]'})
        self.assertEqual(cleaned["filters"], [{"column": "lead_state", "op": "eq", "value": "30"}])


class ValueHintTests(unittest.TestCase):
    def test_value_moved_to_the_right_parameter(self):
        result = apply_value_hints(
            SCHEMA, {"email": "Google", "limit": 1}, "show me leads id, email that came from source Google"
        )
        self.assertEqual(result, {"limit": 1, "source": "Google"})

    def test_any_column_becomes_a_filter(self):
        result = apply_value_hints(SCHEMA, {}, "show me leads with country India")
        self.assertEqual(result, {"filters": [{"column": "lead_country", "op": "contains", "value": "India"}]})

    def test_sql_style_and_numbers(self):
        result = apply_value_hints(SCHEMA, {}, "leads where lead_state = 30")
        self.assertEqual(result, {"filters": [{"column": "lead_state", "op": "eq", "value": "30"}]})

    def test_multi_word_values_and_synonyms(self):
        result = apply_value_hints(SCHEMA, {}, "leads from campaign Summer Admissions and program MBA")
        self.assertEqual(
            result["filters"],
            [
                {"column": "campaign_name", "op": "contains", "value": "Summer Admissions"},
                {"column": "program_interested", "op": "contains", "value": "MBA"},
            ],
        )

    def test_dedicated_parameter_wins_and_model_value_is_kept(self):
        self.assertEqual(apply_value_hints(SCHEMA, {}, "leads in city Mumbai"), {"lead_city": "Mumbai"})
        self.assertEqual(apply_value_hints(SCHEMA, {"source": "Web"}, "leads from source Website"), {"source": "Web"})

    def test_filler_and_column_words_are_not_values(self):
        for question in (
            "leads source wise",
            "which source they came from",
            "show leads id, name, email and source",
            "lead status and campaign for 2 leads",
            "leads by status in September 2026",
        ):
            with self.subTest(question=question):
                self.assertEqual(apply_value_hints(SCHEMA, {}, question), {})

    def test_generic_filter_moves_to_dedicated_parameter(self):
        given = {
            "columns": ["id"],
            "filters": [
                {"column": "source", "op": "eq", "value": "Google"},
                {"column": "lead_country", "op": "eq", "value": "India"},
                {"column": "entity_id", "op": "in", "value": [503, 538]},
            ],
        }
        result = apply_value_hints(SCHEMA, given, "show leads")
        self.assertEqual(result["source"], "Google")
        self.assertEqual(result["entity_id"], [503, 538])
        self.assertEqual(result["filters"], [{"column": "lead_country", "op": "eq", "value": "India"}])

    def test_model_filter_is_not_duplicated(self):
        given = {"filters": [{"column": "lead_country", "op": "eq", "value": "India"}]}
        self.assertEqual(apply_value_hints(SCHEMA, given, "leads country India"), given)


class GroupHintTests(unittest.TestCase):
    def test_area_wise_and_source(self):
        result = apply_group_hint(
            SCHEMA, {"limit": 1, "include_total": True}, "leads area wise and from which source they came"
        )
        self.assertEqual(result, {"group_by": ["lead_city", "source"]})

    def test_any_column_breakdown(self):
        self.assertEqual(apply_group_hint(SCHEMA, {}, "leads country wise"), {"group_by": ["lead_country"]})
        self.assertEqual(apply_group_hint(SCHEMA, {}, "leads by state"), {"group_by": ["lead_state"]})

    def test_by_status_overrides_bogus_filter(self):
        result = apply_group_hint(
            SCHEMA, {"lead_status": "open", "created_from": "2026-09-01"}, "how many leads by status in September"
        )
        self.assertEqual(result, {"created_from": "2026-09-01", "group_by": ["lead_status"]})

    def test_top_n_limit(self):
        self.assertEqual(apply_group_hint(SCHEMA, {}, "top 5 cities by leads"), {"group_by": ["lead_city"], "limit": 5})

    def test_filter_questions_are_not_breakdowns(self):
        arguments = {"lead_city": "Mumbai"}
        self.assertEqual(apply_group_hint(SCHEMA, arguments, "which leads came from city Mumbai"), arguments)
        self.assertEqual(apply_group_hint(SCHEMA, {"limit": 3}, "show 3 leads"), {"limit": 3})

    def test_filter_plus_breakdown(self):
        result = apply_group_hint(SCHEMA, {"source": "Google"}, "leads from source Google by city")
        self.assertEqual(result, {"source": "Google", "group_by": ["lead_city"]})

    def test_group_by_without_breakdown_wording_is_dropped(self):
        result = apply_group_hint(SCHEMA, {"group_by": ["lead_city"], "limit": 3}, "show 3 leads from Mumbai")
        self.assertEqual(result, {"limit": 3})


class CountHintTests(unittest.TestCase):
    def test_show_me_is_not_a_count(self):
        result = apply_count_hint(
            SCHEMA, {"include_total": True, "limit": 1, "source": "Google"}, "show me leads id, name from source Google"
        )
        self.assertEqual(result, {"source": "Google"})

    def test_how_many_forces_count(self):
        self.assertEqual(
            apply_count_hint(SCHEMA, {"source": "Google"}, "how many leads came from Google"),
            {"source": "Google", "include_total": True, "limit": 1},
        )

    def test_explicit_limit_is_kept_for_listings(self):
        self.assertEqual(apply_count_hint(SCHEMA, {"include_total": True, "limit": 5}, "show 5 leads"), {"limit": 5})

    def test_count_ignores_sorting(self):
        result = apply_count_hint(SCHEMA, {"order_by": "session"}, "how many leads are in session 2026")
        self.assertEqual(result, {"include_total": True, "limit": 1})

    def test_limit_one_only_when_asked(self):
        self.assertEqual(apply_count_hint(SCHEMA, {"limit": 1}, "show me leads from Google"), {})
        self.assertEqual(apply_count_hint(SCHEMA, {"limit": 1}, "show the latest lead"), {"limit": 1})


class ColumnHintTests(unittest.TestCase):
    def test_requested_columns_are_selected(self):
        result = apply_column_hint(SCHEMA, {"source": "Google"}, "show 3 leads from source Google with their id and email")
        self.assertEqual(result["columns"], ["id", "email"])

    def test_listing_with_filter_columns_only_selects_the_listed_ones(self):
        result = prepare_arguments(
            SCHEMA, {}, "show me leads id, name, Email and source that came from source Google", TODAY
        )
        self.assertEqual(result["columns"], ["id", "name", "email", "source"])
        self.assertEqual(result["source"], "Google")

    def test_no_columns_for_counts_groups_or_filters_only(self):
        self.assertNotIn("columns", prepare_arguments(SCHEMA, {}, "how many leads with email", TODAY))
        self.assertNotIn("columns", prepare_arguments(SCHEMA, {}, "show leads from city Mumbai", TODAY))
        self.assertNotIn("columns", prepare_arguments(SCHEMA, {}, "show leads country wise", TODAY))


class NullHintTests(unittest.TestCase):
    def test_is_null_phrases(self):
        self.assertEqual(
            apply_value_hints(SCHEMA, {}, "leads where lead city is null")["filters"],
            [{"column": "lead_city", "op": "is_null"}],
        )
        self.assertEqual(
            apply_value_hints(SCHEMA, {}, "show leads with no email")["filters"],
            [{"column": "email", "op": "is_null"}],
        )
        self.assertEqual(
            apply_value_hints(SCHEMA, {}, "leads where email is not empty")["filters"],
            [{"column": "email", "op": "not_null"}],
        )

    def test_trailing_count_word_is_not_part_of_the_value(self):
        result = apply_value_hints(SCHEMA, {}, "leads with lead status Yes count")
        self.assertEqual(result, {"lead_status": "Yes"})


class GroundingTests(unittest.TestCase):
    def test_invented_values_are_dropped(self):
        arguments = {
            "lead_status": "open",
            "entity_id": [532],
            "email": "Google",
            "created_from": "2026-01-01",
            "limit": 5,
            "include_total": True,
            "filters": [
                {"column": "lead_country", "op": "eq", "value": "India"},
                {"column": "lead_state", "op": "eq", "value": "30"},
                {"column": "email", "op": "is_null"},
            ],
        }
        result = drop_ungrounded(SCHEMA, arguments, "show 5 leads from country India with no email")
        self.assertNotIn("lead_status", result)
        self.assertNotIn("entity_id", result)
        self.assertNotIn("email", result)
        self.assertEqual(result["created_from"], "2026-01-01")
        self.assertEqual(result["limit"], 5)
        self.assertEqual(
            result["filters"],
            [{"column": "lead_country", "op": "eq", "value": "India"}, {"column": "email", "op": "is_null"}],
        )

    def test_values_written_by_the_user_are_kept(self):
        arguments = {"entity_id": [503], "lead_city": "Mumbai"}
        result = drop_ungrounded(SCHEMA, arguments, "leads for entity 503 in city mumbai")
        self.assertEqual(result, arguments)

    def test_invented_academic_year_does_not_zero_a_count(self):
        result = prepare_arguments(
            SCHEMA, {"lead_status": "2026-27", "include_total": True, "limit": 1}, "how many leads this year", TODAY
        )
        self.assertEqual(result, {"include_total": True, "limit": 1, "created_from": "2026-01-01", "created_to": "2026-12-31"})


class PipelineTests(unittest.TestCase):
    def test_entity_value_is_coerced_after_hints(self):
        result = prepare_arguments(SCHEMA, {}, "show 3 leads for entity 503", TODAY)
        self.assertEqual(result["entity_id"], [503])

    def test_country_count(self):
        result = prepare_arguments(SCHEMA, {"limit": 1}, "how many leads from country India", TODAY)
        self.assertEqual(
            result,
            {"filters": [{"column": "lead_country", "op": "contains", "value": "India"}], "include_total": True, "limit": 1},
        )


class SchemaTests(unittest.TestCase):
    def test_refs_are_inlined(self):
        schema = {
            "$defs": {"Filter": {"type": "object", "properties": {"column": {"type": "string"}}}},
            "properties": {"filters": {"type": "array", "items": {"$ref": "#/$defs/Filter"}}},
        }
        simple = simplify_schema(schema)
        self.assertNotIn("$defs", simple)
        self.assertEqual(simple["properties"]["filters"]["items"]["type"], "object")


if __name__ == "__main__":
    unittest.main()

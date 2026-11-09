"""Offline tests for the markdown tool framework: python -m unittest tests.test_framework"""

import inspect
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcp_framework.builder import build_query_params, make_tool
from mcp_framework.postgrest import PostgrestService
from mcp_framework.spec import ServiceSpec, SpecError, load_tool

QUERY_MD = """---
name: get_things
description: Things.
kind: query
table: things
columns: [id, name, status, created, org_id]
default_columns: [id, name]
order_by: id.desc
limit: {default: 10, max: 20}
params:
  org_id: {type: "integer[]", required: true, description: Orgs.}
  name: {type: string, op: ilike, description: Name.}
  exact_status: {type: string, column: status, op: ilike, match: exact, description: Status.}
  created_from: {type: date, column: created, op: gte, description: From.}
---
Body text.
"""

RPC_MD = """---
name: do_thing
description: Runs it.
kind: rpc
function: do_thing
mutates: false
params:
  in_ids: {type: "integer[]", required: true, description: Ids.}
  in_flag: {type: boolean, description: Flag.}
---
"""


def load(text: str):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tool.md"
        path.write_text(text, encoding="utf-8")
        return load_tool(path, "svc")


class SpecTests(unittest.TestCase):
    def test_valid_query_spec(self):
        spec = load(QUERY_MD)
        self.assertEqual(spec.table, "things")
        self.assertIn("Body text.", spec.full_description)

    def test_rpc_requires_explicit_mutates(self):
        with self.assertRaisesRegex(SpecError, "mutates"):
            load(RPC_MD.replace("mutates: false\n", ""))

    def test_sensitive_column_rejected(self):
        with self.assertRaisesRegex(SpecError, "sensitive"):
            load(QUERY_MD.replace("status, created, org_id]", "status, created, org_id, password]", 1))

    def test_param_column_must_be_listed(self):
        with self.assertRaisesRegex(SpecError, "not in 'columns'"):
            load(QUERY_MD.replace("column: status", "column: missing"))

    def test_unknown_key_rejected(self):
        with self.assertRaisesRegex(SpecError, "Extra inputs"):
            load(QUERY_MD.replace("kind: query", "kind: query\nbogus: 1"))

    def test_in_requires_array(self):
        with self.assertRaisesRegex(SpecError, "array"):
            load(QUERY_MD.replace("op: ilike, description: Name.", "op: in, description: Name."))

    def test_missing_front_matter(self):
        with self.assertRaisesRegex(SpecError, "front matter"):
            load("just text")


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.spec = load(QUERY_MD)

    def test_filters_and_defaults(self):
        params = build_query_params(
            self.spec,
            {
                "org_id": [1, 2],
                "name": "a*b",
                "exact_status": "Open",
                "created_from": "2026-01-31",
            },
        )
        self.assertEqual(
            params,
            [
                ("select", "id,name"),
                ("org_id", "in.(1,2)"),
                ("name", "ilike.*ab*"),
                ("status", "ilike.Open"),
                ("created", "gte.2026-01-31"),
                ("order", "id.desc"),
                ("limit", "10"),
            ],
        )

    def test_explicit_columns_order_paging(self):
        params = dict(
            build_query_params(
                self.spec,
                {
                    "org_id": [1],
                    "columns": ["id"],
                    "order_by": "name",
                    "descending": True,
                    "limit": 5,
                    "offset": 10,
                },
            )
        )
        self.assertEqual(params["select"], "id")
        self.assertEqual(params["order"], "name.desc")
        self.assertEqual((params["limit"], params["offset"]), ("5", "10"))

    def test_string_values_are_quoted_in_lists(self):
        spec = load(QUERY_MD.replace('"integer[]"', '"string[]"'))
        params = dict(build_query_params(spec, {"org_id": ["a,b", 'c"d']}))
        self.assertEqual(params["org_id"], 'in.("a,b","c\\"d")')

    def test_date_only_upper_bound_on_datetime_includes_whole_day(self):
        spec = load(QUERY_MD.replace("type: date,", "type: datetime,").replace("op: gte", "op: lte"))
        params = dict(build_query_params(spec, {"org_id": [1], "created_from": "2026-09-30"}))
        self.assertEqual(params["created"], "lte.2026-09-30T23:59:59.999999")
        params = dict(build_query_params(spec, {"org_id": [1], "created_from": "2026-09-30T10:00:00Z"}))
        self.assertEqual(params["created"], "lte.2026-09-30T10:00:00Z")

    def test_any_of_builds_or_filter(self):
        spec = load(
            QUERY_MD.replace(
                "  created_from:",
                "  src: {type: string, any_of: [name, status], op: ilike, description: Src.}\n  created_from:",
            )
        )
        params = build_query_params(spec, {"org_id": [1], "src": "Goo"})
        self.assertIn(("or", "(name.ilike.*Goo*,status.ilike.*Goo*)"), params)
        self.assertEqual(params[0], ("select", "id,name,status"))
        params = build_query_params(spec, {"org_id": [1], "src": "a,b"})
        self.assertIn(("or", '(name.ilike."*a,b*",status.ilike."*a,b*")'), params)

    def test_any_of_validation(self):
        bad = QUERY_MD.replace(
            "  created_from:",
            "  src: {type: string, any_of: [name, nope], op: ilike, description: Src.}\n  created_from:",
        )
        with self.assertRaisesRegex(SpecError, "not in 'columns'"):
            load(bad)

    def test_rejects_bad_input(self):
        for args in (
            {"org_id": [1], "columns": ["password"]},
            {"org_id": [1], "limit": 21},
            {"org_id": [1], "offset": -1},
            {"org_id": [1], "created_from": "not-a-date"},
            {"org_id": ["x"]},
            {"org_id": []},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                build_query_params(self.spec, args)


class GroupTests(unittest.TestCase):
    def _spec(self):
        return load(QUERY_MD.replace("order_by: id.desc", "order_by: id.desc\ngroup_by: [name, status]"))

    def test_counts_case_insensitively_and_pages(self):
        spec = self._spec()
        service = mock.Mock()
        service.get.side_effect = [([{"name": "Pune"}, {"name": "pune "}, {"name": None}], 4), ([{"name": "Goa"}], None)]
        with mock.patch("mcp_framework.builder.GROUP_PAGE_SIZE", 3):
            tool = make_tool(spec, service)
            result = tool(org_id=[1], group_by=["name"])
        self.assertEqual(result["rows_counted"], 4)
        self.assertEqual(result["groups"][0], {"name": "Pune", "count": 2, "percent": 50.0})
        self.assertEqual({g["name"]: g["count"] for g in result["groups"]}, {"Pune": 2, "(blank)": 1, "Goa": 1})
        self.assertFalse(result["truncated"])
        first_call = service.get.call_args_list[0]
        self.assertEqual(dict(first_call.args[1])["order"], "name.asc,id.asc")
        self.assertEqual(dict(first_call.args[1])["offset"], "0")
        self.assertEqual(dict(service.get.call_args_list[1].args[1])["offset"], "3")
        self.assertIn(("org_id", "in.(1)"), first_call.args[1])

    def test_group_by_is_validated(self):
        tool = make_tool(self._spec(), mock.Mock())
        self.assertFalse(tool(org_id=[1], group_by=["id"])["success"])
        self.assertFalse(tool(org_id=[1], group_by=["name", "status", "name2"])["success"])

    def test_group_by_param_only_when_declared(self):
        with_group = make_tool(self._spec(), mock.Mock())
        without = make_tool(load(QUERY_MD), mock.Mock())
        self.assertIn("group_by", inspect.signature(with_group).parameters)
        self.assertNotIn("group_by", inspect.signature(without).parameters)


class DynamicTests(unittest.TestCase):
    LIVE = {"id": "integer", "name": "string", "created": "datetime", "password": "string", "flag": "boolean"}

    def _auto_spec(self, extra=""):
        text = (
            "---\nname: dyn_tool\ndescription: d\nkind: query\ntable: things\ncolumns: auto\n"
            f"dynamic_filters: true\ngroup_by: auto\n{extra}---\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.md"
            path.write_text(text, encoding="utf-8")
            return load_tool(path, "svc", lambda table, schema=None: self.LIVE)

    def test_auto_columns_come_from_live_schema_without_sensitive(self):
        spec = self._auto_spec("exclude_columns: [flag]\n")
        self.assertEqual(spec.columns, ["id", "name", "created"])
        self.assertEqual(spec.group_by, ["id", "name", "created"])
        self.assertEqual(spec.column_types["created"], "datetime")

    def test_auto_needs_a_connection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.md"
            path.write_text("---\nname: dyn_tool\ndescription: d\nkind: query\ntable: x\ncolumns: auto\n---\n")
            with self.assertRaisesRegex(SpecError, "live PostgREST"):
                load_tool(path, "svc")

    def test_filters_on_any_column(self):
        spec = self._auto_spec()
        filters = [
            {"column": "name", "op": "eq", "value": "Ann"},
            {"column": "name", "op": "contains", "value": "a*b"},
            {"column": "name", "op": "starts_with", "value": "An"},
            {"column": "id", "op": "gte", "value": "5"},
            {"column": "id", "op": "in", "value": [1, "2"]},
            {"column": "id", "op": "contains", "value": "7"},
            {"column": "created", "op": "lte", "value": "2026-09-30"},
            {"column": "name", "op": "is_null"},
            {"column": "name", "op": "not_null"},
        ]
        params = build_query_params(spec, {"filters": filters})
        self.assertEqual(
            params[1:-1],
            [
                ("name", "eq.Ann"),
                ("name", "ilike.*ab*"),
                ("name", "ilike.An*"),
                ("id", "gte.5"),
                ("id", "in.(1,2)"),
                ("id", "eq.7"),
                ("created", "lte.2026-09-30T23:59:59.999999"),
                ("name", "is.null"),
                ("name", "not.is.null"),
            ],
        )

    def test_bad_filters_are_rejected(self):
        spec = self._auto_spec()
        for bad in (
            {"column": "password", "op": "eq", "value": "x"},
            {"column": "name", "op": "drop", "value": "x"},
            {"column": "id", "op": "eq", "value": "abc"},
            {"column": "name", "op": "eq"},
            "name=x",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build_query_params(spec, {"filters": [bad]})

    def test_filters_not_allowed_unless_enabled(self):
        with self.assertRaisesRegex(ValueError, "does not support"):
            build_query_params(load(QUERY_MD), {"org_id": [1], "filters": [{"column": "id", "value": 1}]})

    def test_filters_param_is_advertised(self):
        tool = make_tool(self._auto_spec(), mock.Mock())
        description = inspect.signature(tool).parameters["filters"].annotation.__metadata__[0].description
        self.assertIn("id (integer)", description)
        self.assertIn("created (datetime)", description)


class ToolCallTests(unittest.TestCase):
    def test_query_tool_strips_sensitive_and_reports_errors(self):
        service = mock.Mock()
        service.get.return_value = ([{"id": 1, "Token": "x", "name": "n"}], None)
        tool = make_tool(load(QUERY_MD), service)
        self.assertEqual(tool(org_id=[1])["rows"], [{"id": 1, "name": "n"}])

        service.get.return_value = ([{"id": 1}], 42)
        result = tool(org_id=[1], include_total=True)
        self.assertEqual(result["total"], 42)
        self.assertTrue(service.get.call_args.kwargs["count"])
        self.assertIn("/things?select=id,name", result["postgrest_query"])

        service.get.side_effect = RuntimeError("boom")
        self.assertEqual(tool(org_id=[1]), {"success": False, "error": "boom"})

    def test_rpc_tool(self):
        service = mock.Mock()
        service.rpc.return_value = [{"a": 1}]
        tool = make_tool(load(RPC_MD), service)
        result = tool(in_ids=[1, 2], in_flag=None)
        service.rpc.assert_called_once_with("do_thing", {"in_ids": [1, 2]})
        self.assertEqual(result["rows"], [{"a": 1}])

    def test_signature_puts_required_first(self):
        tool = make_tool(load(QUERY_MD), mock.Mock())
        self.assertEqual(next(iter(inspect.signature(tool).parameters)), "org_id")

    def test_query_passes_postgrest_schema(self):
        spec = load(QUERY_MD.replace("table: things", "table: things\nschema: crm"))
        service = mock.Mock()
        service.get.return_value = ([{"id": 1}], None)

        make_tool(spec, service)(org_id=[1])

        self.assertEqual(service.get.call_args.kwargs["schema"], "crm")


class PostgrestSchemaTests(unittest.TestCase):
    def test_get_sends_accept_profile_for_schema(self):
        with mock.patch.dict(os.environ, {"POSTGREST_TOKEN": "test-token"}):
            service = PostgrestService(
                ServiceSpec(base_url="http://example.test", token_env="POSTGREST_TOKEN")
            )
        response = mock.Mock()
        response.headers = {"Content-Range": "0-0/1"}
        response.content = b"[]"
        response.json.return_value = []

        with mock.patch.object(service, "_send", return_value=response) as send:
            service.get("vw_sac_crm_lead_rpt", [], schema="crm")

        self.assertEqual(send.call_args.kwargs["headers"], {"Accept-Profile": "crm"})

    def test_openapi_uses_schema_profile(self):
        with mock.patch.dict(os.environ, {"POSTGREST_TOKEN": "test-token"}):
            service = PostgrestService(
                ServiceSpec(base_url="http://example.test", token_env="POSTGREST_TOKEN")
            )
        response = mock.Mock()
        response.json.return_value = {
            "definitions": {
                "vw_sac_application_rpt": {
                    "properties": {"application_id": {"type": "integer", "format": "integer"}}
                }
            }
        }

        with mock.patch("mcp_framework.postgrest.requests.get", return_value=response) as get:
            columns = service.table_columns("vw_sac_application_rpt", schema="public")

        self.assertEqual(get.call_args.kwargs["headers"]["Accept-Profile"], "public")
        self.assertEqual(columns, {"application_id": "integer"})


if __name__ == "__main__":
    unittest.main()

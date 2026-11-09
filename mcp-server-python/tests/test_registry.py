import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from mcp_framework.builder import build_query_params, make_tool
from mcp_framework.postgrest import PostgrestService
from mcp_framework.registry import discover
from mcp_framework.spec import SpecError

DEFINITIONS = Path(__file__).resolve().parent.parent / "definitions"
def _fake_columns() -> dict[str, str]:
    front = (DEFINITIONS / "tools/leads/get_leads.md").read_text(encoding="utf-8").split("---")[1]
    data = yaml.safe_load(front)
    names = set(data["default_columns"]) | {"id", "created_time", "lead_creation_date"}
    for pname, param in data["params"].items():
        names.update(param.get("any_of") or [])
        if not param.get("any_of"):
            names.add(param.get("column") or pname)
    for path in (DEFINITIONS / "tools").rglob("*.md"):
        if path.name.lower() == "readme.md":
            continue
        parts = path.read_text(encoding="utf-8").split("---")
        if len(parts) < 3:
            continue
        tool = yaml.safe_load(parts[1])
        if tool.get("columns") != "auto":
            continue
        names.update(tool.get("default_columns") or [])
        for pname, param in (tool.get("params") or {}).items():
            names.add(param.get("column") or pname)
    return {name: "string" for name in names}


FAKE_COLUMNS = _fake_columns()


def _discover(definitions: Path):
    with mock.patch.dict(
        os.environ, {"POSTGREST_TOKEN": "t", "CRM_POSTGREST_BASE_URL": "http://example.test"}
    ), mock.patch.object(
        PostgrestService, "table_columns", return_value=FAKE_COLUMNS
    ):
        return discover(definitions)


class RegistryTests(unittest.TestCase):
    def test_real_definitions_load(self):
        _, specs = _discover(DEFINITIONS)
        self.assertEqual(
            [s.name for s in specs],
            [
                "get_leads",
                "get_crm_lead_report",
                "get_lead_activities",
                "get_student_registration",
                "get_application_report",
                "get_student_finance_report",
                "get_dashboard_leads",
                "get_agent_assignments",
                "get_agents",
                "get_agent_performance",
                "get_agent_performance_details",
            ],
        )
        self.assertEqual(specs[0].module, "leads")
        self.assertIn("source analytics", specs[0].keywords)
        self.assertFalse(next(s for s in specs if s.name == "get_agent_performance").mutates)
        self.assertFalse(
            next(s for s in specs if s.name == "get_agent_performance_details").mutates
        )

    def test_dashboard_lead_filters_and_active_agent_counts(self):
        _, specs = _discover(DEFINITIONS)
        by_name = {spec.name: spec for spec in specs}

        lead_params = build_query_params(
            by_name["get_dashboard_leads"],
            {
                "agent_id": [7],
                "followup_from": "2026-10-23",
                "followup_to": "2026-10-23",
                "lead_status": "Pending",
            },
        )
        self.assertIn(("agent_id", "in.(7)"), lead_params)
        self.assertIn(("expected_followup_date", "gte.2026-10-23"), lead_params)
        self.assertIn(("expected_followup_date", "lte.2026-10-23"), lead_params)
        self.assertIn(("lead_status", "ilike.Pending"), lead_params)

        assignment_params = dict(
            build_query_params(by_name["get_agent_assignments"], {"group_by": ["agent_id"]})
        )
        self.assertEqual(assignment_params["is_active"], "eq.true")

    def test_student_registration_filters(self):
        _, specs = _discover(DEFINITIONS)
        spec = next(s for s in specs if s.name == "get_student_registration")

        params = build_query_params(
            spec,
            {
                "student_id": 1209,
                "registration_is_active": True,
                "registration_date_from": "2026-01-01",
            },
        )

        self.assertIn(("student_id", "eq.1209"), params)
        self.assertIn(("registration_is_active", "eq.true"), params)
        self.assertIn(("registration_date", "gte.2026-01-01"), params)

    def test_agent_performance_uses_read_only_dashboard_rpc(self):
        _, specs = _discover(DEFINITIONS)
        spec = next(s for s in specs if s.name == "get_agent_performance")
        service = mock.Mock()
        service.rpc.return_value = [{"total_leads": 12}]

        result = make_tool(spec, service)(p_agent_id=7, p_period="This Month")

        service.rpc.assert_called_once_with(
            "get_agent_dashboard_summary", {"p_agent_id": 7, "p_period": "This Month"}
        )
        self.assertTrue(result["success"])
        self.assertEqual(result["rows"], [{"total_leads": 12}])

    def _copy(self, tmp: str) -> Path:
        root = Path(tmp) / "definitions"
        shutil.copytree(DEFINITIONS / "tools", root / "tools")
        for rel in ("service.md", "registration_service.md", "tools_registry.yaml"):
            (root / rel).write_text((DEFINITIONS / rel).read_text(encoding="utf-8"), encoding="utf-8")
        return root

    def test_student_registration_uses_registration_service(self):
        services, specs = _discover(DEFINITIONS)
        spec = next(s for s in specs if s.name == "get_student_registration")

        self.assertEqual(spec.service, "registration")
        self.assertEqual(
            services["registration"].base_url,
            "https://api-dev.si6tech.com/portal_dev",
        )
        self.assertEqual(services["crm"].base_url, "http://example.test")

    def test_report_tools_use_expected_schemas_and_filters(self):
        _, specs = _discover(DEFINITIONS)
        by_name = {spec.name: spec for spec in specs}
        lead_report = by_name["get_crm_lead_report"]
        application_report = by_name["get_application_report"]
        finance_report = by_name["get_student_finance_report"]

        self.assertEqual((lead_report.service, lead_report.schema_name), ("crm", "crm"))
        self.assertEqual(
            (application_report.service, application_report.schema_name),
            ("registration", "public"),
        )
        self.assertEqual(
            (finance_report.service, finance_report.schema_name, finance_report.table),
            ("registration", "public", "vw_sac_student_finance_rpt"),
        )

        params = build_query_params(
            application_report,
            {
                "application_status": "Approved",
                "academic_year": "2026",
                "application_created_from": "2026-01-01",
                "group_by": ["program_name"],
            },
        )
        self.assertIn(("application_status", "ilike.*Approved*"), params)
        self.assertIn(("academic_year", "ilike.2026"), params)
        self.assertIn(("application_created_date", "gte.2026-01-01"), params)

        service = mock.Mock()
        service.get.return_value = ([{"lead_id": 7}], 1)
        result = make_tool(lead_report, service)(lead_id=7, include_total=True)
        self.assertTrue(result["success"])
        self.assertEqual(service.get.call_args.kwargs["schema"], "crm")
        self.assertEqual(service.get.call_args.args[0], "vw_sac_crm_lead_rpt")
        self.assertEqual(result["schema"], "crm")

        service.get.return_value = ([{"program_name": "Nursing"}], 1)
        result = make_tool(application_report, service)(group_by=["program_name"])
        self.assertTrue(result["success"])
        self.assertEqual(service.get.call_args.kwargs["schema"], "public")
        self.assertEqual(service.get.call_args.args[0], "vw_sac_application_rpt")

        service.get.return_value = ([{"student_name": "A", "outstanding_amount": 500}], None)
        params = build_query_params(
            finance_report,
            {"epe_student_id": 45, "is_overdue": True, "due_date_from": "2026-01-01"},
        )
        self.assertIn(("epe_student_id", "eq.45"), params)
        self.assertIn(("is_overdue", "eq.true"), params)
        self.assertIn(("due_date", "gte.2026-01-01"), params)
        result = make_tool(finance_report, service)(epe_student_id=45, is_overdue=True)
        self.assertTrue(result["success"])
        self.assertEqual(service.get.call_args.kwargs["schema"], "public")
        self.assertEqual(service.get.call_args.args[0], "vw_sac_student_finance_rpt")

    def test_unregistered_tool_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy(tmp)
            (root / "tools" / "leads" / "extra.md").write_text("---\nname: extra\n---\n", encoding="utf-8")
            with self.assertRaisesRegex(SpecError, "missing from tools_registry.yaml"):
                _discover(root)

    def test_disabled_tool_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy(tmp)
            registry = root / "tools_registry.yaml"
            registry.write_text(registry.read_text().replace("enabled: true", "enabled: false"))
            self.assertEqual(_discover(root)[1], [])

    def test_name_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._copy(tmp)
            registry = root / "tools_registry.yaml"
            registry.write_text(registry.read_text().replace("name: get_leads", "name: other"))
            with self.assertRaisesRegex(SpecError, "does not match registry name"):
                _discover(root)


if __name__ == "__main__":
    unittest.main()

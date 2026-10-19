import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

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
        self.assertEqual([s.name for s in specs], ["get_leads"])
        self.assertEqual(specs[0].module, "leads")
        self.assertIn("source analytics", specs[0].keywords)

    def _copy(self, tmp: str) -> Path:
        root = Path(tmp) / "definitions"
        (root / "tools" / "leads").mkdir(parents=True)
        for rel in ("service.md", "tools_registry.yaml", "tools/leads/get_leads.md"):
            (root / rel).write_text((DEFINITIONS / rel).read_text(encoding="utf-8"), encoding="utf-8")
        return root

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

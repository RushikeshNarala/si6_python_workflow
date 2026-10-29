"""Load the tools registry and register the tools it lists on an MCP server.

definitions/
  service.md             PostgREST connection (base URL, token env var) + server instructions
  tools_registry.yaml    the list of tools (name, module, file, enabled)
  tools/<module>/*.md    one detailed definition per tool
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from mcp.types import ToolAnnotations

from .builder import make_tool
from .postgrest import PostgrestService
from .spec import SpecError, ToolSpec, load_service, load_tool

logger = logging.getLogger("mcp_framework")

SERVICE_FILE = "service.md"
SERVICE_FILES = {
    "crm": SERVICE_FILE,
    "registration": "registration_service.md",
}
REGISTRY_FILE = "tools_registry.yaml"
TOOLS_SUBDIR = "tools"
SERVICE_NAME = "crm"


def read_registry(definitions_dir: Path) -> list[dict]:
    path = definitions_dir / REGISTRY_FILE
    if not path.exists():
        raise SpecError(f"{path}: tools registry not found")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise SpecError(f"{path}: invalid YAML: {exc}") from exc
    entries = data.get("tools")
    if not isinstance(entries, list):
        raise SpecError(f"{path}: expected a 'tools:' list")
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("name") or not entry.get("file"):
            raise SpecError(f"{path}: every tool needs 'name' and 'file', got {entry!r}")
    return entries


def discover(definitions_dir: Path) -> tuple[dict[str, PostgrestService], list[ToolSpec]]:
    """Parse every enabled tool in the registry; tool files missing from it are an error."""
    definitions_dir = Path(definitions_dir)
    services = {
        name: PostgrestService(load_service(definitions_dir / file, name=name))
        for name, file in SERVICE_FILES.items()
    }
    entries = read_registry(definitions_dir)

    listed = {(definitions_dir / e["file"]).resolve() for e in entries}
    unlisted = [
        p
        for p in (definitions_dir / TOOLS_SUBDIR).rglob("*.md")
        if p.name.lower() != "readme.md" and not p.name.startswith("_") and p.resolve() not in listed
    ]
    if unlisted:
        names = ", ".join(str(p.relative_to(definitions_dir)) for p in unlisted)
        raise SpecError(f"Tool files missing from {REGISTRY_FILE}: {names}")

    specs: list[ToolSpec] = []
    seen: set[str] = set()
    for entry in entries:
        if entry.get("enabled", True) is False:
            logger.info("tool %s disabled in registry", entry["name"])
            continue
        path = definitions_dir / entry["file"]
        if not path.exists():
            raise SpecError(f"{REGISTRY_FILE}: file not found for '{entry['name']}': {path}")
        spec = load_tool(
            path,
            SERVICE_NAME,
            {name: service.table_columns for name, service in services.items()},
        )
        if spec.service not in services:
            raise SpecError(
                f"{path}: unknown service '{spec.service}'; "
                f"expected one of {', '.join(services)}"
            )
        if spec.name != entry["name"]:
            raise SpecError(f"{path}: name '{spec.name}' does not match registry name '{entry['name']}'")
        if entry.get("module") and spec.module and entry["module"] != spec.module:
            raise SpecError(f"{path}: module '{spec.module}' does not match registry '{entry['module']}'")
        if spec.name in seen:
            raise SpecError(f"{REGISTRY_FILE}: tool '{spec.name}' listed twice")
        seen.add(spec.name)
        specs.append(spec)

    specs.sort(key=lambda s: s.priority)
    return services, specs


def register_tools(mcp, definitions_dir: str | Path) -> list[str]:
    """Register all enabled tools on `mcp`; returns the tool names."""
    services, specs = discover(Path(definitions_dir))
    for spec in specs:
        mutates = spec.kind == "rpc" and bool(spec.mutates)
        mcp.add_tool(
            make_tool(spec, services[spec.service]),
            name=spec.name,
            title=spec.title,
            description=spec.full_description,
            annotations=ToolAnnotations(
                read_only_hint=not mutates,
                destructive_hint=mutates,
                open_world_hint=True,
            ),
        )
        logger.info("registered tool %s (%s)", spec.name, spec.source)
    return [spec.name for spec in specs]


def load_instructions(definitions_dir: str | Path) -> str:
    """Markdown body of service.md (server-wide instructions)."""
    return load_service(Path(definitions_dir) / SERVICE_FILE, name=SERVICE_NAME).instructions

"""Generate a draft tool markdown file from a PostgREST OpenAPI document.

    python -m mcp_framework.scaffold leads leads                # print draft
    python -m mcp_framework.scaffold leads leads --write        # definitions/tools/leads/get_leads.md + registry entry
    python -m mcp_framework.scaffold leads get_interested_leads # RPC function
    python -m mcp_framework.scaffold leads --list               # tables + functions

(run from crm-mcp/ with PYTHONPATH=src, or use scripts/new_tool.py)

Review the draft: write a real description and a few domain notes. Table drafts
use `columns: auto`, so new database columns need no edits at all.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv

from .postgrest import PostgrestService, map_type
from .spec import SENSITIVE_COLUMN_NAMES, load_service

ROOT = Path(__file__).resolve().parent.parent.parent
DEFINITIONS_DIR = ROOT / "definitions"
TOOLS_DIR = DEFINITIONS_DIR / "tools"
DEFAULT_COLUMN_COUNT = 8


def table_draft(name: str, tool_name: str, definition: dict) -> tuple[dict, str]:
    """Columns, filters and breakdowns are dynamic, so the draft needs almost no editing."""
    columns = [
        column
        for column in definition.get("properties", {})
        if column.casefold() not in SENSITIVE_COLUMN_NAMES
    ]
    front = {
        "name": tool_name,
        "title": f"Get {name}",
        "description": (
            f"TODO: describe when an assistant should use this tool ({name} records): "
            "list, filter, count and break down rows."
        ),
        "kind": "query",
        "table": name,
        "columns": "auto",
        "dynamic_filters": True,
        "group_by": "auto",
        "default_columns": columns[:DEFAULT_COLUMN_COUNT],
        "limit": {"default": 25, "max": 200},
        "params": {},
    }
    return front, (
        f"Rows come from the `{name}` table. Filter any column with `filters`; "
        "use `group_by` for breakdowns and `include_total` for counts. "
        "TODO: add domain notes (status values, meaning of columns)."
    )


def rpc_draft(name: str, tool_name: str, operation: dict) -> tuple[dict, str]:
    params: dict[str, dict] = {}
    for parameter in operation.get("parameters", []):
        if parameter.get("in") != "body":
            continue
        required = set(parameter.get("schema", {}).get("required", []))
        for arg, info in parameter.get("schema", {}).get("properties", {}).items():
            kind = map_type(info.get("type"), info.get("format"))
            if info.get("type") == "array" and not (info.get("format") or "").endswith("[]"):
                item = info.get("items", {})
                base = map_type(item.get("type"), item.get("format"))
                kind = f"{base}[]" if base else None
            if not kind:
                continue
            params[arg] = {
                "type": kind,
                "required": arg in required,
                "description": f"TODO: describe {arg}.",
            }
    front = {
        "name": tool_name,
        "title": name,
        "description": f"TODO: describe what rpc/{name} returns.",
        "kind": "rpc",
        "function": name,
        "mutates": True,
        "limit": {"default": 50, "max": 200},
        "params": params,
    }
    return front, "TODO: add usage notes. Set `mutates: false` only if the function never writes."


def render(front: dict, body: str, header: str) -> str:
    dumped = yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=100)
    return f"---\n# {header}\n{dumped}---\n{body}\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("module", help="module folder under definitions/tools/, e.g. leads")
    parser.add_argument("target", nargs="?", help="table or rpc function name")
    parser.add_argument("--name", help="tool name (default: get_<table> / <function>)")
    parser.add_argument("--write", action="store_true", help="write the md file and register it")
    parser.add_argument("--list", action="store_true", help="list tables and functions")
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env")
    service_file = DEFINITIONS_DIR / "service.md"
    if not service_file.exists():
        parser.error(f"{service_file} not found")
    openapi = PostgrestService(load_service(service_file, name="crm")).openapi()
    paths = openapi.get("paths", {})

    if args.list or not args.target:
        for path in sorted(paths):
            if path != "/":
                print(path.lstrip("/"))
        return 0

    if f"/rpc/{args.target}" in paths:
        tool_name = args.name or args.target
        operation = paths[f"/rpc/{args.target}"].get("post", {})
        front, body = rpc_draft(args.target, tool_name, operation)
    elif f"/{args.target}" in paths and args.target in openapi.get("definitions", {}):
        tool_name = args.name or f"get_{args.target}"
        front, body = table_draft(args.target, tool_name, openapi["definitions"][args.target])
    else:
        print(f"'{args.target}' is not an exposed table or rpc function.", file=sys.stderr)
        return 1

    front.update(
        {"type": "business_tool", "module": args.module, "keywords": [], "operation": "read",
         "risk": "low", "entities": [args.target], "priority": 100}
    )
    text = render(front, body, "DRAFT generated by mcp_framework.scaffold - review before use.")
    if not args.write:
        print(text)
        return 0

    destination = TOOLS_DIR / args.module / f"{tool_name}.md"
    if destination.exists():
        print(f"{destination} already exists; not overwriting.", file=sys.stderr)
        return 1
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8")
    registry = DEFINITIONS_DIR / "tools_registry.yaml"
    with registry.open("a", encoding="utf-8") as handle:
        handle.write(
            f"  - name: {tool_name}\n    module: {args.module}\n"
            f"    file: tools/{args.module}/{tool_name}.md\n    enabled: true\n"
        )
    print(f"Wrote {destination} and registered it in {registry.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

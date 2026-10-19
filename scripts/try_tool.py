"""Call a CRM MCP tool from the command line.

    python try_tool.py                                  # list tools
    python try_tool.py get_leads entity_id=[503] limit=3
    python try_tool.py get_leads entity_id=[503] program_interested=b order_by=id descending=true
    python try_tool.py get_leads where=lead_country:eq:India include_total=true limit=1
    python try_tool.py get_leads where=lead_state:eq:30 where=source:contains:Google limit=5

Each argument is name=value; values are parsed as JSON, otherwise kept as text.
where=column:op:value adds a filter on ANY column (repeat it for several).
"""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def parse_args(pairs):
    args = {}
    for pair in pairs:
        name, sep, raw = pair.partition("=")
        if not sep:
            sys.exit(f"Bad argument '{pair}'; use name=value")
        if name == "where":  # where=column:op:value, repeatable -> filters
            column, _, rest = raw.partition(":")
            op, _, value = rest.partition(":")
            item = {"column": column, "op": op or "eq"}
            if value:
                item["value"] = value
            args.setdefault("filters", []).append(item)
            continue
        try:
            args[name] = json.loads(raw)
        except json.JSONDecodeError:
            if raw.startswith("[") and raw.endswith("]"):
                # PowerShell strips inner quotes: [a,b] -> list of text
                args[name] = [part.strip() for part in raw[1:-1].split(",") if part.strip()]
            else:
                args[name] = raw
    return args


async def main():
    params = StdioServerParameters(command=sys.executable, args=["crm_server.py"], cwd=str(Path(__file__).resolve().parent.parent / "src"))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            if len(sys.argv) < 2:
                for tool in (await session.list_tools()).tools:
                    print(f"- {tool.name}: {(tool.description or '').splitlines()[0]}")
                return

            result = await session.call_tool(sys.argv[1], parse_args(sys.argv[2:]))
            for item in result.content:
                print(getattr(item, "text", item))


asyncio.run(main())

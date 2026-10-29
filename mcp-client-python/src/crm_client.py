"""Chat client for the CRM MCP server (natural language -> Ollama -> MCP tool).

    python crm_client.py

It discovers whatever tools definitions/tools/*/*.md declare (and their columns), so new
tools and new columns work here without changing this file. Argument clean-up
lives in question_hints.py.
"""

import asyncio
import json
import logging
import os
import re
import sys
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

import ollama
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from question_hints import prepare_arguments, simplify_schema

MODEL = "llama3.2:3b"
ROOT_DIR = Path(__file__).resolve().parents[2]
SERVER_SRC = ROOT_DIR / "mcp-server-python" / "src"
LOG_DIR = ROOT_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
SERVER_SCRIPT = str(SERVER_SRC / "crm_server.py")
MAX_ROWS_SHOWN = 25

SYSTEM_PROMPT = """You are a CRM data assistant. You can only answer by calling the provided tools.

Rules:
- For any question about CRM data, call exactly one tool. Never answer from memory and never invent data.
- Use only the parameters defined by the tool. Do not set a filter the user did not ask for.
- To filter on a column that has no dedicated parameter (country, state, status, session, ...), use `filters` with {column, op, value}, e.g. leads from country India -> filters=[{"column":"lead_country","op":"eq","value":"India"}].
- Only put a value in a parameter that matches its meaning: `source` for "from source X / came from X", `email` only for email text, `lead_city` for city.
- For "how many", "count" or "total" questions set include_total=true and limit=1.
- Do not set `limit` unless the user asks for a specific number of records or a count.
- "N leads" or "first N" means limit=N. It is NOT an id. Only filter by id when the user says "id".
- "after", "since", "from" a date means a *_from parameter; "before", "until", "to" means a *_to parameter.
- Dates must be YYYY-MM-DD.
- For breakdowns ("area wise", "city wise", "source wise", "by status", "which source it came from") use the `group_by` parameter instead of listing rows. Area/city = lead_city, source = source.
- Only set `columns` when the user asks for specific fields.
- Never retrieve or reveal passwords, tokens, secrets or API keys.
"""

SENSITIVE_REQUEST_RE = re.compile(
    r"\b(password|passwd|token|secret|api[\s_-]?key|credential)s?\b", re.IGNORECASE
)

token_logger = logging.getLogger("token_usage")
token_logger.setLevel(logging.INFO)
token_logger.propagate = False
if not token_logger.handlers:
    _handler = RotatingFileHandler(
        LOG_DIR / "token_usage.log", maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    _handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    token_logger.addHandler(_handler)


def parse_tool_call_from_text(text, tool_names):
    """Some small models print the call as JSON text instead of using tool_calls."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    name = data.get("name")
    arguments = data.get("arguments") or data.get("parameters") or {}
    if name in tool_names and isinstance(arguments, dict):
        return name, arguments
    return None


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

def format_row(index, row):
    return f"{index}. " + ", ".join(f"{key}: {value}" for key, value in row.items())


def format_result(result_text):
    try:
        data = json.loads(result_text)
    except json.JSONDecodeError:
        return result_text
    if not isinstance(data, dict):
        return result_text
    if data.get("success") is False:
        return f"The request failed: {data.get('error', 'unknown error')}"

    if "groups" in data:
        groups = data["groups"]
        if not groups:
            return "No matching records were found."
        by = " + ".join(data.get("group_by", []))
        header = (
            f"Counts by {by} ({data.get('rows_counted', 0)} records, "
            f"{data.get('group_count', len(groups))} groups"
        )
        if data.get("group_count", 0) > len(groups):
            header += f", top {len(groups)} shown"
        header += "):"
        lines = [header]
        for index, group in enumerate(groups, 1):
            label = " / ".join(str(group[column]) for column in data.get("group_by", []))
            share = f" ({group['percent']}%)" if "percent" in group else ""
            lines.append(f"{index}. {label}: {group['count']}{share}")
        known = [
            g for g in groups
            if not any(str(g[c]) == "(blank)" for c in data.get("group_by", []))
        ]
        if len(groups) > 1 and known:
            top = known[0]
            label = " / ".join(str(top[c]) for c in data.get("group_by", []))
            lines.append(f"Top (excluding blank): {label} with {top['count']} records.")
        if data.get("truncated"):
            lines.append("Note: only part of the data was scanned; counts are partial.")
        return "\n".join(lines)

    if "rows" in data:
        rows = data["rows"]
        total = data.get("total")
        if total is not None and (not rows or (len(rows) <= 1 and data.get("has_more"))):
            return f"Total matching records: {total}"
        if not rows:
            return "No matching records were found."
        header = f"Found {len(rows)} matching record{'s' if len(rows) != 1 else ''}"
        if total is not None:
            header += f" (total matching: {total})"
        lines = [header + ":"]
        lines += [format_row(i, row) for i, row in enumerate(rows[:MAX_ROWS_SHOWN], 1)]
        if len(rows) > MAX_ROWS_SHOWN:
            lines.append(f"... {len(rows) - MAX_ROWS_SHOWN} more not shown.")
        if data.get("has_more") and total is None:
            lines.append("More records exist; ask for more (e.g. 'show 100 leads') or narrow the filters.")
        return "\n".join(lines)

    return json.dumps(data.get("result", data), indent=2, default=str)


def token_usage_text(response):
    input_tokens = response.get("prompt_eval_count")
    output_tokens = response.get("eval_count")
    token_logger.info("model=%s | input=%s | output=%s", MODEL, input_tokens, output_tokens)
    return (
        "Token Usage:\n"
        f"Input tokens: {input_tokens if input_tokens is not None else 'unavailable'}\n"
        f"Output tokens: {output_tokens if output_tokens is not None else 'unavailable'}"
    )


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def build_system_prompt(today=None):
    return f"Today's date is {(today or date.today()).isoformat()}.\n\n" + SYSTEM_PROMPT


async def handle_question(session, tools, ollama_tools, question):
    try:
        response = ollama.chat(
            model=MODEL,
            messages=[
                {"role": "system", "content": build_system_prompt()},
                {"role": "user", "content": question},
            ],
            tools=ollama_tools,
            options={"temperature": 0},
        )
    except Exception as exc:
        print(f"\nOllama error: {exc}")
        return

    usage = token_usage_text(response)
    message = response["message"]
    calls = []
    for call in message.get("tool_calls") or []:
        function = call["function"]
        calls.append((function["name"], function.get("arguments") or {}))
    if not calls:
        from_text = parse_tool_call_from_text(message.get("content"), set(tools))
        if from_text:
            calls.append(from_text)
        else:
            # Broken JSON that still names a tool: rebuild the arguments from the question alone.
            named = next((n for n in tools if n in (message.get("content") or "")), None)
            if named:
                calls.append((named, {}))

    if not calls:
        answer = (message.get("content") or "").strip() or "I could not map that to a CRM tool."
        print(f"\nAI: {answer}\n\n{usage}")
        return

    tool_name, raw_arguments = calls[0]
    if tool_name not in tools:
        print(f"\nAI: The model asked for an unknown tool '{tool_name}'.\n\n{usage}")
        return
    arguments = prepare_arguments(tools[tool_name].input_schema, raw_arguments, question)

    print(f"\nCalling MCP tool: {tool_name}")
    print(f"Arguments: {arguments}")

    try:
        result = await session.call_tool(tool_name, arguments)
    except Exception as exc:
        print(f"\nMCP tool error: {exc}\n\n{usage}")
        return

    result_text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
    print("\nTool result:")
    print(result_text)

    try:
        route = json.loads(result_text).get("postgrest_query")
    except (json.JSONDecodeError, AttributeError):
        route = None
    if route:
        print("\nPostgREST Query:")
        print(route)

    print(f"\nAI: {format_result(result_text)}")
    print("\n" + usage)


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=[SERVER_SCRIPT],
        cwd=str(SERVER_SRC),
        env={**os.environ, "MCP_TRANSPORT": "stdio"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            ollama_tools = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description or "",
                        "parameters": simplify_schema(t.input_schema),
                    },
                }
                for t in tools.values()
            ]

            print("\n========================================")
            print("       CRM MCP SERVER CONNECTED")
            print("========================================")
            print("\nAvailable tools:")
            for name in tools:
                print(f"- {name}")

            while True:
                try:
                    question = input("\nAsk something: ").strip()
                except (KeyboardInterrupt, EOFError):
                    print("\nGoodbye!")
                    break
                if not question:
                    continue
                if question.lower() in {"exit", "quit", "bye"}:
                    print("Goodbye!")
                    break
                if SENSITIVE_REQUEST_RE.search(question):
                    print(
                        "\nAI: Sorry, I can't retrieve or expose passwords, tokens, "
                        "secrets, API keys or credentials."
                    )
                    continue
                await handle_question(session, tools, ollama_tools, question)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(main())

"""CRM MCP server. Tools are listed in definitions/tools_registry.yaml (see README.md)."""

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from mcp.server import MCPServer

from mcp_framework import load_instructions, register_tools
from mcp_auth import BearerTokenMiddleware

SERVER_DIR = Path(__file__).resolve().parent.parent
ROOT = SERVER_DIR.parent
DEFINITIONS_DIR = SERVER_DIR / "definitions"
LOG_DIR = ROOT / "logs"

load_dotenv(ROOT / ".env")
LOG_DIR.mkdir(exist_ok=True)

logger = logging.getLogger("mcp_framework")
logger.setLevel(logging.INFO)
logger.propagate = False
if not logger.handlers:
    handler = RotatingFileHandler(
        LOG_DIR / "crm_mcp_server.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(handler)


def create_server() -> MCPServer:
    mcp = MCPServer("CRM MCP Server", instructions=load_instructions(DEFINITIONS_DIR) or None)
    names = register_tools(mcp, DEFINITIONS_DIR)
    logger.info("CRM MCP Server ready with %d tools: %s", len(names), ", ".join(names))
    return mcp


def run_server(mcp: MCPServer) -> None:
    transport = os.getenv("MCP_TRANSPORT", "stdio").strip().lower()
    if transport == "stdio":
        print(
            "CRM MCP server started with stdio transport; waiting for an MCP client.",
            file=sys.stderr,
            flush=True,
        )
        mcp.run()
        return
    if transport != "streamable-http":
        raise ValueError("MCP_TRANSPORT must be 'stdio' or 'streamable-http'")

    token = os.getenv("MCP_AUTH_TOKEN")
    if token is None:
        raise RuntimeError("MCP_AUTH_TOKEN is required when MCP_TRANSPORT=streamable-http")

    host = os.getenv("MCP_HTTP_HOST", "127.0.0.1")
    try:
        port = int(os.getenv("MCP_HTTP_PORT", "8000"))
    except ValueError as exc:
        raise RuntimeError("MCP_HTTP_PORT must be an integer from 1 to 65535") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("MCP_HTTP_PORT must be an integer from 1 to 65535")

    app = mcp.streamable_http_app(host=host)
    app.add_middleware(BearerTokenMiddleware, token=token)

    import uvicorn

    print(
        f"Starting authenticated Streamable HTTP MCP server at http://{host}:{port}/mcp",
        file=sys.stderr,
        flush=True,
    )
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server(create_server())

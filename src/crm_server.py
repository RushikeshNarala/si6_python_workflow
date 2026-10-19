"""CRM MCP server. Tools are listed in definitions/tools_registry.yaml (see README.md)."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from mcp.server import MCPServer

from mcp_framework import load_instructions, register_tools

ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_DIR = ROOT / "definitions"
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


if __name__ == "__main__":
    create_server().run()

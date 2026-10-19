"""Markdown-declared MCP tools backed by PostgREST.

Each tool is a `.md` file (YAML front matter + guidance text) under
`tools/<service>/`. See TOOLS.md for the spec.
"""

from .registry import load_instructions, register_tools

__all__ = ["load_instructions", "register_tools"]

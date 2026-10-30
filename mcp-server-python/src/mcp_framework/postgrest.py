"""Thin PostgREST HTTP client, one instance per service."""

from __future__ import annotations

import logging
import os
from typing import Any

import requests

from .spec import ServiceSpec

logger = logging.getLogger("mcp_framework")


def map_type(openapi_type: str | None, fmt: str | None) -> str | None:
    """Map a PostgREST/OpenAPI column type to a framework type."""
    fmt = (fmt or "").lower()
    if fmt.endswith("[]"):
        base = map_type(None, fmt[:-2])
        return f"{base}[]" if base else None
    if fmt in ("integer", "bigint", "smallint") or openapi_type == "integer":
        return "integer"
    if fmt in ("numeric", "double precision", "real") or openapi_type == "number":
        return "number"
    if fmt == "boolean" or openapi_type == "boolean":
        return "boolean"
    if fmt == "date":
        return "date"
    if fmt.startswith("timestamp"):
        return "datetime"
    if fmt in ("text", "character varying", "character", "uuid", "citext") or openapi_type == "string":
        return "string"
    return None


class PostgrestService:
    def __init__(self, spec: ServiceSpec):
        base_url = os.getenv(spec.base_url_env) if spec.base_url_env else None
        base_url = base_url or spec.base_url
        if not base_url:
            setting = f"set {spec.base_url_env} in .env" if spec.base_url_env else "configure a base URL"
            raise RuntimeError(f"Service '{spec.name}': {setting}")
        token = os.getenv(spec.token_env)
        if not token:
            raise RuntimeError(f"Service '{spec.name}': {spec.token_env} is missing in .env")

        self.name = spec.name
        self.base_url = base_url.strip().strip('"').rstrip("/")
        self.timeout = spec.timeout
        self._openapi: dict[str | None, dict[str, Any]] = {}
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def get(
        self,
        table: str,
        params: list[tuple[str, str]],
        count: bool = False,
        schema: str | None = None,
    ) -> tuple[Any, int | None]:
        """Return (rows, total). `total` is only computed when `count` is True."""
        url = f"{self.base_url}/{table}"
        logger.info("GET %s params=%s", url, params)
        headers = {"Prefer": "count=exact"} if count else {}
        if schema:
            headers["Accept-Profile"] = schema
        response = self._send("GET", url, headers=headers, params=params)
        total = None
        if count:
            _, _, total_text = response.headers.get("Content-Range", "").partition("/")
            total = int(total_text) if total_text.isdigit() else None
        return self._json(response), total

    def rpc(self, function: str, body: dict[str, Any]) -> Any:
        url = f"{self.base_url}/rpc/{function}"
        logger.info("POST %s args=%s", url, sorted(body))
        return self._json(self._send("POST", url, json=body))

    def openapi(self, schema: str | None = None) -> dict[str, Any]:
        if schema not in self._openapi:
            headers = {**self._headers, "Accept": "application/openapi+json"}
            if schema:
                headers["Accept-Profile"] = schema
            response = requests.get(self.base_url, headers=headers, timeout=self.timeout)
            response.raise_for_status()
            self._openapi[schema] = response.json()
        return self._openapi[schema]

    def table_columns(self, table: str, schema: str | None = None) -> dict[str, str]:
        """Column name -> framework type (string/integer/...) from the live OpenAPI document."""
        definition = self.openapi(schema).get("definitions", {}).get(table)
        if not definition:
            raise RuntimeError(f"Service '{self.name}': table '{table}' is not exposed by the API")
        columns = {}
        for column, info in definition.get("properties", {}).items():
            columns[column] = map_type(info.get("type"), info.get("format")) or "string"
        return columns

    def _send(self, method: str, url: str, headers: dict[str, str] | None = None, **kwargs: Any):
        try:
            response = requests.request(
                method,
                url,
                headers={**self._headers, **(headers or {})},
                timeout=self.timeout,
                **kwargs,
            )
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"{self.name}: request failed: {exc}") from exc

        logger.info("-> HTTP %s", response.status_code)
        if not response.ok:
            raise RuntimeError(
                f"{self.name}: HTTP {response.status_code}: {response.text[:500]}"
            )
        return response

    @staticmethod
    def _json(response) -> Any:
        return response.json() if response.content else None

"""Pydantic models and the markdown loader for tool declarations."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
SCALAR_TYPES = ("string", "integer", "number", "boolean", "date", "datetime")
FILTER_OPS = ("eq", "neq", "gt", "gte", "lt", "lte", "like", "ilike", "in", "is")
RANGE_OPS = ("gt", "gte", "lt", "lte")
RESERVED_QUERY_PARAMS = (
    "columns", "limit", "offset", "order_by", "descending", "include_total", "group_by"
)

SENSITIVE_COLUMN_NAMES = frozenset(
    name.casefold()
    for name in (
        "password",
        "passwd",
        "token",
        "secret",
        "accessToken",
        "refreshToken",
        "apiKey",
        "api_key",
    )
)

_FRONT_MATTER_RE = re.compile(
    r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?\Z", re.DOTALL
)


class SpecError(ValueError):
    """Raised when a tool/service markdown file is invalid."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServiceSpec(_Model):
    """`definitions/service.md` front matter."""

    base_url_env: str | None = None
    base_url: str | None = None
    token_env: str = "POSTGREST_TOKEN"
    timeout: float = 30
    name: str = ""
    instructions: str = ""

    @model_validator(mode="after")
    def _check_base_url(self) -> "ServiceSpec":
        if not self.base_url_env and not self.base_url:
            raise ValueError("configure either 'base_url_env' or 'base_url'")
        return self


class ParamSpec(_Model):
    type: str
    description: str
    required: bool = False
    enum: list[str | int | float] | None = None
    column: str | None = None
    any_of: list[str] | None = None
    op: str | None = None
    match: Literal["contains", "starts_with", "ends_with", "exact"] = "contains"

    @property
    def is_array(self) -> bool:
        return self.type.endswith("[]")

    @property
    def base_type(self) -> str:
        return self.type[:-2] if self.is_array else self.type

    @model_validator(mode="after")
    def _check(self) -> "ParamSpec":
        if self.base_type not in SCALAR_TYPES:
            raise ValueError(
                f"type '{self.type}' is invalid; use one of {SCALAR_TYPES} "
                "(optionally with a [] suffix)"
            )
        if self.op is not None and self.op not in FILTER_OPS:
            raise ValueError(f"op '{self.op}' is invalid; use one of {FILTER_OPS}")
        if self.is_array and self.enum:
            raise ValueError("enum is only supported on scalar params")
        if self.any_of is not None:
            if self.column:
                raise ValueError("use either 'column' or 'any_of', not both")
            if len(self.any_of) < 2:
                raise ValueError("'any_of' needs at least two columns")
            if self.is_array or self.resolved_op() == "in":
                raise ValueError("'any_of' does not support list params")
        return self

    def resolved_op(self) -> str:
        return self.op or ("in" if self.is_array else "eq")


class LimitSpec(_Model):
    default: int = Field(50, ge=1)
    max: int = Field(200, ge=1)

    @model_validator(mode="after")
    def _check(self) -> "LimitSpec":
        if self.default > self.max:
            raise ValueError("limit.default must be <= limit.max")
        return self


class ToolSpec(_Model):
    name: str
    description: str
    title: str | None = None
    kind: Literal["query", "rpc"]
    params: dict[str, ParamSpec] = {}
    limit: LimitSpec = LimitSpec()

    # kind: query
    table: str | None = None
    schema_name: str | None = Field(default=None, alias="schema")
    columns: list[str] | None = None
    exclude_columns: list[str] = []
    default_columns: list[str] | None = None
    fixed_filters: dict[str, str] = {}
    order_by: str | None = None
    group_by: list[str] | None = None
    group_max_rows: int = Field(20000, ge=1)
    dynamic_filters: bool = False

    # kind: rpc
    function: str | None = None
    mutates: bool | None = None

    # metadata for routing / documentation (not used to build queries)
    type: str = "business_tool"
    module: str | None = None
    service: str = "crm"
    keywords: list[str] = []
    operation: Literal["read", "write"] | None = None
    risk: Literal["low", "medium", "high"] | None = None
    entities: list[str] = []
    priority: int = 100
    # filled in by the loader
    body: str = ""
    source: str = ""
    column_types: dict[str, str] = {}

    @model_validator(mode="after")
    def _check(self) -> "ToolSpec":
        if not NAME_RE.match(self.name):
            raise ValueError(f"name '{self.name}' must match {NAME_RE.pattern}")
        for param_name in self.params:
            if not NAME_RE.match(param_name):
                raise ValueError(f"param name '{param_name}' must match {NAME_RE.pattern}")
        if self.kind == "query":
            self._check_query()
        else:
            self._check_rpc()
        return self

    def _check_query(self) -> None:
        if not self.table:
            raise ValueError("kind 'query' requires 'table'")
        if not self.columns:
            raise ValueError("kind 'query' requires a non-empty 'columns' list")
        if self.schema_name and not SCHEMA_RE.fullmatch(self.schema_name):
            raise ValueError(
                f"schema '{self.schema_name}' must be a lowercase PostgreSQL identifier"
            )
        if self.function or self.mutates is not None:
            raise ValueError("'function'/'mutates' are only valid for kind 'rpc'")

        for column in self.columns:
            if column.casefold() in SENSITIVE_COLUMN_NAMES:
                raise ValueError(f"column '{column}' is sensitive and cannot be exposed")
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("'columns' contains duplicates")

        columns = set(self.columns)
        for column in self.default_columns or []:
            if column not in columns:
                raise ValueError(f"default_columns entry '{column}' is not in 'columns'")
        for column in self.group_by or []:
            if column not in columns:
                raise ValueError(f"group_by entry '{column}' is not in 'columns'")

        for name, param in self.params.items():
            if name in RESERVED_QUERY_PARAMS:
                raise ValueError(f"param name '{name}' is reserved")
            for target in param.any_of or [param.column or name]:
                if target not in columns:
                    raise ValueError(
                        f"param '{name}' targets column '{target}' which is not in 'columns'"
                    )
            self._check_filter(name, param)

        for column, raw in self.fixed_filters.items():
            if column not in columns:
                raise ValueError(f"fixed_filters column '{column}' is not in 'columns'")
            if "." not in raw or raw.split(".", 1)[0] not in FILTER_OPS:
                raise ValueError(
                    f"fixed_filters['{column}'] must look like '<op>.<value>' "
                    f"with op in {FILTER_OPS}"
                )

        if self.order_by:
            column, _, direction = self.order_by.partition(".")
            if column not in columns or direction not in ("", "asc", "desc"):
                raise ValueError("order_by must be '<column>' or '<column>.asc|desc'")

    @staticmethod
    def _check_filter(name: str, param: ParamSpec) -> None:
        op = param.resolved_op()
        if op == "in" and not param.is_array:
            raise ValueError(f"param '{name}': op 'in' needs an array type like 'integer[]'")
        if param.is_array and op != "in":
            raise ValueError(f"param '{name}': array types only support op 'in'")
        if op in ("like", "ilike") and param.base_type != "string":
            raise ValueError(f"param '{name}': op '{op}' needs type 'string'")
        if op == "is" and param.base_type != "boolean":
            raise ValueError(f"param '{name}': op 'is' needs type 'boolean'")
        if op in RANGE_OPS and param.base_type == "boolean":
            raise ValueError(f"param '{name}': op '{op}' is not valid for booleans")

    def _check_rpc(self) -> None:
        if not self.function:
            raise ValueError("kind 'rpc' requires 'function'")
        if self.mutates is None:
            raise ValueError(
                "kind 'rpc' requires an explicit 'mutates: true|false' "
                "(does the function write data?)"
            )
        if (
            self.table
            or self.schema_name
            or self.columns
            or self.default_columns
            or self.fixed_filters
            or self.order_by
            or self.group_by
            or self.dynamic_filters
            or self.exclude_columns
        ):
            raise ValueError(
                "'table'/'columns'/'default_columns'/'fixed_filters'/'order_by'/'group_by' "
                "are only valid for kind 'query'"
            )
        for name, param in self.params.items():
            if param.column or param.op or param.any_of:
                raise ValueError(
                    f"param '{name}': 'column'/'op'/'any_of' are only valid for kind 'query'"
                )

    @property
    def full_description(self) -> str:
        text = self.description.strip()
        if self.body.strip():
            text += "\n\n" + self.body.strip()
        return text


def split_front_matter(text: str, source: str) -> tuple[dict[str, Any], str]:
    match = _FRONT_MATTER_RE.match(text)
    if not match:
        raise SpecError(f"{source}: file must start with a '---' YAML front matter block")
    try:
        data = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SpecError(f"{source}: invalid YAML front matter: {exc}") from exc
    if not isinstance(data, dict):
        raise SpecError(f"{source}: front matter must be a YAML mapping")
    return data, (match.group(2) or "").strip()


def load_service(path: Path, name: str | None = None) -> ServiceSpec:
    data, body = split_front_matter(path.read_text(encoding="utf-8"), str(path))
    if "name" in data or "instructions" in data:
        raise SpecError(f"{path}: 'name'/'instructions' are derived and cannot be set")
    try:
        return ServiceSpec(**data, name=name or path.parent.name, instructions=body)
    except ValueError as exc:
        raise SpecError(f"{path}: {exc}") from exc


def load_tool(path: Path, service: str, column_resolver=None) -> ToolSpec:
    """`column_resolver(table, schema) -> {column: type}` supplies live columns for `columns: auto`."""
    data, body = split_front_matter(path.read_text(encoding="utf-8"), str(path))
    for derived in ("body", "source", "column_types"):
        if derived in data:
            raise SpecError(f"{path}: '{derived}' is derived and cannot be set")

    data.setdefault("service", service)
    wants_auto = data.get("columns") == "auto" or data.get("group_by") == "auto"
    if (wants_auto or data.get("dynamic_filters")) and data.get("kind") == "query" and data.get("table"):
        if column_resolver is None:
            if wants_auto:
                raise SpecError(f"{path}: 'auto' needs a live PostgREST connection")
        else:
            try:
                resolver = (
                    column_resolver.get(data["service"])
                    if isinstance(column_resolver, dict)
                    else column_resolver
                )
                if resolver is None:
                    raise ValueError(f"unknown service '{data['service']}'")
                live = resolver(data["table"], data.get("schema"))
            except Exception as exc:
                raise SpecError(
                    f"{path}: cannot read columns of '{data['table']}' "
                    f"from service '{data['service']}': {exc}"
                ) from exc
            excluded = set(data.get("exclude_columns") or [])
            allowed = {
                column: kind
                for column, kind in live.items()
                if column.casefold() not in SENSITIVE_COLUMN_NAMES and column not in excluded
            }
            if data.get("columns") == "auto":
                data["columns"] = list(allowed)
            if data.get("group_by") == "auto":
                data["group_by"] = list(data["columns"])
            if isinstance(data.get("columns"), list):
                data["column_types"] = {c: allowed[c] for c in data["columns"] if c in allowed}
    try:
        return ToolSpec(**data, body=body, source=str(path))
    except ValueError as exc:
        raise SpecError(f"{path}: {exc}") from exc

"""Turn a ToolSpec into a callable MCP tool."""

from __future__ import annotations

import inspect
import logging
from collections import Counter
from datetime import date, datetime
from typing import Annotated, Any, Callable, Literal, Optional, Union
from urllib.parse import urlencode

from pydantic import ConfigDict, Field, create_model

from .postgrest import PostgrestService
from .spec import SCALAR_TYPES, SENSITIVE_COLUMN_NAMES, ParamSpec, ToolSpec

logger = logging.getLogger("mcp_framework")

PY_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "date": str,
    "datetime": str,
}

TYPE_HINTS = {
    "date": " Format: YYYY-MM-DD.",
    "datetime": " Format: ISO 8601, e.g. 2026-01-31T10:00:00Z.",
}


# ---------------------------------------------------------------------------
# Value coercion / PostgREST encoding
# ---------------------------------------------------------------------------

def coerce(value: Any, param: ParamSpec, name: str) -> Any:
    kind = param.base_type
    try:
        if kind == "integer":
            if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
                raise ValueError
            value = int(value)
        elif kind == "number":
            if isinstance(value, bool):
                raise ValueError
            value = float(value)
        elif kind == "boolean":
            if not isinstance(value, bool):
                raise ValueError
        elif kind == "date":
            date.fromisoformat(str(value))
            value = str(value)
        elif kind == "datetime":
            datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            value = str(value)
        else:
            if not isinstance(value, str):
                raise ValueError
    except (ValueError, TypeError):
        raise ValueError(f"Parameter '{name}' must be of type '{kind}'.") from None

    if param.enum is not None and value not in param.enum:
        raise ValueError(f"Parameter '{name}' must be one of {param.enum}.")
    return value


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _quote(value: Any) -> str:
    if not isinstance(value, str):
        return _scalar(value)
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def encode_filter(param: ParamSpec, value: Any) -> str:
    op = param.resolved_op()
    if op == "in":
        if not value:
            raise ValueError("List filters must not be empty.")
        return "in.(" + ",".join(_quote(item) for item in value) + ")"
    if op in ("like", "ilike"):
        text = value.replace("*", "").replace("%", "")
        pattern = {
            "contains": f"*{text}*",
            "starts_with": f"{text}*",
            "ends_with": f"*{text}",
            "exact": text,
        }[param.match]
        return f"{op}.{pattern}"
    return f"{op}.{_scalar(value)}"


def _encode_any_of(param: ParamSpec, value: Any) -> str:
    """`or=(col1.op.value,col2.op.value)`: match if ANY of the columns matches."""
    op, _, operand = encode_filter(param, value).partition(".")
    if any(ch in operand for ch in ',()"\\'):
        operand = '"' + operand.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return "(" + ",".join(f"{column}.{op}.{operand}" for column in param.any_of) + ")"


def _widen_date_only(param: ParamSpec, value: Any) -> Any:
    """A date-only upper bound on a datetime column should include that whole day."""
    if (
        param.base_type == "datetime"
        and param.resolved_op() in ("lte", "gt")
        and isinstance(value, str)
        and len(value) == 10
    ):
        return value + "T23:59:59.999999"
    return value


# ---------------------------------------------------------------------------
# Dynamic filters: any column, no per-column declaration needed
# ---------------------------------------------------------------------------

DYNAMIC_OPS = (
    "eq", "neq", "gt", "gte", "lt", "lte",
    "contains", "starts_with", "ends_with", "like", "ilike",
    "in", "is_null", "not_null",
)
TEXT_OPS = ("contains", "starts_with", "ends_with", "like", "ilike")


def encode_dynamic_filter(spec: ToolSpec, item: Any) -> tuple[str, str]:
    if hasattr(item, "model_dump"):
        item = item.model_dump()
    if not isinstance(item, dict):
        raise ValueError("Each filter must be an object with column, op and value.")

    column, op, value = item.get("column"), item.get("op") or "eq", item.get("value")
    if column not in spec.columns:
        raise ValueError(f"Unknown filter column '{column}'. Available: {spec.columns}")
    if op not in DYNAMIC_OPS:
        raise ValueError(f"Unknown filter op '{op}'. Use one of {DYNAMIC_OPS}.")
    if op == "is_null":
        return column, "is.null"
    if op == "not_null":
        return column, "not.is.null"
    if value is None or value == "" or value == []:
        raise ValueError(f"Filter on '{column}' needs a value.")

    kind = spec.column_types.get(column, "string")
    base = kind if kind in SCALAR_TYPES else "string"
    if op in TEXT_OPS and base != "string":
        op = "eq"  # text matching does not apply to numbers, dates or booleans

    if op in ("like", "ilike"):
        return column, f"{op}.{str(value).replace('%', '*')}"
    if op in ("contains", "starts_with", "ends_with"):
        param = ParamSpec(type="string", description="", op="ilike", match=op)
        return column, encode_filter(param, str(value))

    def prepare(raw: Any) -> Any:
        if base == "string":
            return str(raw)
        if base == "boolean" and isinstance(raw, str):
            return raw.strip().lower() in ("true", "yes", "1")
        return raw

    if op == "in":
        values = value if isinstance(value, list) else [value]
        param = ParamSpec(type=f"{base}[]", description="", op="in")
        return column, encode_filter(param, [coerce(prepare(v), param, column) for v in values])

    param = ParamSpec(type=base, description="", op=op)
    return column, encode_filter(param, _widen_date_only(param, coerce(prepare(value), param, column)))


# ---------------------------------------------------------------------------
# Query construction
# ---------------------------------------------------------------------------

def build_query_params(spec: ToolSpec, args: dict[str, Any]) -> list[tuple[str, str]]:
    columns = args.get("columns") or spec.default_columns or spec.columns
    unknown = [column for column in columns if column not in spec.columns]
    if unknown:
        raise ValueError(f"Unknown columns {unknown}. Available: {spec.columns}")

    params: list[tuple[str, str]] = []
    params.extend(spec.fixed_filters.items())

    for name, param in spec.params.items():
        value = args.get(name)
        if value is None:
            continue
        if param.is_array:
            value = [coerce(item, param, name) for item in value]
        else:
            value = _widen_date_only(param, coerce(value, param, name))
        if param.any_of:
            params.append(("or", _encode_any_of(param, value)))
            # show the matched columns so the user can see why a row matched
            columns = [*columns, *(c for c in param.any_of if c not in columns)]
        else:
            params.append((param.column or name, encode_filter(param, value)))
    params.insert(0, ("select", ",".join(columns)))

    if args.get("filters"):
        if not spec.dynamic_filters:
            raise ValueError("This tool does not support 'filters'.")
        params.extend(encode_dynamic_filter(spec, item) for item in args["filters"])

    order_by = args.get("order_by")
    if order_by:
        if order_by not in spec.columns:
            raise ValueError(f"Unknown order_by column '{order_by}'.")
        params.append(("order", f"{order_by}.{'desc' if args.get('descending') else 'asc'}"))
    elif spec.order_by:
        params.append(("order", spec.order_by if "." in spec.order_by else f"{spec.order_by}.asc"))

    limit = args.get("limit") or spec.limit.default
    if not 1 <= limit <= spec.limit.max:
        raise ValueError(f"limit must be between 1 and {spec.limit.max}.")
    params.append(("limit", str(limit)))

    offset = args.get("offset") or 0
    if offset < 0:
        raise ValueError("offset must be >= 0.")
    if offset:
        params.append(("offset", str(offset)))
    return params


def _strip_sensitive(row: Any) -> Any:
    if isinstance(row, dict):
        return {k: v for k, v in row.items() if k.casefold() not in SENSITIVE_COLUMN_NAMES}
    return row


# ---------------------------------------------------------------------------
# Group counting (PostgREST aggregates are not enabled, so count client-side)
# ---------------------------------------------------------------------------

GROUP_PAGE_SIZE = 1000
MAX_GROUP_COLUMNS = 2
BLANK = "(blank)"


def _group_key(value: Any) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        return BLANK
    return value.strip().casefold() if isinstance(value, str) else value


def _display(value: Any) -> Any:
    if value is None or (isinstance(value, str) and not value.strip()):
        return BLANK
    return value.strip() if isinstance(value, str) else value


def count_groups(
    spec: ToolSpec, service: PostgrestService, args: dict[str, Any]
) -> dict[str, Any]:
    group_by = list(dict.fromkeys(args["group_by"]))
    if not spec.group_by:
        raise ValueError("This tool does not support group_by.")
    unknown = [column for column in group_by if column not in spec.group_by]
    if unknown:
        raise ValueError(f"Cannot group by {unknown}. Allowed: {spec.group_by}")
    if not 1 <= len(group_by) <= MAX_GROUP_COLUMNS:
        raise ValueError(f"group_by takes 1 to {MAX_GROUP_COLUMNS} columns.")

    limit = args.get("limit") or spec.limit.default
    if not 1 <= limit <= spec.limit.max:
        raise ValueError(f"limit must be between 1 and {spec.limit.max}.")

    filters = [
        item
        for item in build_query_params(
            spec, {**args, "columns": group_by, "limit": 1, "offset": None, "order_by": None}
        )
        if item[0] not in ("select", "order", "limit", "offset")
    ]
    # A unique tie-breaker keeps offset paging from skipping or repeating rows.
    order = [f"{column}.asc" for column in group_by] + (["id.asc"] if "id" in spec.columns else [])
    base = [("select", ",".join(group_by)), *filters, ("order", ",".join(order))]

    counts: Counter = Counter()
    spellings: dict[Any, Counter] = {}
    scanned = 0
    total = None
    while True:
        page = [*base, ("limit", str(GROUP_PAGE_SIZE)), ("offset", str(scanned))]
        rows, page_total = service.get(
            spec.table, page, count=total is None, schema=spec.schema_name
        )
        total = page_total if total is None else total
        if not rows:
            break
        for row in rows:
            key = tuple(_group_key(row.get(column)) for column in group_by)
            counts[key] += 1
            for column in group_by:
                value = row.get(column)
                spellings.setdefault((column, _group_key(value)), Counter())[_display(value)] += 1
        scanned += len(rows)
        if scanned >= spec.group_max_rows:
            break
        if total is not None and scanned >= total:
            break
        if total is None and len(rows) < GROUP_PAGE_SIZE:
            break

    ranked = sorted(counts.items(), key=lambda item: (-item[1], str(item[0])))
    groups = []
    for key, count in ranked[:limit]:
        group = {
            column: spellings[(column, value)].most_common(1)[0][0]
            for column, value in zip(group_by, key)
        }
        group["count"] = count
        group["percent"] = round(100 * count / scanned, 1) if scanned else 0.0
        groups.append(group)

    return {
        "success": True,
        "table": spec.table,
        "schema": spec.schema_name,
        "postgrest_query": f"/{spec.table}?{urlencode([*base, ('limit', str(GROUP_PAGE_SIZE))], safe='.*,$()')}",
        "group_by": group_by,
        "rows_counted": scanned,
        "group_count": len(counts),
        "truncated": bool(total is not None and scanned < total),
        "groups": groups,
    }




# ---------------------------------------------------------------------------
# Callable factory
# ---------------------------------------------------------------------------

def _annotation(param: ParamSpec) -> Any:
    base: Any = Literal[tuple(param.enum)] if param.enum else PY_TYPES[param.base_type]
    return list[base] if param.is_array else base


def _filter_model(spec: ToolSpec):
    return create_model(
        "Filter",
        __config__=ConfigDict(extra="forbid"),
        column=(Literal[tuple(spec.columns)], Field(description="Column to filter on.")),
        op=(Literal[DYNAMIC_OPS], Field("eq", description="Comparison operator.")),
        value=(
            Optional[Union[str, int, float, bool, list[Union[str, int, float]]]],
            Field(None, description="Value to compare with (a list for op 'in'; omit for is_null/not_null)."),
        ),
    )


def _filters_description(spec: ToolSpec) -> str:
    columns = ", ".join(f"{c} ({spec.column_types.get(c, 'string')})" for c in spec.columns)
    return (
        "Conditions on ANY column, all ANDed, as a list of {column, op, value}. "
        "ops: eq (exact), neq, gt/gte/lt/lte (numbers, dates), contains / starts_with / ends_with "
        "(case-insensitive text), in (value is a list), is_null / not_null (no value). "
        "Example: [{\"column\": \"lead_country\", \"op\": \"eq\", \"value\": \"India\"}]. "
        f"Columns: {columns}."
    )


def _signature_params(spec: ToolSpec) -> list[inspect.Parameter]:
    entries: list[tuple[str, Any, str, bool]] = []
    for name, param in spec.params.items():
        description = param.description.strip() + TYPE_HINTS.get(param.base_type, "")
        entries.append((name, _annotation(param), description, param.required))

    if spec.kind == "query":
        column_type = Literal[tuple(spec.columns)]
        entries += [
            ("columns", list[column_type],
             "Columns to return. Omit for the default set.", False),
            ("order_by", column_type, "Column to sort by.", False),
            ("descending", bool, "Sort descending (with order_by).", False),
            ("limit", int,
             f"Max rows (default {spec.limit.default}, max {spec.limit.max}).", False),
            ("offset", int, "Rows to skip, for pagination.", False),
            ("include_total", bool,
             "Also return `total`, the number of ALL matching rows. "
             "Use for 'how many' questions (with limit 1).", False),
        ]
        if spec.group_by:
            entries.append((
                "group_by",
                list[Literal[tuple(spec.group_by)]],
                "Count rows per value of these columns (max 2) instead of listing rows. "
                "Use for 'area wise', 'city wise', 'source wise', 'by status' style questions. "
                "`limit` then caps the number of groups returned.",
                False,
            ))
        if spec.dynamic_filters:
            entries.append((
                "filters",
                list[_filter_model(spec)],
                _filters_description(spec),
                False,
            ))

    required = [e for e in entries if e[3]]
    optional = [e for e in entries if not e[3]]
    result = []
    for name, annotation, description, is_required in required + optional:
        if is_required:
            hint = Annotated[annotation, Field(description=description)]
            default = inspect.Parameter.empty
        else:
            hint = Annotated[Optional[annotation], Field(description=description)]
            default = None
        result.append(
            inspect.Parameter(name, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=hint)
        )
    return result


def make_tool(spec: ToolSpec, service: PostgrestService) -> Callable[..., dict[str, Any]]:
    def run_query(args: dict[str, Any]) -> dict[str, Any]:
        if args.get("group_by"):
            return count_groups(spec, service, args)
        params = build_query_params(spec, args)
        rows, total = service.get(
            spec.table, params, count=bool(args.get("include_total")), schema=spec.schema_name
        )
        rows = [_strip_sensitive(row) for row in (rows if isinstance(rows, list) else [rows])]
        limit = int(dict(params)["limit"])
        response = {
            "success": True,
            "table": spec.table,
            "postgrest_query": f"/{spec.table}?{urlencode(params, safe='.*,$()')}",
            "count": len(rows),
            "has_more": len(rows) == limit,
            "rows": rows,
        }
        if spec.schema_name:
            response["schema"] = spec.schema_name
        if total is not None:
            response["total"] = total
        return response

    def run_rpc(args: dict[str, Any]) -> dict[str, Any]:
        body = {}
        for name, param in spec.params.items():
            value = args.get(name)
            if value is None:
                continue
            body[name] = (
                [coerce(item, param, name) for item in value]
                if param.is_array
                else coerce(value, param, name)
            )
        result = service.rpc(spec.function, body)
        response: dict[str, Any] = {"success": True, "function": spec.function}
        if isinstance(result, list):
            truncated = len(result) > spec.limit.max
            response.update(
                count=len(result),
                truncated=truncated,
                rows=[_strip_sensitive(row) for row in result[: spec.limit.max]],
            )
        else:
            response["result"] = _strip_sensitive(result)
        return response

    runner = run_query if spec.kind == "query" else run_rpc

    def tool(**kwargs: Any) -> dict[str, Any]:
        try:
            return runner(kwargs)
        except Exception as exc:
            logger.exception("tool %s failed", spec.name)
            return {"success": False, "error": str(exc)}

    tool.__name__ = spec.name
    tool.__qualname__ = spec.name
    tool.__doc__ = spec.full_description
    tool.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        _signature_params(spec), return_annotation=dict[str, Any]
    )
    tool.__annotations__ = {"return": dict[str, Any]}
    return tool

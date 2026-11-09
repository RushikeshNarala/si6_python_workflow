"""Turn a small model's rough tool call into a correct one.

Everything here is driven by the tool's JSON schema (column names, parameter
names), so it keeps working when columns or tools are added or changed.
`prepare_arguments` is the single entry point.
"""

import calendar
import json
import re
from datetime import date, timedelta


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

def inline_refs(schema):
    """Replace $ref/$defs with the referenced schema (small models cannot follow refs)."""
    defs = schema.get("$defs", {}) if isinstance(schema, dict) else {}

    def walk(node):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                return walk(defs[ref.rsplit("/", 1)[-1]])
            return {key: walk(value) for key, value in node.items() if key != "$defs"}
        if isinstance(node, list):
            return [walk(item) for item in node]
        return node

    return walk(schema)


def simplify_schema(schema):
    """Make a JSON schema friendlier for small models (no titles, no nullable anyOf)."""
    return _simplify(inline_refs(schema))


def _simplify(schema):
    if isinstance(schema, list):
        return [_simplify(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "anyOf" in schema:
        options = [o for o in schema["anyOf"] if o.get("type") != "null"]
        if len(options) == 1:
            merged = {k: v for k, v in schema.items() if k not in ("anyOf", "default")}
            return _simplify({**options[0], **merged})
    return {
        key: _simplify(value)
        for key, value in schema.items()
        if key not in ("title", "default")
    }


def _base_type(prop):
    if "type" in prop:
        return prop["type"]
    for option in prop.get("anyOf", []):
        if option.get("type") not in (None, "null"):
            return option["type"]
    return None


def _item_schema(prop):
    if "items" in prop:
        return prop["items"]
    for option in prop.get("anyOf", []):
        if "items" in option:
            return option["items"]
    return {}


def schema_columns(schema):
    """Selectable columns advertised by the tool (the `columns` parameter's enum)."""
    prop = schema.get("properties", {}).get("columns", {})
    return list(_item_schema(prop).get("enum") or [])


# ---------------------------------------------------------------------------
# Argument cleanup
# ---------------------------------------------------------------------------

EMPTY_TEXT = {"", "null", "none", "n/a", "na", "undefined", "[]", "[null]", "[none]"}
NULL_OPS = {"is_null", "not_null"}
OP_SYNONYMS = {
    "=": "eq", "==": "eq", "equals": "eq", "equal": "eq", "is": "eq", "exact": "eq",
    "!=": "neq", "<>": "neq", "not": "neq", "not_equal": "neq",
    ">": "gt", ">=": "gte", "<": "lt", "<=": "lte",
    "like": "ilike", "includes": "contains", "has": "contains", "match": "contains",
    "isnull": "is_null", "null": "is_null", "empty": "is_null",
    "notnull": "not_null", "not_empty": "not_null",
}


def _is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in EMPTY_TEXT
    return isinstance(value, (list, dict)) and not value


def _clean_item(value):
    return value.strip(" []'\"") if isinstance(value, str) else value


def _coerce(value, prop):
    kind = _base_type(prop)
    if kind == "array":
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                value = parsed if isinstance(parsed, list) else [value]
            except json.JSONDecodeError:
                value = value.split(",")
        elif not isinstance(value, list):
            value = [value]
        item = _item_schema(prop)
        value = [_clean_item(v) for v in value]
        return [_coerce(v, item) for v in value if not _is_empty(v)]
    if kind == "integer" and isinstance(value, (str, float)) and not isinstance(value, bool):
        try:
            return int(float(value))
        except ValueError:
            return value
    if kind == "number" and isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return value
    if kind == "boolean" and isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    if kind == "string" and isinstance(value, list):
        return ", ".join(str(item) for item in value if not _is_empty(item))
    if kind == "string" and isinstance(value, str) and value.startswith("[") and value.endswith("]"):
        return value.strip(" []'\"")
    if kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


def _normalize_filters(value, columns):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if isinstance(value, dict):
        value = [value]
    by_lower = {column.lower(): column for column in columns}
    cleaned = []
    for item in value or []:
        if not isinstance(item, dict):
            continue
        raw_column = str(item.get("column") or item.get("field") or item.get("name") or "")
        column = by_lower.get(raw_column.strip().lower().replace(" ", "_"))
        if columns and not column:
            continue
        op = str(item.get("op") or item.get("operator") or "eq").strip().lower()
        op = OP_SYNONYMS.get(op, op)
        filter_value = item.get("value")
        if op not in NULL_OPS and _is_empty(filter_value):
            continue
        entry = {"column": column or raw_column, "op": op}
        if op not in NULL_OPS:
            entry["value"] = filter_value
        cleaned.append(entry)
    return cleaned


def normalize_arguments(schema, arguments):
    """Drop unknown/empty args and coerce the types small models often get wrong."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return {}
    properties = schema.get("properties", {})
    columns = schema_columns(schema)
    cleaned = {}
    for name, value in (arguments or {}).items():
        if name not in properties:
            continue
        if name == "filters":
            filters = _normalize_filters(value, columns)
            if filters:
                cleaned[name] = filters
            continue
        if _is_empty(value):
            continue
        value = _coerce(value, properties[name])
        if not _is_empty(value):
            cleaned[name] = value
    return cleaned


# ---------------------------------------------------------------------------
# Month ranges: "created in September 2026"
# ---------------------------------------------------------------------------

MONTH_NAMES = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
MONTH_ABBREVIATIONS = {name.lower(): number for number, name in enumerate(calendar.month_abbr) if name}
MONTH_ABBREVIATIONS["sept"] = 9
_MONTH_PATTERN = "|".join(sorted({*MONTH_NAMES, *MONTH_ABBREVIATIONS}, key=len, reverse=True))
MONTH_RE = re.compile(rf"\b({_MONTH_PATTERN})\b\.?(?:\s*,?\s*(\d{{4}}))?", re.IGNORECASE)
OPEN_RANGE_RE = re.compile(r"\b(after|before|since|until|till|between|older|newer)\b", re.IGNORECASE)


def month_bounds(year, month):
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return first, last


RELATIVE_DAYS_RE = re.compile(r"\b(?:last|past|previous)\s+(\d+)\s+(day|week|month)s?\b", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(?:in|during|for|of|year)\s+(\d{4})\b", re.IGNORECASE)


def _months_back(day, months):
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def resolve_date_range(question, today):
    """Return (first_day, last_day) for relative or named periods, else None.

    Handles today, yesterday, this/last week|month|year, last N days|weeks|months,
    'in 2026' and month names ('September 2026').
    """
    lowered = question.lower()

    relative = RELATIVE_DAYS_RE.search(lowered)
    if relative:
        amount, unit = int(relative.group(1)), relative.group(2)
        if unit == "month":
            return _months_back(today, amount), today
        return today - timedelta(days=amount * (7 if unit == "week" else 1)), today

    if re.search(r"\byesterday\b", lowered):
        yesterday = today - timedelta(days=1)
        return yesterday, yesterday
    if re.search(r"\btoday\b|\btoday's\b", lowered):
        return today, today
    if "this week" in lowered:
        monday = today - timedelta(days=today.weekday())
        return monday, monday + timedelta(days=6)
    if "last week" in lowered:
        monday = today - timedelta(days=today.weekday() + 7)
        return monday, monday + timedelta(days=6)
    if "this month" in lowered:
        return month_bounds(today.year, today.month)
    if "last month" in lowered:
        previous = today.replace(day=1) - timedelta(days=1)
        return month_bounds(previous.year, previous.month)
    if "this year" in lowered:
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if "last year" in lowered:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)

    for match in MONTH_RE.finditer(question):
        word, year = match.group(1).lower(), match.group(2)
        preceding = question[: match.start()].rstrip().lower()
        if word == "may" and not year and not preceding.endswith(("in", "during", "of", "for")):
            continue  # "may" is usually the verb
        if word in MONTH_NAMES:
            month = MONTH_NAMES[word]
        elif year:  # abbreviations like "mar" are only trusted with a year
            month = MONTH_ABBREVIATIONS[word]
        else:
            continue
        return month_bounds(int(year) if year else today.year, month)

    year_match = YEAR_RE.search(question)
    if year_match:
        year = int(year_match.group(1))
        return date(year, 1, 1), date(year, 12, 31)
    return None


def apply_month_range(schema, arguments, question, today=None):
    """Resolve dates in the question ourselves; the model does not know today's date."""
    if OPEN_RANGE_RE.search(question):
        return arguments
    prefix = "lead_creation_date" if "lead creation date" in question.lower() else "created"
    properties = schema.get("properties", {})
    if f"{prefix}_from" not in properties or f"{prefix}_to" not in properties:
        return arguments
    bounds = resolve_date_range(question, today or date.today())
    if not bounds:
        return arguments
    # drop the model's guesses for any other date column (they would be ANDed with ours)
    cleaned = {
        key: value
        for key, value in arguments.items()
        if not key.endswith(("_from", "_to")) or key.startswith(prefix)
    }
    return {
        **cleaned,
        f"{prefix}_from": bounds[0].isoformat(),
        f"{prefix}_to": bounds[1].isoformat(),
    }


# ---------------------------------------------------------------------------
# Column mentions: "country India", "lead_state = 30", "source wise"
# ---------------------------------------------------------------------------

# Everyday words people use for CRM columns. Only used when the column exists.
COLUMN_SYNONYMS = {
    "area": "lead_city", "areas": "lead_city", "location": "lead_city", "locations": "lead_city",
    "channel": "subsource", "channels": "subsource",
    "agency": "lead_provider", "agencies": "lead_provider", "provider": "lead_provider",
    "program": "program_interested", "programs": "program_interested",
    "course": "program_interested", "courses": "program_interested",
    "campaign": "campaign_name", "campaigns": "campaign_name",
    "entity": "entity_id", "entities": "entity_id",
    "agent": "current_agent_id", "agents": "current_agent_id",
    "phone": "mobile_number", "mobile": "mobile_number",
}


def _plural(word):
    return word[:-1] + "ies" if word.endswith("y") else word + "s"


def column_phrases(columns):
    """phrase -> column, e.g. {'lead country': 'lead_country', 'country': 'lead_country', ...}."""
    phrases = {}
    for column in columns:
        names = {column.replace("_", " ")}
        if column.startswith("lead_"):
            names.add(column[len("lead_"):].replace("_", " "))
        for name in names:
            phrases.setdefault(name, column)
            phrases.setdefault(_plural(name), column)
    for phrase, column in COLUMN_SYNONYMS.items():
        if column in columns:
            phrases.setdefault(phrase, column)
    return phrases


def _phrase_regex(phrases):
    ordered = sorted(phrases, key=len, reverse=True)
    body = "|".join(re.escape(p).replace(r"\ ", r"[\s_]+") for p in ordered)
    return re.compile(rf"(?<![\w])({body})(?![\w])", re.IGNORECASE)


VALUE_AFTER_RE = re.compile(
    r"\s*(?:(?:is|are|equals?|equal\s+to|=|:|as|named|called|of)\s*)?"
    r"(?P<value>\"[^\"]+\"|'[^']+'|[\w@.&+\-/]+(?:\s+[\w@.&+\-/]+){0,2}?)"
    r"(?=\s+(?:and|or|in|for|with|from|that|whose|who|where|during|between|after|before|"
    r"created|having|sorted|order|limit|group|on|at|to|count|total|only|please|also|too)\b"
    r"|\s*[,;.?!]\s|\s*[,;.?!]?$)",
    re.IGNORECASE,
)
NULL_AFTER_RE = re.compile(
    r"\s*(?:is|are|=|:)?\s*(?P<neg>not\s+|isn'?t\s+)?(?:null|empty|blank|missing)\b", re.IGNORECASE
)
NULL_BEFORE_RE = re.compile(r"\b(?:no|without|missing|blank|empty)\s+$", re.IGNORECASE)
NOT_A_VALUE = {
    "wise", "by", "they", "them", "it", "and", "or", "in", "for", "of", "the", "is", "from", "came",
    "to", "with", "as", "per", "each", "which", "what", "that", "this", "are", "was", "were",
    "on", "at", "a", "an", "count", "total", "where", "do", "does", "did", "has", "have", "who",
    "whose", "any", "all", "not", "no", "null", "empty", "blank", "missing",
    "analytics", "analytic", "analysis", "compare", "comparison", "ranking", "performance",
    "report", "summary", "giving", "gives", "more", "most", "best", "top",
}
NUMBER_RE = re.compile(r"-?\d+(\.\d+)?")


def find_mentions(question, columns):
    """[(column, start, end)] for every column named in the question, in order."""
    phrases = column_phrases(columns)
    if not phrases:
        return []
    mentions = []
    for match in _phrase_regex(phrases).finditer(question):
        key = re.sub(r"[\s_]+", " ", match.group(1).lower())
        mentions.append((phrases[key], match.start(), match.end()))
    return mentions


def mention_value(question, end, phrase_words):
    """The value written right after a column mention ('source Google' -> 'Google'), else None."""
    match = VALUE_AFTER_RE.match(question, end)
    if not match:
        return None
    value = match.group("value").strip("\"'").strip()
    first_word = value.split()[0].lower() if value else ""
    if not value or first_word in NOT_A_VALUE or value.lower() in phrase_words:
        return None
    return value


def _all_phrase_words(columns):
    words = set()
    for phrase in column_phrases(columns):
        words.add(phrase)
        words.update(phrase.split())
    return words


def _null_op(question, start, end):
    """'campus is null' / 'email is not empty' / 'with no email' -> is_null / not_null."""
    after = NULL_AFTER_RE.match(question, end)
    if after:
        return "not_null" if after.group("neg") else "is_null"
    if NULL_BEFORE_RE.search(question[:start]):
        return "is_null"
    return None


def _move_filters_to_parameters(schema, arguments):
    """A generic filter on a column that has a dedicated parameter belongs in that parameter."""
    properties = schema.get("properties", {})
    result = dict(arguments)
    kept = []
    for item in result.get("filters") or []:
        column, op, value = item.get("column"), item.get("op"), item.get("value")
        dedicated = column in properties and column not in ("columns", "filters", "group_by")
        scalar_ok = op in ("eq", "contains", "ilike", "like") and isinstance(value, (str, int, float))
        list_ok = op == "in" and isinstance(value, list)
        if dedicated and column not in result and (scalar_ok or list_ok):
            result[column] = value
        else:
            kept.append(item)
    if kept:
        result["filters"] = kept
    else:
        result.pop("filters", None)
    return result


def apply_value_hints(schema, arguments, question):
    """'country India' / 'from source Google' -> a filter, even if the model forgot or misplaced it."""
    columns = schema_columns(schema)
    properties = schema.get("properties", {})
    if not columns:
        return arguments

    result = _move_filters_to_parameters(schema, arguments)
    filters = list(result.get("filters") or [])
    used = {item.get("column") for item in filters if isinstance(item, dict)}
    words = _all_phrase_words(columns)

    for column, start, end in find_mentions(question, columns):
        if column in used:
            continue
        null_op = _null_op(question, start, end)
        if null_op:
            if "filters" in properties:
                filters.append({"column": column, "op": null_op})
                used.add(column)
            continue
        value = mention_value(question, end, words)
        if value is None:
            continue
        if column in properties:  # a dedicated parameter exists for this column
            if column in result:
                continue
            target = column
        elif "filters" in properties:
            target = None
        else:
            continue
        for key, current in list(result.items()):  # the model put the value in the wrong place
            if (
                key not in (target, "filters")
                and isinstance(current, str)
                and current.strip().lower() == value.lower()
            ):
                del result[key]
        if target:
            result[target] = value
        else:
            op = "eq" if NUMBER_RE.fullmatch(value) else "contains"
            filters.append({"column": column, "op": op, "value": value})
            used.add(column)

    if filters:
        result["filters"] = filters
    return result


# ---------------------------------------------------------------------------
# Breakdowns: "area wise", "by status", "which source they came from"
# ---------------------------------------------------------------------------

BREAKDOWN_RE = re.compile(
    r"\b(wise|breakdown|break\s+down|distribution|split|by|per|which|what|each|"
    r"analytics?|analysis|compare|comparison|ranking|rank|best|most|more|top)\b",
    re.IGNORECASE,
)
STRONG_BREAKDOWN_RE = re.compile(
    r"\b(wise|breakdown|break\s+down|distribution|split|by|per|each|"
    r"analytics?|analysis|compare|comparison|ranking|rank|best|most|more|top)\b",
    re.IGNORECASE,
)
TOP_N_RE = re.compile(r"\btop\s+(\d+)\b", re.IGNORECASE)
GROUP_MODE_DROPPED = ("include_total", "limit", "offset", "order_by", "descending", "columns")


def apply_group_hint(schema, arguments, question):
    """Turn breakdown wording into group_by, fixing common model slips."""
    allowed = _item_schema(schema.get("properties", {}).get("group_by", {})).get("enum") or []
    if not allowed:
        return arguments
    if not BREAKDOWN_RE.search(question):
        # No breakdown wording: a group_by from the model is a hallucination.
        return {k: v for k, v in arguments.items() if k != "group_by"}

    strong = bool(STRONG_BREAKDOWN_RE.search(question))
    filtered = {item.get("column") for item in arguments.get("filters", []) if isinstance(item, dict)}
    words = _all_phrase_words(allowed)
    columns = []
    for column, _, end in find_mentions(question, allowed):
        if mention_value(question, end, words) is not None:
            continue  # "source Google" is a filter, not a breakdown
        # "which leads came from city X" is a filter, not a breakdown
        if column in columns or (not strong and (column in arguments or column in filtered)):
            continue
        columns.append(column)
    columns = columns[:2]
    if not columns:
        return arguments

    result = {
        key: value
        for key, value in arguments.items()
        if key not in GROUP_MODE_DROPPED and key not in columns
    }
    result["group_by"] = columns
    top = TOP_N_RE.search(question)
    if top:
        result["limit"] = int(top.group(1))
    return result


# ---------------------------------------------------------------------------
# Counts: "how many ..."
# ---------------------------------------------------------------------------

COUNT_RE = re.compile(r"\b(how\s+many|count|total|number\s+of)\b", re.IGNORECASE)
ONE_RECORD_RE = re.compile(r"\b(one|1|single|latest|last|first|newest|oldest|a\s+lead)\b", re.IGNORECASE)


def apply_count_hint(schema, arguments, question):
    """include_total/limit=1 is only for "how many" questions; the model mixes them up."""
    if "include_total" not in schema.get("properties", {}):
        return arguments
    result = dict(arguments)
    if COUNT_RE.search(question):
        result["include_total"] = True
        result.pop("order_by", None)
        result.pop("descending", None)
        if "group_by" not in result:
            result["limit"] = 1
        return result
    result.pop("include_total", None)
    if result.get("limit") == 1 and not ONE_RECORD_RE.search(question):
        del result["limit"]  # the model defaults to 1; a listing question should not
    return result


# ---------------------------------------------------------------------------
# Requested columns: "show leads with their mobile number and campus"
# ---------------------------------------------------------------------------

LISTING_CUE_RE = re.compile(r"\b(with|their|including|show|list|display|give|get|fetch|find)\b", re.IGNORECASE)


def apply_column_hint(schema, arguments, question):
    """Columns named in a listing question (and not used as filters) are the ones to return."""
    columns = schema_columns(schema)
    if (
        not columns
        or "group_by" in arguments
        or arguments.get("include_total")
        or COUNT_RE.search(question)
        or not LISTING_CUE_RE.search(question)
    ):
        return arguments

    words = _all_phrase_words(columns)
    wanted = []
    for column, start, end in find_mentions(question, columns):
        if (
            column in wanted
            or mention_value(question, end, words) is not None
            or _null_op(question, start, end)
        ):
            continue
        wanted.append(column)
    if not wanted:
        return arguments
    return {**arguments, "columns": wanted}


# ---------------------------------------------------------------------------
# Hallucination guard: filter values must come from the question
# ---------------------------------------------------------------------------

NON_FILTER_ARGUMENTS = {
    "columns", "group_by", "order_by", "descending", "limit", "offset", "include_total", "filters",
}


def _grounded(value, question_lower):
    if isinstance(value, (list, tuple)):
        return all(_grounded(item, question_lower) for item in value)
    if isinstance(value, bool):
        return True
    return str(value).strip().lower() in question_lower


def drop_ungrounded(schema, arguments, question):
    """Small models invent filters ('academic_year': '2026-27'); keep only values the user wrote."""
    lowered = question.lower()
    properties = schema.get("properties", {})
    result = {}
    for name, value in arguments.items():
        if name == "filters":
            kept = [
                item for item in value
                if item.get("op") in NULL_OPS or _grounded(item.get("value"), lowered)
            ]
            if kept:
                result[name] = kept
            continue
        prop = properties.get(name, {})
        kind = _base_type(prop)
        item_kind = _base_type(_item_schema(prop)) if kind == "array" else kind
        is_range = name.endswith(("_from", "_to"))
        if (
            name not in NON_FILTER_ARGUMENTS
            and not is_range
            and item_kind in ("string", "integer", "number")
            and not _grounded(value, lowered)
        ):
            continue
        result[name] = value
    return result


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def prepare_arguments(schema, raw_arguments, question, today=None):
    arguments = normalize_arguments(schema, raw_arguments)
    arguments = drop_ungrounded(schema, arguments, question)
    arguments = apply_month_range(schema, arguments, question, today)
    arguments = apply_value_hints(schema, arguments, question)
    arguments = apply_count_hint(schema, arguments, question)
    arguments = apply_group_hint(schema, arguments, question)
    arguments = apply_column_hint(schema, arguments, question)
    return normalize_arguments(schema, arguments)

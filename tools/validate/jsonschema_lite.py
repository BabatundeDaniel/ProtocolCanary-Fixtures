#!/usr/bin/env python3
"""A small JSON Schema validator using only the standard library.

This repository's CI runs on a bare interpreter with no third-party installs,
so the schemas under ``schemas/`` cannot be checked with the ``jsonschema``
package. This module implements the subset of JSON Schema those schemas use,
which is enough to validate a document against them for real instead of
mirroring them with hand-written predicates.

It is deliberately strict about what it does not know. A schema that uses a
keyword outside ``SUPPORTED_KEYWORDS`` raises :class:`SchemaError` instead of
being skipped, because silently ignoring a keyword would let an invalid
document pass. To use a new keyword, implement it here and add a test.

Supported: ``type``, ``enum``, ``const``, ``required``, ``properties``,
``patternProperties``, ``additionalProperties``, ``items``, ``minItems``,
``maxItems``, ``uniqueItems``, ``minLength``, ``maxLength``, ``pattern``,
``minimum``, ``maximum``, ``minProperties``, ``allOf``, ``anyOf``, ``if`` /
``then`` / ``else``, ``format`` and local ``$ref`` pointers.
Annotation keywords (``$schema``, ``$id``, ``$comment``, ``title``,
``description``, ``examples``, ``default``) are ignored.

``if`` / ``then`` / ``else`` follow Draft 2020-12: the ``if`` schema is only
a test, so its own failures are never reported; ``then`` applies when the
value passes it and ``else`` when it does not. ``then`` and ``else`` without
an ``if`` have no effect.

``format`` is asserted, not treated as an annotation: a string that is not a
valid instance of the format is an error. Only ``date-time`` (RFC 3339
section 5.6) is implemented; any other format raises :class:`SchemaError`,
like any other keyword this module does not know. Values that are not strings
are not checked, as the specification says.

``pattern`` and ``patternProperties`` keep ECMA-262 semantics: ``$`` matches
only at the end of the input, not before a trailing newline as Python's
``re`` would allow (see :func:`_ecma_pattern`). Patterns are searched for,
not required to match the whole value.

Usage:
    from jsonschema_lite import validate
    errors = validate(document, schema)   # [] when the document conforms
"""

from __future__ import annotations

import calendar
import math
import re
from functools import lru_cache
from typing import Any

# ``$defs``/``definitions`` only hold reusable sub-schemas; they are validated
# when something ``$ref``s them, so they are not applied on their own.
ANNOTATION_KEYWORDS = frozenset(
    {
        "$schema",
        "$id",
        "$comment",
        "title",
        "description",
        "examples",
        "default",
        "$defs",
        "definitions",
    }
)
SUPPORTED_KEYWORDS = frozenset(
    {
        "type",
        "enum",
        "const",
        "required",
        "properties",
        "patternProperties",
        "additionalProperties",
        "items",
        "minItems",
        "maxItems",
        "uniqueItems",
        "minLength",
        "maxLength",
        "pattern",
        "minimum",
        "maximum",
        "minProperties",
        "allOf",
        "anyOf",
        "if",
        "then",
        "else",
        "format",
        "$ref",
    }
)
SUPPORTED_FORMATS = frozenset({"date-time"})
_JSON_TYPES = ("string", "integer", "number", "boolean", "object", "array", "null")


class SchemaError(ValueError):
    """The schema itself uses something this validator does not implement."""


def _ecma_pattern(pattern: str) -> str:
    r"""Return ``pattern`` with every anchor ``$`` rewritten as ``\Z``.

    JSON Schema patterns follow ECMA-262, where ``$`` matches only at the
    end of the input, but Python's ``$`` also matches just before a trailing
    newline, so an anchored pattern would wrongly accept a value that ends
    in ``\n``. ``\Z`` is exactly the end of the string, so translating the
    anchor keeps the rest of the pattern interpreted as before. An escaped
    ``\$`` and a ``$`` inside a character class are literals in both and
    are left untouched.
    """
    translated: list[str] = []
    index = 0
    in_class = False
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            translated.append(pattern[index : index + 2])  # keep the escape pair
            index += 2
        elif in_class:
            translated.append(char)  # a literal $ in a class is left alone
            if char == "]":
                in_class = False
            index += 1
        elif char == "[":
            in_class = True
            translated.append(char)
            index += 1
            if index < len(pattern) and pattern[index] == "^":
                translated.append("^")  # negated class
                index += 1
            if index < len(pattern) and pattern[index] == "]":
                translated.append("]")  # a leading ] is a literal, not the end
                index += 1
        elif char == "$":
            translated.append("\\Z")
            index += 1
        else:
            translated.append(char)
            index += 1
    return "".join(translated)


@lru_cache(maxsize=512)
def _compiled_pattern(pattern: str):
    return re.compile(_ecma_pattern(pattern))


def _compile_pattern(pattern: str, path: str):
    try:
        return _compiled_pattern(pattern)
    except re.error as error:
        raise SchemaError(
            f"{_where(path)}: pattern {pattern!r} is unsupported or is not a valid "
            f"regular expression: {error}"
        ) from None


# RFC 3339 section 5.6 ``date-time``: full-date "T" partial-time time-offset.
# The "T" and "Z" may be lowercase (RFC 3339 section 5.6, NOTE). The ranges of
# the month, hour, minute and offset are in the pattern; the day of the month
# and the leap second are checked in :func:`_is_date_time`.
_DATE_TIME = re.compile(
    r"(?P<year>[0-9]{4})-(?P<month>0[1-9]|1[0-2])-(?P<day>[0-9]{2})"
    r"[Tt]"
    r"(?P<hour>[01][0-9]|2[0-3]):(?P<minute>[0-5][0-9]):(?P<second>[0-5][0-9]|60)"
    r"(?:\.[0-9]+)?"
    r"(?:[Zz]|(?P<sign>[+-])(?P<off_hour>[01][0-9]|2[0-3]):(?P<off_minute>[0-5][0-9]))",
    re.ASCII,
)


def _is_date_time(value: str) -> bool:
    """True when ``value`` is an RFC 3339 ``date-time``.

    The day must exist in its month, leap years included. A leap second
    (second 60) is only valid at 23:59:60 UTC, so its local time is first
    moved to UTC with the offset.
    """
    match = _DATE_TIME.fullmatch(value)
    if match is None:
        return False
    year, month, day = (int(match[name]) for name in ("year", "month", "day"))
    if not 1 <= day <= calendar.monthrange(year, month)[1]:
        return False
    if match["second"] != "60":
        return True
    minutes = int(match["hour"]) * 60 + int(match["minute"])
    if match["sign"] is not None:
        offset = int(match["off_hour"]) * 60 + int(match["off_minute"])
        minutes += -offset if match["sign"] == "+" else offset
    return minutes % (24 * 60) == 23 * 60 + 59


_FORMAT_CHECKS = {"date-time": _is_date_time}


def _is_type(value: Any, name: str) -> bool:
    if name == "string":
        return isinstance(value, str)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "null":
        return value is None
    raise SchemaError(f"unknown JSON type {name!r} in schema")


def _type_name(value: Any) -> str:
    for name in ("null", "boolean", "integer", "number", "string", "array", "object"):
        if _is_type(value, name):
            return name
    return type(value).__name__


def _resolve(ref: Any, root: dict, schema_path: str = "$") -> Any:
    where = _where(schema_path)
    if not isinstance(ref, str):
        raise SchemaError(f"$ref must be a string at {where}, got {ref!r}")
    if not ref.startswith("#"):
        raise SchemaError(f"only local $ref pointers are supported at {where}, got {ref!r}")
    if ref == "#":
        return root
    if not ref.startswith("#/"):
        raise SchemaError(f"$ref {ref!r} is not a valid JSON Pointer at {where}")
    node: Any = root
    # Split after the leading slash and keep empty segments: a pointer such as
    # ``#/`` names the empty-string member, not the root, and ``#/a/`` names
    # ``a`` followed by the empty-string member.
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict):
            if part not in node:
                raise SchemaError(f"$ref {ref!r} does not resolve at {where}")
            node = node[part]
        elif isinstance(node, list):
            if not part.isdigit() or (part != "0" and part.startswith("0")):
                raise SchemaError(f"$ref {ref!r} does not resolve at {where}")
            index = int(part)
            if index >= len(node):
                raise SchemaError(f"$ref {ref!r} does not resolve at {where}")
            node = node[index]
        else:
            raise SchemaError(f"$ref {ref!r} does not resolve at {where}")
    return node


def _where(path: str) -> str:
    return path or "$"


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_keyword_values(schema: dict, schema_path: str) -> None:
    """Reject malformed keyword values with the schema path in the error."""
    where = _where(schema_path)

    def keyword_path(keyword: str) -> str:
        return f"{where}.{keyword}"

    if "type" in schema:
        wanted = schema["type"]
        names = wanted if isinstance(wanted, list) else [wanted]
        if not isinstance(wanted, (str, list)) or not names:
            raise SchemaError(
                f"type must be a string or a non-empty list of strings at "
                f"{keyword_path('type')}, got {wanted!r}"
            )
        for name in names:
            if not isinstance(name, str):
                raise SchemaError(
                    f"type names must be strings at {keyword_path('type')}, got {name!r}"
                )
            if name not in _JSON_TYPES:
                raise SchemaError(f"unknown JSON type {name!r} at {keyword_path('type')}")

    if "pattern" in schema and not isinstance(schema["pattern"], str):
        raise SchemaError(
            f"pattern must be a string at {keyword_path('pattern')}, got {schema['pattern']!r}"
        )

    for keyword in ("properties", "patternProperties"):
        if keyword in schema:
            mapping = schema[keyword]
            if not isinstance(mapping, dict):
                raise SchemaError(
                    f"{keyword} must be an object at {keyword_path(keyword)}, got {mapping!r}"
                )
            for key in mapping:
                if not isinstance(key, str):
                    raise SchemaError(
                        f"{keyword} keys must be strings at {keyword_path(keyword)}, got {key!r}"
                    )

    if "required" in schema:
        required = schema["required"]
        if not isinstance(required, list) or any(not isinstance(name, str) for name in required):
            raise SchemaError(
                f"required must be a list of strings at {keyword_path('required')}, "
                f"got {required!r}"
            )

    if "enum" in schema and not isinstance(schema["enum"], list):
        raise SchemaError(f"enum must be a list at {keyword_path('enum')}, got {schema['enum']!r}")

    for keyword in (
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minProperties",
    ):
        if keyword in schema:
            bound = schema[keyword]
            if not _is_integer(bound) or bound < 0:
                raise SchemaError(
                    f"{keyword} must be a non-negative integer at "
                    f"{keyword_path(keyword)}, got {bound!r}"
                )

    for keyword in ("minimum", "maximum"):
        if keyword in schema:
            bound = schema[keyword]
            if not _is_finite_number(bound):
                raise SchemaError(
                    f"{keyword} must be a finite number at {keyword_path(keyword)}, got {bound!r}"
                )

    if "uniqueItems" in schema and not isinstance(schema["uniqueItems"], bool):
        raise SchemaError(
            f"uniqueItems must be a boolean at {keyword_path('uniqueItems')}, "
            f"got {schema['uniqueItems']!r}"
        )

    for keyword in ("items", "additionalProperties"):
        if keyword in schema and not isinstance(schema[keyword], (dict, bool)):
            raise SchemaError(
                f"a schema must be an object or a boolean at {keyword_path(keyword)}, "
                f"got {schema[keyword]!r}"
            )


def _check(
    value: Any,
    schema: Any,
    root: dict,
    path: str,
    errors: list[str],
    schema_path: str = "$",
    ref_stack: tuple[str, ...] = (),
) -> None:
    if schema is True:
        return
    if schema is False:
        errors.append(f"{_where(path)}: no value is allowed here")
        return
    if not isinstance(schema, dict):
        raise SchemaError(
            f"a schema must be an object or a boolean at {_where(schema_path)}, got {schema!r}"
        )

    unknown = set(schema) - SUPPORTED_KEYWORDS - ANNOTATION_KEYWORDS
    if unknown:
        raise SchemaError(
            f"unsupported schema keyword(s) {sorted(unknown)} at {_where(schema_path)}; "
            "implement them in tools/validate/jsonschema_lite.py before using them"
        )

    _validate_keyword_values(schema, schema_path)

    if "pattern" in schema:
        _compile_pattern(schema["pattern"], path)
    if "format" in schema and (
        not isinstance(schema["format"], str) or schema["format"] not in SUPPORTED_FORMATS
    ):
        raise SchemaError(
            f"unsupported format {schema['format']!r} at {_where(schema_path)}; "
            f"jsonschema_lite implements {sorted(SUPPORTED_FORMATS)}"
        )
    for pattern in schema.get("patternProperties", {}):
        _compile_pattern(pattern, path)

    if "$ref" in schema:
        ref = schema["$ref"]
        if not isinstance(ref, str):
            raise SchemaError(f"$ref must be a string at {_where(schema_path)}.$ref, got {ref!r}")
        if ref in ref_stack:
            chain = " -> ".join((*ref_stack, ref))
            raise SchemaError(f"$ref cycle detected at {_where(schema_path)}: {chain}")
        resolved = _resolve(ref, root, schema_path)
        _check(
            value,
            resolved,
            root,
            path,
            errors,
            schema_path,
            (*ref_stack, ref),
        )

    if "type" in schema:
        wanted = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, name) for name in wanted):
            errors.append(
                f"{_where(path)}: expected {' or '.join(wanted)}, got {_type_name(value)}"
            )
            # Type-specific keywords below are guarded by the value's type.
            # Continue so composition and other sibling keywords still apply.

    if "const" in schema and not (
        value == schema["const"] and _type_name(value) == _type_name(schema["const"])
    ):
        errors.append(f"{_where(path)}: must equal {schema['const']!r}, got {value!r}")

    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{_where(path)}: {value!r} is not one of {schema['enum']!r}")

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(
                f"{_where(path)}: {value!r} is shorter than {schema['minLength']} character(s)"
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(
                f"{_where(path)}: is {len(value)} characters, more than {schema['maxLength']}"
            )
        if "pattern" in schema and not _compile_pattern(schema["pattern"], path).search(value):
            errors.append(
                f"{_where(path)}: {value!r} does not match pattern {schema['pattern']!r}"
            )
        if "format" in schema and not _FORMAT_CHECKS[schema["format"]](value):
            errors.append(f"{_where(path)}: {value!r} is not a valid {schema['format']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{_where(path)}: {value!r} is less than {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{_where(path)}: {value!r} is greater than {schema['maximum']}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(
                f"{_where(path)}: has {len(value)} item(s), fewer than {schema['minItems']}"
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(
                f"{_where(path)}: has {len(value)} item(s), more than {schema['maxItems']}"
            )
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in value:
                if item in seen:
                    errors.append(f"{_where(path)}: items must be unique, {item!r} repeats")
                    break
                seen.append(item)
        if "items" in schema:
            for index, item in enumerate(value):
                _check(
                    item, schema["items"], root, f"{path}[{index}]", errors, f"{schema_path}.items"
                )

    if isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errors.append(
                f"{_where(path)}: has {len(value)} propert(ies), fewer than "
                f"{schema['minProperties']}"
            )
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{_where(path)}: missing required property {name!r}")
        properties = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        for name, member in value.items():
            child = f"{path}.{name}" if path else f"$.{name}"
            matched = False
            if name in properties:
                matched = True
                _check(
                    member,
                    properties[name],
                    root,
                    child,
                    errors,
                    f"{schema_path}.properties.{name}",
                )
            for pattern, sub in patterns.items():
                if _compile_pattern(pattern, path).search(name):
                    matched = True
                    _check(
                        member,
                        sub,
                        root,
                        child,
                        errors,
                        f"{schema_path}.patternProperties.{pattern}",
                    )
            if not matched and "additionalProperties" in schema:
                extra = schema["additionalProperties"]
                if extra is False:
                    errors.append(f"{_where(path)}: unexpected property {name!r}")
                elif extra is not True:
                    _check(
                        member, extra, root, child, errors, f"{schema_path}.additionalProperties"
                    )

    if "allOf" in schema:
        subschemas = schema["allOf"]
        all_of_path = f"{schema_path}.allOf"
        if not isinstance(subschemas, list) or not subschemas:
            raise SchemaError(f"allOf must be a non-empty list at {_where(all_of_path)}")
        for index, subschema in enumerate(subschemas):
            sub_path = f"{all_of_path}[{index}]"
            if not isinstance(subschema, (dict, bool)):
                raise SchemaError(
                    f"allOf entries must be schemas (objects or booleans) at "
                    f"{_where(sub_path)}, got {subschema!r}"
                )
            _check(value, subschema, root, path, errors, sub_path, ref_stack)

    if "anyOf" in schema:
        alternatives = _subschema_list(schema["anyOf"], f"{schema_path}.anyOf", "anyOf")
        failures: list[str] = []
        for index, alternative in enumerate(alternatives):
            branch: list[str] = []
            _check(
                value,
                alternative,
                root,
                path,
                branch,
                f"{schema_path}.anyOf[{index}]",
                ref_stack,
            )
            if not branch:
                break
            failures.append(branch[0])
        else:
            errors.append(
                f"{_where(path)}: does not match any of the {len(alternatives)} anyOf "
                f"alternative(s); the first fails with: {failures[0]}"
            )

    if "if" in schema:
        condition = _subschema(schema["if"], f"{schema_path}.if")
        # The if schema is only a test: its errors go to a scratch list and
        # are never reported themselves.
        probe: list[str] = []
        _check(value, condition, root, path, probe, f"{schema_path}.if", ref_stack)
        branch_name = "then" if not probe else "else"
        if branch_name in schema:
            branch_path = f"{schema_path}.{branch_name}"
            _check(
                value,
                _subschema(schema[branch_name], branch_path),
                root,
                path,
                errors,
                branch_path,
                ref_stack,
            )


def _subschema(candidate: Any, schema_path: str) -> Any:
    """``candidate`` when it is a schema (an object or a boolean)."""
    if not isinstance(candidate, (dict, bool)):
        raise SchemaError(
            f"a schema must be an object or a boolean at {_where(schema_path)}, got {candidate!r}"
        )
    return candidate


def _subschema_list(candidates: Any, schema_path: str, keyword: str) -> list[Any]:
    """``candidates`` when it is a non-empty list of schemas."""
    if not isinstance(candidates, list) or not candidates:
        raise SchemaError(f"{keyword} must be a non-empty list at {_where(schema_path)}")
    for index, candidate in enumerate(candidates):
        _subschema(candidate, f"{schema_path}[{index}]")
    return candidates


def validate(document: Any, schema: dict) -> list[str]:
    """Return one message per violation; an empty list means ``document`` conforms."""
    errors: list[str] = []
    _check(document, schema, schema, "", errors)
    return errors

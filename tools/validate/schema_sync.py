#!/usr/bin/env python3
"""Checks that the fixture and registry schemas stay in sync with validate.py.

``schemas/fixture-v1.schema.json`` is this repository's editor-facing mirror
of the fixture contract described in ``CONTRIBUTING.md``. Nothing consumes it
at run time, so without an explicit check a rule change in
``tools/validate/validate.py`` -- for example adding a new XDR type or RPC
method -- could land without a matching schema update, silently leaving the
schema stale for anyone relying on editor-side validation.

``schemas/registry-v1.schema.json`` repeats two of those vocabularies for each
registry entry -- its ``surface`` enum and its ``requiredCapabilities`` enum --
so the same check covers them too.

This tool closes that gap using only the Python standard library: there is no
third-party JSON Schema engine in this repository's dependency set. It loads
both schemas and compares their declared enums and required-field lists
against the corresponding constants in ``tools/validate/validate.py``. Any
disagreement is reported as an error and exits non-zero, so drift fails CI
(via ``tests/test_validate.py``, which runs this check against the shipped
schemas).

It does not execute fixtures, contact the network, or validate fixture files
end to end -- that remains ``tools/validate/validate.py``'s job.

Usage:
    python3 tools/validate/schema_sync.py          # run the drift check
    python3 tools/validate/schema_sync.py --help    # print usage and exit 0

Arguments are parsed with argparse: ``--help`` prints usage and exits 0, and
any other argument prints usage to stderr and exits 2, so a misspelt flag can
never be mistaken for a successful check.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
VALIDATE_PATH = REPO_ROOT / "tools" / "validate" / "validate.py"
SCHEMA_PATH = REPO_ROOT / "schemas" / "fixture-v1.schema.json"
REGISTRY_SCHEMA_PATH = REPO_ROOT / "schemas" / "registry-v1.schema.json"
FIXTURE_SCHEMA_NAME = "schemas/fixture-v1.schema.json"
REGISTRY_SCHEMA_NAME = "schemas/registry-v1.schema.json"


def load_validator(path: Path = VALIDATE_PATH):
    """Import tools/validate/validate.py as a standalone module."""
    spec = importlib.util.spec_from_file_location("validate", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["validate"] = module
    spec.loader.exec_module(module)
    return module


def load_schema(path: Path | None = None) -> dict:
    """Load the fixture JSON Schema as a plain dict."""
    schema_path = SCHEMA_PATH if path is None else path
    return json.loads(schema_path.read_text(encoding="utf-8"))


def load_registry_schema(path: Path | None = None) -> dict:
    """Load the registry JSON Schema as a plain dict."""
    schema_path = REGISTRY_SCHEMA_PATH if path is None else path
    return json.loads(schema_path.read_text(encoding="utf-8"))


def surface_block(schema: dict, surface: str) -> dict | None:
    """Return the ``then`` block of the schema's ``allOf`` entry for ``surface``.

    ``schemas/fixture-v1.schema.json`` selects each surface's body rules with
    an ``if``/``then`` block keyed on the ``surface`` constant. Returns
    ``None`` when no block declares ``surface``.
    """
    for block in schema.get("allOf", []):
        condition = block.get("if", {}).get("properties", {}).get("surface", {})
        if condition.get("const") == surface:
            return block.get("then", {})
    return None


def _get(node, *keys):
    """Walk nested dict ``keys``, returning ``None`` at the first miss."""
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _enum_values(node) -> list:
    value = node.get("enum") if isinstance(node, dict) else None
    return value if isinstance(value, list) else []


def _required_fields(node) -> list:
    value = node.get("required") if isinstance(node, dict) else None
    return value if isinstance(value, list) else []


def _conditional_blocks(node) -> list[tuple[dict, dict]]:
    """Return every ``(if, then)`` pair in ``node`` and its ``allOf`` entries."""
    if not isinstance(node, dict):
        return []
    blocks: list[tuple[dict, dict]] = []
    direct_if = node.get("if")
    direct_then = node.get("then")
    if isinstance(direct_if, dict) and isinstance(direct_then, dict):
        blocks.append((direct_if, direct_then))
    all_of = node.get("allOf")
    if isinstance(all_of, list):
        for entry in all_of:
            if not isinstance(entry, dict):
                continue
            inner_if = entry.get("if")
            inner_then = entry.get("then")
            if isinstance(inner_if, dict) and isinstance(inner_then, dict):
                blocks.append((inner_if, inner_then))
    return blocks


def _compare(
    label: str, expected, actual, errors: list[str], schema_name: str = FIXTURE_SCHEMA_NAME
) -> None:
    """Record an error when the schema's ``actual`` set differs from ``expected``."""
    expected_set, actual_set = set(expected), set(actual)
    if expected_set == actual_set:
        return
    details = []
    missing = sorted(expected_set - actual_set)
    extra = sorted(actual_set - expected_set)
    if missing:
        details.append(f"schema is missing {missing}")
    if extra:
        details.append(f"schema lists unsupported {extra}")
    errors.append(
        f"{label}: tools/validate/validate.py and {schema_name} disagree ({'; '.join(details)})"
    )


def check_sync(schema: dict, validator) -> list[str]:
    """Return one message per schema/validator disagreement (empty when in sync)."""
    errors: list[str] = []
    properties = schema.get("properties", {})

    _compare(
        "top-level required fields",
        validator.COMMON_REQUIRED_FIELDS,
        _required_fields(schema),
        errors,
    )
    _compare(
        "surface enum",
        validator.SURFACES,
        _enum_values(_get(properties, "surface")),
        errors,
    )
    _compare(
        "required_capabilities enum",
        validator.CAPABILITIES,
        _enum_values(_get(properties, "required_capabilities", "items")),
        errors,
    )

    expected_pattern = f"^({validator.SOURCE_REFERENCE_PATTERN})$"
    actual_pattern = _get(properties, "source_reference", "pattern")
    if actual_pattern != expected_pattern:
        errors.append(
            "source_reference pattern: tools/validate/validate.py and "
            "schemas/fixture-v1.schema.json disagree "
            f"(validator expects {expected_pattern!r}, schema has {actual_pattern!r})"
        )

    xdr = surface_block(schema, "xdr")
    if xdr is None:
        errors.append("xdr surface: schema has no allOf/if block for surface 'xdr'")
    else:
        _compare(
            "xdr required fields",
            validator.XDR_REQUIRED_FIELDS,
            _required_fields(xdr),
            errors,
        )
        xdr_properties = _get(xdr, "properties")
        _compare(
            "xdr fields",
            validator.SURFACE_FIELDS["xdr"],
            list(xdr_properties) if isinstance(xdr_properties, dict) else [],
            errors,
        )
        _compare(
            "xdr type enum",
            validator.XDR_TYPES,
            _enum_values(_get(xdr, "properties", "type")),
            errors,
        )
        _compare(
            "xdr kind enum",
            validator.XDR_KINDS,
            _enum_values(_get(xdr, "properties", "kind")),
            errors,
        )
        conditionals = _conditional_blocks(xdr)
        for kind, fields in validator.XDR_CONDITIONAL_REQUIRED_FIELDS.items():
            then_block = next(
                (
                    then
                    for condition, then in conditionals
                    if _get(condition, "properties", "kind", "const") == kind
                ),
                None,
            )
            if then_block is not None:
                _compare(
                    f"xdr kind={kind} required fields",
                    fields,
                    _required_fields(then_block),
                    errors,
                )
            else:
                errors.append(f"xdr kind={kind}: schema has no conditional required-field block")

    rpc = surface_block(schema, "rpc")
    if rpc is None:
        errors.append("rpc surface: schema has no allOf/if block for surface 'rpc'")
    else:
        _compare(
            "rpc required fields",
            validator.RPC_REQUIRED_FIELDS,
            _required_fields(rpc),
            errors,
        )
        rpc_properties = _get(rpc, "properties")
        _compare(
            "rpc fields",
            validator.SURFACE_FIELDS["rpc"],
            list(rpc_properties) if isinstance(rpc_properties, dict) else [],
            errors,
        )
        _compare(
            "rpc method enum",
            validator.RPC_METHODS,
            _enum_values(_get(rpc, "properties", "method")),
            errors,
        )
        assert_items = _get(rpc, "properties", "assert", "items")
        if not isinstance(assert_items, dict):
            errors.append("rpc assert: schema has no assert.items object")
        else:
            _compare(
                "rpc assert kind enum",
                validator.RPC_ASSERT_KINDS,
                _enum_values(_get(assert_items, "properties", "kind")),
                errors,
            )
            _compare(
                "rpc assert expected_type enum",
                validator.RPC_ASSERT_TYPES,
                _enum_values(_get(assert_items, "properties", "expected_type")),
                errors,
            )
            assert_properties = _get(assert_items, "properties")
            _compare(
                "rpc assert fields",
                validator.RPC_ASSERT_FIELDS,
                list(assert_properties) if isinstance(assert_properties, dict) else [],
                errors,
            )
            if assert_items.get("additionalProperties") is not False:
                errors.append(
                    "rpc assert: schema must set additionalProperties: false on "
                    "assert.items, mirroring canary-rpc's closed key set"
                )

    soroban = surface_block(schema, "soroban")
    if soroban is None:
        errors.append("soroban surface: schema has no allOf/if block for surface 'soroban'")
    else:
        _compare(
            "soroban required fields",
            validator.SOROBAN_REQUIRED_FIELDS,
            _required_fields(soroban),
            errors,
        )
        soroban_properties = _get(soroban, "properties")
        _compare(
            "soroban fields",
            validator.SURFACE_FIELDS["soroban"],
            list(soroban_properties) if isinstance(soroban_properties, dict) else [],
            errors,
        )
        expect_obj = _get(soroban, "properties", "expect")
        if not isinstance(expect_obj, dict):
            errors.append("soroban expect: schema has no expect object")
        else:
            _compare(
                "soroban expect kind enum",
                validator.SOROBAN_EXPECT_KINDS,
                _enum_values(_get(expect_obj, "properties", "kind")),
                errors,
            )
            expect_properties = _get(expect_obj, "properties")
            _compare(
                "soroban expect fields",
                validator.SOROBAN_EXPECT_FIELDS,
                list(expect_properties) if isinstance(expect_properties, dict) else [],
                errors,
            )
            if expect_obj.get("additionalProperties") is not False:
                errors.append(
                    "soroban expect: schema must set additionalProperties: false on "
                    "expect, mirroring canary-soroban's closed key set"
                )

        args_items = _get(soroban, "properties", "args", "items")
        if not isinstance(args_items, dict):
            errors.append("soroban args: schema has no args.items object")
        else:
            _compare(
                "soroban args kind enum",
                validator.SOROBAN_ARG_KINDS,
                _enum_values(_get(args_items, "properties", "kind")),
                errors,
            )
            arg_properties = _get(args_items, "properties")
            _compare(
                "soroban args fields",
                validator.SOROBAN_ARG_FIELDS,
                list(arg_properties) if isinstance(arg_properties, dict) else [],
                errors,
            )
            if args_items.get("additionalProperties") is not False:
                errors.append(
                    "soroban args: schema must set additionalProperties: false on "
                    "args.items, mirroring canary-soroban's closed key set"
                )

    return errors


def check_registry_sync(schema: dict, validator) -> list[str]:
    """Return one message per registry-schema/validator disagreement.

    Each ``fixtures[]`` entry of ``schemas/registry-v1.schema.json`` repeats a
    fixture's ``surface`` and its required capabilities, so both enums must
    list exactly ``validate.py``'s ``SURFACES`` and ``CAPABILITIES``.
    """
    errors: list[str] = []
    entry = _get(schema, "properties", "fixtures", "items", "properties")
    if not isinstance(entry, dict):
        return ["registry fixtures: schema has no properties.fixtures.items.properties object"]
    _compare(
        "registry surface enum",
        validator.SURFACES,
        _enum_values(_get(entry, "surface")),
        errors,
        REGISTRY_SCHEMA_NAME,
    )
    _compare(
        "registry requiredCapabilities enum",
        validator.CAPABILITIES,
        _enum_values(_get(entry, "requiredCapabilities", "items")),
        errors,
        REGISTRY_SCHEMA_NAME,
    )
    return errors


def build_parser() -> argparse.ArgumentParser:
    """The command-line contract: no options besides the implicit ``--help``."""
    return argparse.ArgumentParser(
        prog=Path(__file__).name,
        allow_abbrev=False,
        description=(
            "Check that schemas/fixture-v1.schema.json and "
            "schemas/registry-v1.schema.json stay in sync with "
            "tools/validate/validate.py."
        ),
    )


def main(argv: list[str]) -> int:
    # No arguments are accepted: argparse answers --help with usage on stdout
    # (exit 0) and rejects anything else with usage on stderr (exit 2), before
    # the schema or validator is read.
    try:
        build_parser().parse_args(argv)
    except SystemExit as exc:
        # argparse has already printed usage and chosen the status; translate
        # it into this function's int-returning contract (the process exit
        # code is unchanged).
        return exc.code if isinstance(exc.code, int) else 0
    try:
        schema = load_schema()
    except (OSError, ValueError) as error:
        print(
            f"error: could not load {FIXTURE_SCHEMA_NAME}: {error}",
            file=sys.stderr,
        )
        return 2
    try:
        registry_schema = load_registry_schema()
    except (OSError, ValueError) as error:
        print(
            f"error: could not load {REGISTRY_SCHEMA_NAME}: {error}",
            file=sys.stderr,
        )
        return 2
    validator = load_validator()
    errors = check_sync(schema, validator) + check_registry_sync(registry_schema, validator)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    if errors:
        print(f"FAILED: {len(errors)} schema/validator drift error(s)", file=sys.stderr)
        return 1
    print(f"OK: {FIXTURE_SCHEMA_NAME} matches tools/validate/validate.py")
    print(f"OK: {REGISTRY_SCHEMA_NAME} matches tools/validate/validate.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

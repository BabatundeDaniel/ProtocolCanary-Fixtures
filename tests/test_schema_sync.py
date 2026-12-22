"""Tests for the schema/validator synchronization check.

Run with: python3 -m unittest tests/test_schema_sync.py
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import types
import unittest
import unittest.mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA_SYNC_PATH = REPO_ROOT / "tools" / "validate" / "schema_sync.py"

_spec = importlib.util.spec_from_file_location("schema_sync_under_test", SCHEMA_SYNC_PATH)
schema_sync = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(schema_sync)


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the same schema-sync entry point used by CI."""
    return subprocess.run(
        [sys.executable, str(SCHEMA_SYNC_PATH), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
        check=False,
    )


def run_main_with_schema(
    schema: dict, registry_schema: dict | None = None
) -> tuple[int, str, str]:
    """Run ``main`` against in-memory schemas without changing repository files."""
    validator = schema_sync.load_validator()
    if registry_schema is None:
        registry_schema = schema_sync.load_registry_schema()
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        unittest.mock.patch.object(schema_sync, "load_schema", return_value=schema),
        unittest.mock.patch.object(
            schema_sync, "load_registry_schema", return_value=registry_schema
        ),
        unittest.mock.patch.object(schema_sync, "load_validator", return_value=validator),
        contextlib.redirect_stdout(stdout),
        contextlib.redirect_stderr(stderr),
    ):
        exit_code = schema_sync.main([])
    return exit_code, stdout.getvalue(), stderr.getvalue()


class SchemaSyncCliTests(unittest.TestCase):
    def test_current_schema_and_validator_are_synchronized(self) -> None:
        result = run_cli()

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout,
            "OK: schemas/fixture-v1.schema.json matches tools/validate/validate.py\n"
            "OK: schemas/registry-v1.schema.json matches tools/validate/validate.py\n",
        )
        self.assertEqual(result.stderr, "")

    def test_help_prints_usage_and_exits_zero(self) -> None:
        result = run_cli("--help")

        self.assertEqual(result.returncode, 0)
        self.assertIn("usage:", result.stdout)
        self.assertIn("schema_sync.py", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_unknown_flag_prints_usage_to_stderr_and_exits_two(self) -> None:
        result = run_cli("--unexpected")

        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stderr)
        self.assertEqual(result.stdout, "")


class XdrAllOfConditionalTests(unittest.TestCase):
    """Issue #797: xdr conditionals may live in allOf as well as directly."""

    def test_direct_if_then_is_accepted(self) -> None:
        schema = schema_sync.load_schema()
        validator = schema_sync.load_validator()
        self.assertEqual(schema_sync.check_sync(schema, validator), [])

    def test_conditional_inside_xdr_allof_is_inspected(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        xdr = schema_sync.surface_block(schema, "xdr")
        assert xdr is not None
        conditional = {"if": xdr.pop("if"), "then": xdr.pop("then")}
        xdr["allOf"] = [conditional]

        self.assertEqual(schema_sync.check_sync(schema, schema_sync.load_validator()), [])

    def test_conditional_drift_inside_xdr_allof_is_reported(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        xdr = schema_sync.surface_block(schema, "xdr")
        assert xdr is not None
        conditional = {"if": xdr.pop("if"), "then": xdr.pop("then")}
        conditional["then"]["required"] = []
        xdr["allOf"] = [conditional]

        errors = schema_sync.check_sync(schema, schema_sync.load_validator())

        self.assertEqual(len(errors), 1, errors)
        self.assertIn("xdr kind=encode-equals required fields", errors[0])
        self.assertIn("schema is missing ['expected_base64']", errors[0])

    def test_missing_conditional_inside_xdr_allof_is_reported(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        xdr = schema_sync.surface_block(schema, "xdr")
        assert xdr is not None
        xdr.pop("if")
        xdr.pop("then")
        xdr["allOf"] = []

        errors = schema_sync.check_sync(schema, schema_sync.load_validator())

        self.assertEqual(len(errors), 1, errors)
        self.assertIn(
            "xdr kind=encode-equals: schema has no conditional required-field block",
            errors[0],
        )


class SchemaSyncDriftTests(unittest.TestCase):
    def test_enum_drift_reports_missing_and_extra_values(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        schema["properties"]["surface"]["enum"].remove("rpc")
        schema["properties"]["required_capabilities"]["items"]["enum"].append("stale-capability")

        exit_code, stdout, stderr = run_main_with_schema(schema)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("surface enum", stderr)
        self.assertIn("schema is missing ['rpc']", stderr)
        self.assertIn("required_capabilities enum", stderr)
        self.assertIn("schema lists unsupported ['stale-capability']", stderr)
        self.assertIn("FAILED: 2 schema/validator drift error(s)", stderr)

    def test_missing_required_fields_are_reported(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        schema["required"].remove("description")
        xdr = schema_sync.surface_block(schema, "xdr")
        assert xdr is not None
        xdr["required"].remove("value_base64")

        exit_code, stdout, stderr = run_main_with_schema(schema)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("top-level required fields", stderr)
        self.assertIn("schema is missing ['description']", stderr)
        self.assertIn("xdr required fields", stderr)
        self.assertIn("schema is missing ['value_base64']", stderr)
        self.assertIn("FAILED: 2 schema/validator drift error(s)", stderr)

    def test_surface_fields_drift_is_reported(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        xdr = schema_sync.surface_block(schema, "xdr")
        rpc = schema_sync.surface_block(schema, "rpc")
        soroban = schema_sync.surface_block(schema, "soroban")
        assert xdr is not None and rpc is not None and soroban is not None
        xdr["properties"]["extra_xdr"] = {"type": "string"}
        del rpc["properties"]["request"]
        soroban["properties"]["extra_soroban"] = {"type": "string"}

        exit_code, stdout, stderr = run_main_with_schema(schema)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("xdr fields", stderr)
        self.assertIn("schema lists unsupported ['extra_xdr']", stderr)
        self.assertIn("rpc fields", stderr)
        self.assertIn("schema is missing ['request']", stderr)
        self.assertIn("soroban fields", stderr)
        self.assertIn("schema lists unsupported ['extra_soroban']", stderr)
        self.assertIn("FAILED: 3 schema/validator drift error(s)", stderr)

    def test_rpc_assert_and_soroban_expect_fields_drift_is_reported(self) -> None:
        schema = copy.deepcopy(schema_sync.load_schema())
        rpc = schema_sync.surface_block(schema, "rpc")
        soroban = schema_sync.surface_block(schema, "soroban")
        assert rpc is not None and soroban is not None

        assert_items = rpc["properties"]["assert"]["items"]
        del assert_items["properties"]["min"]
        assert_items["additionalProperties"] = True

        expect_obj = soroban["properties"]["expect"]
        expect_obj["properties"]["extra_expect"] = {"type": "string"}
        expect_obj["additionalProperties"] = True

        exit_code, stdout, stderr = run_main_with_schema(schema)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("rpc assert fields", stderr)
        self.assertIn("schema is missing ['min']", stderr)
        self.assertIn("rpc assert: schema must set additionalProperties: false", stderr)
        self.assertIn("soroban expect fields", stderr)
        self.assertIn("schema lists unsupported ['extra_expect']", stderr)
        self.assertIn("soroban expect: schema must set additionalProperties: false", stderr)
        self.assertIn("FAILED: 4 schema/validator drift error(s)", stderr)


def registry_entry(schema: dict) -> dict:
    """The schema of one ``fixtures[]`` entry in the registry schema."""
    return schema["properties"]["fixtures"]["items"]["properties"]


class SchemaSyncRegistryTests(unittest.TestCase):
    """Issue #715: the registry schema's enums are checked too."""

    def setUp(self) -> None:
        self.validator = schema_sync.load_validator()
        self.registry = copy.deepcopy(schema_sync.load_registry_schema())

    def test_shipped_registry_schema_is_in_sync(self) -> None:
        self.assertEqual(schema_sync.check_registry_sync(self.registry, self.validator), [])

    def test_surface_enum_drift_reports_missing_and_extra_values(self) -> None:
        surface = registry_entry(self.registry)["surface"]
        surface["enum"].remove("rpc")
        surface["enum"].append("wallet")

        errors = schema_sync.check_registry_sync(self.registry, self.validator)

        self.assertEqual(
            errors,
            [
                "registry surface enum: tools/validate/validate.py and "
                "schemas/registry-v1.schema.json disagree (schema is missing ['rpc']; "
                "schema lists unsupported ['wallet'])"
            ],
        )

    def test_required_capabilities_enum_drift_is_reported(self) -> None:
        enum = registry_entry(self.registry)["requiredCapabilities"]["items"]["enum"]
        enum.remove("wasm-artifact")
        enum.append("stale-capability")

        errors = schema_sync.check_registry_sync(self.registry, self.validator)

        self.assertEqual(len(errors), 1, errors)
        self.assertIn("registry requiredCapabilities enum", errors[0])
        self.assertIn("schemas/registry-v1.schema.json", errors[0])
        self.assertIn("schema is missing ['wasm-artifact']", errors[0])
        self.assertIn("schema lists unsupported ['stale-capability']", errors[0])

    def test_free_form_capability_strings_are_reported(self) -> None:
        # The loose form the issue started from: any non-empty string.
        registry_entry(self.registry)["requiredCapabilities"]["items"] = {
            "type": "string",
            "minLength": 1,
        }

        errors = schema_sync.check_registry_sync(self.registry, self.validator)

        self.assertEqual(len(errors), 1, errors)
        self.assertIn("registry requiredCapabilities enum", errors[0])
        self.assertIn(f"schema is missing {sorted(self.validator.CAPABILITIES)}", errors[0])

    def test_a_capability_added_to_the_validator_is_reported(self) -> None:
        validator = types.SimpleNamespace(
            SURFACES=set(self.validator.SURFACES),
            CAPABILITIES=set(self.validator.CAPABILITIES) | {"new-capability"},
        )

        errors = schema_sync.check_registry_sync(self.registry, validator)

        self.assertEqual(len(errors), 1, errors)
        self.assertIn("schema is missing ['new-capability']", errors[0])

    def test_a_registry_schema_without_entry_properties_is_reported(self) -> None:
        for broken in ({}, {"properties": {"fixtures": {"items": True}}}):
            with self.subTest(schema=broken):
                self.assertEqual(
                    schema_sync.check_registry_sync(broken, self.validator),
                    [
                        "registry fixtures: schema has no "
                        "properties.fixtures.items.properties object"
                    ],
                )

    def test_main_fails_on_registry_drift_alone(self) -> None:
        registry_entry(self.registry)["surface"]["enum"].remove("soroban")

        exit_code, stdout, stderr = run_main_with_schema(schema_sync.load_schema(), self.registry)

        self.assertEqual(exit_code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("registry surface enum", stderr)
        self.assertIn("schema is missing ['soroban']", stderr)
        self.assertIn("FAILED: 1 schema/validator drift error(s)", stderr)


class SchemaLoadErrorTests(unittest.TestCase):
    """Issue #799: missing or malformed schema JSON exits 2 cleanly."""

    def run_main_with_loaders(self, *, load_schema=None, load_registry_schema=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        patches = []
        if load_schema is not None:
            patches.append(
                unittest.mock.patch.object(schema_sync, "load_schema", side_effect=load_schema)
            )
        if load_registry_schema is not None:
            patches.append(
                unittest.mock.patch.object(
                    schema_sync, "load_registry_schema", side_effect=load_registry_schema
                )
            )
        patches.append(
            unittest.mock.patch.object(schema_sync, "load_validator", return_value=object())
        )
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                exit_code = schema_sync.main([])
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_missing_fixture_schema_exits_two(self) -> None:
        exit_code, stdout, stderr = self.run_main_with_loaders(
            load_schema=FileNotFoundError("missing fixture schema")
        )
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertIn("schemas/fixture-v1.schema.json", stderr)
        self.assertIn("missing fixture schema", stderr)

    def test_malformed_fixture_schema_exits_two(self) -> None:
        error = json.JSONDecodeError("Expecting value", "{bad", 1)
        exit_code, stdout, stderr = self.run_main_with_loaders(load_schema=error)
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertIn("schemas/fixture-v1.schema.json", stderr)

    def test_missing_registry_schema_exits_two(self) -> None:
        exit_code, stdout, stderr = self.run_main_with_loaders(
            load_schema=lambda: {},
            load_registry_schema=FileNotFoundError("missing registry schema"),
        )
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertIn("schemas/registry-v1.schema.json", stderr)

    def test_malformed_registry_schema_exits_two(self) -> None:
        error = json.JSONDecodeError("Expecting value", "{bad", 1)
        exit_code, stdout, stderr = self.run_main_with_loaders(
            load_schema=lambda: {},
            load_registry_schema=error,
        )
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout, "")
        self.assertIn("error:", stderr)
        self.assertIn("schemas/registry-v1.schema.json", stderr)

    def test_real_missing_schema_path_exits_two(self) -> None:
        import tempfile

        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "missing.json"
            with unittest.mock.patch.object(schema_sync, "SCHEMA_PATH", missing):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    exit_code = schema_sync.main([])
        self.assertEqual(exit_code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("error:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()

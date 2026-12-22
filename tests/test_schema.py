"""Tests for the validator report JSON schema.

Validates that the schema file exists, declares a well-formed schema, and
that real `validate.py --format json` output conforms to it.

Run with: python3 -m unittest discover tests
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "schemas" / "validator-report-v1.schema.json"
FIXTURE_SCHEMA_PATH = REPO_ROOT / "schemas" / "fixture-v1.schema.json"
VALIDATE_PATH = REPO_ROOT / "tools" / "validate" / "validate.py"
SCHEMA_LITE_PATH = REPO_ROOT / "tools" / "validate" / "jsonschema_lite.py"

# Import the repository's canonical lite validator.
_spec = importlib.util.spec_from_file_location("jsonschema_lite", SCHEMA_LITE_PATH)
jsonschema_lite = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules["jsonschema_lite"] = jsonschema_lite
_spec.loader.exec_module(jsonschema_lite)


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_fixture_schema() -> dict:
    return json.loads(FIXTURE_SCHEMA_PATH.read_text(encoding="utf-8"))


def fixture_schema_errors(fixture: object) -> list[str]:
    """Check a fixture against the parts of fixture-v1 jsonschema_lite supports.

    fixture-v1's per-surface conditionals use ``if``/``then``, which
    jsonschema_lite deliberately does not implement, so they are enforced by
    tools/validate/validate.py instead. The top-level rules this function
    checks -- required keys, a closed property set, and each declared
    property's type/length/pattern/enum/range -- are read from the schema
    itself rather than duplicated here.
    """
    schema = load_fixture_schema()
    if not isinstance(fixture, dict):
        return ["a fixture must be a JSON object"]

    errors: list[str] = []
    required = schema.get("required", [])
    for field in required:
        if field not in fixture:
            errors.append(f"missing required property {field!r}")

    properties = schema.get("properties", {})
    for field, value in fixture.items():
        if field not in properties:
            errors.append(f"unknown property {field!r}")
            continue
        for problem in jsonschema_lite.validate(value, properties[field]):
            errors.append(f"property {field!r}: {problem}")
    return errors


def run_validator_json(root: Path | None = None) -> dict:
    """Run the validator CLI with --format json and return the parsed report."""
    cmd = [sys.executable, str(VALIDATE_PATH)]
    if root is not None:
        cmd.append(str(root))
    cmd.append("--format")
    cmd.append("json")

    result = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)
    # The validator writes JSON to stdout even on failure (it returns non-zero exit)
    return json.loads(result.stdout)


def run_validator_json_with_warning(root: Path) -> dict:
    """Run ``validate.main`` in-process and return a report carrying a warning.

    The validator has no warning-producing path of its own today, so the
    warning is injected the way ``tests/test_validate.py`` does it: the real
    ``validate_directory`` is wrapped and one warning is added to the report
    it returns. The JSON document is still built and printed by the real
    ``--format json`` path, so what is validated below is genuine output.
    """
    spec = importlib.util.spec_from_file_location("validator_report_validate", VALIDATE_PATH)
    validate = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["validator_report_validate"] = validate
    spec.loader.exec_module(validate)

    real = validate.validate_directory

    def wrapper(directory: Path, *args, **kwargs):
        report = real(directory, *args, **kwargs)
        report.warning(directory / "injected.toml", "injected warning")
        return report

    stdout = io.StringIO()
    with mock.patch.object(validate, "validate_directory", side_effect=wrapper):
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(io.StringIO()):
            validate.main(["--format", "json", str(root)])
    return json.loads(stdout.getvalue())


def write_temp_toml(name: str, contents: str, tmp_dir: Path) -> Path:
    """Write a temporary TOML fixture file."""
    path = tmp_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    return path


VALID_XDR = """
id = "p28-xdr-cap83-example"
protocol = 28
surface = "xdr"
category = "cap-0083"
description = "example"
source_reference = "CAP-0083"

type = "StellarValue"
kind = "decode-success"
value_base64 = "AAAAAA=="
"""


class SchemaFileTests(unittest.TestCase):
    def test_schema_file_exists(self) -> None:
        self.assertTrue(SCHEMA_PATH.is_file(), f"Schema file not found: {SCHEMA_PATH}")

    def test_schema_is_valid_json(self) -> None:
        with SCHEMA_PATH.open(encoding="utf-8") as f:
            json.load(f)  # Raises if not valid JSON

    def test_schema_has_required_fields(self) -> None:
        schema = load_schema()
        self.assertIn("$schema", schema)
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertIn("$id", schema)
        self.assertIn("title", schema)
        self.assertIn("type", schema)
        self.assertEqual(schema["type"], "object")
        self.assertIn("properties", schema)
        self.assertIn("required", schema)
        self.assertEqual(set(schema["required"]), {"valid", "errors", "warnings", "summary"})
        for field in ("valid", "errors", "warnings", "summary"):
            self.assertIn(field, schema["properties"])


class MinimalFixtureSchemaTests(unittest.TestCase):
    """A fixture may carry only the mandatory fields and nothing else."""

    MINIMAL = {
        "id": "p28-xdr-minimal",
        "protocol": 28,
        "surface": "xdr",
        "category": "cap-0083",
        "description": "minimal fixture",
        "source_reference": "CAP-0083",
    }

    def test_the_fixture_schema_is_present_and_declares_its_requirements(self) -> None:
        schema = load_fixture_schema()
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            set(schema["required"]),
            {
                "id",
                "protocol",
                "surface",
                "category",
                "description",
                "source_reference",
            },
        )

    def test_a_minimal_fixture_validates(self) -> None:
        self.assertEqual(fixture_schema_errors(dict(self.MINIMAL)), [])

    def test_optional_collections_can_be_omitted(self) -> None:
        # required_capabilities is an array; tags, telemetry and dependencies
        # are not part of fixture-v1 at all. Omitting all of them must leave a
        # valid fixture, not one that needs empty placeholders.
        self.assertNotIn("required_capabilities", self.MINIMAL)
        for field in ("required_capabilities", "tags", "telemetry", "dependencies"):
            with self.subTest(field=field):
                self.assertNotIn(field, self.MINIMAL)
        self.assertEqual(fixture_schema_errors(dict(self.MINIMAL)), [])

    def test_an_optional_capability_array_may_be_present(self) -> None:
        fixture = dict(self.MINIMAL, required_capabilities=["rpc-client"])
        self.assertEqual(fixture_schema_errors(fixture), [])

    def test_an_unknown_capability_is_rejected(self) -> None:
        fixture = dict(self.MINIMAL, required_capabilities=["not-a-capability"])
        problems = fixture_schema_errors(fixture)
        self.assertTrue(problems)
        self.assertTrue(any("required_capabilities" in problem for problem in problems))

    def test_omitting_each_mandatory_field_is_rejected(self) -> None:
        for field in load_fixture_schema()["required"]:
            with self.subTest(field=field):
                fixture = dict(self.MINIMAL)
                del fixture[field]
                problems = fixture_schema_errors(fixture)
                self.assertTrue(problems)
                self.assertTrue(any(field in problem for problem in problems), problems)

    def test_omitting_the_id_names_the_missing_field(self) -> None:
        fixture = dict(self.MINIMAL)
        del fixture["id"]
        problems = fixture_schema_errors(fixture)
        self.assertEqual(len(problems), 1)
        self.assertIn("missing required property 'id'", problems[0])

    def test_an_empty_id_is_rejected_descriptively(self) -> None:
        problems = fixture_schema_errors(dict(self.MINIMAL, id=""))
        self.assertTrue(problems)
        self.assertTrue(any("property 'id'" in problem for problem in problems))

    def test_a_malformed_id_is_rejected(self) -> None:
        for bad in ("P28-UPPER", "has space", "-leading-dash"):
            with self.subTest(id=bad):
                problems = fixture_schema_errors(dict(self.MINIMAL, id=bad))
                self.assertTrue(problems)
                self.assertTrue(any("'id'" in problem for problem in problems))

    def test_a_wrong_protocol_type_is_rejected(self) -> None:
        problems = fixture_schema_errors(dict(self.MINIMAL, protocol="28"))
        self.assertTrue(problems)
        self.assertTrue(any("property 'protocol'" in problem for problem in problems))

    def test_protocol_is_bounded_to_the_signed_64_bit_range(self) -> None:
        limit = 2**63 - 1
        self.assertEqual(fixture_schema_errors(dict(self.MINIMAL, protocol=limit)), [])
        for bad in (limit + 1, 2**64):
            with self.subTest(protocol=bad):
                problems = fixture_schema_errors(dict(self.MINIMAL, protocol=bad))
                self.assertTrue(problems)
                self.assertTrue(any("property 'protocol'" in p for p in problems), problems)

    def test_sequence_number_is_bounded_to_the_signed_64_bit_range(self) -> None:
        low, high = -(2**63), 2**63 - 1
        for value in (low, high):
            with self.subTest(value=value):
                self.assertEqual(
                    fixture_schema_errors(dict(self.MINIMAL, sequence_number=value)), []
                )
        for bad in (low - 1, high + 1):
            with self.subTest(value=bad):
                problems = fixture_schema_errors(dict(self.MINIMAL, sequence_number=bad))
                self.assertTrue(problems)
                self.assertTrue(any("property 'sequence_number'" in p for p in problems), problems)
        # The soroban conditional block carries the same bound.
        schema = load_fixture_schema()
        blocks = [
            block
            for block in schema["allOf"]
            if block.get("then", {}).get("properties", {}).get("sequence_number")
        ]
        self.assertEqual(len(blocks), 1)
        prop = blocks[0]["then"]["properties"]["sequence_number"]
        self.assertEqual(prop["minimum"], low)
        self.assertEqual(prop["maximum"], high)

    def test_an_unknown_top_level_field_is_rejected(self) -> None:
        problems = fixture_schema_errors(dict(self.MINIMAL, surprise=True))
        self.assertTrue(problems)
        self.assertTrue(any("unknown property 'surprise'" in problem for problem in problems))


class FixtureSchemaConstraintTests(unittest.TestCase):
    """Issue #749 and #750: nested per-kind constraints in fixture-v1."""

    BASE = {
        "id": "p28-schema-constraint",
        "protocol": 28,
        "category": "cap-0083",
        "description": "schema constraint fixture",
        "source_reference": "CAP-0083",
    }

    def full_schema_errors(self, fixture: dict) -> list[str]:
        return jsonschema_lite.validate(fixture, load_fixture_schema())

    def soroban_fixture(self, *args: dict) -> dict:
        return dict(
            self.BASE,
            surface="soroban",
            source_account="G" + "A" * 55,
            contract_id="C" + "A" * 55,
            function="name",
            sequence_number=1,
            expect={"kind": "simulation-success"},
            args=list(args),
        )

    def rpc_fixture(self, assertions: list[dict]) -> dict:
        return dict(
            self.BASE,
            surface="rpc",
            method="get-network",
            **{"assert": assertions},
        )

    def test_duration_and_timepoint_accept_integers(self) -> None:
        for kind in ("duration", "timepoint"):
            with self.subTest(kind=kind):
                fixture = self.soroban_fixture({"kind": kind, "value": 42})
                self.assertEqual(self.full_schema_errors(fixture), [])

    def test_duration_and_timepoint_reject_non_integers(self) -> None:
        for kind in ("duration", "timepoint"):
            for bad in ("42", 1.5, True, None, [42]):
                with self.subTest(kind=kind, value=bad):
                    fixture = self.soroban_fixture({"kind": kind, "value": bad})
                    problems = self.full_schema_errors(fixture)
                    self.assertTrue(problems)
                    self.assertTrue(any("args" in problem for problem in problems), problems)

    def test_field_equals_requires_value(self) -> None:
        valid = self.rpc_fixture(
            [{"kind": "field-equals", "field": "passphrase", "value": "test"}]
        )
        self.assertEqual(self.full_schema_errors(valid), [])
        problems = self.full_schema_errors(
            self.rpc_fixture([{"kind": "field-equals", "field": "passphrase"}])
        )
        self.assertTrue(problems)
        self.assertTrue(any("value" in problem for problem in problems), problems)

    def test_field_type_requires_expected_type(self) -> None:
        valid = self.rpc_fixture(
            [{"kind": "field-type", "field": "passphrase", "expected_type": "string"}]
        )
        self.assertEqual(self.full_schema_errors(valid), [])
        problems = self.full_schema_errors(
            self.rpc_fixture([{"kind": "field-type", "field": "passphrase"}])
        )
        self.assertTrue(problems)
        self.assertTrue(any("expected_type" in problem for problem in problems), problems)


class SchemaValidationTests(unittest.TestCase):
    def test_validates_passing_run(self) -> None:
        """Real output from a passing run conforms to the schema."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_temp_toml("valid.toml", VALID_XDR, root)
            report = run_validator_json(root)

        self.assertTrue(report["valid"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(jsonschema_lite.validate(report, load_schema()), [])

    def test_validates_failing_run(self) -> None:
        """Real output from a failing run conforms to the schema."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create a fixture with an invalid surface
            bad = VALID_XDR.replace('surface = "xdr"', 'surface = "wallet"')
            write_temp_toml("bad.toml", bad, root)
            report = run_validator_json(root)

        self.assertFalse(report["valid"])
        self.assertTrue(report["errors"])
        self.assertEqual(jsonschema_lite.validate(report, load_schema()), [])

    def test_validates_warn_run(self) -> None:
        """Real output from a run with warnings conforms to the schema."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_temp_toml("valid.toml", VALID_XDR, root)
            report = run_validator_json_with_warning(root)

        self.assertTrue(report["warnings"])
        self.assertEqual(report["warnings"][0]["message"], "injected warning")
        # A warning is not an error: the run still reports valid.
        self.assertTrue(report["valid"])
        self.assertEqual(jsonschema_lite.validate(report, load_schema()), [])

    def test_fails_on_missing_required_field(self) -> None:
        """A report missing a required field is rejected."""
        bad_report = {
            "errors": [],
            "warnings": [],
            "summary": {"roots": [], "fixtures": 0, "errors": 0, "warnings": 0},
        }

        errors = jsonschema_lite.validate(bad_report, load_schema())
        self.assertTrue(errors)
        self.assertTrue(any("valid" in message for message in errors), errors)

    def test_fails_on_wrong_type(self) -> None:
        """A report with a wrong type is rejected."""
        bad_report = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "summary": {"roots": [], "fixtures": "not-a-number", "errors": 0, "warnings": 0},
        }

        errors = jsonschema_lite.validate(bad_report, load_schema())
        self.assertTrue(errors)
        self.assertTrue(any("fixtures" in message for message in errors), errors)

    def test_fails_on_incomplete_diagnostic(self) -> None:
        """A diagnostic missing its message field is rejected."""
        bad_report = {
            "valid": False,
            "errors": [{"path": "x.toml", "id": None, "line": None}],
            "warnings": [],
            "summary": {"roots": [], "fixtures": 1, "errors": 1, "warnings": 0},
        }

        errors = jsonschema_lite.validate(bad_report, load_schema())
        self.assertTrue(errors)
        self.assertTrue(any("message" in message for message in errors), errors)

    def test_failing_run_reports_a_line_the_schema_accepts(self) -> None:
        """A located diagnostic carries a 1-based line, which the schema allows."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_temp_toml("broken.toml", 'id = "p28-broken"\nprotocol = \n', root)
            report = run_validator_json(root)

        lines = [entry["line"] for entry in report["errors"] if entry["line"] is not None]
        self.assertTrue(lines, report["errors"])
        self.assertTrue(all(line >= 1 for line in lines), lines)
        self.assertEqual(jsonschema_lite.validate(report, load_schema()), [])


def sample_report() -> dict:
    """A report with one located error and one unlocated warning."""
    return {
        "valid": False,
        "errors": [{"path": "protocol-28/x.toml", "id": "p28-x", "line": 1, "message": "bad"}],
        "warnings": [
            {"path": "protocol-28/y.toml", "id": None, "line": None, "message": "careful"}
        ],
        "summary": {"roots": ["protocol-28"], "fixtures": 0, "errors": 1, "warnings": 1},
    }


class SchemaBoundsTests(unittest.TestCase):
    """Issue #714: closed objects and numeric bounds."""

    def test_boundary_values_are_accepted(self) -> None:
        # Zero counters, line 1 and a null line are all valid.
        report = sample_report()
        report["summary"].update(fixtures=0, errors=0, warnings=0)
        self.assertEqual(jsonschema_lite.validate(report, load_schema()), [])

    def test_negative_counters_are_rejected(self) -> None:
        for counter in ("fixtures", "errors", "warnings"):
            with self.subTest(counter=counter):
                report = sample_report()
                report["summary"][counter] = -1
                self.assertEqual(
                    jsonschema_lite.validate(report, load_schema()),
                    [f"$.summary.{counter}: -1 is less than 0"],
                )

    def test_line_numbers_below_one_are_rejected(self) -> None:
        for array in ("errors", "warnings"):
            for line in (0, -1):
                with self.subTest(array=array, line=line):
                    report = sample_report()
                    report[array][0]["line"] = line
                    self.assertEqual(
                        jsonschema_lite.validate(report, load_schema()),
                        [f"$.{array}[0].line: {line} is less than 1"],
                    )

    def test_unknown_properties_are_rejected_at_every_level(self) -> None:
        cases = [
            ((), "$: unexpected property 'unknown_future_field'"),
            (("summary",), "$.summary: unexpected property 'unknown_future_field'"),
            (("errors", 0), "$.errors[0]: unexpected property 'unknown_future_field'"),
            (("warnings", 0), "$.warnings[0]: unexpected property 'unknown_future_field'"),
        ]
        for where, message in cases:
            with self.subTest(where=where):
                report = sample_report()
                node = report
                for key in where:
                    node = node[key]
                node["unknown_future_field"] = "not part of the format"
                self.assertEqual(jsonschema_lite.validate(report, load_schema()), [message])


class SchemaContentTypeTests(unittest.TestCase):
    def test_valid_field_is_boolean(self) -> None:
        """The valid field must be a boolean."""
        valid_prop = load_schema()["properties"]["valid"]
        self.assertEqual(valid_prop["type"], "boolean")

    def test_summary_fields_are_pinned(self) -> None:
        """The summary must declare the four derived counters."""
        summary_schema = load_schema()["properties"]["summary"]
        self.assertEqual(summary_schema["required"], ["roots", "fixtures", "errors", "warnings"])
        self.assertEqual(summary_schema["properties"]["roots"]["items"]["type"], "string")
        for counter in ("fixtures", "errors", "warnings"):
            self.assertEqual(summary_schema["properties"][counter]["type"], "integer")
            self.assertEqual(summary_schema["properties"][counter]["minimum"], 0)

    def test_diagnostics_are_pinned(self) -> None:
        """Errors and warnings must both be the four-field diagnostic object."""
        schema = load_schema()
        diagnostic = schema["$defs"]["diagnostic"]
        self.assertEqual(
            schema["properties"]["errors"]["items"],
            {"$ref": "#/$defs/diagnostic"},
        )
        self.assertEqual(
            schema["properties"]["warnings"]["items"],
            {"$ref": "#/$defs/diagnostic"},
        )
        self.assertEqual(diagnostic["required"], ["path", "id", "line", "message"])
        self.assertEqual(diagnostic["properties"]["path"]["type"], "string")
        self.assertEqual(diagnostic["properties"]["message"]["type"], "string")
        self.assertIn("null", diagnostic["properties"]["id"]["type"])
        self.assertIn("null", diagnostic["properties"]["line"]["type"])
        self.assertEqual(diagnostic["properties"]["line"]["minimum"], 1)

    def test_every_object_is_closed(self) -> None:
        """validate.py emits exactly the declared keys, so none may be added."""
        schema = load_schema()
        self.assertIs(schema["additionalProperties"], False)
        self.assertIs(schema["properties"]["summary"]["additionalProperties"], False)
        self.assertIs(schema["$defs"]["diagnostic"]["additionalProperties"], False)


if __name__ == "__main__":
    unittest.main()

"""Tests for tools/validate/jsonschema_lite.py.

The module stands in for the third-party ``jsonschema`` package, which CI does
not install, so it must (a) accept and reject documents correctly for the
keywords it supports and (b) refuse, loudly, any keyword it does not.

Run with: python3 -m unittest discover tests
"""

from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "jsonschema_lite_under_test", REPO_ROOT / "tools" / "validate" / "jsonschema_lite.py"
)
lite = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
sys.modules["jsonschema_lite_under_test"] = lite
_spec.loader.exec_module(lite)


class KeywordTests(unittest.TestCase):
    def errors(self, document, schema) -> list[str]:
        return lite.validate(document, schema)

    def test_type(self) -> None:
        self.assertEqual(self.errors("x", {"type": "string"}), [])
        self.assertEqual(self.errors(None, {"type": "null"}), [])
        self.assertEqual(self.errors(1, {"type": ["string", "integer"]}), [])
        self.assertIn("expected string, got integer", self.errors(1, {"type": "string"})[0])

    def test_booleans_are_not_integers_or_numbers(self) -> None:
        self.assertNotEqual(self.errors(True, {"type": "integer"}), [])
        self.assertNotEqual(self.errors(True, {"type": "number"}), [])
        self.assertEqual(self.errors(True, {"type": "boolean"}), [])

    def test_integer_and_number(self) -> None:
        self.assertEqual(self.errors(3, {"type": "number"}), [])
        self.assertEqual(self.errors(3.5, {"type": "number"}), [])
        self.assertNotEqual(self.errors(3.5, {"type": "integer"}), [])

    def test_const_does_not_confuse_booleans_with_integers(self) -> None:
        self.assertEqual(self.errors(1, {"const": 1}), [])
        self.assertNotEqual(self.errors(True, {"const": 1}), [])
        self.assertNotEqual(self.errors(2, {"const": 1}), [])

    def test_enum(self) -> None:
        self.assertEqual(self.errors("a", {"enum": ["a", "b"]}), [])
        self.assertIn("is not one of", self.errors("c", {"enum": ["a", "b"]})[0])

    def test_string_keywords(self) -> None:
        schema = {"type": "string", "minLength": 2, "maxLength": 3, "pattern": "^[a-z]+$"}
        self.assertEqual(self.errors("abc", schema), [])
        self.assertNotEqual(self.errors("a", schema), [])
        self.assertNotEqual(self.errors("abcd", schema), [])
        self.assertIn("does not match pattern", self.errors("A1", schema)[0])

    def test_pattern_is_a_search_not_a_full_match(self) -> None:
        self.assertEqual(self.errors("xxabcxx", {"pattern": "abc"}), [])
        self.assertNotEqual(self.errors("xxabxx", {"pattern": "^abc$"}), [])

    def test_dollar_anchors_at_the_end_of_the_input(self) -> None:
        # ECMA-262: $ is the end of the input, not "just before a trailing
        # newline" as Python's re would have it, so a value ending in \n
        # fails an anchored pattern (issue #446).
        digest = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
        errors = self.errors("a" * 64 + "\n", digest)
        self.assertEqual(len(errors), 1)
        self.assertIn("does not match pattern", errors[0])
        self.assertEqual(self.errors("a" * 64, digest), [])

        id_pattern = {"type": "string", "pattern": "^[a-z0-9][a-z0-9-]*$"}
        errors = self.errors("abc\n", id_pattern)
        self.assertEqual(len(errors), 1)
        self.assertIn("does not match pattern", errors[0])
        self.assertEqual(self.errors("abc", id_pattern), [])

    def test_an_embedded_newline_is_not_a_trailing_newline(self) -> None:
        self.assertNotEqual(self.errors("a\nb", {"pattern": "^[a-z]+$"}), [])

    def test_an_escaped_dollar_stays_a_literal_dollar(self) -> None:
        schema = {"pattern": r"^a\$$"}
        self.assertEqual(self.errors("a$", schema), [])
        self.assertNotEqual(self.errors("a", schema), [])

    def test_a_dollar_inside_a_character_class_stays_a_literal(self) -> None:
        schema = {"pattern": "^[a$]$"}
        self.assertEqual(self.errors("a", schema), [])
        self.assertEqual(self.errors("$", schema), [])
        # the anchor after the class still means the end of the input
        self.assertNotEqual(self.errors("a\n", schema), [])

    def test_a_pattern_properties_key_follows_the_same_end_anchor(self) -> None:
        schema = {
            "type": "object",
            "patternProperties": {"^[0-9]+$": {"type": "string"}},
            "additionalProperties": False,
        }
        self.assertEqual(self.errors({"28": "x"}, schema), [])
        errors = self.errors({"28\n": "x"}, schema)
        self.assertEqual(len(errors), 1)
        self.assertIn("unexpected property", errors[0])

    def test_uncompilable_patterns_are_schema_errors_with_schema_paths(self) -> None:
        for pattern in ("(", r"^\p{L}+$", r"^(?<a>x)$"):
            with self.subTest(pattern=pattern):
                with self.assertRaises(lite.SchemaError) as caught:
                    lite.validate(
                        {"id": "x"},
                        {
                            "type": "object",
                            "properties": {"id": {"type": "string", "pattern": pattern}},
                        },
                    )
                self.assertIn("$.id", str(caught.exception))
                self.assertIn(repr(pattern), str(caught.exception))

    def test_uncompilable_pattern_properties_key_is_a_schema_error(self) -> None:
        with self.assertRaises(lite.SchemaError) as caught:
            lite.validate({}, {"patternProperties": {"(": {"type": "string"}}})
        self.assertIn("$", str(caught.exception))
        self.assertIn("(", str(caught.exception))

    def test_numeric_bounds(self) -> None:
        schema = {"type": "integer", "minimum": 1, "maximum": 3}
        self.assertEqual(self.errors(2, schema), [])
        self.assertNotEqual(self.errors(0, schema), [])
        self.assertNotEqual(self.errors(4, schema), [])
        # Exact boundary values must be accepted.
        self.assertEqual(self.errors(1, schema), [])
        self.assertEqual(self.errors(3, schema), [])
        # Float bounds: exact boundary values accepted, out-of-range rejected.
        float_schema = {"type": "number", "minimum": -1.5, "maximum": 2.5}
        self.assertEqual(self.errors(-1.5, float_schema), [])
        self.assertEqual(self.errors(2.5, float_schema), [])
        self.assertEqual(self.errors(0.0, float_schema), [])
        self.assertNotEqual(self.errors(-2.0, float_schema), [])
        self.assertNotEqual(self.errors(3.0, float_schema), [])
        # Negative integer ranges.
        neg_schema = {"type": "integer", "minimum": -10, "maximum": -1}
        self.assertEqual(self.errors(-5, neg_schema), [])
        self.assertEqual(self.errors(-10, neg_schema), [])
        self.assertEqual(self.errors(-1, neg_schema), [])
        self.assertNotEqual(self.errors(-11, neg_schema), [])
        self.assertNotEqual(self.errors(0, neg_schema), [])

    def test_array_keywords(self) -> None:
        schema = {
            "type": "array",
            "minItems": 1,
            "maxItems": 2,
            "uniqueItems": True,
            "items": {"type": "integer"},
        }
        self.assertEqual(self.errors([1, 2], schema), [])
        self.assertNotEqual(self.errors([], schema), [])
        self.assertNotEqual(self.errors([1, 2, 3], schema), [])
        self.assertIn("repeats", self.errors([1, 1], schema)[0])
        self.assertIn("[1]", self.errors([1, "x"], schema)[0])
        # The validator uses Python equality for uniqueItems: 1 == True in
        # Python, so [1, True] is flagged as containing a duplicate. This
        # documents the current behaviour.
        mixed_unique_schema = {"type": "array", "uniqueItems": True}
        self.assertNotEqual(self.errors([1, True], mixed_unique_schema), [])
        self.assertNotEqual(self.errors([0, False], mixed_unique_schema), [])
        # A boundary array with exactly one element passes uniqueItems.
        self.assertEqual(self.errors([42], mixed_unique_schema), [])
        # An empty array passes uniqueItems.
        self.assertEqual(self.errors([], mixed_unique_schema), [])
        # Mixed-type arrays with actual duplicates are still rejected.
        self.assertNotEqual(self.errors(["a", "a"], mixed_unique_schema), [])

    def test_object_keywords(self) -> None:
        schema = {
            "type": "object",
            "required": ["a"],
            "additionalProperties": False,
            "properties": {"a": {"type": "integer"}, "b": {"type": "string"}},
        }
        self.assertEqual(self.errors({"a": 1, "b": "x"}, schema), [])
        self.assertIn("missing required property 'a'", self.errors({}, schema)[0])
        self.assertIn("unexpected property 'c'", self.errors({"a": 1, "c": 2}, schema)[0])
        self.assertIn("$.a", self.errors({"a": "no"}, schema)[0])

    def test_pattern_properties_and_additional_schema(self) -> None:
        schema = {
            "type": "object",
            "patternProperties": {"^[0-9]+$": {"type": "string"}},
            "additionalProperties": False,
        }
        self.assertEqual(self.errors({"28": "x"}, schema), [])
        self.assertNotEqual(self.errors({"abc": "x"}, schema), [])
        self.assertNotEqual(self.errors({"28": 1}, schema), [])
        extra = {"type": "object", "additionalProperties": {"type": "integer"}}
        self.assertEqual(self.errors({"a": 1}, extra), [])
        self.assertNotEqual(self.errors({"a": "x"}, extra), [])

    def test_min_properties(self) -> None:
        self.assertNotEqual(self.errors({}, {"type": "object", "minProperties": 1}), [])
        self.assertEqual(self.errors({"a": 1}, {"type": "object", "minProperties": 1}), [])

    def test_local_ref(self) -> None:
        schema = {
            "$defs": {"id": {"type": "string", "minLength": 1}},
            "properties": {"x": {"$ref": "#/$defs/id"}},
        }
        self.assertEqual(self.errors({"x": "a"}, schema), [])
        self.assertNotEqual(self.errors({"x": ""}, schema), [])

    def test_annotations_are_ignored(self) -> None:
        schema = {
            "$schema": "x",
            "$id": "y",
            "title": "t",
            "description": "d",
            "$comment": "c",
            "examples": [1],
            "default": 2,
            "type": "integer",
        }
        self.assertEqual(self.errors(1, schema), [])

    def test_a_keyword_the_validator_does_not_implement_is_an_error(self) -> None:
        for keyword in ("oneOf", "not", "dependencies", "contains", "propertyNames"):
            with self.assertRaises(lite.SchemaError, msg=keyword):
                lite.validate(1, {keyword: []})

    def test_all_of_subschemas(self) -> None:
        self.assertEqual(self.errors(3, {"allOf": [{"type": "integer"}, {"minimum": 2}]}), [])
        self.assertIn("expected string", self.errors(3, {"allOf": [{"type": "string"}]})[0])

    def test_all_of_reports_all_failures_in_array_order(self) -> None:
        errors = self.errors(3, {"allOf": [{"minimum": 5}, {"maximum": 1}]})
        self.assertEqual(len(errors), 2)
        self.assertIn("less than 5", errors[0])
        self.assertIn("greater than 1", errors[1])

    def test_all_of_with_sibling_keywords_and_type_mismatch(self) -> None:
        schema = {
            "type": "string",
            "required": ["x"],
            "properties": {"x": {"allOf": [{"type": "integer"}]}},
            "allOf": [{"const": 4}],
        }
        errors = self.errors({"x": "bad"}, schema)
        self.assertTrue(any("expected string" in error for error in errors))
        self.assertTrue(any("must equal 4" in error for error in errors))
        self.assertTrue(any("expected integer" in error for error in errors))

    def test_all_of_single_nested_and_boolean_subschemas(self) -> None:
        self.assertEqual(self.errors(1, {"allOf": [{"allOf": [True, {"type": "integer"}]}]}), [])
        self.assertEqual(self.errors(1, {"allOf": [True]}), [])
        self.assertEqual(self.errors(1, {"allOf": [False]}), ["$: no value is allowed here"])

    def test_all_of_local_ref(self) -> None:
        schema = {"$defs": {"positive": {"minimum": 1}}, "allOf": [{"$ref": "#/$defs/positive"}]}
        self.assertEqual(self.errors(2, schema), [])
        self.assertNotEqual(self.errors(0, schema), [])

    def test_all_of_nested_instance_paths(self) -> None:
        schema = {"properties": {"rows": {"items": {"allOf": [{"type": "integer"}]}}}}
        self.assertIn("$.rows[1]", self.errors({"rows": [1, "x"]}, schema)[0])

    def test_all_of_invalid_values_and_unsupported_subschema_keyword(self) -> None:
        for value in ([], {}):
            with self.assertRaisesRegex(lite.SchemaError, r"\$\.allOf"):
                lite.validate(1, {"allOf": value})
        with self.assertRaisesRegex(lite.SchemaError, r"\$\.allOf\[0\]"):
            lite.validate(1, {"allOf": [3]})
        with self.assertRaises(lite.SchemaError):
            lite.validate(1, {"allOf": [{"not": True}]})

    def test_fixture_and_verification_schemas_are_validated_for_real(self) -> None:
        for name in ("fixture-v1.schema.json", "verification-v1.schema.json"):
            with self.subTest(schema=name):
                schema = json.loads((REPO_ROOT / "schemas" / name).read_text(encoding="utf-8"))
                self.assertIn("missing required property", " ".join(self.errors({}, schema)))

    def test_a_remote_ref_is_an_error(self) -> None:
        with self.assertRaises(lite.SchemaError):
            lite.validate(1, {"$ref": "https://example.com/schema.json"})

    def test_an_unresolvable_ref_is_an_error(self) -> None:
        with self.assertRaises(lite.SchemaError):
            lite.validate(1, {"$ref": "#/nope"})

    def test_boolean_and_malformed_schemas_are_handled_explicitly(self) -> None:
        self.assertEqual(self.errors({"x": 1}, True), [])
        self.assertEqual(self.errors({"x": 1}, False), ["$: no value is allowed here"])
        with self.assertRaisesRegex(lite.SchemaError, "unknown JSON type 'decimal'"):
            self.errors(1, {"type": "decimal"})
        with self.assertRaisesRegex(lite.SchemaError, "schema must be an object or a boolean"):
            self.errors(1, None)

    def test_unrecognized_python_values_get_a_stable_type_name(self) -> None:
        errors = self.errors(object(), {"type": "string"})
        self.assertEqual(errors, ["$: expected string, got object"])

    def test_true_additional_properties_are_accepted(self) -> None:
        schema = {"type": "object", "additionalProperties": True}
        self.assertEqual(self.errors({"extra": {"anything": 1}}, schema), [])


class ConditionalTests(unittest.TestCase):
    """if / then / else (Draft 2020-12 section 10.2.2)."""

    SCHEMA = {
        "if": {"properties": {"surface": {"const": "rpc"}}},
        "then": {"required": ["method"]},
        "else": {"required": ["value"]},
    }

    def errors(self, document, schema) -> list[str]:
        return lite.validate(document, schema)

    def test_then_applies_when_if_passes(self) -> None:
        self.assertEqual(self.errors({"surface": "rpc", "method": "m"}, self.SCHEMA), [])
        self.assertEqual(
            self.errors({"surface": "rpc"}, self.SCHEMA),
            ["$: missing required property 'method'"],
        )

    def test_else_applies_when_if_fails(self) -> None:
        self.assertEqual(self.errors({"surface": "xdr", "value": 1}, self.SCHEMA), [])
        self.assertEqual(
            self.errors({"surface": "xdr"}, self.SCHEMA),
            ["$: missing required property 'value'"],
        )

    def test_the_failures_of_if_itself_are_never_reported(self) -> None:
        errors = self.errors({"surface": "xdr", "value": 1}, self.SCHEMA)
        self.assertEqual(errors, [])
        self.assertNotIn("rpc", " ".join(self.errors({"surface": "xdr"}, self.SCHEMA)))

    def test_an_if_on_an_absent_property_passes(self) -> None:
        # properties only constrains members that are present, so {} passes the
        # if and the then applies: the reference implementation does the same.
        self.assertEqual(self.errors({}, self.SCHEMA), ["$: missing required property 'method'"])

    def test_if_without_then_or_else_constrains_nothing(self) -> None:
        self.assertEqual(self.errors({"surface": "xdr"}, {"if": {"required": ["x"]}}), [])
        self.assertEqual(
            self.errors({}, {"if": {"required": ["x"]}, "then": {"required": ["y"]}}), []
        )
        self.assertEqual(
            self.errors({"x": 1}, {"if": {"required": ["x"]}, "else": {"required": ["y"]}}),
            [],
        )

    def test_then_and_else_without_if_have_no_effect(self) -> None:
        self.assertEqual(self.errors({}, {"then": False, "else": False}), [])

    def test_boolean_subschemas(self) -> None:
        self.assertEqual(self.errors(1, {"if": True, "then": True, "else": False}), [])
        self.assertEqual(
            self.errors(1, {"if": False, "else": False}), ["$: no value is allowed here"]
        )

    def test_nested_paths_and_sibling_keywords(self) -> None:
        schema = {
            "type": "object",
            "properties": {"items": {"items": self.SCHEMA}},
        }
        errors = self.errors(
            {"items": [{"surface": "rpc", "method": "m"}, {"surface": "rpc"}]}, schema
        )
        self.assertEqual(errors, ["$.items[1]: missing required property 'method'"])

    def test_malformed_conditionals_are_schema_errors(self) -> None:
        with self.assertRaisesRegex(lite.SchemaError, r"\$\.if"):
            lite.validate(1, {"if": []})
        with self.assertRaisesRegex(lite.SchemaError, r"\$\.then"):
            lite.validate(1, {"if": True, "then": 3})
        with self.assertRaisesRegex(lite.SchemaError, r"\$\.else"):
            lite.validate(1, {"if": False, "else": "no"})
        with self.assertRaisesRegex(lite.SchemaError, "unsupported schema keyword"):
            lite.validate(1, {"if": {"not": {}}})


class AnyOfTests(unittest.TestCase):
    """anyOf (Draft 2020-12 section 10.2.1.2)."""

    SCHEMA = {"anyOf": [{"required": ["min"]}, {"required": ["max"]}]}

    def errors(self, document, schema) -> list[str]:
        return lite.validate(document, schema)

    def test_one_matching_alternative_is_enough(self) -> None:
        self.assertEqual(self.errors({"min": 1}, self.SCHEMA), [])
        self.assertEqual(self.errors({"max": 1}, self.SCHEMA), [])
        self.assertEqual(self.errors({"min": 1, "max": 2}, self.SCHEMA), [])

    def test_no_matching_alternative_is_one_error(self) -> None:
        errors = self.errors({}, self.SCHEMA)
        self.assertEqual(len(errors), 1)
        self.assertIn("does not match any of the 2 anyOf alternative(s)", errors[0])
        self.assertIn("missing required property 'min'", errors[0])

    def test_failures_inside_a_branch_that_does_not_match_are_not_reported(self) -> None:
        schema = {"anyOf": [{"type": "string"}, {"type": "integer", "minimum": 5}]}
        self.assertEqual(self.errors("x", schema), [])
        self.assertEqual(self.errors(7, schema), [])
        self.assertEqual(len(self.errors(3, schema)), 1)

    def test_boolean_alternatives(self) -> None:
        self.assertEqual(self.errors(1, {"anyOf": [False, True]}), [])
        self.assertEqual(len(self.errors(1, {"anyOf": [False]})), 1)

    def test_nested_path(self) -> None:
        schema = {"properties": {"range": self.SCHEMA}}
        self.assertTrue(self.errors({"range": {}}, schema)[0].startswith("$.range: "))

    def test_malformed_anyof_is_a_schema_error(self) -> None:
        for value in ([], {}, "x"):
            with self.assertRaisesRegex(lite.SchemaError, r"\$\.anyOf"):
                lite.validate(1, {"anyOf": value})
        with self.assertRaisesRegex(lite.SchemaError, r"\$\.anyOf\[1\]"):
            lite.validate(1, {"anyOf": [True, 3]})


class DateTimeFormatTests(unittest.TestCase):
    """format: date-time, asserted per RFC 3339 section 5.6."""

    SCHEMA = {"type": "string", "format": "date-time"}

    def errors(self, document, schema=None) -> list[str]:
        return lite.validate(document, schema or self.SCHEMA)

    def test_valid_date_times(self) -> None:
        for value in (
            "2026-12-20T13:22:41Z",
            "2026-12-20T13:22:41.250Z",
            "2026-12-20t13:22:41z",
            "2026-12-20T13:22:41+01:00",
            "2026-12-20T13:22:41-08:00",
            "2026-12-20T13:22:41.5-00:00",
            "2024-02-29T00:00:00Z",
            "2000-02-29T00:00:00Z",
            "2026-12-31T23:59:60Z",
            "2027-01-01T00:59:60+01:00",
            "2026-12-31T15:59:60-08:00",
            "0000-01-01T00:00:00Z",
        ):
            with self.subTest(value=value):
                self.assertEqual(self.errors(value), [])

    def test_invalid_date_times(self) -> None:
        for value in (
            "",
            "2026-12-20",
            "13:22:41Z",
            "2026-12-20T13:22:41",
            "2026-12-20 13:22:41Z",
            "2026-12-20T13:22Z",
            "2026-12-20T13:22:41.Z",
            "2026-13-01T00:00:00Z",
            "2026-00-01T00:00:00Z",
            "2026-04-31T00:00:00Z",
            "2026-02-29T00:00:00Z",
            "1900-02-29T00:00:00Z",
            "2026-12-00T00:00:00Z",
            "2026-12-20T24:00:00Z",
            "2026-12-20T13:60:00Z",
            "2026-12-20T13:22:61Z",
            "2026-12-20T12:00:60Z",
            "2026-12-31T23:59:60+01:00",
            "2026-12-20T13:22:41+24:00",
            "2026-12-20T13:22:41+0100",
            "2026-12-20T13:22:41Z\n",
            " 2026-12-20T13:22:41Z",
            "2026-12-20T13:22:41\u00a0Z",
            "\u0662\u0660\u0662\u0666-12-20T13:22:41Z",
        ):
            with self.subTest(value=value):
                errors = self.errors(value)
                self.assertEqual(len(errors), 1)
                self.assertIn("is not a valid date-time", errors[0])

    def test_non_strings_are_not_checked(self) -> None:
        schema = {"format": "date-time"}
        for value in (0, 1.5, True, None, [], {}):
            with self.subTest(value=value):
                self.assertEqual(self.errors(value, schema), [])

    def test_format_and_pattern_are_both_applied(self) -> None:
        schema = {"type": "string", "format": "date-time", "pattern": "Z$"}
        self.assertEqual(self.errors("2026-12-20T13:22:41Z", schema), [])
        self.assertEqual(len(self.errors("2026-12-20T13:22:41+01:00", schema)), 1)
        self.assertEqual(len(self.errors("2026-02-30T00:00:00Z", schema)), 1)

    def test_other_formats_are_schema_errors(self) -> None:
        for value in ("date", "email", "uri", "", 3, None, ["date-time"]):
            with self.subTest(value=value):
                with self.assertRaisesRegex(lite.SchemaError, "unsupported format"):
                    lite.validate("x", {"format": value})


class RegistrySchemaTests(unittest.TestCase):
    """The registry schema is checked for real, not mirrored by predicates."""

    SCHEMA = json.loads(
        (REPO_ROOT / "schemas" / "registry-v1.schema.json").read_text(encoding="utf-8")
    )
    SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"

    def manifest(self) -> dict:
        return {
            "registryVersion": 1,
            "protocol": 28,
            "fixtures": [
                {
                    "id": "p28-xdr-a",
                    "path": "xdr/a.toml",
                    "sha256": self.SHA,
                    "surface": "xdr",
                    "category": "cap-0083",
                    "description": "d",
                    "payloads": [],
                }
            ],
            "packDigest": "sha256:" + self.SHA,
        }

    def test_the_schema_uses_only_supported_keywords(self) -> None:
        # Raises SchemaError on any keyword the validator does not implement.
        lite.validate(self.manifest(), self.SCHEMA)

    def test_a_valid_manifest_conforms(self) -> None:
        self.assertEqual(lite.validate(self.manifest(), self.SCHEMA), [])

    def test_violations_are_reported_with_a_location(self) -> None:
        bad = self.manifest()
        bad["registryVersion"] = 2
        bad["fixtures"][0]["sha256"] = "XYZ"
        bad["fixtures"][0]["surface"] = "grpc"
        bad["packDigest"] = "md5:abc"
        bad["extra"] = True
        text = "\n".join(lite.validate(bad, self.SCHEMA))
        self.assertIn("$.registryVersion", text)
        self.assertIn("$.fixtures[0].sha256", text)
        self.assertIn("$.fixtures[0].surface", text)
        self.assertIn("$.packDigest", text)
        self.assertIn("unexpected property 'extra'", text)

    def test_an_empty_fixture_list_is_rejected(self) -> None:
        bad = self.manifest()
        bad["fixtures"] = []
        self.assertIn("fewer than 1", "\n".join(lite.validate(bad, self.SCHEMA)))

    def test_a_trailing_newline_fails_the_anchored_patterns(self) -> None:
        # The digest, path and packDigest patterns are anchored; a value
        # carrying a trailing newline must not pass them (issue #446).
        bad = self.manifest()
        bad["fixtures"][0]["sha256"] = self.SHA + "\n"
        bad["fixtures"][0]["path"] = "xdr/a.toml\n"
        bad["packDigest"] = "sha256:" + self.SHA + "\n"
        text = "\n".join(lite.validate(bad, self.SCHEMA))
        self.assertIn("$.fixtures[0].sha256", text)
        self.assertIn("$.fixtures[0].path", text)
        self.assertIn("$.packDigest", text)
        self.assertIn("does not match pattern", text)


class MalformedConstraintTypeTests(unittest.TestCase):
    """Issue #796: malformed keyword values are SchemaError, not TypeError."""

    def assert_schema_error(self, document, schema, path: str) -> None:
        with self.assertRaises(lite.SchemaError) as caught:
            lite.validate(document, schema)
        self.assertIn(path, str(caught.exception))

    def test_non_integer_length_bounds(self) -> None:
        for keyword in ("minLength", "maxLength", "minItems", "maxItems", "minProperties"):
            for value in ("1", 1.5, True, -1, None, []):
                with self.subTest(keyword=keyword, value=value):
                    self.assert_schema_error("x", {keyword: value}, f"$.{keyword}")

    def test_non_numeric_and_boolean_numeric_bounds(self) -> None:
        for keyword in ("minimum", "maximum"):
            for value in (True, False, "0", None, [], float("nan"), float("inf")):
                with self.subTest(keyword=keyword, value=value):
                    self.assert_schema_error(0, {keyword: value}, f"$.{keyword}")

    def test_malformed_constraint_path_is_the_schema_path(self) -> None:
        schema = {
            "type": "object",
            "properties": {"id": {"type": "string", "minLength": "2"}},
        }
        self.assert_schema_error({"id": "a"}, schema, "$.properties.id")

    def test_malformed_non_numeric_keyword_values(self) -> None:
        self.assert_schema_error(1, {"pattern": 3}, "$.pattern")
        self.assert_schema_error(1, {"patternProperties": []}, "$.patternProperties")
        self.assert_schema_error(1, {"properties": []}, "$.properties")
        self.assert_schema_error({}, {"required": "x"}, "$.required")
        self.assert_schema_error(1, {"enum": "x"}, "$.enum")
        self.assert_schema_error([], {"uniqueItems": "yes"}, "$.uniqueItems")
        self.assert_schema_error(1, {"type": []}, "$.type")
        self.assert_schema_error(1, {"type": 3}, "$.type")
        self.assert_schema_error(1, {"items": 3}, "$.items")
        self.assert_schema_error(1, {"$ref": 3}, "$ref")

    def test_valid_and_boundary_constraints_still_work(self) -> None:
        self.assertEqual(lite.validate("", {"minLength": 0}), [])
        self.assertEqual(lite.validate(0, {"minimum": 0, "maximum": 0}), [])
        self.assertEqual(lite.validate(0, {"minimum": -1.5, "maximum": 0.5}), [])
        self.assertEqual(lite.validate([], {"minItems": 0, "maxItems": 0}), [])
        self.assertEqual(lite.validate({}, {"minProperties": 0}), [])
        self.assertEqual(lite.validate([1], {"uniqueItems": True}), [])


class RefResolutionTests(unittest.TestCase):
    """Issue #795: JSON Pointer arrays, empty segments, and $ref cycles."""

    def test_ref_into_a_list_uses_the_numeric_index(self) -> None:
        schema = {
            "$defs": {"choice": [{"type": "string"}, {"type": "integer"}]},
            "$ref": "#/$defs/choice/1",
        }
        self.assertEqual(lite.validate(1, schema), [])
        errors = lite.validate("x", schema)
        self.assertEqual(len(errors), 1)
        self.assertIn("expected integer", errors[0])

    def test_ref_into_a_list_rejects_bad_or_missing_indices(self) -> None:
        for pointer in (
            "#/$defs/choice/2",
            "#/$defs/choice/-",
            "#/$defs/choice/01",
            "#/$defs/choice/x",
        ):
            with self.subTest(pointer=pointer):
                with self.assertRaises(lite.SchemaError):
                    lite.validate(1, {"$defs": {"choice": [True]}, "$ref": pointer})

    def test_ref_keeps_empty_pointer_segments(self) -> None:
        schema = {
            "$defs": {"": {"type": "string"}},
            "$ref": "#/$defs/",
        }
        self.assertEqual(lite.validate("x", schema), [])
        self.assertNotEqual(lite.validate(1, schema), [])

        nested_empty = {
            "$defs": {"outer": {"": {"type": "string"}}},
            "$ref": "#/$defs/outer/",
        }
        self.assertEqual(lite.validate("x", nested_empty), [])
        self.assertNotEqual(lite.validate(1, nested_empty), [])

        root = {"": "empty-key-target"}
        self.assertEqual(lite._resolve("#/", root), "empty-key-target")
        self.assertIs(lite._resolve("#", root), root)

    def test_invalid_pointer_syntax_is_a_schema_error(self) -> None:
        for pointer in ("#not-a-pointer", "#/$defs"):
            with self.subTest(pointer=pointer):
                with self.assertRaises(lite.SchemaError):
                    lite.validate(1, {"$defs": {"x": True}, "$ref": pointer})

    def test_self_and_mutual_ref_cycles_raise_schema_error(self) -> None:
        cases = {
            "self": {"$ref": "#"},
            "direct": {"$defs": {"a": {"$ref": "#/$defs/a"}}, "$ref": "#/$defs/a"},
            "mutual": {
                "$defs": {
                    "a": {"$ref": "#/$defs/b"},
                    "b": {"$ref": "#/$defs/a"},
                },
                "$ref": "#/$defs/a",
            },
            "via_all_of": {
                "$defs": {"a": {"allOf": [{"$ref": "#/$defs/a"}]}},
                "$ref": "#/$defs/a",
            },
        }
        for name, schema in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(lite.SchemaError) as caught:
                    lite.validate(1, schema)
                self.assertIn("cycle", str(caught.exception))

    def test_recursive_ref_through_a_child_property_is_still_valid(self) -> None:
        schema = {
            "$defs": {
                "node": {
                    "type": "object",
                    "properties": {"next": {"$ref": "#/$defs/node"}},
                }
            },
            "$ref": "#/$defs/node",
        }
        self.assertEqual(lite.validate({"next": {"next": {}}}, schema), [])
        errors = lite.validate({"next": {"next": 1}}, schema)
        self.assertEqual(len(errors), 1)
        self.assertIn("$.next.next", errors[0])

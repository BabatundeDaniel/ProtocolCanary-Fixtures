"""Focused offline checks for Protocol 30 CAP-84 decode-failure vectors (issue #702).

Each malformed vector is derived from the committed CAP-84 source fixture
``p30-xdr-cap0084-muxed-contract-address-roundtrip`` with a single documented
mutation or truncation boundary. Tests verify that ``tests/scval_xdr.py``
rejects each malformed payload for the expected reason and that restoring the
mutated field or truncated bytes produces the valid source value that decodes
and round-trips byte-for-byte.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests import scval_xdr  # noqa: E402
from tools.validate import validate  # noqa: E402

PACK = ROOT / "protocol-30"
FIXTURE_DIR = PACK / "xdr" / "cap-0084"
RECORD_DIR = PACK / "evidence" / "records"

SOURCE_ID = "p30-xdr-cap0084-muxed-contract-address-roundtrip"
INVALID_ADDRESS_TYPE_ID = "p30-xdr-cap0084-muxed-contract-invalid-address-type-decode-failure"
TRUNCATED_ID_ID = "p30-xdr-cap0084-muxed-contract-truncated-id-decode-failure"
TRUNCATED_CONTRACT_ID_ID = "p30-xdr-cap0084-muxed-contract-truncated-contract-id-decode-failure"
ALL_IDS = (
    INVALID_ADDRESS_TYPE_ID,
    TRUNCATED_ID_ID,
    TRUNCATED_CONTRACT_ID_ID,
)

CAP_COMMIT = "1ae39233055a0fb94bb737650a39ede8d77d924c"
EXPECTED_SOURCE_VALUE = (
    "address",
    {
        "type": "muxed-contract",
        "id": 0x0102030405060708,
        "contract_id": b"\x22" * 32,
    },
)


def _load(fixture_id: str) -> tuple[dict, str, bytes, Path]:
    path = FIXTURE_DIR / f"{fixture_id}.toml"
    text = path.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    return data, text, base64.b64decode(data["value_base64"], validate=True), path


class Cap84DecodeFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        _, _, self.source, _ = _load(SOURCE_ID)

    def test_metadata_validation_and_provenance(self) -> None:
        for fixture_id in ALL_IDS:
            with self.subTest(fixture_id=fixture_id):
                data, text, _, path = _load(fixture_id)
                report = validate.Report()
                fixture = validate.load_fixture(path, report)
                validate.validate_xdr_body(fixture, report)
                self.assertEqual(report.errors, [])
                self.assertEqual(data["id"], fixture_id)
                self.assertEqual(data["protocol"], 30)
                self.assertEqual(data["surface"], "xdr")
                self.assertEqual(data["category"], "cap-0084")
                self.assertEqual(data["type"], "ScVal")
                self.assertEqual(data["kind"], "decode-failure")
                self.assertIn(CAP_COMMIT, data["source_reference"])
                self.assertIn("rs-stellar-xdr", text)
                self.assertIn("v30.0.0", text)
                self.assertIn("not a captured or deployed", text)

    def test_source_vector_is_valid_48_byte_muxed_contract(self) -> None:
        self.assertEqual(len(self.source), 48)
        self.assertEqual(self.source[0:4], scval_xdr.SCV_ADDRESS.to_bytes(4, "big"))
        self.assertEqual(
            self.source[4:8], scval_xdr.SC_ADDRESS_TYPE_MUXED_CONTRACT.to_bytes(4, "big")
        )
        self.assertEqual(scval_xdr.decode(self.source), EXPECTED_SOURCE_VALUE)
        self.assertEqual(scval_xdr.encode(EXPECTED_SOURCE_VALUE), self.source)

    def test_invalid_address_type_discriminant_is_rejected_and_restorable(self) -> None:
        data, _, raw, _ = _load(INVALID_ADDRESS_TYPE_ID)
        expected = self.source[:4] + (6).to_bytes(4, "big") + self.source[8:]
        self.assertEqual(raw, expected)
        self.assertEqual(int.from_bytes(raw[4:8], "big"), 6)

        with self.assertRaisesRegex(scval_xdr.XdrDecodeError, r"unsupported SCAddressType 6"):
            scval_xdr.decode(raw)
        with self.assertRaisesRegex(scval_xdr.XdrDecodeError, r"unsupported SCAddressType 6"):
            scval_xdr.decode_base64(data["value_base64"])

        restored = raw[:4] + (5).to_bytes(4, "big") + raw[8:]
        self.assertEqual(restored, self.source)
        decoded = scval_xdr.decode(restored)
        self.assertEqual(decoded, EXPECTED_SOURCE_VALUE)
        self.assertEqual(scval_xdr.encode(decoded), restored)

    def test_truncated_muxed_id_is_rejected_at_boundary_and_restorable(self) -> None:
        data, _, raw, _ = _load(TRUNCATED_ID_ID)
        self.assertEqual(len(raw), 12)
        self.assertEqual(raw, self.source[:12])

        with self.assertRaisesRegex(
            scval_xdr.XdrDecodeError, r"truncated: needed 8 byte\(s\) but only 4 remain"
        ):
            scval_xdr.decode(raw)
        with self.assertRaisesRegex(
            scval_xdr.XdrDecodeError, r"truncated: needed 8 byte\(s\) but only 4 remain"
        ):
            scval_xdr.decode_base64(data["value_base64"])

        restored = raw + self.source[12:]
        self.assertEqual(restored, self.source)
        decoded = scval_xdr.decode(restored)
        self.assertEqual(decoded, EXPECTED_SOURCE_VALUE)
        self.assertEqual(scval_xdr.encode(decoded), restored)

    def test_truncated_contract_id_is_rejected_at_boundary_and_restorable(self) -> None:
        data, _, raw, _ = _load(TRUNCATED_CONTRACT_ID_ID)
        self.assertEqual(len(raw), 32)
        self.assertEqual(raw, self.source[:32])

        with self.assertRaisesRegex(
            scval_xdr.XdrDecodeError, r"truncated: needed 32 byte\(s\) but only 16 remain"
        ):
            scval_xdr.decode(raw)
        with self.assertRaisesRegex(
            scval_xdr.XdrDecodeError, r"truncated: needed 32 byte\(s\) but only 16 remain"
        ):
            scval_xdr.decode_base64(data["value_base64"])

        restored = raw + self.source[32:]
        self.assertEqual(restored, self.source)
        decoded = scval_xdr.decode(restored)
        self.assertEqual(decoded, EXPECTED_SOURCE_VALUE)
        self.assertEqual(scval_xdr.encode(decoded), restored)

    def test_structural_evidence_records_bind_exact_fixture_hashes(self) -> None:
        for fixture_id in ALL_IDS:
            with self.subTest(fixture_id=fixture_id):
                _, _, _, fixture_path = _load(fixture_id)
                record = json.loads(
                    (RECORD_DIR / f"{fixture_id}.json").read_text(encoding="utf-8")
                )
                self.assertEqual(record["fixtureId"], fixture_id)
                self.assertEqual(
                    record["fixtureSha256"],
                    hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
                )
                self.assertEqual(record["method"], "structural")
                self.assertEqual(record["outcome"], "matched")
                self.assertIsNone(record["evidenceRef"])
                self.assertNotIn("network", record)


if __name__ == "__main__":
    unittest.main()

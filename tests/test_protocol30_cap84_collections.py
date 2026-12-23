"""Focused offline checks for CAP-84 muxed-contract addresses in ScVal collections (issue #703).

Covers Protocol 30 ``ScVal::Vec`` and ``ScVal::Map`` fixtures carrying nested
``SC_ADDRESS_TYPE_MUXED_CONTRACT`` addresses, asserting wire layout, exact
contract ID and unsigned 64-bit muxed ID preservation, byte-for-byte roundtrip
with ``tests/scval_xdr.py``, and structural evidence records.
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

VEC_FIXTURE_ID = "p30-xdr-cap0084-scval-vec-muxed-contract"
MAP_FIXTURE_ID = "p30-xdr-cap0084-scval-map-muxed-contract"

VEC_CONTRACT_ID = b"\x22" * 32
VEC_MUXED_ID = 0x0102030405060708
EXPECTED_VEC = (
    "vec",
    [
        (
            "address",
            {
                "type": "muxed-contract",
                "id": VEC_MUXED_ID,
                "contract_id": VEC_CONTRACT_ID,
            },
        )
    ],
)

MAP_KEY = "dest"
MAP_CONTRACT_ID = b"\x33" * 32
MAP_MUXED_ID = 2**64 - 1
EXPECTED_MAP = (
    "map",
    [
        (
            ("symbol", MAP_KEY),
            (
                "address",
                {
                    "type": "muxed-contract",
                    "id": MAP_MUXED_ID,
                    "contract_id": MAP_CONTRACT_ID,
                },
            ),
        )
    ],
)

EXISTING_TOP_LEVEL_IDS = (
    "p30-xdr-cap0084-muxed-contract-address-roundtrip",
    "p30-xdr-cap0084-muxed-contract-id-zero",
    "p30-xdr-cap0084-muxed-contract-id-u64-max",
)


def _load(fixture_id: str) -> tuple[dict, str, bytes, Path]:
    path = FIXTURE_DIR / f"{fixture_id}.toml"
    text = path.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    return data, text, base64.b64decode(data["value_base64"], validate=True), path


class Cap84ScValCollectionTests(unittest.TestCase):
    def test_collection_fixtures_pass_schema_and_provenance_checks(self) -> None:
        for fixture_id in (VEC_FIXTURE_ID, MAP_FIXTURE_ID):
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
                self.assertEqual(data["kind"], "roundtrip")
                self.assertIn("v30.0.0", text)
                self.assertIn("not a captured or deployed", text)

    def test_vec_fixture_wire_layout_and_roundtrip_preserve_nested_fields(self) -> None:
        data, _, raw, _ = _load(VEC_FIXTURE_ID)
        self.assertEqual(len(raw), 60)
        self.assertEqual(raw[0:4], scval_xdr.SCV_VEC.to_bytes(4, "big"))
        self.assertEqual(raw[4:8], (1).to_bytes(4, "big"))
        self.assertEqual(raw[8:12], (1).to_bytes(4, "big"))
        self.assertEqual(raw[12:16], scval_xdr.SCV_ADDRESS.to_bytes(4, "big"))
        self.assertEqual(
            raw[16:20], scval_xdr.SC_ADDRESS_TYPE_MUXED_CONTRACT.to_bytes(4, "big")
        )
        self.assertEqual(raw[20:28], VEC_MUXED_ID.to_bytes(8, "big"))
        self.assertEqual(raw[28:60], VEC_CONTRACT_ID)

        decoded = scval_xdr.decode(raw)
        self.assertEqual(decoded, EXPECTED_VEC)
        self.assertEqual(scval_xdr.decode_base64(data["value_base64"]), EXPECTED_VEC)

        address = decoded[1][0][1]
        self.assertEqual(address["type"], "muxed-contract")
        self.assertEqual(address["id"], VEC_MUXED_ID)
        self.assertEqual(address["contract_id"], VEC_CONTRACT_ID)

        self.assertEqual(scval_xdr.encode(decoded), raw)
        self.assertEqual(scval_xdr.encode_base64(decoded), data["value_base64"])
        self.assertEqual(scval_xdr.from_json(scval_xdr.to_json(decoded)), decoded)

    def test_map_fixture_wire_layout_and_roundtrip_preserve_u64_max_id(self) -> None:
        data, _, raw, _ = _load(MAP_FIXTURE_ID)
        self.assertEqual(len(raw), 72)
        self.assertEqual(raw[0:4], scval_xdr.SCV_MAP.to_bytes(4, "big"))
        self.assertEqual(raw[4:8], (1).to_bytes(4, "big"))
        self.assertEqual(raw[8:12], (1).to_bytes(4, "big"))
        self.assertEqual(raw[12:16], scval_xdr.SCV_SYMBOL.to_bytes(4, "big"))
        self.assertEqual(raw[16:20], len(MAP_KEY).to_bytes(4, "big"))
        self.assertEqual(raw[20:24], MAP_KEY.encode("ascii"))
        self.assertEqual(raw[24:28], scval_xdr.SCV_ADDRESS.to_bytes(4, "big"))
        self.assertEqual(
            raw[28:32], scval_xdr.SC_ADDRESS_TYPE_MUXED_CONTRACT.to_bytes(4, "big")
        )
        self.assertEqual(raw[32:40], MAP_MUXED_ID.to_bytes(8, "big"))
        self.assertEqual(raw[40:72], MAP_CONTRACT_ID)

        decoded = scval_xdr.decode(raw)
        self.assertEqual(decoded, EXPECTED_MAP)
        self.assertEqual(scval_xdr.decode_base64(data["value_base64"]), EXPECTED_MAP)

        key, value = decoded[1][0]
        self.assertEqual(key, ("symbol", MAP_KEY))
        self.assertEqual(value[0], "address")
        self.assertEqual(value[1]["type"], "muxed-contract")
        self.assertEqual(value[1]["id"], MAP_MUXED_ID)
        self.assertGreater(value[1]["id"], 2**63 - 1)
        self.assertEqual(value[1]["contract_id"], MAP_CONTRACT_ID)

        self.assertEqual(scval_xdr.encode(decoded), raw)
        self.assertEqual(scval_xdr.encode_base64(decoded), data["value_base64"])
        self.assertEqual(scval_xdr.from_json(scval_xdr.to_json(decoded)), decoded)

    def test_structural_evidence_records_bind_exact_fixture_hashes(self) -> None:
        for fixture_id in (VEC_FIXTURE_ID, MAP_FIXTURE_ID):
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

    def test_existing_top_level_cap84_fixtures_and_records_remain_present(self) -> None:
        for fixture_id in EXISTING_TOP_LEVEL_IDS:
            with self.subTest(fixture_id=fixture_id):
                _, _, _, fixture_path = _load(fixture_id)
                record = json.loads(
                    (RECORD_DIR / f"{fixture_id}.json").read_text(encoding="utf-8")
                )
                self.assertEqual(
                    record["fixtureSha256"],
                    hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
                )


if __name__ == "__main__":
    unittest.main()

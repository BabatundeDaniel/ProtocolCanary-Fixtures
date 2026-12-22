"""Focused tests for the CAP-84 muxed-contract LedgerEntry fixtures (issue #704).

The payloads are synthetic. The expected fields are the ones the fixtures'
generator passed to the official ``stellar-xdr`` 30.0.0 crate.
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

from tests import xdr_codec  # noqa: E402
from tools.validate import validate  # noqa: E402

PACK = ROOT / "protocol-30"
CONTRACT_ID = b"\x22" * 32
CASES = {
    "p30-xdr-cap0084-ledger-entry-muxed-contract-id-zero": 0,
    "p30-xdr-cap0084-ledger-entry-muxed-contract-id-u64-max": 2**64 - 1,
}
# lastModifiedLedgerSeq, CONTRACT_DATA (6), ExtensionPoint V0.
PREFIX = (1_234_569).to_bytes(4, "big") + (6).to_bytes(4, "big") + bytes(4)
ADDRESS_OFFSET = len(PREFIX)
ID_OFFSET = ADDRESS_OFFSET + 4
CONTRACT_ID_OFFSET = ID_OFFSET + 8
KEY_OFFSET = CONTRACT_ID_OFFSET + 32


def fixture_path(fixture_id: str) -> Path:
    return PACK / "xdr" / "cap-0084" / f"{fixture_id}.toml"


def load(fixture_id: str) -> tuple[dict, bytes]:
    data = tomllib.loads(fixture_path(fixture_id).read_text(encoding="utf-8"))
    return data, base64.b64decode(data["value_base64"], validate=True)


class Cap84LedgerEntryTests(unittest.TestCase):
    def test_fixtures_are_valid_protocol_30_ledger_entries(self) -> None:
        for fixture_id in CASES:
            with self.subTest(fixture_id):
                report = validate.Report()
                fixture = validate.load_fixture(fixture_path(fixture_id), report)
                validate.validate_xdr_body(fixture, report)
                self.assertEqual(report.errors, [])
                self.assertEqual(fixture.data["id"], fixture_id)
                self.assertEqual(fixture.data["protocol"], 30)
                self.assertEqual(fixture.data["type"], "LedgerEntry")
                self.assertEqual(fixture.data["kind"], "roundtrip")

    def test_wire_layout_places_the_muxed_address_in_the_entry(self) -> None:
        for fixture_id, muxed_id in CASES.items():
            with self.subTest(fixture_id):
                _, raw = load(fixture_id)
                self.assertEqual(raw[:ADDRESS_OFFSET], PREFIX)
                self.assertEqual(raw[ADDRESS_OFFSET:ID_OFFSET], (5).to_bytes(4, "big"))
                self.assertEqual(raw[ID_OFFSET:CONTRACT_ID_OFFSET], muxed_id.to_bytes(8, "big"))
                self.assertEqual(raw[CONTRACT_ID_OFFSET:KEY_OFFSET], CONTRACT_ID)

    def test_decoded_fields_and_exact_roundtrip(self) -> None:
        for fixture_id, muxed_id in CASES.items():
            with self.subTest(fixture_id):
                _, raw = load(fixture_id)
                entry = xdr_codec.decode_xdr("LedgerEntry", raw)
                self.assertEqual(entry.last_modified_ledger_seq, 1_234_569)
                self.assertEqual(entry.entry_type, xdr_codec.LEDGER_ENTRY_TYPE_CONTRACT_DATA)
                self.assertIsNone(entry.ext_v1)
                data = entry.contract_data
                self.assertEqual(
                    data.contract.address_type, xdr_codec.SC_ADDRESS_TYPE_MUXED_CONTRACT
                )
                self.assertEqual(data.contract.address_type, 5)
                self.assertEqual(data.contract.muxed_contract.id, muxed_id)
                self.assertEqual(data.contract.muxed_contract.contract_id, CONTRACT_ID)
                self.assertIsNone(data.contract.contract_id)
                self.assertEqual(data.key, ("symbol", "counter"))
                self.assertEqual(data.durability, 1)
                self.assertEqual(data.val, ("u32", 42))
                self.assertEqual(xdr_codec.encode_xdr("LedgerEntry", entry), raw)

    def test_endpoints_differ_only_in_the_muxed_id(self) -> None:
        zero, maximum = (load(fixture_id)[1] for fixture_id in CASES)
        self.assertEqual(sorted(CASES.values()), [0, 2**64 - 1])
        self.assertEqual(zero[:ID_OFFSET], maximum[:ID_OFFSET])
        self.assertEqual(zero[CONTRACT_ID_OFFSET:], maximum[CONTRACT_ID_OFFSET:])

    def test_malformed_payloads_are_rejected(self) -> None:
        for fixture_id in CASES:
            _, raw = load(fixture_id)
            for name, payload in (
                ("truncated in muxed id", raw[: ID_OFFSET + 4]),
                ("truncated in contract id", raw[: CONTRACT_ID_OFFSET + 16]),
                ("truncated before ext", raw[:-4]),
                ("trailing bytes", raw + bytes(4)),
                (
                    "unassigned address type 6",
                    raw[:ADDRESS_OFFSET] + (6).to_bytes(4, "big") + raw[ID_OFFSET:],
                ),
                # The plain contract arm is 8 bytes shorter, so relabelling the
                # address must not decode.
                (
                    "relabelled as plain contract",
                    raw[:ADDRESS_OFFSET] + (1).to_bytes(4, "big") + raw[ID_OFFSET:],
                ),
            ):
                with self.subTest(fixture=fixture_id, case=name):
                    with self.assertRaises(xdr_codec.XdrCodecError):
                        xdr_codec.decode_xdr("LedgerEntry", payload)

    def test_evidence_records_bind_the_fixture_bytes(self) -> None:
        for fixture_id in CASES:
            with self.subTest(fixture_id):
                record = json.loads(
                    (PACK / "evidence" / "records" / f"{fixture_id}.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(record["fixtureId"], fixture_id)
                self.assertEqual(record["method"], "structural")
                self.assertEqual(
                    record["fixtureSha256"],
                    hashlib.sha256(fixture_path(fixture_id).read_bytes()).hexdigest(),
                )


if __name__ == "__main__":
    unittest.main()

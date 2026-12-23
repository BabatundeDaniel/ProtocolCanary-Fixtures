"""Focused tests for the CAP-84 muxed-contract ContractExecutable fixtures (issue #705).

The payloads are synthetic. The expected fields are the ones the fixtures'
headers describe for the pinned stellar-xdr v30.0.0 layout.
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
TAG = "fleet-v1"
CASES = {
    "p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-zero": 0,
    "p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-u64-max": 2**64 - 1,
}
# ContractExecutable EXTERNAL_REF (2), SC_ADDRESS_TYPE_MUXED_CONTRACT (5).
PREFIX = (2).to_bytes(4, "big") + (5).to_bytes(4, "big")
ID_OFFSET = len(PREFIX)
CONTRACT_ID_OFFSET = ID_OFFSET + 8
TAG_LENGTH_OFFSET = CONTRACT_ID_OFFSET + 32
TAG_OFFSET = TAG_LENGTH_OFFSET + 4


def fixture_path(fixture_id: str) -> Path:
    return PACK / "xdr" / "cap-0084" / f"{fixture_id}.toml"


def load(fixture_id: str) -> tuple[dict, bytes, Path]:
    path = fixture_path(fixture_id)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return data, base64.b64decode(data["value_base64"], validate=True), path


class Cap84ExternalRefMuxedOwnerTests(unittest.TestCase):
    def test_fixtures_are_valid_protocol_30_contract_executables(self) -> None:
        for fixture_id in CASES:
            with self.subTest(fixture_id):
                path = fixture_path(fixture_id)
                report = validate.Report()
                fixture = validate.load_fixture(path, report)
                validate.validate_xdr_body(fixture, report)
                self.assertEqual(report.errors, [])
                data = fixture.data
                self.assertEqual(data["id"], fixture_id)
                self.assertEqual(data["protocol"], 30)
                self.assertEqual(data["surface"], "xdr")
                self.assertEqual(data["category"], "cap-0084")
                self.assertEqual(data["type"], "ContractExecutable")
                self.assertEqual(data["kind"], "roundtrip")
                header = path.read_text(encoding="utf-8")
                self.assertIn("v30.0.0", header)
                self.assertIn("ContractExecutable::ExternalRef", header)
                self.assertIn("SC_ADDRESS_TYPE_MUXED_CONTRACT", header)

    def test_wire_layout_places_the_muxed_address_before_the_tag(self) -> None:
        for fixture_id, muxed_id in CASES.items():
            with self.subTest(fixture_id):
                _, raw, _ = load(fixture_id)
                self.assertEqual(len(raw), TAG_OFFSET + len(TAG))
                self.assertEqual(raw[:ID_OFFSET], PREFIX)
                self.assertEqual(raw[ID_OFFSET:CONTRACT_ID_OFFSET], muxed_id.to_bytes(8, "big"))
                self.assertEqual(raw[CONTRACT_ID_OFFSET:TAG_LENGTH_OFFSET], CONTRACT_ID)
                self.assertEqual(raw[TAG_LENGTH_OFFSET:TAG_OFFSET], len(TAG).to_bytes(4, "big"))
                self.assertEqual(raw[TAG_OFFSET:], TAG.encode("utf-8"))

    def test_decoded_fields_and_both_roundtrip_interfaces(self) -> None:
        for fixture_id, muxed_id in CASES.items():
            with self.subTest(fixture_id):
                _, raw, _ = load(fixture_id)
                focused = xdr_codec.decode_contract_executable(raw)
                generic = xdr_codec.decode_xdr("ContractExecutable", raw)
                self.assertEqual(focused, generic)
                self.assertEqual(
                    focused.executable_type, xdr_codec.CONTRACT_EXECUTABLE_EXTERNAL_REF
                )
                self.assertIsNone(focused.wasm_hash)
                self.assertIsNotNone(focused.external_ref)
                ref = focused.external_ref
                self.assertEqual(ref.tag, TAG)
                owner = ref.executable_owner
                self.assertEqual(owner.address_type, xdr_codec.SC_ADDRESS_TYPE_MUXED_CONTRACT)
                self.assertIsNotNone(owner.muxed_contract)
                self.assertEqual(owner.muxed_contract.id, muxed_id)
                self.assertEqual(owner.muxed_contract.contract_id, CONTRACT_ID)
                self.assertIsNone(owner.account_id)
                self.assertIsNone(owner.contract_id)
                self.assertEqual(xdr_codec.encode_contract_executable(focused), raw)
                self.assertEqual(xdr_codec.encode_xdr("ContractExecutable", focused), raw)

    def test_endpoints_differ_only_in_the_muxed_id(self) -> None:
        zero = load(next(iter(CASES)))[1]
        maximum = load(list(CASES)[1])[1]
        self.assertEqual(sorted(CASES.values()), [0, 2**64 - 1])
        self.assertEqual(zero[:ID_OFFSET], maximum[:ID_OFFSET])
        self.assertEqual(zero[CONTRACT_ID_OFFSET:], maximum[CONTRACT_ID_OFFSET:])

    def test_malformed_payloads_are_rejected(self) -> None:
        for fixture_id in CASES:
            _, raw, _ = load(fixture_id)
            for name, payload in (
                ("truncated in muxed id", raw[: ID_OFFSET + 4]),
                ("truncated in contract id", raw[: CONTRACT_ID_OFFSET + 16]),
                ("truncated before tag length", raw[:TAG_LENGTH_OFFSET]),
                ("truncated in tag", raw[: TAG_OFFSET + 3]),
                ("trailing bytes", raw + bytes(4)),
                (
                    "unassigned address type 6",
                    raw[:4] + (6).to_bytes(4, "big") + raw[8:],
                ),
                (
                    "relabelled as plain contract",
                    raw[:4] + (1).to_bytes(4, "big") + raw[8:],
                ),
                (
                    "unassigned executable type 3",
                    (3).to_bytes(4, "big") + raw[4:],
                ),
            ):
                with self.subTest(fixture=fixture_id, case=name):
                    with self.assertRaises(xdr_codec.XdrCodecError):
                        xdr_codec.decode_xdr("ContractExecutable", payload)

    def test_evidence_records_bind_the_fixture_bytes(self) -> None:
        for fixture_id in CASES:
            with self.subTest(fixture_id):
                _, _, path = load(fixture_id)
                record = json.loads(
                    (PACK / "evidence" / "records" / f"{fixture_id}.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(record["fixtureId"], fixture_id)
                self.assertEqual(record["method"], "structural")
                self.assertEqual(
                    record["fixtureSha256"],
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )


if __name__ == "__main__":
    unittest.main()

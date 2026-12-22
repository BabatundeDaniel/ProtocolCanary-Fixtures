"""Focused offline tests for the SAC ``balance()`` simulation fixture (issue #731).

The fixture is the pack's simulation-success case with a non-empty ``[[args]]``.
These checks validate its structure and pin the wire encoding of its ``address``
argument; the live observation is recorded in the fixture's header comment.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests import scval_xdr  # noqa: E402
from tools.validate import validate  # noqa: E402

FIXTURE_ID = "p28-soroban-sim-success-balance-address"
PACK = REPO_ROOT / "protocol-28"
FIXTURE = PACK / "soroban" / f"{FIXTURE_ID}.toml"
RECORD = PACK / "evidence" / "records" / f"{FIXTURE_ID}.json"
NATIVE_SAC = "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC"
CONTRACT_ID = hashlib.sha256(b"protocol-canary-nonexistent-contract").digest()


class BalanceAddressFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = FIXTURE.read_text(encoding="utf-8")
        cls.fx = validate.load_fixture(FIXTURE, validate.Report())
        assert cls.fx is not None

    def validate_contents(self, contents: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.toml").write_text(contents, encoding="utf-8")
            return validate.validate_directory(root).errors

    def test_fixture_expects_success_with_one_address_argument(self) -> None:
        self.assertEqual(self.validate_contents(self.text), [])
        data = self.fx.data
        self.assertEqual(data["id"], FIXTURE_ID)
        self.assertEqual(data["protocol"], 28)
        self.assertEqual(data["contract_id"], NATIVE_SAC)
        self.assertEqual(data["function"], "balance")
        self.assertEqual([arg["kind"] for arg in data["args"]], ["address"])
        self.assertEqual(data["expect"], {"kind": "simulation-success"})

    def test_address_encodes_to_the_expected_scval(self) -> None:
        # strkey: version byte (2 << 3 for a contract), 32-byte id, CRC-16.
        strkey = base64.b32decode(self.fx.data["args"][0]["value"])
        self.assertEqual(strkey[0], 2 << 3)
        self.assertEqual(strkey[1:33], CONTRACT_ID)
        encoded = scval_xdr.encode(("address", {"type": "contract", "contract_id": strkey[1:33]}))
        # SCV_ADDRESS (18), SC_ADDRESS_TYPE_CONTRACT (1), contract id.
        self.assertEqual(encoded, bytes.fromhex("0000001200000001") + CONTRACT_ID)

    def test_recorded_result_is_an_i128(self) -> None:
        recorded = "AAAACgAAAAAAAAAAAAAAAAAAAAA="
        self.assertIn(recorded, self.text)
        self.assertEqual(scval_xdr.decode_base64(recorded), ("i128", 0))

    def test_malformed_address_arguments_are_rejected(self) -> None:
        address = self.fx.data["args"][0]["value"]
        good = f'kind = "address"\nvalue = "{address}"'
        self.assertEqual(self.text.count(good), 1)
        for name, value in (
            ("empty", '""'),
            ("truncated", f'"{address[:-1]}"'),
            ("too long", f'"{address}A"'),
            ("wrong prefix", f'"S{address[1:]}"'),
            ("not a string", "1"),
        ):
            with self.subTest(name):
                bad = self.text.replace(good, f'kind = "address"\nvalue = {value}')
                self.assertTrue(any("address" in error for error in self.validate_contents(bad)))

    def test_evidence_record_binds_the_fixture_bytes(self) -> None:
        record = json.loads(RECORD.read_text(encoding="utf-8"))
        self.assertEqual(record["fixtureId"], FIXTURE_ID)
        self.assertEqual(record["method"], "structural")
        self.assertEqual(record["fixtureSha256"], hashlib.sha256(FIXTURE.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()

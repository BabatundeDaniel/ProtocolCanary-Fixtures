"""Checks the public CAP-84 W-StrKey vector without making a network call."""

from __future__ import annotations

import base64
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tests"))
import scval_xdr  # noqa: E402

VECTOR = REPO_ROOT / "protocol-30" / "soroban-vectors" / "p30-cap0084-muxed-contract-address.json"


def decode_strkey(value: str) -> tuple[int, bytes]:
    raw = base64.b32decode(value + "=" * (-len(value) % 8))
    payload, checksum = raw[:-2], raw[-2:]
    crc = 0
    for byte in payload:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    if crc.to_bytes(2, "little") != checksum:
        raise ValueError("invalid StrKey checksum")
    return payload[0], payload[1:]


class Protocol30Cap84WStrkeyVectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.vector = json.loads(VECTOR.read_text(encoding="utf-8"))

    def test_vector_pins_cap84_source_and_decoded_address_fields(self) -> None:
        self.assertEqual(self.vector["formatVersion"], 1)
        self.assertEqual(self.vector["protocol"], 30)
        self.assertIn("cap-0084.md", self.vector["sourceReference"])
        version, payload = decode_strkey(self.vector["strkey"])
        self.assertEqual(self.vector["strkey"][0], "W")
        self.assertEqual(version, 22 << 3)
        self.assertEqual(len(payload), 40)
        self.assertEqual(int.from_bytes(payload[:8], "big"), self.vector["decoded"]["muxedId"])
        self.assertEqual(payload[8:].hex(), self.vector["decoded"]["contractIdHex"])
        self.assertEqual(self.vector["decoded"]["muxedId"], 42)
        self.assertEqual(
            self.vector["decoded"]["contractIdHex"],
            "0102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f20",
        )

    def test_vector_maps_to_the_expected_muxed_contract_scval(self) -> None:
        _version, payload = decode_strkey(self.vector["strkey"])
        encoded = scval_xdr.encode(
            (
                "address",
                {
                    "type": "muxed-contract",
                    "id": int.from_bytes(payload[:8], "big"),
                    "contract_id": payload[8:],
                },
            )
        )
        self.assertEqual(
            encoded,
            bytes.fromhex("0000001200000005000000000000002a")
            + bytes.fromhex(self.vector["decoded"]["contractIdHex"]),
        )

    def test_corrupted_checksum_is_rejected(self) -> None:
        value = self.vector["strkey"]
        last = "2" if value[-1] != "2" else "3"
        with self.assertRaises(ValueError):
            decode_strkey(value[:-1] + last)


if __name__ == "__main__":
    unittest.main()

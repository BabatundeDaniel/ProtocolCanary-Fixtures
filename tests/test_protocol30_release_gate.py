"""Fail-closed Protocol 30 Testnet release gate tests (synthetic mutations)."""

from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack_support as support  # noqa: E402

pack = support.pack
ROOT = support.REPO_ROOT


class Protocol30ReleaseEvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.pack_dir = Path(self.temp.name) / "protocol-30"
        shutil.copytree(ROOT / "protocol-30", self.pack_dir)
        records = self.pack_dir / "evidence/live/testnet/records"
        self.record = records / "p30-rpc-version-info-protocol-30.live-read-only.json"
        self.version = self.pack_dir / "evidence/live/testnet/captures/get-version-info.json"
        self.network = self.pack_dir / "evidence/live/testnet/captures/get-network.json"
        now = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        record_time = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        network_time = (now - datetime.timedelta(seconds=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for record in records.glob("*.json"):
            self.mutate(record, lambda r: r.update(checkedAt=record_time))
        for capture in self.version.parent.glob("*.json"):
            self.mutate(capture, lambda c: c.update(capturedAt=record_time))
        self.mutate(self.network, lambda c: c.update(capturedAt=network_time))
        # The getNetwork fixture's raw capture is the identity capture itself, so
        # its record carries the capture's own timestamp.
        self.mutate(
            records / "p30-rpc-network.live-read-only.json",
            lambda r: r.update(checkedAt=network_time),
        )
        self.add_latest_ledger_evidence(record_time)

    def add_latest_ledger_evidence(self, checked_at: str) -> None:
        fixture_path = self.pack_dir / "rpc" / "p30-rpc-get-latest-ledger-protocol-30.toml"
        capture_path = self.pack_dir / "evidence/live/testnet/captures/get-latest-ledger.json"
        capture_path.write_text(
            json.dumps(
                {
                    "capturedAt": checked_at,
                    "endpointHost": "soroban-testnet.stellar.org",
                    "request": {"jsonrpc": "2.0", "id": 1, "method": "getLatestLedger"},
                    "response": {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "id": "a" * 64,
                            "protocolVersion": 30,
                            "sequence": 123,
                        },
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (self.pack_dir / "evidence/live/testnet/records").mkdir(parents=True, exist_ok=True)
        record_path = (
            self.pack_dir
            / "evidence/live/testnet/records/p30-rpc-get-latest-ledger-protocol-30.live-read-only.json"
        )
        record_path.write_text(
            json.dumps(
                {
                    "verificationVersion": 1,
                    "fixtureId": "p30-rpc-get-latest-ledger-protocol-30",
                    "fixtureSha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
                    "method": "live-read-only",
                    "checkedAt": checked_at,
                    "verifier": {
                        "name": "protocolcanary-fixtures-capture-live",
                        "version": "test",
                    },
                    "outcome": "matched",
                    "network": {
                        "name": "testnet",
                        "passphrase": "Test SDF Network ; September 2015",
                        "observedProtocol": 30,
                    },
                    "endpointHost": "soroban-testnet.stellar.org",
                    "evidenceRef": "protocol-30/evidence/live/testnet/captures/get-latest-ledger.json",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        self.latest_ledger = capture_path

    def mutate(self, path, change):
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    def assert_rejected(self, message):
        with self.assertRaisesRegex(pack.PackError, message):
            pack.check_verified_evidence(self.pack_dir)

    def test_valid_testnet_evidence_passes(self):
        pack.check_verified_evidence(self.pack_dir)

    def test_health_and_fee_stats_captures_are_checked(self):
        for name, field in (("get-health", "status"), ("get-fee-stats", "inclusionFee")):
            path = self.version.with_name(f"{name}.json")
            original = path.read_bytes()
            with self.subTest(name=name):
                self.mutate(path, lambda c, key=field: c["response"]["result"].pop(key))
                self.assert_rejected("does not match its fixture assertion")
            path.write_bytes(original)

    def test_latest_ledger_capture_checks_protocol_and_stable_fields(self):
        original = self.latest_ledger.read_bytes()
        mutations = (
            (
                "wrong protocol",
                lambda c: c["response"]["result"].update(protocolVersion=29),
                "incorrect RPC identity",
            ),
            (
                "non-numeric sequence",
                lambda c: c["response"]["result"].update(sequence="123"),
                "does not match its fixture assertion",
            ),
            (
                "non-string hash",
                lambda c: c["response"]["result"].update(id=123),
                "does not match its fixture assertion",
            ),
        )
        for name, change, error in mutations:
            with self.subTest(name=name):
                self.mutate(self.latest_ledger, change)
                self.assert_rejected(error)
            self.latest_ledger.write_bytes(original)

    def test_paged_captures_must_answer_the_fixture_request(self):
        changes = {
            "another cursor": lambda c: c["request"]["params"]["pagination"].update(cursor="1"),
            "another limit": lambda c: c["request"]["params"]["pagination"].update(limit=3),
            "no params": lambda c: c["request"].pop("params"),
            "failed assertion": lambda c: c["response"]["result"].update(latestLedger="1"),
            "malformed page": lambda c: c["response"]["result"].pop("cursor"),
            "oversized page": lambda c: c["response"]["result"].update(
                {"ledgers": [{}] * 3, "transactions": [{}] * 3}
            ),
        }
        for method in ("get-ledgers", "get-transactions"):
            path = self.version.with_name(f"{method}.p30-rpc-{method}-bounded-page.json")
            original = path.read_bytes()
            for name, change in changes.items():
                with self.subTest(method=method, change=name):
                    self.mutate(path, change)
                    self.assert_rejected("does not match its fixture")
                path.write_bytes(original)

    def test_a_paged_record_must_link_its_own_capture(self):
        record = self.record.with_name("p30-rpc-get-ledgers-bounded-page.live-read-only.json")
        self.mutate(
            record,
            lambda r: r.update(
                evidenceRef="protocol-30/evidence/live/testnet/captures/get-version-info.json"
            ),
        )
        self.assert_rejected("exact raw capture")

    def test_missing_offline_xdr_structural_record_fails(self):
        records = self.pack_dir / "evidence" / "records"
        (records / "p30-xdr-cap0084-muxed-contract-address-roundtrip.json").unlink()
        with self.assertRaisesRegex(pack.PackError, "missing .*cap0084-muxed-contract-address"):
            pack.check_verified_evidence(self.pack_dir)

    def test_soroban_simulation_fixtures_need_a_structural_record(self):
        records = self.pack_dir / "evidence" / "records"
        (records / "p30-soroban-native-asset-name.json").unlink()
        with self.assertRaisesRegex(pack.PackError, "missing .*p30-soroban-native-asset-name"):
            pack.check_verified_evidence(self.pack_dir)

    def test_soroban_simulation_fixtures_cannot_claim_live_evidence(self):
        record = (
            self.pack_dir / "evidence" / "records" / "p30-soroban-sim-error-unknown-function.json"
        )
        self.mutate(record, lambda r: r.update(method="live-read-only"))
        self.assert_rejected(
            "invalid verification evidence|soroban fixture requires structural evidence"
        )

    def test_a_soroban_record_must_sit_under_evidence_records(self):
        records = self.pack_dir / "evidence" / "records"
        misplaced = self.pack_dir / "evidence" / "live" / "testnet" / "records"
        shutil.move(
            records / "p30-soroban-sim-error-missing-contract.json",
            misplaced / "p30-soroban-sim-error-missing-contract.json",
        )
        self.assert_rejected("structural record must be under evidence/records")

    def test_stale_capture_fails(self):
        self.mutate(self.record, lambda r: r.update(checkedAt="2020-01-01T00:00:00Z"))
        self.assert_rejected("freshness")

    def test_structural_evidence_is_not_a_release_gate(self):
        self.mutate(self.record, lambda r: r.update(method="structural"))
        self.assert_rejected("live-read-only")

    def test_other_network_is_not_accepted(self):
        self.mutate(
            self.record,
            lambda r: r["network"].update(
                name="futurenet", passphrase="Test SDF Future Network ; October 2022"
            ),
        )
        self.assert_rejected("Testnet identity")

    def test_wrong_version_capture_protocol_fails(self):
        self.mutate(self.version, lambda c: c["response"]["result"].update(protocolVersion=29))
        self.assert_rejected("incorrect RPC identity")

    def test_wrong_network_passphrase_fails(self):
        self.mutate(
            self.network, lambda c: c["response"]["result"].update(passphrase="wrong network")
        )
        self.assert_rejected("passphrase mismatch")

    def test_missing_network_capture_fails(self):
        self.network.unlink()
        self.assert_rejected("missing or a symlink")

    def test_missing_json_rpc_ids_are_rejected(self):
        self.mutate(self.version, lambda c: (c["request"].pop("id"), c["response"].pop("id")))
        self.assert_rejected("incorrect RPC identity")

    def test_json_rpc_id_type_mismatch_is_rejected(self):
        self.mutate(self.version, lambda c: c["response"].update(id=2.0))
        self.assert_rejected("incorrect RPC identity")

    @unittest.skipIf(sys.platform == "win32", "symlink privileges vary on Windows")
    def test_symlinked_capture_directory_is_rejected(self):
        capture_dir = self.version.parent
        outside = self.pack_dir.parent / "external-captures"
        capture_dir.rename(outside)
        capture_dir.symlink_to(outside, target_is_directory=True)
        self.assert_rejected("symbolic link|resolves outside the pack")

    def test_wrong_endpoint_host_fails(self):
        self.mutate(self.version, lambda c: c.update(endpointHost="example.invalid"))
        self.assert_rejected("incorrect RPC identity")

    def test_wrong_version_capture_timestamp_fails(self):
        self.mutate(self.version, lambda c: c.update(capturedAt="2026-01-01T00:00:00Z"))
        self.assert_rejected("timestamp mismatch")

    def test_not_contemporaneous_network_capture_fails(self):
        self.mutate(self.network, lambda c: c.update(capturedAt="2026-01-01T00:00:00Z"))
        self.assert_rejected("not contemporaneous")

    def test_wrong_fixture_digest_fails(self):
        self.mutate(self.record, lambda r: r.update(fixtureSha256="0" * 64))
        self.assert_rejected("fixture")

    def test_missing_record_fails(self):
        self.record.unlink()
        self.assert_rejected("missing")

    def test_wrong_evidence_reference_fails(self):
        self.mutate(
            self.record,
            lambda r: r.update(
                evidenceRef="protocol-29/evidence/live/testnet/captures/get-version-info.json"
            ),
        )
        self.assert_rejected("exact raw capture")


if __name__ == "__main__":
    unittest.main()

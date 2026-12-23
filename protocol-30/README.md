# Protocol 30 fixture pack

This pack has two separate kinds of evidence: offline structural XDR vectors
for selected CAP-84 and CAP-88 types, a structural CAP-84 W-StrKey vector,
and live Testnet RPC checks of the protocol identity, the `getLatestLedger`,
`getHealth` and `getFeeStats` shapes and two paged response shapes.
The offline vectors are synthetic, deterministic byte encodings. They do not
come from a network capture and do not establish consensus validity or live
protocol behavior. The live fixtures verify only the observed RPC protocol
identity and the asserted response fields at the captured Testnet endpoint and
time.

Together these fixtures do not establish complete Protocol 30 compatibility.
They do not verify CAP-84 host behavior, CAP-88 consensus signatures or ledger
semantics, Soroban execution, RPC behavior beyond the asserted fields, or
Mainnet. The existing Protocol 29 pack and its historical evidence remain
unchanged.

| Fixture | Surface | CAP | What it proves |
| --- | --- | --- | --- |
| [`p30-rpc-version-info-protocol-30`](rpc/p30-rpc-version-info-protocol-30.toml) | rpc | - | `getVersionInfo.protocolVersion` equals 30 |
| [`p30-rpc-get-latest-ledger-protocol-30`](rpc/p30-rpc-get-latest-ledger-protocol-30.toml) | rpc | - | `getLatestLedger` reports protocol 30, a string ledger hash and a numeric sequence |
| [`p30-rpc-health-shape`](rpc/p30-rpc-health-shape.toml) | rpc | - | `getHealth.status` is `healthy`; `latestLedger`, `oldestLedger` and `ledgerRetentionWindow` are integers |
| [`p30-rpc-fee-stats-shape`](rpc/p30-rpc-fee-stats-shape.toml) | rpc | - | `getFeeStats` has `sorobanInclusionFee` and `inclusionFee` objects and an integer `latestLedger` |
| [`p30-rpc-get-ledgers-bounded-page`](rpc/p30-rpc-get-ledgers-bounded-page.toml) | rpc | - | `getLedgers` answers a caught-up cursor with an array, integer ledger bounds and the same cursor |
| [`p30-rpc-get-transactions-bounded-page`](rpc/p30-rpc-get-transactions-bounded-page.toml) | rpc | - | `getTransactions` answers a caught-up cursor with an array, integer ledger bounds and the same cursor |
| [`p30-xdr-cap0084-muxed-contract-address-roundtrip`](xdr/cap-0084/p30-xdr-cap0084-muxed-contract-address-roundtrip.toml) | xdr | cap-0084 | A `ScVal` containing `SC_ADDRESS_TYPE_MUXED_CONTRACT` round-trips with the CAP-84 `id` and `contractId` fields |
| [`p30-xdr-cap0084-ledger-entry-muxed-contract-id-zero`](xdr/cap-0084/p30-xdr-cap0084-ledger-entry-muxed-contract-id-zero.toml) | xdr | cap-0084 | A `CONTRACT_DATA` `LedgerEntry` whose `contract` is `SC_ADDRESS_TYPE_MUXED_CONTRACT` with `id` 0 round-trips |
| [`p30-xdr-cap0084-ledger-entry-muxed-contract-id-u64-max`](xdr/cap-0084/p30-xdr-cap0084-ledger-entry-muxed-contract-id-u64-max.toml) | xdr | cap-0084 | The same `LedgerEntry` with `id` `u64::MAX` round-trips |
| [`p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-zero`](xdr/cap-0084/p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-zero.toml) | xdr | cap-0084 | A `ContractExecutable::ExternalRef` whose muxed-contract owner has `id` 0 round-trips |
| [`p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-u64-max`](xdr/cap-0084/p30-xdr-cap0084-contract-executable-external-ref-muxed-owner-id-u64-max.toml) | xdr | cap-0084 | The same `ExternalRef` with owner `id` `u64::MAX` round-trips |
| [`p30-xdr-cap0088-stellar-value-signed-ms-roundtrip`](xdr/cap-0088/p30-xdr-cap0088-stellar-value-signed-ms-roundtrip.toml) | xdr | cap-0088 | `STELLAR_VALUE_SIGNED_MS` decodes with `closeTimeMs` and the signature structure |
| [`p30-xdr-cap0088-stellar-value-empty-tx-set-ms-roundtrip`](xdr/cap-0088/p30-xdr-cap0088-stellar-value-empty-tx-set-ms-roundtrip.toml) | xdr | cap-0088 | `STELLAR_VALUE_EMPTY_TX_SET_MS` decodes with `closeTimeMs`, proposed hashes and previous ledger version |
| [`p30-xdr-cap0088-ledger-header-signed-ms`](xdr/cap-0088/p30-xdr-cap0088-ledger-header-signed-ms.toml) | xdr | cap-0088 | A `LedgerHeader` carries `STELLAR_VALUE_SIGNED_MS` in `scpValue` |
| [`p30-xdr-cap0088-ledger-header-empty-tx-set-ms`](xdr/cap-0088/p30-xdr-cap0088-ledger-header-empty-tx-set-ms.toml) | xdr | cap-0088 | A `LedgerHeader` carries `STELLAR_VALUE_EMPTY_TX_SET_MS` in `scpValue` |
| [`p30-xdr-cap0088-ledger-close-meta-v0`](xdr/cap-0088/p30-xdr-cap0088-ledger-close-meta-v0.toml) | xdr | cap-0088 | `LedgerCloseMeta` V0 nests a `SignedMs` header |
| [`p30-xdr-cap0088-ledger-close-meta-v1`](xdr/cap-0088/p30-xdr-cap0088-ledger-close-meta-v1.toml) | xdr | cap-0088 | `LedgerCloseMeta` V1 (ext v1) nests an `EmptyTxSetMs` header |
| [`p30-xdr-cap0088-ledger-close-meta-v2`](xdr/cap-0088/p30-xdr-cap0088-ledger-close-meta-v2.toml) | xdr | cap-0088 | `LedgerCloseMeta` V2 nests a `SignedMs` header |
| [`p30-xdr-cap0088-stellar-value-invalid-ext-discriminant-decode-failure`](xdr/stellar-value/p30-xdr-cap0088-stellar-value-invalid-ext-discriminant-decode-failure.toml) | xdr | - | Discriminant 5, the first one CAP-88 does not assign, is rejected |
| [`p30-xdr-cap0088-stellar-value-signed-ms-truncated-decode-failure`](xdr/stellar-value/p30-xdr-cap0088-stellar-value-signed-ms-truncated-decode-failure.toml) | xdr | - | A `STELLAR_VALUE_SIGNED_MS` payload cut inside `closeTimeMs` is rejected |
| [`p30-xdr-cap0088-stellar-value-empty-tx-set-ms-truncated-decode-failure`](xdr/stellar-value/p30-xdr-cap0088-stellar-value-empty-tx-set-ms-truncated-decode-failure.toml) | xdr | - | A `STELLAR_VALUE_EMPTY_TX_SET_MS` payload cut before `previousLedgerVersion` is rejected |
| [`p30-xdr-cap0088-stellar-value-signed-ms-trailing-bytes-decode-failure`](xdr/stellar-value/p30-xdr-cap0088-stellar-value-signed-ms-trailing-bytes-decode-failure.toml) | xdr | - | Four bytes after a complete `STELLAR_VALUE_SIGNED_MS` value are rejected |

The `decode-failure` vectors are malformed on purpose. They prove decoder
rejection only, not how a node treats an invalid ledger value.

The [CAP-84 W-StrKey vector](soroban-vectors/p30-cap0084-muxed-contract-address.json)
pins one deterministic `W...` address and its decoded muxed ID and contract ID.
It is structural test data for the `ScVal::Address::MuxedContract` argument
encoding path, not a Soroban invocation fixture or live host-behavior claim.
The values use muxed ID 42 and contract ID bytes `01` through `20`; the
address is encoded according to the pinned `stellar-strkey` implementation.
See the live-verification guide for why this pack does not currently assert a
simulation result for the W-address argument.

The paged captures are empty pages, so they do not cover the fields of a ledger
or transaction record; see
[Protocol 30 Testnet RPC evidence](../docs/protocol-30-live-verification.md#paged-response-shapes).

The RPC method is defined in the [Stellar RPC documentation](https://developers.stellar.org/docs/data/apis/rpc/api-reference/methods/getVersionInfo).
Protocol definitions: [CAP-84](https://github.com/stellar/stellar-protocol/blob/1ae39233055a0fb94bb737650a39ede8d77d924c/core/cap-0084.md) and [CAP-88](https://github.com/stellar/stellar-protocol/blob/1ae39233055a0fb94bb737650a39ede8d77d924c/core/cap-0088.md). The tagged `stellar-xdr` v30.0.0 definitions used to verify the XDR layout are [ScAddress](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/sc_address.rs), [MuxedContract](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/muxed_contract.rs), [ContractExecutable](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/contract_executable.rs), [ContractExecutableExternalRef](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/contract_executable_external_ref.rs), [ContractExecutableType](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/contract_executable_type.rs), [StellarValueExt](https://github.com/stellar/rs-stellar-xdr/blob/v30.0.0/src/generated/stellar_value_ext.rs) and [StellarValueType](https://raw.githubusercontent.com/stellar/rs-stellar-xdr/v30.0.0/src/generated/stellar_value_type.rs).

The offline XDR vectors are checked by the repository's independent Python
codecs and compared with fixed expected fields in the tests. Their sentinel
hashes, node ID and signature are not cryptographically verified and are not
claims about a real ledger object. The `LedgerHeader` and `LedgerCloseMeta`
vectors use empty transaction and processing lists. The CAP-84 `LedgerEntry`
vectors are synthetic too: they show that a muxed contract address encodes
inside `ContractDataEntry.contract`. They do not show that a ledger stores such
an entry; CAP-84 makes the host reject muxed contract addresses in storage keys.

The two CAP-84 `ContractExecutable` vectors are also synthetic and offline.
They show only that `CONTRACT_EXECUTABLE_EXTERNAL_REF` encodes with an
executable owner of type `SC_ADDRESS_TYPE_MUXED_CONTRACT`, with the fixed 32-byte
contract ID, muxed ID 0 or `u64::MAX`, enclosing discriminants and tag
`fleet-v1`, and that the bytes round-trip through both the focused
`ContractExecutable` codec and the generic XDR interface. They do not show
that a host accepts such an owner, that it occurs in a ledger, or complete
Protocol 30 compatibility.

The corresponding structural CF-04 records only state that the fixture files
pass repository validation. They do not claim that an XDR payload was accepted
by a Stellar node or that a consensus signature is valid. The release gate
continues to require fresh live Testnet identity evidence for the RPC fixture.

The table above lists representative fixtures, not the complete pack. Each
independent fixture contribution has its own file and focused test; adding one
does not require changing this README or a central fixture-count assertion.

The repository's read-only capture tool must create evidence under
`evidence/live/testnet/`. Without a passing fresh capture and its matched
verification record, do not claim the live fixture pack is verified.

The release selector supports a Protocol 30 scoped tag only when the
Testnet-only verified evidence gate passes. Live evidence still proves only
RPC protocol identity and the asserted response fields. A release requires a separately reviewed tag,
protected tag ruleset, archive verification and provenance attestation.

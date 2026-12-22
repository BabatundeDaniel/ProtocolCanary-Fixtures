# Staged simulation authorization-failure fixture (issue #729)

`p28-soroban-sim-error-auth-invalid-action.toml` records a real
`Error(Auth, InvalidAction)` from `simulateTransaction`: SEP-41 `transfer()` on
the native Stellar Asset Contract with no authorization for `from`.

It is staged here, not shipped in `protocol-28/soroban/`, because the error
appears only with `authMode = "enforce"`. `canary-soroban` sends no `authMode`
and an empty `auth` vector, so the endpoint
[defaults to `record`](https://github.com/stellar/stellar-docs/blob/33a94468d499e5d83cce34626e5aa83b86389405/openrpc/src/stellar-rpc/contentDescriptors/AuthMode.json)
and the same call succeeds. In the pack, the fixture would pass this
repository's validator and fail in the engine.

[`tests/test_sim_error_fixtures.py`](../../test_sim_error_fixtures.py) checks it
offline: the shipped validator accepts its body, the recorded envelope matches
its fields byte for byte, and the recorded error names a real
`SCErrorType`/`SCErrorCode` pair.

## Promotion criteria

Move the file into `protocol-28/soroban/` once a **released** `Protocol-Canary`
lets a fixture request enforcing simulation. At that point, replace
`[staged_request]` with the released key, delete `[staged_observation]`, update
the schema and validator to match the loader, and add an evidence record.

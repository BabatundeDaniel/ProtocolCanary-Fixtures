# Tool Command-Line Contracts

This document records the exact command-line interface, options, exit codes, and output streams of the repository's maintenance, packaging, and validation tools.

CI jobs, release workflows, and contributor scripts rely on these contracts. Any changes to exit codes or stream destinations represent changes to these contracts.

---

## Table of Tools

1. [`tools/pack/pack.py`](#toolspackpackpy)
2. [`tools/pack/verify_archive.py`](#toolspackverify_archivepy)
3. [`tools/pack/archive_digests.py`](#toolspackarchive_digestspy)
4. [`tools/evidence/record_structural.py`](#toolsevidencerecord_structuralpy)
5. [`tools/registry/generate.py`](#toolsregistrygeneratepy)
6. [`tools/registry/diff.py`](#toolsregistrydiffpy)
7. [`tools/inventory/compare.py`](#toolsinventorycomparepy)
8. [`tools/release/manifest.py`](#toolsreleasemanifestpy)
9. [`tools/badge/badge.py`](#toolsbadgebadgepy)
10. [`tools/validate/validate.py`](#toolsvalidatevalidatepy)
11. [`tools/validate/schema_sync.py`](#toolsvalidateschema_syncpy)
12. [`tools/evidence/capture_live.py`](#toolsevidencecapture_livepy)
13. [`tools/validate/validate_registry.py`](#toolsvalidatevalidate_registrypy)
14. [`tools/catalogue/generate_html.py`](#toolscataloguegeneratehtmlpy)
15. [`tools/coverage/report.py`](#toolscoveragereportpy)
16. [`tools/evidence/freshness.py`](#toolsfreshnesspypy)
17. [`tools/registry/check_all.py`](#toolsregistrycheck_allpy)
18. [`tools/release/changelog.py`](#toolsreleasechangelogpy)
19. [`tools/release/select_pack.py`](#toolsreleaseselect_packpy)
20. [`tools/scaffold/new_fixture.py`](#toolsnewscaffoldnew_fixture_py)
21. [`tools/validate/check_changelog.py`](#toolsvalidatecheck_changelogpy)
22. [`tools/validate/check_root_files.py`](#toolsvalidatecheck_root_filespy)
23. [`tools/validate/check_source_links.py`](#toolsvalidatecheck_source_linkspy)
24. [Observed Inconsistencies](#observed_inconsistencies)

---

## `tools/pack/pack.py`

Builds the deterministic release archive for one protocol pack (CF-06). Reads pack fixtures and generated registry; verifies limits and produces a reproducible `.tar.gz`.

### Synopsis

```bash
python3 tools/pack/pack.py PACK --version VERSION [--output-dir DIR] [--verified]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--version VERSION`: release version, MAJOR.MINOR.PATCH; names the archive
- `--output-dir DIR`: directory for the archive (default: dist)
- `--verified`: require valid, passing CF-04 evidence for every fixture

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: deterministic archive created in output directory. |
| `1` | Pack error: pack path is not a directory, empty pack, invalid semver format, broken fixture, missing or invalid verification evidence with `--verified`, limit violation, or archive write failure. |
| `2` | Command-line syntax error: missing required arguments (`PACK` or `--version`), or unknown options. |

### Output Streams

- **stdout**: Information about created archive (archive name, SHA-256 digest, uncompressed byte size); help text when `--help` is invoked.
- **stderr**: Argument parsing errors and pack build failures.

---

## `tools/pack/verify_archive.py`

Extracts a fixture-pack archive safely and validates its contents according to CF-06.

### Synopsis

```bash
python3 tools/pack/verify_archive.py [--sha256 HEX] [--manifest PATH] archive
```

### Options

- `-h`, `--help`: show this help message and exit
- `--sha256 HEX`: expected SHA-256 of the archive (64 hexadecimal characters)
- `--manifest PATH`: a release manifest the archive must match. The archive hash and the pack digest are compared, and every fact the manifest states about the archive is checked against the archive: the file name, the size, the entry count, the uncompressed bytes, the version in the file name, the pack name, the manifest version, and the protocols and the registry version of the archived `registry.json`. Every difference is reported, with the field, the value the manifest states and the value the archive gives.

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: archive passes all extraction safety and validation checks, and matches expected SHA-256 / manifest if supplied. |
| `1` | Archive verification error: archive hash mismatch, `--sha256` disagreeing with the manifest, a fact of the manifest that the archive does not bear out, or archive contents violate pack limits/rules. |
| `2` | Unusable input: missing archive argument, unknown command-line option, a `--sha256` that is not 64 hexadecimal characters, a manifest that cannot be read or does not carry `archive.sha256` and `packDigest`, an archive file that does not exist, or a path that is not a regular file. |

### Output Streams

- **stdout**: Verification status message (`OK: <archive>: ... valid; registry and pack digest match`); help text when `--help` is invoked.
- **stderr**: Error diagnostics on failure.

---

## `tools/pack/archive_digests.py`

Measures the archive's two digests and compares them across cells (issue #365, `docs/archive-reproducibility.md`). Builds the archive with `tools/pack/pack.py` and only reads the bytes back; it never changes the archive format or the compression settings.

### Synopsis

```bash
python3 tools/pack/archive_digests.py build [--pack PACK] [--version VERSION]
    [--output PATH] [--stream PATH] [--cell NAME]
python3 tools/pack/archive_digests.py compare --results DIR
    [--expected-cell CELL] [--expected-matrix JSON] [--summary-file PATH]
```

A subcommand (`build` or `compare`) is required.

### Options

`build`:

- `-h`, `--help`: show this help message and exit
- `--pack PACK`: pack directory to build (default: `protocol-28`)
- `--version VERSION`: release version used to name the archive (default: `0.0.0`)
- `--output PATH`: also write the result document here (default: stdout only)
- `--stream PATH`: also write the uncompressed tar stream here (default: `stream.tar` next to `--output`; not written when neither option is given)
- `--cell NAME`: the name of the cell this measurement was made in (default: the platform and Python version)

`compare`:

- `-h`, `--help`: show this help message and exit
- `--results DIR`: directory holding the result documents of the cells (required)
- `--expected-cell CELL`: a cell that must be present; may be given more than once
- `--expected-matrix JSON`: the matrix the cells come from, as JSON (`{"os": [...], "python": [...]}`); every cell it names must be present
- `--summary-file PATH`: also write the report here (for example `$GITHUB_STEP_SUMMARY`)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: the digests were measured (`build`), or the cells agree on the uncompressed tar-stream digest (`compare`). |
| `1` | `build`: the archive could not be built or read back. `compare`: the uncompressed digests differ between cells, an expected cell produced no digest document, there are more cells than the declared matrix, or a result document is unreadable. |
| `2` | Command-line syntax error: no subcommand, missing `--results`, unknown options, or `--expected-matrix` that is not valid JSON or not a JSON object. |

### Output Streams

- **stdout**: the JSON result document (`build`) or the markdown table and report (`compare`); help text when `--help` is invoked.
- **stderr**: error diagnostics. A `build` failure ends with `FAILED: no digests computed`; a `compare` input failure ends with `FAILED: the cells could not be compared`, and each comparison failure in the report is repeated there as `error: …`.

---

## `tools/evidence/record_structural.py`

Writes CF-04 verification records for the structural check of a pack (issue #366, `docs/verification-records.md`). Runs the structural validation, then writes one record per fixture with the SHA-256 of the fixture file, the instant the check ran and `method: "structural"`. It writes nothing when a fixture does not validate, never derives an instant from a header comment, and never records a live observation.

### Synopsis

```bash
python3 tools/evidence/record_structural.py PACK [--output-dir DIR]
    [--verifier-version VERSION] [--dry-run]
```

### Options

- `-h`, `--help`: show this help message and exit
- `PACK`: the pack directory to check (required)
- `--output-dir DIR`: where to write the records (default: `PACK/evidence/records`)
- `--verifier-version VERSION`: the version to record for the verifier (default: the commit the validator was read from)
- `--dry-run`: run the check and report what would be written, but write nothing

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: the pack validates and every record was written (or would be, with `--dry-run`). |
| `1` | The records cannot be written: the pack is not found, does not validate, holds no fixture, or a record would not satisfy the CF-04 rules (nothing is written in these cases); or the output directory or a record file could not be written. |
| `2` | Command-line syntax error: missing `PACK` or unknown options. |

### Output Streams

- **stdout**: `OK: wrote N record(s) at <instant>` followed by the path of each record, or `OK: the pack validates; no record written (dry run at <instant>)`; help text when `--help` is invoked.
- **stderr**: `error: …` diagnostics, including the validator's own findings when the pack does not validate, followed by `FAILED: no record written`.

---

## `tools/registry/generate.py`

Generates the canonical fixture registry (`registry-v1.json`) for one protocol pack per CF-02. Reads pack contents, validates against the unchanged schema, and prints the registry or writes it outside the pack. Only pack files (`*.toml` fixtures and payloads referenced by fixtures) are read and counted toward extraction limits; other files are still checked for path, link and case-collision safety, but are not buffered. A source checkout does not contain a committed registry.

### Synopsis

```bash
python3 tools/registry/generate.py [--allow-empty] [--protocol N]
    [--output PATH | --stdout] pack
```

### Options

- `-h`, `--help`: show this help message and exit
- `--allow-empty`: allow generating an empty baseline registry (requires `--protocol N`)
- `--protocol N`: protocol number for the pack (required with `--allow-empty`)
- `--output PATH`: write the registry to a path outside the pack
- `--stdout`: print the registry instead of writing a file; this is the default

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: canonical registry generated and validated against `schemas/registry-v1.schema.json`. |
| `1` | Pack error: pack path is not a directory, contains invalid fixtures, violates extraction limits, empty pack without `--allow-empty`, an invalid `--protocol`, or an output path inside the pack. |
| `2` | Command-line syntax error: missing `pack` argument, unknown options, or mutually exclusive options (`--output` and `--stdout` together). |

### Output Streams

- **stdout**: Serialized registry JSON document when neither output option is specified or when `--stdout` is specified; help text when `--help` is invoked.
- **stderr**: Error messages and validation diagnostics.

For the CI check, `python3 tools/registry/check_all.py protocol-28 protocol-29 protocol-30`
generates two independent external outputs for every populated pack, requires
byte-identical output, and validates the generated registry against the pack.
All temporary outputs are removed at the end of the command.

---

## `tools/registry/diff.py`

Compares two fixture registries (`registry-v1.json`) and reports which fixtures were added, removed or changed, so that the release notes of a new pack release can be written from the registry data instead of by hand. Reads the two registry files only; never executes anything and never reads a fixture.

### Synopsis

```bash
python3 tools/registry/diff.py [--format text|json|markdown] [--allow-protocol-mismatch] OLD NEW
```

### Options

- `-h`, `--help`: show this help message and exit
- `--format text|json|markdown`: output format (default: `text`)
- `--allow-protocol-mismatch`: compare registries of different protocols instead of refusing

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: the registries were compared. There may or may not be differences; a difference is not an error. |
| `2` | Unusable input: a missing, unreadable or non-JSON file, a registry that does not conform to `schemas/registry-v1.schema.json`, a duplicate fixture id, an empty fixtures list, a protocol mismatch without `--allow-protocol-mismatch`, or a command-line syntax error. |

### Output Streams

- **stdout**: The report in the requested format; help text when `--help` is invoked.
- **stderr**: Error messages.

---

## `tools/inventory/compare.py`

Compares the fixture inventory that `stellar-canary fixtures --format json` prints with a pack's `registry-v1.json`, and asserts that the engine's loader discovered exactly the fixtures the registry lists, each with the same `surface` and `category`. Reads the two JSON documents only; it never opens a fixture, scans a directory or executes anything. It is not part of `make check` because it needs an inventory captured from the engine.

### Synopsis

```bash
python3 tools/inventory/compare.py INVENTORY REGISTRY [--format text|json]
```

`INVENTORY` is the JSON document the engine printed, or `-` to read it from standard input; `REGISTRY` is a `registry-v1.json`.

### Options

- `-h`, `--help`: show this help message and exit
- `--format text|json`: output format (default: `text`)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: the inventories match. The same fixture ids are present with the same surfaces and categories. |
| `1` | The inventories differ: a fixture is in the registry but the engine did not discover it, a fixture was discovered but the registry does not list it, or a fixture's surface or category differs. The missing, extra and mismatched entries are printed. |
| `2` | Unusable input: a missing or unreadable file, a document that is not valid UTF-8 or valid JSON, an unknown `inventoryVersion`/`fixtureFormat`/`registryVersion`, `directoryFound: false`, a `counts.total` that disagrees with the fixture list, a duplicate fixture id, a registry that does not conform to `schemas/registry-v1.schema.json`, an inventory and a registry for different protocols, or a command-line syntax error. |

### Output Streams

- **stdout**: The report in the requested format; help text when `--help` is invoked.
- **stderr**: Error messages.

---

## `tools/release/manifest.py`

Generates the CF-06 release manifest (`.manifest.json`) for a built fixture-pack archive.

### Synopsis

```bash
python3 tools/release/manifest.py --revision REVISION [--engine VERSION] [--runs DIR] [--output PATH] [--sha256-file PATH] archive
```

### Options

- `-h`, `--help`: show this help message and exit
- `--revision REVISION`: full 40-character git commit hash of the pack source
- `--engine VERSION`: an exact engine version to list as a compatible engine, recorded as unverified unless a run record says that exact engine version ran against this exact pack; may be given more than once
- `--runs DIR`: directory of pack-by-engine run records (issue #367); an engine is marked `verified` only when a record there names that exact engine version, this exact pack digest and a passed run. Without this option every engine stays unverified
- `--output PATH`: write the manifest here (default: next to the archive, .manifest.json)
- `--sha256-file PATH`: also write the sha256sum-format checksum line here

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: manifest generated and validated against `schemas/release-manifest-v1.schema.json`. |
| `1` | Manifest error: archive does not exist, revision is not a 40-character commit hash, invalid archive content, cannot write output file, or a run record in `--runs` is unreadable, malformed, describes another pack, or is dated in the future. |
| `2` | Command-line syntax error: missing required arguments (`archive` or `--revision`), or unrecognized options. |

### Output Streams

- **stdout**: Help text when `--help` is invoked; the path of the written manifest; one line per engine marked `verified`, naming the instant of the recorded run.
- **stderr**: Usage and error diagnostics on failure.

See [`docs/run-records.md`](run-records.md) for the run-record format and the rule the `verified` flag follows.

---

## `tools/badge/badge.py`

Legacy utility for the generated fixture-count badge. The root `README.md` no
longer publishes that badge, and fixture contributions, validation CI and
release publishing do not use this tool. The current `README.md` has no badge
markers, so write and `--check` modes exit with status 1 without modifying the
file. Keep this section as the CLI reference for the retained utility, not as
contributor instructions.

### Synopsis

```bash
python3 tools/badge/badge.py [-h] [--check]
```

### Options

- `-h`, `--help`: show this help message and exit without modifying `README.md`
- `--check`: verify that the badge count in `README.md` is current without modifying the file; exits non-zero if the badge is stale or its markers are missing.

Any other argument is a command-line error: usage is printed to stderr and the tool exits 2 without touching `README.md` (issue #392).

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: badge updated or already current, or `--help` requested. |
| `1` | `README.md` cannot be read, its badge markers are missing, or `--check` finds a stale badge. |
| `2` | Command-line syntax error: unrecognized arguments (usage printed to stderr; `README.md` is not modified). |

### Output Streams

- **stdout**: Success and status messages (`OK: README.md fixtures badge ...`); help text on `--help`.
- **stderr**: Error message when the badge is stale or file read fails; usage on a command-line syntax error.

---

## `tools/validate/validate.py`

Structural validator for fixture packs and evidence records.

### Synopsis

```bash
python3 tools/validate/validate.py [--evidence PATH] [-q] [--format {text,json}] [root ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--evidence PATH`: a verification record file, or a directory of *.json records (CF-04); may be given more than once. A record whose `checkedAt` is later than the current time is rejected, with a five-minute tolerance for clock skew between the verifier's machine and the validator's
- `-q`, `--quiet`: suppress warning output in the text format; errors and the final OK/FAILED summary are still printed (JSON output is unaffected)
- `--format {text,json}`: output format: 'text' (default) is the human-readable report; 'json' prints one structured JSON document on stdout and nothing on stderr

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | All fixtures valid; or `--help` requested. |
| `1` | One or more validation errors occurred, or a specified root directory does not exist. |
| `2` | Command-line syntax error: unrecognized arguments or invalid format option. |

### Output Streams

- **stdout**: In text format: warnings and summary line (`OK: ...` or `FAILED: ...`). In JSON format: single structured JSON document containing all errors and warnings. On `--help`: help text.
- **stderr**: In text format: error diagnostics. In JSON format: nothing is emitted to stderr. Syntax errors on argument parsing write usage to stderr.

---

## `tools/validate/schema_sync.py`

Verifies that `schemas/fixture-v1.schema.json` mirrors the constants in `tools/validate/validate.py`, and that the `surface` and `requiredCapabilities` enums of each entry in `schemas/registry-v1.schema.json` list exactly the validator's surfaces and capabilities.

### Synopsis

```bash
python3 tools/validate/schema_sync.py [-h]
```

### Options

- `-h`, `--help`: show this help message and exit.

Without arguments the tool performs the sync check.

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: both schemas match the validator constants; or `--help` requested. |
| `1` | Schema drift: one or more discrepancies found between a schema and the validator. |
| `2` | Command-line syntax error: any argument other than `-h`/`--help` (usage printed to stderr), or a schema file that is missing, unreadable or malformed JSON. |

### Output Streams

- **stdout**: `OK: schemas/fixture-v1.schema.json matches tools/validate/validate.py` and `OK: schemas/registry-v1.schema.json matches tools/validate/validate.py` on success; help text on `--help`.
- **stderr**: Drift errors and summary on failure; usage on a command-line syntax error; an error naming the schema file when it cannot be read or parsed.

---

## `tools/evidence/capture_live.py`

Captures live read-only RPC evidence from an approved endpoint and writes one CF-04 verification record per RPC fixture of a pack. Only the read-only methods CF-04 section 8 names and bounded `getLedgers` and `getTransactions` pages (at most 10 records, with parameters taken from the fixture) are called, public network passphrases are checked, no credentials are used, and a record is written only for a capture that actually happened. See [`docs/live-verification.md`](live-verification.md) and [`docs/protocol-29-live-verification.md`](protocol-29-live-verification.md).

### Synopsis

```bash
python3 tools/evidence/capture_live.py PACK [--output-dir DIR] [--endpoint HOST]
    [--local-endpoint URL] [--capture-method METHOD] [--timeout SECONDS]
    [--verifier-version VERSION] [--dry-run] [--require-matched]
```

### Options

- `-h`, `--help`: show this help message and exit
- `PACK`: the pack directory whose RPC fixtures are verified live
- `--output-dir DIR`: where to write the captures and the records (default: `PACK/evidence/live`)
- `--endpoint HOST`: the approved endpoint to call (default: `soroban-testnet.stellar.org`)
- `--local-endpoint URL`: a loopback mock endpoint to call instead of an approved one, for the tests and for a dry run on a fork
- `--capture-method METHOD`: an extra parameterless read-only method to capture, on top of the ones the pack's fixtures need (repeatable)
- `--timeout SECONDS`: how long one call may take before it is a failure (default: 30)
- `--verifier-version VERSION`: the version to record for the verifier (default: the commit the script was read from)
- `--dry-run`: make the calls and print what would be written, but write nothing
- `--require-matched`: fail unless at least one fixture check executed and every fixture check matched with no skipped fixtures

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success: every capture succeeded; the captures and the records were written (or printed, in a dry run). |
| `1` | Capture error: a call failed, timed out or answered with something that is not a JSON-RPC result; no record was written for it. The same code is used for a refused method, request, endpoint or local endpoint. |
| `2` | Command-line syntax error: missing the `PACK` argument, or an unknown option. |

### Output Streams

- **stdout**: the endpoint, the captures, the records and their outcomes; the documents that would be written in a dry run; help text when `--help` is invoked.
- **stderr**: the reason each failed capture failed, and the `FAILED:` summary.

---

## `tools/validate/validate_registry.py`

Cross-validates a protocol pack against a generated registry: every regular `*.toml` file on disk must be listed in `fixtures[]`, every fixture and payload must exist as a regular file, and every recorded SHA-256 must match the bytes on disk. The registry is checked against `schemas/registry-v1.schema.json`. With no registry path, the tool generates canonical registry JSON in an isolated temporary directory; `--registry PATH` validates an external generated registry. Reads files only and never executes anything.

### Synopsis

```bash
python3 tools/validate/validate_registry.py [PACK ...] [--registry PATH]
```

### Options

- `-h`, `--help`: show this help message and exit
- `PACK ...`: pack directories to check; when omitted, every `protocol-*` directory in the repository is checked
- `--registry PATH`: external registry to check; may be used with exactly one `PACK`

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Every checked pack matches its generated or supplied registry (fixtureless packs need no registry). |
| `1` | Cross-validation problems: a fixture on disk is not listed in the registry, a listed fixture or payload is missing on disk, a SHA-256 differs, or the canonical registry cannot be generated from the pack. |
| `2` | Unusable input: a pack path that is not a directory, a registry that cannot be read or is not a usable registry document (invalid JSON, schema violation, a path that escapes the pack), or a command-line error. |

### Output Streams

- **stdout**: one `OK:` line per pack that matches its generated registry; help text when `--help` is invoked.
- **stderr**: one `error:` line per problem, a final `FAILED: N problem(s)` summary, input errors, and usage on a command-line error.

---

## `tools/catalogue/generate_html.py`

Generates a browsable HTML fixture catalogue from `registry-v1.json` (F-005, issue #274).

### Synopsis

```bash
python3 tools/catalogue/generate_html.py [registry] [--registry REGISTRY] [--output OUTPUT] [--link-prefix LINK_PREFIX]
```

### Options

- `-h`, `--help`: show this help message and exit
- `registry`: path to `registry-v1.json`
- `--registry REGISTRY`: path to `registry-v1.json`
- `--output OUTPUT`, `-o OUTPUT`: output HTML path (default: `docs/catalogue.html`)
- `--link-prefix LINK_PREFIX`: prefix for fixture file hyperlinks

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/coverage/report.py`

Fixture coverage report: counts, per capability constant, of the fixtures present under each pack.

### Synopsis

```bash
python3 tools/coverage/report.py [--format {text,json}] [--validator PATH] [pack ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--format {text,json}`: output format (default: text)
- `--validator PATH`: load this copy of `tools/validate/validate.py` instead of the repository's one
- `pack ...`: directories to report on (default: every `protocol-*/` directory)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: coverage report; help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/evidence/freshness.py`

Report verification freshness and flag stale evidence records.

### Synopsis

```bash
python3 tools/evidence/freshness.py [--strict] [paths ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--strict`: exit with code 1 if any stale (>90d) records exist
- `paths ...`: directories or record files to evaluate (default: searches `protocol-*/evidence/records`)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Stale records found with `--strict`. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: freshness report; help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/registry/check_all.py`

Generate each populated protocol registry twice in a temporary directory, compare canonical bytes, then validate full pack contents.

### Synopsis

```bash
python3 tools/registry/check_all.py [packs ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `packs ...`: protocol pack directories (default: all `protocol-*` directories)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Registry mismatch or validation error. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: status messages; help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/release/changelog.py`

Generate deterministic release notes from added changelog fragments.

### Synopsis

```bash
python3 tools/release/changelog.py --protocol PROTOCOL --version VERSION --output OUTPUT
```

### Options

- `-h`, `--help`: show this help message and exit
- `--protocol PROTOCOL`: protocol pack number
- `--version VERSION`: release version MAJOR.MINOR.PATCH
- `--output OUTPUT`: output Markdown path

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Generation error. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/release/select_pack.py`

Select a fixture pack from an explicit versioned tag or dispatch choice.

### Synopsis

```bash
python3 tools/release/select_pack.py --event {push,release,workflow_dispatch} [--tag TAG] [--protocol PROTOCOL] [--version VERSION] [--ref REF] [--sha SHA] [--main-ref MAIN_REF]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--event {push,release,workflow_dispatch}`: event type (required)
- `--tag TAG`: tag name
- `--protocol PROTOCOL`: protocol number
- `--version VERSION`: version string
- `--ref REF`: git ref
- `--sha SHA`: commit SHA
- `--main-ref MAIN_REF`: main branch ref

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Selection error. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: selection result; help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/scaffold/new_fixture.py`

Scaffold a new fixture template with explicit placeholders.

### Synopsis

```bash
python3 tools/scaffold/new_fixture.py --surface {rpc,soroban,xdr} --protocol PROTOCOL --id ID --category CATEGORY [--output-dir OUTPUT_DIR] [--force]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--surface {rpc,soroban,xdr}`: surface: rpc, soroban, xdr
- `--protocol PROTOCOL`: positive protocol version integer
- `--id ID`: stable lowercase fixture id
- `--category CATEGORY`: fixture category
- `--output-dir OUTPUT_DIR`: base output directory (default: repository root)
- `--force`: replace an existing fixture file (a symlink is still refused)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Scaffold error. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/validate/check_changelog.py`

Verify that PRs modifying fixtures, schemas, or tools add a changelog fragment (F-055).

### Synopsis

```bash
python3 tools/validate/check_changelog.py [--files FLAG_FILES ...] [--base REF] [--stdin] [--label LABELS] [--labels LABELS_STR] [--event-path PATH] [--summary-file FILE] [--repo-root DIR] [files ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--base REF`: git base reference to diff against (an explicitly supplied reference is authoritative)
- `--stdin`: read list of changed file paths from stdin
- `files ...`: changed file paths to validate

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Check failure. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/validate/check_root_files.py`

Verify that no stray or unexpected files exist in the repository root.

### Synopsis

```bash
python3 tools/validate/check_root_files.py [--root ROOT]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--root ROOT`: path to repository root

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Root file check failure. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## `tools/validate/check_source_links.py`

Check links in fixture `source_reference` fields and header comments on a schedule.

### Synopsis

```bash
python3 tools/validate/check_source_links.py [--timeout TIMEOUT] [--max-redirects MAX_REDIRECTS] [--summary-file SUMMARY_FILE] [roots ...]
```

### Options

- `-h`, `--help`: show this help message and exit
- `--timeout TIMEOUT`: request timeout in seconds (default: 10.0s)
- `--max-redirects MAX_REDIRECTS`: maximum number of redirects (default: 5)
- `--summary-file SUMMARY_FILE`: optional path to append the markdown table
- `roots ...`: directories or `.toml` files to scan (default: `protocol-*` directories)

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success. |
| `1` | Link check failure. |
| `2` | Command-line syntax error. |

### Output Streams

- **stdout**: help text when `--help` is invoked.
- **stderr**: error diagnostics.

---

## Observed Inconsistencies

The following behaviors are recorded as observations of current implementations, not normative decisions. Changing any of them is out of scope for documentation issue #351 and belongs in separate issues should maintainers choose to open them:

1. **Legacy `tools/badge/badge.py` cannot update the current root README**:
   The script uses `argparse`, but the current root `README.md` has no fixture-badge marker pair. A valid write or `--check` invocation therefore exits 1 before writing. `--help` exits 0 and unknown arguments exit 2. This legacy utility is not part of fixture contribution or CI workflows.
2. **Nonexistent input path exit codes**:
   When passed a nonexistent path argument, the tools diverge in exit codes:
   - `tools/validate/validate.py`: exits `1` (treated as validation failure).
   - `tools/registry/generate.py`: exits `1` (treated as pack load failure).
   - `tools/pack/pack.py`: exits `2` (handled via argument error).
   - `tools/pack/verify_archive.py`: exits `2` (handled via archive error).
   - `tools/release/manifest.py`: exits `2` (handled via archive error).
   - `tools/validate/validate_registry.py`: exits `2` (handled as unusable input).
   - `tools/badge/badge.py`: accepts no path argument; a positional path is rejected by `argparse` with exit code `2`.

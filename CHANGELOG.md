# Changelog

## Unreleased

### Added

- Opt-in `quirewise-migrate` transport for Core v1 JSON through experimental
  QWIR text 0.1 or QWB binary 0.1, preserving the original bytes in a default
  `main:@legacy` payload. Existing `quirewise` commands and default builds are
  unchanged.
- `--editable-text` Flow projection for TXT and Markdown: only existing
  `Run.text` values can be replaced, and return to v1 changes only the matching
  JSON string tokens while retaining unknown fields, formatting and escapes.
- `tests/migration_matrix.py` cross-checks the source/target carrier cells,
  unknown optional versus required payloads, version rejection and Flow edits;
  `--report FILE` emits per-cell exit codes, diagnostics and digests.
- Explicit test-only CMake option `QUIREWISE_MIGRATE_TEST_HOOKS` and
  `tests/migration_faults.py` for deterministic cancellation/allocation faults.

### Changed

- Migrator input growth is overflow-checked and reports read/I/O, empty input
  and allocation failures separately. Output is written in 64 KiB chunks to a
  new adjacent staging file, closed, and only then linked or renamed into
  place. I/O errors, allocation failures and cancellations discard staging and
  preserve both the input and existing or absent destinations.
- Injected cancellation exits with code 8 and names the read, convert, write
  or pre-publication stage; allocation failure exits with code 1 and names the
  failed allocation stage. The default release path contains no
  environment-controlled fault injection.
- `MIGRATION.md` now documents failure behavior, the compatibility matrix,
  version window, opt-in scope, deprecation status and rollback data.

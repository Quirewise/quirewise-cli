# Preserving a Core v1 JSON document

The experimental `quirewise-migrate` executable transports one Core v1 JSON
document through QWIR text 0.1 or QWB 0.1. It preserves the original bytes,
including formatting, UTF-8 text and fields the current Core reader ignores.
By default it keeps the document as a single payload. An optional text
projection exposes editable run strings for TXT and Markdown documents.

## Build and run

Use the normal CLI build with `-DQUIREWISE_BUILD_MIGRATOR=ON`. Supply an
installed QuirewiseIr package or set `QUIREWISE_IR_SOURCE_DIR` to its source
directory. Enable both IR codecs. The default build leaves the existing
`quirewise` commands and their dependencies unchanged.

With both executables on the search path, run these commands in an empty
directory on a POSIX system.

```sh
printf 'First paragraph.\n' > example.txt
quirewise read example.txt --format txt --json > before.json
quirewise-migrate v1 qwb before.json saved.qwb
quirewise-migrate qwb v1 saved.qwb restored.json
cmp before.json restored.json
quirewise-migrate v1 qwir before.json saved.qwir
quirewise-migrate qwir v1 saved.qwir restored-text.json
cmp before.json restored-text.json
```

The syntax is `quirewise-migrate FROM TO INPUT NEW_OUTPUT [--allow-loss] [--ir-budget=N] [--editable-text]`.
The three format names are `v1`, `qwir` and `qwb`. The output must be a new
path. Validation precedes publication. The tool stages output in the target
directory, writes it in chunks after allocation succeeds, closes it and only
then publishes it; POSIX uses a hard link and Windows uses the C runtime's
narrow file paths and non-replacing rename. A reported I/O error, allocation
failure or cancellation removes the staging file and never creates or replaces
the destination. An external process kill can still leave a staging file ending
in `.qwpart-<pid>`; clean up only such staging files from your own interrupted
run. Keep the original until a restored copy passes your application checks.

## Failure and cancellation behavior

Input is read into memory before any output is created. Conversion, including
Core validation, QWIR decoding or encoding, and the final compatibility checks,
fully completes before staging starts. Staging uses a new adjacent path and is
not visible as the destination until the final link or rename. Existing
destinations (and an alias of the input) are never overwritten. On a
pre-publication failure the original input, an existing destination and an
absent destination all keep their prior state, and no completed or partial
staging file remains.

The normal build reports a failed operation as exit code 1 and a usage error as
2. For deterministic fault tests, configure with
`-DQUIREWISE_BUILD_MIGRATOR=ON -DQUIREWISE_MIGRATE_TEST_HOOKS=ON`. Only that
test build reads `QUIREWISE_MIGRATE_TEST_FAIL` with one of
`cancel:read`, `cancel:convert`, `cancel:write`, `cancel:prepublish`,
`alloc:read`, `alloc:convert`, `alloc:write` or `alloc:prepublish`.
Cancellation exits with code 8 and reports the affected stage; allocation
failure exits with code 1 and reports memory failure. The default build
contains no environment-controlled failure path. With hooks enabled,
`tests/migration_faults.py` checks each fault against absent and existing
destinations, input digests and staging cleanup; the regular migration suites
remain unchanged.

## Editing text in a v1 document

Build the CLI with the migrator and the matching TXT sources. Enable
`QUIREWISE_TXT_BUILD_M5_TEXT_IR` and `QUIREWISE_TXT_BUILD_M5_ENCODING` and
provide the Layout, Shaping, Unicode and Font dependencies. The option
`--editable-text` applies only to v1 input with a QWIR or QWB destination.
Use the same build to read the result. Starting with the example above,
change the first paragraph and verify the recovered JSON.

```sh
quirewise-migrate v1 qwir before.json editable.qwir --editable-text
sed 's/text = "First paragraph."/text = "Edited paragraph."/' editable.qwir > edit.qwir
quirewise-migrate qwir qwb edit.qwir edit.qwb
quirewise-migrate qwb v1 edit.qwb edit.json
python3 -c 'import json; d=json.load(open("edit.json")); assert d["views"]["flow"]["sections"][0]["blocks"][0]["runs"][0]["text"]=="Edited paragraph."'
```

The source format must be `txt` or `md` with only a supported Flow view.
The tool projects the parsed view into `org.quirewise.txt` Document, Block
and Run objects. It keeps the original v1 bytes at `main:@flow-source`.
Only edit `Run.text`. Keep IDs, source payload, order, roles, styles and
links intact. Tables, figures and mixed views are unsupported. Text and
binary copies preserve the original envelope so edits can be applied later.

On return to v1 the tool replaces only changed JSON string tokens. Original
source hashes describe the input file. Unchanged tokens, extension fields
and formatting remain byte-identical. The tool reparses the result and
compares its projection to the supplied graph before publishing. Ambiguous
paths, escaped member names on the edited path, embedded NULs, nesting over
128 levels and unsupported graph changes can cause rejection. Keep the
original v1 file for rollback. This operation does not rewrite the source
Markdown or TXT file.

## Compatibility and loss

| Input | Destination | Result |
| --- | --- | --- |
| v1 | QWIR or QWB | Validate with `qw_document_parse` and store all original bytes |
| QWIR or QWB | v1 | Validate the embedded document and apply supported run edits if present |
| QWIR | QWB | Encode the decoded graph at text revision 1 |
| QWB | QWIR | Require explicit consent if the revision would reset to 1 |
| Any supported input | Same format | Validate and copy the original bytes to a new path |

The default carrier contains `main:@legacy` of type
`org.quirewise.legacy:JsonV1@1` with one required bytes property named
`payload`. Only the editable projection above supports additional objects.
Unexpected edges, operations and data blocks are rejected.
QWIR comments and source formatting are outside the graph. Keep the original
text if those matter. Returning to v1 omits wrapper metadata.

QWB conversion requires the canonical graph encoding apart from its
revision. Unknown optional chunks, capability flags and retired ID counters
are preserved by same-format copying. Cross-format conversion refuses these
extensions even with `--allow-loss`. Unknown required capabilities, unregistered
dialects, malformed input and unsupported versions fail before publication.
The v1 acceptance rules are the Core reader's rules, not full schema validation.

A QWB created directly from v1 has revision 2 by default or 3 for editable
text. For a text copy, run
`quirewise-migrate qwb qwir saved.qwb new.qwir --allow-loss`. The tool reports
the revision change on standard error. This flag permits only that change.
The positive decimal `--ir-budget=N` limits IR context allocations in bytes.
The input buffer, Core parser and file operations are outside that budget.

## Compatibility matrix and version window

`tests/migration_matrix.py` is shipped with the tool and is registered as
`quirewise_cli_migration_matrix`; in a build with the editable TXT dialect the
CTest invocation passes `--flow` to include the editable cells and select that
build's budget thresholds. Pass `--report FILE` to retain a machine-readable cell list.
Every cell records the process exit, full diagnostic and output digest; rejected
cells also assert that no output file exists. The 0.1 carriers and v1 JSON are
checked as follows:

| Source (version) | Target `v1` | Target `qwir` text 0.1 | Target `qwb` binary 0.1 |
| --- | --- | --- | --- |
| Core v1 JSON | same bytes, new file | accepted default wrapper | accepted default wrapper |
| QWIR text 0.1 | original v1 bytes from payload | same bytes | canonical binary encoding |
| QWB binary 0.1 | original v1 bytes from payload when canonical apart from the reset revision | original v1 bytes; a canonical binary whose decoded revision is already 1 converts directly, revision 2/3 needs `--allow-loss` | same bytes |

The default `v1 -> qwir/qwb` carrier is one `main:@legacy` object of type
`org.quirewise.legacy:JsonV1@1` with the complete original v1 bytes in
`payload`. Unknown v1 fields therefore survive any supported conversion back
to v1. Text-source copies preserve comments and original formatting; QWB copies
preserve opaque optional chunks and retired ID counters when the source and
target are both `qwb`. Source-to-binary and binary-to-text conversions compare
against the codec's canonical encoding: a noncanonical QWB (including an
informational future minor, optional capability bits, retired IDs or opaque
chunks) is rejected cross-carrier with `unsupported/extension`, even with
`--allow-loss`. Use a new same-format `qwb` copy for that data.

Unknown optional chunks/capabilities are retained only on the byte-preserving
same-format `qwb` path. An unknown required capability or required chunk is
rejected for every target, including `qwb`, with `qwir/unsupported` status 13;
`--allow-loss` does not weaken that check. An unregistered dialect in text is
reported as `qwir/type_mismatch` status 8 with its line and column; a future
text version is `qwir/version` status 2 at line 1 column 6. A binary major other
than 0 is `qwir/version` status 2 at offset 0. Truncation, syntax errors, the
IR memory budget and usage each have distinct codes/exit statuses, as recorded
per cell. The matrix budget cells fail at format work rather than only during
context setup. In the Flow-enabled build, `v1 -> qwb` at `4096` fails while
building binary output, `qwir -> qwb` at `2048` while tokenizing text, and
`qwb -> v1` at `2048` while adding an object. The carrier-only build has no
Flow module or properties, so its corresponding `qwir`/`qwb` cells use
`4096` (setting the payload property) and `2048` (decoding binary bytes).
Lower budgets fail earlier type registration/creation with the same
`qwir/budget` status 4.

With `--editable-text` and the TXT/Markdown Flow projection, source and binary
carriers retain the original envelope and add Run objects. The only accepted
graph edits are replacements of existing `Run.text` values. They are applied
as JSON string-token replacements in a new v1 file, including escapes and
duplicate original strings; all other tokens keep their original bytes.
Changing an ID, flags, order, source payload or prose outside a Run text value
is rejected as `unsupported/graph`, even with `--allow-loss`. This option does
not convert arbitrary documents to TXT, rewrite the original source format, or
provide an in-place updater. The editable QWB has revision 3; returning it to
text requires the explicit `loss/revision` consent and exits successfully only
after the caller opts in.

The supported migration window in this batch is v1 JSON, QWIR text 0.1 and
QWB binary 0.1; 0.1 is an experimental carrier rather than a frozen permanent
format. Existing `quirewise` commands, v1 readers/writers and their APIs are
unchanged; this binary is a new opt-in tool and no replacement signature is
required. There are no deprecated entry points or scheduled removals in this
batch. The normal build defaults to a single legacy payload and rejects
unrecoverable graph edits. Keep the original v1 file or a verified restored
JSON for rollback; outputs are always written to a new path, the tool never
edits the input, and an older binary or v1 reader can continue to consume the
original or restored document. See `CHANGELOG.md` for the batch summary.

Exit codes are 0 for success, 2 for usage errors, 1 for a failed operation and
8 for an injected cancellation in the hook-enabled test build. Diagnostics
identify the failing layer and include available codec locations. The carrier
is experimental and has no scheduled replacement date. It does not remove any
v1 API. For rollback, use the original or restored JSON with the corresponding
v1 reader. Do not pass the wrapper to a v1 reader.

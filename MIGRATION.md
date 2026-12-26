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

Exit codes are 0 for success, 2 for usage errors, 1 for a failed operation and
8 for an injected cancellation in the hook-enabled test build. Diagnostics
identify the failing layer and include available codec locations. The carrier
is experimental and has no scheduled replacement date. It does not remove any
v1 API. For rollback, use the original or restored JSON with the corresponding
v1 reader. Do not pass the wrapper to a v1 reader.

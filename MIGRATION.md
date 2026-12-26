# Preserving a Core v1 JSON document

The experimental `quirewise-migrate` executable transports one Core v1 JSON
document through QWIR text 0.1 or QWB 0.1. It preserves the original bytes,
including formatting, UTF-8 text and fields the current Core reader ignores.
It keeps the document as a single payload. Its paragraphs, pages and resources
are not independently editable QWIR objects.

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

The syntax is `quirewise-migrate FROM TO INPUT NEW_OUTPUT [--allow-loss] [--ir-budget=N]`.
The three format names are `v1`, `qwir` and `qwb`. The output must be a new
path. Validation precedes publication. The tool stages output in the target
directory and needs hard-link support on POSIX. On Windows it uses the C
runtime's narrow file paths and non-replacing rename. A process interruption
can leave a staging file ending in `.qwpart-<pid>`. Keep the original until
a restored copy passes your application checks.

## Compatibility and loss

| Input | Destination | Result |
| --- | --- | --- |
| v1 | QWIR or QWB | Validate with `qw_document_parse` and store all original bytes |
| QWIR or QWB | v1 | Validate the embedded document and extract its bytes |
| QWIR | QWB | Encode the decoded graph at text revision 1 |
| QWB | QWIR | Require explicit consent if the revision would reset to 1 |
| Any supported input | Same format | Validate and copy the original bytes to a new path |

The only supported graph contains `main:@legacy` of type
`org.quirewise.legacy:JsonV1@1` with one required bytes property named
`payload`. Additional objects, edges, operations and data blocks are rejected.
QWIR comments and source formatting are outside the graph. Keep the original
text if those matter. Returning to v1 extracts the embedded document, including
any original extension fields. It does not serialize wrapper metadata.

QWB conversion requires the canonical single-object encoding apart from its
revision. Unknown optional chunks, capability flags and retired ID counters
are preserved by same-format copying. Cross-format conversion refuses these
extensions even with `--allow-loss`. Unknown required capabilities, unregistered
dialects, malformed input and unsupported versions fail before publication.
The v1 acceptance rules are the Core reader's rules, not full schema validation.

A QWB created directly from v1 has revision 2. For a text copy, run
`quirewise-migrate qwb qwir saved.qwb new.qwir --allow-loss`. The tool reports
the revision change on standard error. This flag permits only that change.
The positive decimal `--ir-budget=N` limits IR context allocations in bytes.
The input buffer, Core parser and file operations are outside that budget.

Exit codes are 0 for success, 2 for usage errors and 1 for a failed operation.
Diagnostics identify the failing layer and include available codec locations.
The carrier is experimental and has no scheduled replacement date. It does
not remove any v1 API. For rollback, use the original or restored JSON with
the corresponding v1 reader. Do not pass the wrapper to a v1 reader.

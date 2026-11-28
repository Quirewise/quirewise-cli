# quirewise-cli

The Quirewise v0.4 command line: exactly three verbs — `read`, `write`,
`convert`. Validation is an internal conformance gate and repair is a read
option, so neither appears as a verb.

## Build

```powershell
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release `
      -DQUIREWISE_CORE_SOURCE_DIR=../quirewise-core `
      -DQUIREWISE_TXT_SOURCE_DIR=../quirewise-txt
cmake --build build
ctest --test-dir build --output-on-failure
```

Or against installed packages:

```powershell
cmake -S . -B build -DCMAKE_PREFIX_PATH=<prefix>
```

The executable is named `quirewise`. Providers are registered at startup:
TXT/HTML/Markdown, PDF, DOCX/ODT/PPTX/ODP/XLSX/ODS, and EPUB/FB2/MOBI/AZW3.
Pass the corresponding `QUIREWISE_*_SOURCE_DIR` options (see the build command
above) to link all five provider packages.

Capability summary: 14 T1 read formats; 8 write targets (`txt`, `html`, `md`,
`docx`, `pdf`, `epub`, `mobi`, `azw3`); repair `R1`/`R2` for every T1 format,
`R3` for PDF and EPUB; external PDF oracle (pypdf + mutool) for write outputs.

## Verbs

```text
quirewise read    INPUT [options]
quirewise write   IR_JSON --to TARGET -o OUT [options]
quirewise convert INPUT --to TARGET -o OUT [options]
quirewise --providers          # generated capability matrix (JSON)
quirewise --version
```

`INPUT` may be `-` to read from stdin. `-o -` writes to stdout.

### read

```powershell
quirewise read doc.txt --format txt --json            # IR v1 JSON on stdout
quirewise read doc.txt --json -o doc.ir.json
quirewise read doc.txt --metadata                     # metadata JSON
quirewise read doc.txt --text -o doc.normalised.txt   # plain text projection
quirewise read broken.txt --format txt --repair R2    # recovery mode
quirewise read scan.pdf --format pdf --pages 0-9      # page range
quirewise read big.bin --limits max_bytes=1048576     # byte budget
```

### Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 2 | usage / input |
| 3 | unsupported |
| 4 | format error |
| 5 | I/O |
| 6 | resource limit |
| 7 | internal |
| 8 | cancelled |
| 9 | security |

### convert

```powershell
quirewise convert doc.txt --to txt -o out.txt
quirewise convert doc.txt --to txt -o out.txt --overwrite
quirewise convert doc.txt --to txt -o out.txt --view flow
quirewise convert doc.txt --to pdf -o out.pdf --profile pdf/a-2b
```

### write

```powershell
quirewise write doc.ir.json --to txt -o out.txt
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 2 | usage error (unknown flag, missing argument, invalid value) |
| 3 | unsupported format, target or view |
| 4 | format or input error |
| 5 | I/O error (including "output exists" without `--overwrite`) |
| 6 | resource limit hit |
| 7 | internal error |
| 8 | cancelled |
| 9 | security error |

Diagnostics go to stderr as `error[code]: message`, `warning[code]`,
`loss[feature/severity]` and `repair[level/damage]`. Data goes to stdout (or the
requested file). `--quiet` suppresses warnings, losses and repair notes.

## Determinism

For the same input and options the CLI produces byte-identical output. This is
checked by `tests/cli_smoke.py` and by `quirewise-conformance`.

## Removed surfaces

- `--check` is gone (validation is internal; conformance owns it).
- The old `--to png`/image conversion route is not part of the v0.4 verbs.
- `--pdfa` was replaced by `--profile`, which is optional and never part of the
  T1 certification gate.

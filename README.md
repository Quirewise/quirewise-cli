# quirewise-cli

The Quirewise v0.4 command line: exactly three verbs — `read`, `write`,
`convert`. Validation is an internal conformance gate and repair is a read
option, so neither appears as a verb.

The optional [v1 migration tool](MIGRATION.md) preserves a Core JSON document
inside QWIR text or binary and restores its original bytes. It builds as a
separate executable and is disabled by default.

## Build

```powershell
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release `
      -DQUIREWISE_CORE_SOURCE_DIR=../quirewise-core `
      -DQUIREWISE_TXT_SOURCE_DIR=../quirewise-txt `
      -DQUIREWISE_PDF_SOURCE_DIR=../quirewise-pdf `
      -DQUIREWISE_PDF_SDK_SOURCE_DIR=../quirewise-pdf-sdk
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

`QUIREWISE_PDF_SDK_SOURCE_DIR` (or an installed `QuirewisePdfRaster` /
`QuirewisePdfView` package) is required whenever both the PDF and image
providers are enabled, which is the default: PDF pages are rasterized for image
targets through the public PDF SDK (`Quirewise::PdfView` and
`Quirewise::PdfRaster`). Configuration fails with an explicit error if the SDK
is absent; pass `-DQUIREWISE_WITH_PDF_RASTER=OFF` to build without PDF-to-image
rasterization (PDF image targets then fail with the old image-block error).
The audit runtime closure for the `cli` package must add the pinned `pdf-sdk`
dependency together with this build option. The CLI CTest gate runs the CLI
tests and the provider dependency tests; it does not register the embedded PDF
SDK's own component tests (that suite runs in the SDK repository CI).

## Corpus integration test

The cross-format conformance runner, conversion matrix and repair matrix are
maintained in this repository under `tests/conformance/`:

- `corpus.lock.json` is the single index of the corpus: every entry records its
  owner repository, repository-relative path, SHA-256, size, format, category,
  license and expectations. The 317 entries are owned by 18 feature
  repositories under `tests/` (each owner also carries a schema-valid
  `corpus-manifest.json`).
- `runner.py` verifies each owner manifest against the lock, then drives the
  built `quirewise` binary through read, metadata, convert, repair, conversion
  matrix, repair matrix, resource and performance checks. External oracles
  remain optional and offline; missing oracles are recorded as skipped, never
  as passed.
- `CONVERSION_MATRIX.md`, `REPAIR_MATRIX.md`, `REPAIR_SPEC.md` and
  `CLI_SURFACE.md` are the maintained contract tables.

The CMake test target `quirewise_cli_conformance` is registered when the
corpus owner repositories and the Core protocol schemas are reachable. Run it
explicitly with:

```powershell
python tests/conformance/runner.py `
  --quirewise build/quirewise `
  --corpus-lock tests/conformance/corpus.lock.json `
  --libraries-root .. `
  --schema-dir ../quirewise-core/schema `
  --report build/conformance/conformance.json
```

`--libraries-root` is the directory that contains the owner repositories (for
example `libraries` in the workspace or new layout). `--schema-dir` points at
the IR, provider and corpus-manifest schemas installed or shipped by
`Quirewise::Core`. A missing lock, owner manifest, corpus file, schema or
validator is a failure or an incomplete result, never a silent pass.

Capability summary: 14 T1 read formats; 8 write targets (`txt`, `html`, `md`,
`docx`, `pdf`, `epub`, `mobi`, `azw3`); when the image provider is built,
image targets such as `png`, `jpg` and `bmp` are also writable (PDF inputs are
rasterized through the PDF SDK; image inputs keep the image-provider path);
repair `R1`/`R2` for every T1 format, `R3` for PDF and EPUB; external PDF
oracle (pypdf + mutool) for write outputs.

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
quirewise read scan.pdf --format pdf --pages 1-9      # page range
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

#### PDF to image

```powershell
quirewise convert page.pdf --to png -o page.png
quirewise convert book.pdf --pages 3-3 --to png -o page3.png
```

With the image provider compiled in, image targets (`png`, `jpg`, `bmp`, ...)
are served by the image writer. PDF inputs are rendered through the public PDF
SDK (`Quirewise::PdfView` + `Quirewise::PdfRaster`) at 1 px per PDF point
(72 dpi) using the rotated CropBox, then encoded by the image writer. `--pages`
sets the page range and image targets write its first page; a start page beyond
the document exits 2 with `convert/page_range`. Image targets accept only
`--view fixed`. A true blank page produces a blank PNG of the page size. Text,
Type0/CID text, Form XObjects, annotation appearances and mesh shadings follow
the SDK rasterizer; unembedded fonts are not synthesized and can render blank.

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
checked by `tests/cli_smoke.py` and by `tests/conformance/runner.py`.

## Removed surfaces

- `--check` is gone (validation is internal; conformance owns it).
- `--pdfa` was replaced by `--profile`, which is optional and never part of the
  T1 certification gate.

## Image targets

- Image inputs use the image provider (read, passthrough, transcode).
- PDF inputs are rasterized through the public PDF SDK and then encoded by the
  image writer; the old image-block route is no longer used for PDF pages.
- `--to png` and other image targets are therefore available again for PDF
  pages, with the PDF SDK dependency described under Build.

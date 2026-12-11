"""CLI smoke test for the v0.4 Quirewise command line.

Usage: python cli_smoke.py <path-to-quirewise.exe> <work-dir>
"""

import json
import os
import re
import struct
import zipfile
import zlib
import shutil
import subprocess
import sys

FAILURES = []


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print("FAIL: " + message)


def run(binary, args, stdin=None, cwd=None):
    return subprocess.run(
        [binary] + args,
        input=stdin,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )



def png_encode_gray8(width, height, pixels):
    """Minimal PNG writer used by the bilevel image checks."""
    raw = bytearray()
    for row in range(height):
        raw.append(0)
        raw.extend(pixels[row * width:(row + 1) * width])

    def chunk(kind, payload):
        body = kind + payload
        return (struct.pack(">I", len(payload)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def png_decode_gray8(data):
    """Decodes 8-bit gray/RGB PNGs with the standard row filters."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    position = 8
    width = height = 0
    color_type = 0
    idat = bytearray()
    while position + 12 <= len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        payload = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            width, height = struct.unpack(">II", payload[:8])
            depth = payload[8]
            color_type = payload[9]
            if depth != 8 or color_type not in (0, 2):
                raise ValueError("unsupported PNG flavour")
        elif kind == b"IDAT":
            idat.extend(payload)
        position += 12 + length
    channels = 1 if color_type == 0 else 3
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    out = bytearray(width * height)
    previous = bytearray(stride)
    offset = 0
    for row in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset:offset + stride])
        offset += stride
        for index in range(stride):
            left = line[index - channels] if index >= channels else 0
            up = previous[index]
            up_left = previous[index - channels] if index >= channels else 0
            if filter_type == 0:
                value = line[index]
            elif filter_type == 1:
                value = (line[index] + left) & 0xFF
            elif filter_type == 2:
                value = (line[index] + up) & 0xFF
            elif filter_type == 3:
                value = (line[index] + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                probe = left + up - up_left
                pa = abs(probe - left)
                pb = abs(probe - up)
                pc = abs(probe - up_left)
                predictor = left if pa <= pb and pa <= pc else (
                    up if pb <= pc else up_left)
                value = (line[index] + predictor) & 0xFF
            else:
                raise ValueError("bad PNG filter")
            line[index] = value
        previous = line
        for column in range(width):
            out[row * width + column] = line[column * channels]
    return width, height, bytes(out)


SYMBOL_JBIG2_HEX = (
    "0000000030000100000013000000840000000e0000000000000000010000"
    "0000000100010100000064080002ff00000008000000083a48378aacb406"
    "30e091ea7be5641dfe6dbff0458dbddb2091ce6d7074e6f3914f6e2f68bb"
    "e02f6ceb6b85e228d25453121e91d1ce4a4421813cd28b9d43ff2ad018b3"
    "31c9c1f34f5fbb375f6037a2ef8ab953dc341bffac000000020720010100"
    "000026000000840000000e000000000000000000000400000009e8d09ef9"
    "daf0877061c539fabfffac")
SYMBOL_PBM_HEX = (
    "0ff3fe07fc07e81f0001ffcffe1e3c7ff000808100400818208001084202"
    "041042100080808040100840400108420202204210008080804010004020"
    "010842000220421000808080402000002001084210014042100080810040"
    "2000002000080210008002000080fe004020000040000803f00080020000"
    "80818040200001800008021001400200c08080404020fc06000008021002"
    "200200808080404020080800000802010220020080808040403008100000"
    "080201041002008080804040100820000008020108080200410080804008"
    "18402000080201080802003e03ff07fc07e07fe0003e0fff1e1e0f80")


def build_jbig2_pdf_bytes(stream, width, height):
    content = b"q %d 0 0 %d 0 0 cm /Im0 Do Q\n" % (width, height)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
        b"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>" %
        (width, height),
        b"<< /Length %d >>\nstream\n" % len(content) + content +
        b"\nendstream",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
        b"/ColorSpace /DeviceGray /BitsPerComponent 1 /Filter /JBIG2Decode "
        b"/DecodeParms << /BlackIs1 true >> /Length %d >>\nstream\n" %
        (width, height, len(stream)) + stream + b"\nendstream",
    ]
    payload = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload += b"%d 0 obj\n" % index + obj + b"\nendobj\n"
    xref = len(payload)
    payload += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        payload += b"%010d 00000 n \n" % offset
    payload += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n"
                b"%%%%EOF\n" % (len(objects) + 1, xref))
    return bytes(payload)

def main():
    if len(sys.argv) != 3:
        print("usage: cli_smoke.py <quirewise executable> <work dir>")
        return 2
    binary = sys.argv[1]
    work = sys.argv[2]
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work)

    sample = os.path.join(work, "sample.txt")
    with open(sample, "w", encoding="utf-8", newline="") as handle:
        handle.write("alpha\n\nbeta\r\n")

    # 1. version and help
    result = run(binary, ["--version"])
    check(result.returncode == 0, "version exits 0")
    check(re.search(rb"quirewise\s+\d+\.\d+\.\d+", result.stdout) is not None,
          "version mentions a semantic version")

    result = run(binary, ["--help"])
    check(result.returncode == 0, "help exits 0")
    check(b"convert" in result.stdout, "help lists convert")

    # 2. providers matrix is generated JSON
    matrix = {}
    result = run(binary, ["--providers"])
    check(result.returncode == 0, "providers exits 0")
    try:
        matrix = json.loads(result.stdout.decode("utf-8"))
        check(matrix["schema_version"] == "1.0", "matrix schema 1.0")
        ids = [entry["id"] for entry in matrix["providers"]]
        check("txt" in ids, "matrix contains txt")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "providers output is JSON: %r" % (exc,))

    # The full flavor registers PNG readers/writers; native does not. The image
    # checks below follow the capability matrix instead of assuming full.
    provider_entries = matrix.get("providers", []) if isinstance(matrix, dict) else []
    png_read = any("png" in entry.get("formats", []) for entry in provider_entries)
    png_write = any("png" in entry.get("write", {}).get("targets", [])
                    for entry in provider_entries)

    # 3. convert txt -> txt is byte-identical to the normalised input
    converted = os.path.join(work, "converted.txt")
    result = run(binary, ["convert", sample, "--to", "txt", "-o", converted])
    check(result.returncode == 0, "convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(converted):
        with open(converted, "rb") as handle:
            data = handle.read()
        check(data == b"alpha\nbeta\n", "convert normalises text: %r" % (data,))
    else:
        check(False, "convert produced an output file")

    # 4. convert refuses to overwrite without --overwrite
    result = run(binary, ["convert", sample, "--to", "txt", "-o", converted])
    check(result.returncode == 5, "existing output exits 5 (io)")
    check(b"io/exists" in result.stderr, "existing output reports io/exists")
    result = run(
        binary, ["convert", sample, "--to", "txt", "-o", converted, "--overwrite"]
    )
    check(result.returncode == 0, "convert --overwrite exits 0")

    # 5. read emits an IR v1 document
    result = run(binary, ["read", sample, "--format", "txt", "--json"])
    check(result.returncode == 0, "read exits 0")
    ir = None
    if result.returncode == 0:
        try:
            ir = json.loads(result.stdout.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "read output is JSON: %r" % (exc,))
    if ir is not None:
        check(ir.get("schema_version") == "1.0", "IR schema 1.0")
        check(ir.get("source", {}).get("format") == "txt", "IR source format txt")
        blocks = ir.get("views", {}).get("flow", {}).get("sections", [{}])[0].get(
            "blocks", []
        )
        check(len(blocks) == 2, "IR has two paragraph blocks")
        check(blocks and blocks[0]["type"] == "paragraph", "first block is paragraph")

    # 6. read --metadata
    result = run(binary, ["read", sample, "--metadata"])
    check(result.returncode == 0, "read --metadata exits 0")
    try:
        metadata = json.loads(result.stdout.decode("utf-8"))
        check(metadata.get("format") == "txt", "metadata format txt")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "metadata output is JSON: %r" % (exc,))

    # 7. read --text round-trips through the txt writer
    result = run(binary, ["read", converted, "--format", "txt", "--text"])
    check(result.returncode == 0, "read --text exits 0")
    check(result.stdout == b"alpha\nbeta\n", "read --text matches input")

    # 8. write from the IR JSON produced by read
    ir_path = os.path.join(work, "doc.ir.json")
    result = run(binary, ["read", sample, "--format", "txt", "-o", ir_path])
    check(result.returncode == 0, "read -o exits 0")
    written = os.path.join(work, "written.txt")
    result = run(binary, ["write", ir_path, "--to", "txt", "-o", written])
    check(result.returncode == 0, "write exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(written):
        with open(written, "rb") as handle:
            check(handle.read() == b"alpha\nbeta\n", "write reproduces the text")
    else:
        check(False, "write produced an output file")

    # 9. unsupported target and unknown option
    result = run(binary, ["convert", sample, "--to", "rtf", "-o", os.path.join(work, "x.rtf")])
    check(result.returncode == 3, "unsupported target exits 3")
    result = run(binary, ["read", sample, "--check"])
    check(result.returncode == 2, "removed --check exits 2 (usage)")

    # 10. malformed flag values
    result = run(binary, ["read", sample, "--repair", "R9"])
    check(result.returncode == 2, "invalid repair level exits 2")

    # 11. stdin input
    result = run(binary, ["convert", "-", "--format", "txt", "--to", "txt", "-o", os.path.join(work, "stdin.txt")],
                 stdin=b"from stdin\n")
    check(result.returncode == 0, "convert from stdin exits 0")

    # 12. capability discovery surfaces
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "--capabilities exits 0")
    try:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        check(
            capabilities["providers"][0]["read"]["tier"] == "T1",
            "capabilities carries the read tier",
        )
        check(
            "native_views" in capabilities["providers"][0]["write"],
            "capabilities carries writer view preferences",
        )
        check(
            "magic" in capabilities["providers"][0],
            "capabilities carries magic rules",
        )
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "capabilities output is JSON: %r" % (exc,))
    result = run(binary, ["--list-providers"])
    check(result.returncode == 0, "--list-providers exits 0")
    check(b"txt" in result.stdout, "--list-providers mentions txt")

    # 13. operation report on stdout for convert --json
    reported = os.path.join(work, "reported.txt")
    result = run(
        binary, ["convert", sample, "--to", "txt", "-o", reported, "--json"]
    )
    check(result.returncode == 0, "convert --json exits 0")
    try:
        report = json.loads(result.stdout.decode("utf-8"))
        check(report.get("status") == 0, "report status is 0")
        check(isinstance(report.get("losses"), list), "report carries losses")
        check(isinstance(report.get("metrics"), dict), "report carries metrics")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "report output is JSON: %r" % (exc,))

    # 14. limits accept both key spellings
    limited = os.path.join(work, "limited.txt")
    result = run(
        binary,
        ["convert", sample, "--to", "txt", "-o", limited, "--limits", "bytes=1048576"],
    )
    check(result.returncode == 0, "--limits bytes=... exits 0")

    # 15. page ranges are rejected by a format without pages
    result = run(binary, ["read", sample, "--pages", "1-1"])
    check(result.returncode == 3, "txt page range exits 3 (unsupported)")
    check(
        b"txt/page_range_unsupported" in result.stderr,
        "txt page range reports the provider code",
    )

    # 16. option validation
    result = run(binary, ["read", sample, "--view", "flow"])
    check(result.returncode == 2, "read --view without --text exits 2")
    result = run(binary, ["read", sample, "-o", "a.json", "-o", "b.json"])
    check(result.returncode == 2, "duplicate -o exits 2")
    result = run(binary, ["convert", sample, "--to", "txt", "-o", "-", "--json"])
    check(result.returncode == 2, "-o - together with --json exits 2")
    result = run(binary, ["read", sample, "--pdfa", "2b"])
    check(result.returncode == 2, "--pdfa exits 2")
    check(b"--profile" in result.stderr, "--pdfa suggests --profile")

    # 17. Markdown and HTML read paths (text-family providers)
    markdown = os.path.join(work, "sample.md")
    with open(markdown, "w", encoding="utf-8", newline="") as handle:
        handle.write("# Title\n\nBody with **bold** and `code`.\n\n- one\n- two\n")
    result = run(binary, ["read", markdown, "--json"])
    check(result.returncode == 0, "read markdown exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check(document["source"]["format"] == "md", "markdown source format")
            check(blocks[0]["type"] == "heading", "markdown heading block")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "markdown IR is well formed: %r" % (exc,))
    md_out = os.path.join(work, "sample-md.txt")
    result = run(binary, ["convert", markdown, "--to", "txt", "-o", md_out])
    check(result.returncode == 0, "markdown convert exits 0")
    if os.path.exists(md_out):
        with open(md_out, "rb") as handle:
            md_text = handle.read()
        check(md_text == b"Title\nBody with bold and code.\none\ntwo\n",
              "markdown text projection: %r" % (md_text,))
    html = os.path.join(work, "sample.html")
    with open(html, "w", encoding="utf-8", newline="") as handle:
        handle.write(
            "<!DOCTYPE html><html><head><title>T</title></head>"
            "<body><h1>Heading</h1><p>Text &amp; more</p>"
            "<ul><li>a</li><li>b</li></ul></body></html>"
        )
    result = run(binary, ["read", html, "--json"])
    check(result.returncode == 0, "read html exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "html", "html source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check(blocks[0]["type"] == "heading", "html heading block")
            check(any(block["type"] == "list" for block in blocks), "html list block")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "html IR is well formed: %r" % (exc,))

    # 18. PDF read, conversion, layout projection and repair (quirewise-pdf)

    def build_pdf(content):
        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
               b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            4: b"<< /Length %d >>\nstream\n" % len(content) + content
               + b"\nendstream",
            5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
               b"/Encoding /WinAnsiEncoding >>",
        }
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = {}
        for number in sorted(objects):
            offsets[number] = len(out)
            out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
        xref_offset = len(out)
        out += b"xref\n0 %d\n" % (max(objects) + 1)
        for number in range(max(objects) + 1):
            if number in offsets:
                out += b"%010d 00000 n \n" % offsets[number]
            else:
                out += b"0000000000 65535 f \n"
        out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                % (max(objects) + 1, xref_offset))
        return bytes(out)

    pdf_path = os.path.join(work, "sample.pdf")
    with open(pdf_path, "wb") as handle:
        handle.write(build_pdf(b"BT /F1 24 Tf 72 700 Td (Hello PDF) Tj ET\n"))
    result = run(binary, ["read", pdf_path, "--json"])
    check(result.returncode == 0, "read pdf exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "pdf", "pdf source format")
            fixed = document["views"].get("fixed")
            check(fixed is not None and len(fixed["pages"]) == 1, "pdf fixed page")
            if fixed:
                runs = [run["text"] for page in fixed["pages"] for block in page["blocks"]
                        for run in block.get("text_runs", [])]
                check("Hello PDF" in "".join(runs), "pdf text is extracted: %r" % (runs,))
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "pdf IR is well formed: %r" % (exc,))
    pdf_out = os.path.join(work, "sample-pdf.txt")
    result = run(binary, ["convert", pdf_path, "--to", "txt", "-o", pdf_out])
    check(result.returncode == 0, "pdf convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(pdf_out):
        with open(pdf_out, "rb") as handle:
            check(b"Hello PDF" in handle.read(), "pdf text projection")
    columns_path = os.path.join(work, "columns.pdf")
    with open(columns_path, "wb") as handle:
        handle.write(build_pdf(
            b"BT /F1 12 Tf 72 700 Td (Left one) Tj ET\n"
            b"BT /F1 12 Tf 320 700 Td (Right one) Tj ET\n"))
    columns_out = os.path.join(work, "columns.txt")
    result = run(binary, ["convert", columns_path, "--to", "txt", "-o", columns_out])
    check(result.returncode == 0, "pdf column convert exits 0")
    if os.path.exists(columns_out):
        with open(columns_out, "rb") as handle:
            text = handle.read()
        check(b"Left one" in text and b"Right one" in text, "pdf columns extracted")
        check(text.find(b"Left one") < text.find(b"Right one"),
              "pdf columns follow reading order: %r" % (text,))
    damaged_path = os.path.join(work, "damaged.pdf")
    with open(pdf_path, "rb") as handle:
        payload = handle.read()
    marker = payload.rfind(b"startxref\n")
    damaged = payload[:marker + len(b"startxref\n")] + b"0" + payload[payload.rfind(b"\n%%EOF"):]
    with open(damaged_path, "wb") as handle:
        handle.write(damaged)
    result = run(binary, ["read", damaged_path, "--format", "pdf"])
    check(result.returncode == 4, "damaged pdf exits 4 (format)")
    check(b"pdf/xref" in result.stderr, "damaged pdf reports pdf/xref")
    result = run(binary, ["read", damaged_path, "--format", "pdf", "--repair", "R1"])
    check(result.returncode == 0, "pdf R1 repair exits 0")
    check(b"pdf/xref_rebuilt" in result.stderr, "pdf R1 repair is reported")
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"pdf\"" in result.stdout,
          "capabilities list the pdf provider")

    # 19. DOCX read and conversion (Office providers)

    docx_path = os.path.join(work, "sample.docx")
    with zipfile.ZipFile(docx_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/word/document.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/>"
            "</Types>")
        archive.writestr(
            "word/document.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<w:document xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\">"
            "<w:body>"
            "<w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr><w:r><w:t>Office Title</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Office body.</w:t></w:r></w:p>"
            "</w:body></w:document>")
    result = run(binary, ["read", docx_path, "--json"])
    check(result.returncode == 0, "read docx exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "docx", "docx source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check(blocks[0]["type"] == "heading", "docx heading block")
            check(blocks[0].get("level") == 1, "docx heading level")
            check(any(block["type"] == "paragraph" for block in blocks), "docx paragraph block")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "docx IR is well formed: %r" % (exc,))
    docx_out = os.path.join(work, "sample-docx.txt")
    result = run(binary, ["convert", docx_path, "--to", "txt", "-o", docx_out])
    check(result.returncode == 0, "docx convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(docx_out):
        with open(docx_out, "rb") as handle:
            text = handle.read()
        check(b"Office Title" in text and b"Office body." in text,
              "docx text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"docx\"" in result.stdout,
          "capabilities list the docx provider")

    # 20. ODT read and conversion (OpenDocument text)

    odt_path = os.path.join(work, "sample.odt")
    with zipfile.ZipFile(odt_path, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/vnd.oasis.opendocument.text")
        archive.writestr(
            "content.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<office:document-content "
            "xmlns:office=\"urn:oasis:names:tc:opendocument:xmlns:office:1.0\" "
            "xmlns:text=\"urn:oasis:names:tc:opendocument:xmlns:text:1.0\">"
            "<office:body><office:text>"
            "<text:h text:outline-level=\"1\">ODT Title</text:h>"
            "<text:p>ODT body.</text:p>"
            "</office:text></office:body></office:document-content>")
    result = run(binary, ["read", odt_path, "--json"])
    check(result.returncode == 0, "read odt exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "odt", "odt source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check(blocks[0]["type"] == "heading", "odt heading block")
            check(blocks[0].get("level") == 1, "odt heading level")
            check(any(block["type"] == "paragraph" for block in blocks),
                  "odt paragraph block")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "odt IR is well formed: %r" % (exc,))
    odt_out = os.path.join(work, "sample-odt.txt")
    result = run(binary, ["convert", odt_path, "--to", "txt", "-o", odt_out])
    check(result.returncode == 0, "odt convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(odt_out):
        with open(odt_out, "rb") as handle:
            text = handle.read()
        check(b"ODT Title" in text and b"ODT body." in text,
              "odt text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"odt\"" in result.stdout,
          "capabilities list the odt provider")

    # 21. PPTX read and conversion (Presentation + Fixed projection)

    pptx_path = os.path.join(work, "sample.pptx")
    with zipfile.ZipFile(pptx_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/ppt/presentation.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml\"/>"
            "</Types>")
        archive.writestr(
            "ppt/presentation.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<p:presentation xmlns:p=\"http://schemas.openxmlformats.org/presentationml/2006/main\" "
            "xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\" "
            "xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">"
            "<p:sldIdLst><p:sldId id=\"256\" r:id=\"rId1\"/></p:sldIdLst>"
            "<p:sldSz cx=\"12192000\" cy=\"6858000\"/></p:presentation>")
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
            "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide\" "
            "Target=\"slides/slide1.xml\"/></Relationships>")
        archive.writestr(
            "ppt/slides/slide1.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<p:sld xmlns:p=\"http://schemas.openxmlformats.org/presentationml/2006/main\" "
            "xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\" "
            "xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">"
            "<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>"
            "<p:sp><p:nvSpPr><p:cNvPr id=\"2\" name=\"Title\"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>"
            "<p:spPr><a:xfrm><a:off x=\"838200\" y=\"365125\"/><a:ext cx=\"10515600\" cy=\"1325563\"/></a:xfrm></p:spPr>"
            "<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>Deck Title</a:t></a:r></a:p></p:txBody></p:sp>"
            "</p:spTree></p:cSld></p:sld>")
    result = run(binary, ["read", pptx_path, "--json"])
    check(result.returncode == 0, "read pptx exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "pptx", "pptx source format")
            presentation = document["views"].get("presentation")
            check(presentation is not None and len(presentation["slides"]) == 1,
                  "pptx presentation slide")
            fixed = document["views"].get("fixed")
            check(fixed is not None and len(fixed["pages"]) == 1, "pptx fixed projection")
            if presentation:
                shapes = presentation["slides"][0]["shapes"]
                check(any(shape["type"] == "text" for shape in shapes),
                      "pptx text shape")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "pptx IR is well formed: %r" % (exc,))
    pptx_out = os.path.join(work, "sample-pptx.txt")
    result = run(binary, ["convert", pptx_path, "--to", "txt", "-o", pptx_out])
    check(result.returncode == 0, "pptx convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(pptx_out):
        with open(pptx_out, "rb") as handle:
            text = handle.read()
        check(b"Deck Title" in text, "pptx text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"pptx\"" in result.stdout,
          "capabilities list the pptx provider")

    # 22. XLSX and ODS read + conversion (Sheet + Fixed projection)

    xlsx_path = os.path.join(work, "sample.xlsx")
    with zipfile.ZipFile(xlsx_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/xl/workbook.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml\"/>"
            "</Types>")
        archive.writestr(
            "xl/workbook.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\" "
            "xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">"
            "<sheets><sheet name=\"Data\" sheetId=\"1\" r:id=\"rId1\"/></sheets></workbook>")
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">"
            "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet\" "
            "Target=\"worksheets/sheet1.xml\"/></Relationships>")
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<worksheet xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\">"
            "<sheetData><row r=\"1\"><c r=\"A1\" t=\"inlineStr\"><is><t>Cell</t></is></c>"
            "<c r=\"B1\"><v>7</v></c></row></sheetData></worksheet>")
    result = run(binary, ["read", xlsx_path, "--json"])
    check(result.returncode == 0, "read xlsx exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "xlsx", "xlsx source format")
            sheets = document["views"]["sheet"]["worksheets"]
            check(len(sheets) == 1 and sheets[0]["name"] == "Data", "xlsx sheet")
            fixed = document["views"].get("fixed")
            check(fixed is not None and len(fixed["pages"]) == 1, "xlsx fixed projection")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "xlsx IR is well formed: %r" % (exc,))
    xlsx_out = os.path.join(work, "sample-xlsx.txt")
    result = run(binary, ["convert", xlsx_path, "--to", "txt", "-o", xlsx_out])
    check(result.returncode == 0, "xlsx convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(xlsx_out):
        with open(xlsx_out, "rb") as handle:
            text = handle.read()
        check(b"Cell" in text and b"7" in text, "xlsx text projection: %r" % (text,))

    ods_path = os.path.join(work, "sample.ods")
    with zipfile.ZipFile(ods_path, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/vnd.oasis.opendocument.spreadsheet")
        archive.writestr(
            "content.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<office:document-content "
            "xmlns:office=\"urn:oasis:names:tc:opendocument:xmlns:office:1.0\" "
            "xmlns:table=\"urn:oasis:names:tc:opendocument:xmlns:table:1.0\" "
            "xmlns:text=\"urn:oasis:names:tc:opendocument:xmlns:text:1.0\">"
            "<office:body><office:spreadsheet><table:table table:name=\"Data\">"
            "<table:table-row><table:table-cell office:value-type=\"string\">"
            "<text:p>Cell</text:p></table:table-cell>"
            "<table:table-cell office:value-type=\"float\" office:value=\"7\">"
            "<text:p>7</text:p></table:table-cell></table:table-row>"
            "</table:table></office:spreadsheet></office:body></office:document-content>")
    result = run(binary, ["read", ods_path, "--json"])
    check(result.returncode == 0, "read ods exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "ods", "ods source format")
            sheets = document["views"]["sheet"]["worksheets"]
            check(len(sheets) == 1, "ods sheet")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "ods IR is well formed: %r" % (exc,))
    ods_out = os.path.join(work, "sample-ods.txt")
    result = run(binary, ["convert", ods_path, "--to", "txt", "-o", ods_out])
    check(result.returncode == 0, "ods convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(ods_out):
        with open(ods_out, "rb") as handle:
            text = handle.read()
        check(b"Cell" in text and b"7" in text, "ods text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"xlsx\"" in result.stdout,
          "capabilities list the xlsx provider")
    check(result.returncode == 0 and b"\"ods\"" in result.stdout,
          "capabilities list the ods provider")

    # 23. ODP read and conversion (OpenDocument presentation)

    odp_path = os.path.join(work, "sample.odp")
    with zipfile.ZipFile(odp_path, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/vnd.oasis.opendocument.presentation")
        archive.writestr(
            "content.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<office:document-content "
            "xmlns:office=\"urn:oasis:names:tc:opendocument:xmlns:office:1.0\" "
            "xmlns:draw=\"urn:oasis:names:tc:opendocument:xmlns:drawing:1.0\" "
            "xmlns:text=\"urn:oasis:names:tc:opendocument:xmlns:text:1.0\" "
            "xmlns:svg=\"urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0\">"
            "<office:body><office:presentation>"
            "<draw:page draw:name=\"Slide 1\"><draw:frame svg:x=\"2cm\" svg:y=\"1cm\" "
            "svg:width=\"24cm\" svg:height=\"3cm\"><draw:text-box>"
            "<text:p>Deck Title</text:p></draw:text-box></draw:frame></draw:page>"
            "</office:presentation></office:body></office:document-content>")
    result = run(binary, ["read", odp_path, "--json"])
    check(result.returncode == 0, "read odp exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "odp", "odp source format")
            presentation = document["views"].get("presentation")
            check(presentation is not None and len(presentation["slides"]) == 1,
                  "odp presentation slide")
            check(document["views"].get("fixed") is not None, "odp fixed projection")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "odp IR is well formed: %r" % (exc,))
    odp_out = os.path.join(work, "sample-odp.txt")
    result = run(binary, ["convert", odp_path, "--to", "txt", "-o", odp_out])
    check(result.returncode == 0, "odp convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(odp_out):
        with open(odp_out, "rb") as handle:
            text = handle.read()
        check(b"Deck Title" in text, "odp text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"odp\"" in result.stdout,
          "capabilities list the odp provider")

    # 24. EPUB read and conversion (spine-ordered Flow view)

    epub_path = os.path.join(work, "sample.epub")
    with zipfile.ZipFile(epub_path, "w", zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo("mimetype", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_STORED
        archive.writestr(info, "application/epub+zip")
        archive.writestr(
            "META-INF/container.xml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<container version=\"1.0\" xmlns=\"urn:oasis:names:tc:opendocument:xmlns:container\">"
            "<rootfiles><rootfile full-path=\"OEBPS/content.opf\" "
            "media-type=\"application/oebps-package+xml\"/></rootfiles></container>")
        archive.writestr(
            "OEBPS/content.opf",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<package xmlns=\"http://www.idpf.org/2007/opf\" version=\"3.0\">"
            "<metadata xmlns:dc=\"http://purl.org/dc/elements/1.1/\">"
            "<dc:title>Smoke Book</dc:title><dc:creator>Smoke Author</dc:creator></metadata>"
            "<manifest><item id=\"ch1\" href=\"ch1.xhtml\" media-type=\"application/xhtml+xml\"/></manifest>"
            "<spine><itemref idref=\"ch1\"/></spine></package>")
        archive.writestr(
            "OEBPS/ch1.xhtml",
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
            "<html xmlns=\"http://www.w3.org/1999/xhtml\"><body>"
            "<h1>Chapter One</h1><p>Hello <strong>bold</strong> world.</p></body></html>")
    result = run(binary, ["read", epub_path, "--json"])
    check(result.returncode == 0, "read epub exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "epub", "epub source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            kinds = [block["type"] for block in blocks]
            check("heading" in kinds and "paragraph" in kinds,
                  "epub flow blocks: %r" % (kinds,))
            check(document["metadata"]["title"] == "Smoke Book", "epub metadata")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "epub IR is well formed: %r" % (exc,))
    epub_out = os.path.join(work, "sample-epub.txt")
    result = run(binary, ["convert", epub_path, "--to", "txt", "-o", epub_out])
    check(result.returncode == 0, "epub convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(epub_out):
        with open(epub_out, "rb") as handle:
            text = handle.read()
        check(b"Chapter One" in text and b"Hello bold world." in text,
              "epub text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"epub\"" in result.stdout,
          "capabilities list the epub provider")

    # 25. FB2 and MOBI/AZW3 read + conversion

    fb2_path = os.path.join(work, "sample.fb2")
    with open(fb2_path, "wb") as handle:
        handle.write(
            "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
            "<FictionBook xmlns=\"http://www.gribuser.ru/xml/fictionbook/2.0\">"
            "<description><title-info><book-title>FB2 Smoke</book-title>"
            "<author><first-name>Smoke</first-name><last-name>Author</last-name></author>"
            "<lang>en</lang></title-info></description>"
            "<body><section><title><p>FB2 Heading</p></title>"
            "<p>FB2 paragraph.</p></section></body></FictionBook>".encode("utf-8"))
    result = run(binary, ["read", fb2_path, "--json"])
    check(result.returncode == 0, "read fb2 exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "fb2", "fb2 source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check([b["type"] for b in blocks] == ["heading", "paragraph"],
                  "fb2 flow blocks: %r" % ([b["type"] for b in blocks],))
            check(document["metadata"]["title"] == "FB2 Smoke", "fb2 metadata")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "fb2 IR is well formed: %r" % (exc,))
    fb2_out = os.path.join(work, "sample-fb2.txt")
    result = run(binary, ["convert", fb2_path, "--to", "txt", "-o", fb2_out])
    check(result.returncode == 0, "fb2 convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(fb2_out):
        with open(fb2_out, "rb") as handle:
            text = handle.read()
        check(b"FB2 Heading" in text and b"FB2 paragraph." in text,
              "fb2 text projection: %r" % (text,))

    mobi_path = os.path.join(work, "sample.mobi")
    html = b"<html><body><h1>Mobi Smoke</h1><p>MOBI paragraph.</p></body></html>"
    record0 = bytearray(16 + 232)
    struct.pack_into(">H", record0, 0, 1)
    struct.pack_into(">L", record0, 4, len(html))
    struct.pack_into(">H", record0, 8, 1)
    struct.pack_into(">H", record0, 10, 4096)
    struct.pack_into(">H", record0, 12, 0)
    record0[16:20] = b"MOBI"
    struct.pack_into(">L", record0, 20, 232)
    struct.pack_into(">L", record0, 24, 2)
    struct.pack_into(">L", record0, 28, 65001)
    struct.pack_into(">L", record0, 32, 1)
    struct.pack_into(">L", record0, 36, 6)
    text_record = html + b"\x00" * (4096 - len(html))
    records = [bytes(record0), text_record]
    header = bytearray(78)
    header[0:12] = b"MOBI Fixture"
    header[60:64] = b"BOOK"
    header[64:68] = b"MOBI"
    struct.pack_into(">H", header, 76, len(records))
    base = 78 + 8 * len(records)
    table = bytearray()
    payload = bytearray()
    offset = base
    for record in records:
        table += struct.pack(">LL", offset, 0)
        payload += record
        offset += len(record)
    with open(mobi_path, "wb") as handle:
        handle.write(bytes(header + table + payload))
    result = run(binary, ["read", mobi_path, "--json"])
    check(result.returncode == 0, "read mobi exits 0: " + result.stderr.decode("utf-8", "replace"))
    if result.returncode == 0:
        try:
            document = json.loads(result.stdout.decode("utf-8"))
            check(document["source"]["format"] == "mobi", "mobi source format")
            blocks = document["views"]["flow"]["sections"][0]["blocks"]
            check("Mobi Smoke" in "".join(
                r["text"] for b in blocks for r in b.get("runs", [])), "mobi heading")
        except Exception as exc:  # noqa: BLE001 - smoke test
            check(False, "mobi IR is well formed: %r" % (exc,))
    mobi_out = os.path.join(work, "sample-mobi.txt")
    result = run(binary, ["convert", mobi_path, "--to", "txt", "-o", mobi_out])
    check(result.returncode == 0, "mobi convert exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(mobi_out):
        with open(mobi_out, "rb") as handle:
            text = handle.read()
        check(b"Mobi Smoke" in text and b"MOBI paragraph." in text,
              "mobi text projection: %r" % (text,))
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0 and b"\"fb2\"" in result.stdout,
          "capabilities list the fb2 provider")
    check(result.returncode == 0 and b"\"mobi\"" in result.stdout,
          "capabilities list the mobi provider")

    # 26. HTML and Markdown writers via convert and via the write verb

    rich_path = os.path.join(work, "rich-writer.html")
    with open(rich_path, "wb") as handle:
        handle.write(
            b"<!DOCTYPE html><html><body><h1>Writer Title</h1>"
            b"<p>Plain <strong>bold</strong> and <em>italic</em> text.</p>"
            b"<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
            b"</body></html>")
    html_out = os.path.join(work, "sample-write.html")
    result = run(binary, ["convert", rich_path, "--to", "html", "-o", html_out])
    check(result.returncode == 0, "convert html to html exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(html_out):
        with open(html_out, "rb") as handle:
            text = handle.read()
        check(b"<!DOCTYPE html>" in text, "html writer doctype")
        check(b"<strong>bold</strong>" in text, "html writer bold")
        check(b"<table>" in text, "html writer table")
        check(b"<h1>Writer Title</h1>" in text, "html writer heading")
        result = run(binary, ["read", html_out, "--json"])
        check(result.returncode == 0, "read written html exits 0")
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            blocks = parsed["views"]["flow"]["sections"][0]["blocks"]
            joined = "".join(r.get("text", "") for b in blocks for r in b.get("runs", []))
            check("Writer Title" in joined, "written html keeps the title")

    md_out = os.path.join(work, "sample-write.md")
    result = run(binary, ["convert", rich_path, "--to", "md", "-o", md_out])
    check(result.returncode == 0, "convert html to md exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(md_out):
        with open(md_out, "rb") as handle:
            text = handle.read()
        check(b"# Writer Title" in text, "md writer heading")
        check(b"**bold**" in text, "md writer bold")
        check(b"| --- |" in text, "md writer table separator")

    docx_html_out = os.path.join(work, "sample-docx-write.html")
    result = run(binary, ["convert", docx_path, "--to", "html", "-o", docx_html_out])
    check(result.returncode == 0, "convert docx to html exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(docx_html_out):
        with open(docx_html_out, "rb") as handle:
            text = handle.read()
        check(b"<h1>Office Title</h1>" in text, "docx to html keeps the heading")

    ir_path = os.path.join(work, "sample.ir.json")
    result = run(binary, ["read", docx_path, "--json"])
    check(result.returncode == 0, "read docx to IR exits 0")
    with open(ir_path, "wb") as handle:
        handle.write(result.stdout)
    write_out = os.path.join(work, "sample-write-from-ir.html")
    result = run(binary, ["write", ir_path, "--to", "html", "-o", write_out])
    check(result.returncode == 0, "write IR to html exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(write_out):
        with open(write_out, "rb") as handle:
            text = handle.read()
        check(b"<h1>Office Title</h1>" in text, "write verb renders IR heading")

    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "capabilities exits 0")
    try:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        providers = capabilities.get("providers", capabilities)
        by_id = {provider.get("id"): provider for provider in providers}
        html_write = by_id.get("html", {}).get("write", {})
        md_write = by_id.get("md", {}).get("write", {})
        check(html_write.get("targets") == ["html"], "capabilities list the html write target")
        check(md_write.get("targets") == ["md"], "capabilities list the md write target")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "capabilities are well formed: %r" % (exc,))

    # 27. DOCX writer: convert to docx, re-read and inspect the round trip

    docx_roundtrip = os.path.join(work, "sample-roundtrip.docx")
    result = run(binary, ["convert", docx_path, "--to", "docx", "-o", docx_roundtrip])
    check(result.returncode == 0, "convert docx to docx exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(docx_roundtrip):
        result = run(binary, ["read", docx_roundtrip, "--json"])
        check(result.returncode == 0, "read written docx exits 0: " + result.stderr.decode("utf-8", "replace"))
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            check(parsed["source"]["format"] == "docx", "written docx is detected as docx")
            blocks = parsed["views"]["flow"]["sections"][0]["blocks"]
            check(blocks[0]["type"] == "heading" and blocks[0].get("level") == 1,
                  "written docx keeps the heading")
            joined = "".join(r.get("text", "") for b in blocks for r in b.get("runs", []))
            check("Office Title" in joined and "Office body." in joined,
                  "written docx keeps the text")
        roundtrip_txt = os.path.join(work, "sample-roundtrip.txt")
        result = run(binary, ["convert", docx_roundtrip, "--to", "txt", "-o", roundtrip_txt])
        check(result.returncode == 0, "written docx converts to txt")
        if os.path.exists(roundtrip_txt):
            with open(roundtrip_txt, "rb") as handle:
                text = handle.read()
            check(b"Office Title" in text and b"Office body." in text,
                  "written docx text projection")

    docx_ir_out = os.path.join(work, "sample-write-from-ir.docx")
    result = run(binary, ["write", ir_path, "--to", "docx", "-o", docx_ir_out])
    check(result.returncode == 0, "write IR to docx exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(docx_ir_out):
        result = run(binary, ["read", docx_ir_out, "--json"])
        check(result.returncode == 0, "read docx written from IR exits 0")
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            joined = "".join(r.get("text", "") for b in parsed["views"]["flow"]["sections"][0]["blocks"] for r in b.get("runs", []))
            check("Office Title" in joined, "write verb renders IR to docx")

    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "capabilities exits 0 for docx")
    try:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        providers = capabilities.get("providers", capabilities)
        by_id = {provider.get("id"): provider for provider in providers}
        docx_write = by_id.get("docx", {}).get("write", {})
        check(docx_write.get("targets") == ["docx"], "capabilities list the docx write target")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "capabilities are well formed for docx: %r" % (exc,))

    # 28. EPUB and MOBI/AZW3 writers: round trips through convert

    epub_roundtrip = os.path.join(work, "sample-roundtrip.epub")
    result = run(binary, ["convert", epub_path, "--to", "epub", "-o", epub_roundtrip])
    check(result.returncode == 0, "convert epub to epub exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(epub_roundtrip):
        result = run(binary, ["read", epub_roundtrip, "--json"])
        check(result.returncode == 0, "read written epub exits 0: " + result.stderr.decode("utf-8", "replace"))
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            check(parsed["source"]["format"] == "epub", "written epub is detected as epub")
            blocks = parsed["views"]["flow"]["sections"][0]["blocks"]
            joined = "".join(r.get("text", "") for b in blocks for r in b.get("runs", []))
            check("Smoke Book" in joined or "Chapter One" in joined,
                  "written epub keeps the text")
            check(parsed["metadata"].get("title") == "Smoke Book", "written epub keeps the title")

    mobi_roundtrip = os.path.join(work, "sample-roundtrip.mobi")
    result = run(binary, ["convert", mobi_path, "--to", "mobi", "-o", mobi_roundtrip])
    check(result.returncode == 0, "convert mobi to mobi exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(mobi_roundtrip):
        result = run(binary, ["read", mobi_roundtrip, "--json"])
        check(result.returncode == 0, "read written mobi exits 0: " + result.stderr.decode("utf-8", "replace"))
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            blocks = parsed["views"]["flow"]["sections"][0]["blocks"]
            joined = "".join(r.get("text", "") for b in blocks for r in b.get("runs", []))
            check("Mobi Smoke" in joined and "MOBI paragraph." in joined,
                  "written mobi keeps the text")

    azw3_roundtrip = os.path.join(work, "sample-roundtrip.azw3")
    result = run(binary, ["convert", mobi_path, "--to", "azw3", "-o", azw3_roundtrip])
    check(result.returncode == 0, "convert mobi to azw3 exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(azw3_roundtrip):
        result = run(binary, ["read", azw3_roundtrip, "--json"])
        check(result.returncode == 0, "read written azw3 exits 0")
        if result.returncode == 0:
            parsed = json.loads(result.stdout.decode("utf-8"))
            joined = "".join(r.get("text", "") for b in parsed["views"]["flow"]["sections"][0]["blocks"] for r in b.get("runs", []))
            check("Mobi Smoke" in joined, "written azw3 keeps the text")

    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "capabilities exits 0 for ebook writers")
    try:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        providers = capabilities.get("providers", capabilities)
        by_id = {provider.get("id"): provider for provider in providers}
        check(by_id.get("epub", {}).get("write", {}).get("targets") == ["epub"],
              "capabilities list the epub write target")
        check(by_id.get("mobi", {}).get("write", {}).get("targets") == ["mobi"],
              "capabilities list the mobi write target")
        check(by_id.get("azw3", {}).get("write", {}).get("targets") == ["azw3"],
              "capabilities list the azw3 write target")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "capabilities are well formed for ebook writers: %r" % (exc,))

    # 29. PDF writer: convert to pdf, convert back to text, check determinism

    pdf_out = os.path.join(work, "sample-write.pdf")
    result = run(binary, ["convert", docx_path, "--to", "pdf", "-o", pdf_out])
    check(result.returncode == 0, "convert docx to pdf exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(pdf_out):
        with open(pdf_out, "rb") as handle:
            data = handle.read()
        check(data.startswith(b"%PDF-"), "pdf writer header")
        pdf_text_out = os.path.join(work, "sample-write-pdf.txt")
        result = run(binary, ["convert", pdf_out, "--to", "txt", "-o", pdf_text_out])
        check(result.returncode == 0, "written pdf converts to txt: " + result.stderr.decode("utf-8", "replace"))
        if os.path.exists(pdf_text_out):
            with open(pdf_text_out, "rb") as handle:
                text = handle.read()
            check(b"Office Title" in text and b"Office body." in text,
                  "written pdf keeps the text: %r" % (text,))
        pdf_out2 = os.path.join(work, "sample-write2.pdf")
        result = run(binary, ["convert", docx_path, "--to", "pdf", "-o", pdf_out2])
        check(result.returncode == 0, "second pdf write exits 0")
        if os.path.exists(pdf_out2):
            with open(pdf_out2, "rb") as handle:
                check(data == handle.read(), "pdf writer is deterministic")

    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "capabilities exits 0 for pdf")
    try:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        providers = capabilities.get("providers", capabilities)
        by_id = {provider.get("id"): provider for provider in providers}
        check(by_id.get("pdf", {}).get("write", {}).get("targets") == ["pdf"],
              "capabilities list the pdf write target")
    except Exception as exc:  # noqa: BLE001 - smoke test
        check(False, "capabilities are well formed for pdf: %r" % (exc,))

    # 30. Failed output operations never create or replace the target file.
    #     The atomic file sink must be aborted, not committed, on failure.

    failed_target = os.path.join(work, "failed-target.odt")
    result = run(binary, ["convert", docx_path, "--to", "odt", "-o", failed_target])
    check(result.returncode == 3, "convert to an unsupported target exits 3")
    check(not os.path.exists(failed_target),
          "failed convert leaves no output file")

    keep_path = os.path.join(work, "keep-me.txt")
    with open(keep_path, "wb") as handle:
        handle.write(b"KEEP")
    result = run(binary, ["convert", docx_path, "--to", "odt", "-o", keep_path,
                          "--overwrite"])
    check(result.returncode == 3, "failed overwrite convert exits 3")
    if os.path.exists(keep_path):
        with open(keep_path, "rb") as handle:
            check(handle.read() == b"KEEP",
                  "failed convert does not replace an existing file")
    else:
        check(False, "failed convert removed the existing target file")

    bad_ir = os.path.join(work, "bad-ir.json")
    with open(bad_ir, "w", encoding="utf-8") as handle:
        handle.write("{\"not\": \"a document\"}")
    bad_ir_out = os.path.join(work, "bad-ir.pdf")
    result = run(binary, ["write", bad_ir, "--to", "pdf", "-o", bad_ir_out])
    check(result.returncode != 0, "write of invalid IR fails")
    check(not os.path.exists(bad_ir_out),
          "failed write leaves no output file")

    bad_input = os.path.join(work, "not-a-pdf.pdf")
    with open(bad_input, "wb") as handle:
        handle.write(b"this is not a pdf")
    bad_read_out = os.path.join(work, "bad-read.json")
    result = run(binary, ["read", bad_input, "-o", bad_read_out])
    check(result.returncode != 0, "read of an undecodable file fails")
    check(not os.path.exists(bad_read_out),
          "failed read leaves no output file")

    leftovers = [name for name in os.listdir(work) if ".qwtmp-" in name]
    check(not leftovers,
          "failed operations leave no temporary files: %r" % (leftovers,))

    # 31. Object-level PDF composition: merge and split keep page content.

    merged_pdf = os.path.join(work, "merged.pdf")
    result = run(binary, ["merge", pdf_path, columns_path, "-o", merged_pdf])
    check(result.returncode == 0, "merge exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(merged_pdf):
        result = run(binary, ["read", merged_pdf, "--metadata"])
        check(result.returncode == 0, "merged pdf reads back")
        if result.returncode == 0:
            try:
                metadata = json.loads(result.stdout.decode("utf-8"))
                check(metadata.get("page_count") == 2, "merged pdf has 2 pages")
            except Exception as exc:  # noqa: BLE001 - smoke test
                check(False, "merged metadata parses: %r" % (exc,))
        merged_again = os.path.join(work, "merged-again.pdf")
        result = run(binary, ["merge", pdf_path, columns_path, "-o", merged_again])
        check(result.returncode == 0, "second merge exits 0")
        if os.path.exists(merged_again):
            with open(merged_pdf, "rb") as handle:
                first_bytes = handle.read()
            with open(merged_again, "rb") as handle:
                check(first_bytes == handle.read(), "merge is deterministic")

    split_pdf = os.path.join(work, "split.pdf")
    result = run(binary, ["split", merged_pdf, "--pages", "2-2", "-o", split_pdf])
    check(result.returncode == 0, "split exits 0: " + result.stderr.decode("utf-8", "replace"))
    if os.path.exists(split_pdf):
        result = run(binary, ["read", split_pdf, "--metadata"])
        if result.returncode == 0:
            try:
                metadata = json.loads(result.stdout.decode("utf-8"))
                check(metadata.get("page_count") == 1, "split pdf has 1 page")
            except Exception as exc:  # noqa: BLE001 - smoke test
                check(False, "split metadata parses: %r" % (exc,))
        split_text = os.path.join(work, "split.txt")
        result = run(binary, ["convert", split_pdf, "--to", "txt", "-o", split_text])
        if result.returncode == 0 and os.path.exists(split_text):
            with open(split_text, "rb") as handle:
                text = handle.read()
            check(b"Left one" in text and b"Hello PDF" not in text,
                  "split keeps the selected page content: %r" % (text,))

    bad_split = os.path.join(work, "bad-split.pdf")
    result = run(binary, ["split", merged_pdf, "--pages", "9-9", "-o", bad_split])
    check(result.returncode != 0, "out-of-range split fails")
    check(not os.path.exists(bad_split), "out-of-range split leaves no file")

    if not (png_read and png_write):
        print("skip: image provider with png read/write is not registered")
    else:
        # 32. Bilevel images: CCITT embedding and a pixel-exact round trip.

        scan_width, scan_height = 128, 64
        scan_pixels = bytearray(scan_width * scan_height)
        for y in range(scan_height):
            for x in range(scan_width):
                ink = (x // 7 + y // 3) % 4 == 0 or (x * y) % 53 == 0
                scan_pixels[y * scan_width + x] = 0 if ink else 255
        scan_png = os.path.join(work, "scan-bilevel.png")
        with open(scan_png, "wb") as handle:
            handle.write(png_encode_gray8(scan_width, scan_height, scan_pixels))
        scan_pdf = os.path.join(work, "scan-bilevel.pdf")
        result = run(binary, ["convert", scan_png, "--to", "pdf", "-o", scan_pdf])
        check(result.returncode == 0, "bilevel png converts to pdf: " +
              result.stderr.decode("utf-8", "replace"))
        if os.path.exists(scan_pdf):
            with open(scan_pdf, "rb") as handle:
                texture = handle.read()
            uses_ccitt = b"/CCITTFaxDecode" in texture
            uses_jbig2 = b"/JBIG2Decode" in texture
            check(uses_ccitt or uses_jbig2,
                  "bilevel image uses a bitonal filter (CCITT or JBIG2)")
            check(len(texture) < scan_width * scan_height * 3,
                  "bitonal compression beats a raw bitmap: %d bytes" % len(texture))
            back_png = os.path.join(work, "scan-back.png")
            result = run(binary, ["convert", scan_pdf, "--to", "png", "-o", back_png])
            check(result.returncode == 0, "ccitt pdf converts back to png")
            if os.path.exists(back_png):
                with open(back_png, "rb") as handle:
                    decoded = png_decode_gray8(handle.read())
                check(decoded[0] == scan_width and decoded[1] == scan_height,
                      "round-trip dimensions")
                check(decoded[2] == bytes(scan_pixels),
                      "bitonal round trip is pixel exact")
            pdfa_scan = os.path.join(work, "scan-bilevel-pdfa.pdf")
            result = run(binary, ["convert", scan_png, "--to", "pdf", "--profile",
                                  "pdf/a-2b", "-o", pdfa_scan])
            check(result.returncode == 0, "bilevel png converts to PDF/A-2b")
            if os.path.exists(pdfa_scan):
                with open(pdfa_scan, "rb") as handle:
                    pdfa_texture = handle.read()
                check(b"<pdfaid:part>2</pdfaid:part>" in pdfa_texture,
                      "PDF/A-2b identification in XMP")
                check(b"/CCITTFaxDecode" in pdfa_texture,
                      "PDF/A keeps the CCITT image")

        # 32b. A larger sparse page picks JBIG2 and still round-trips exactly.

        big_width, big_height = 400, 240
        big_pixels = bytearray([255]) * (big_width * big_height)
        for y in range(20, big_height, 40):
            for x in range(10, big_width - 10):
                big_pixels[y * big_width + x] = 0
        for y in range(big_height):
            big_pixels[y * big_width + (y % big_width)] = 0
        big_png = os.path.join(work, "scan-big.png")
        with open(big_png, "wb") as handle:
            handle.write(png_encode_gray8(big_width, big_height, big_pixels))
        big_pdf = os.path.join(work, "scan-big.pdf")
        result = run(binary, ["convert", big_png, "--to", "pdf", "-o", big_pdf])
        check(result.returncode == 0, "large bilevel png converts to pdf")
        if os.path.exists(big_pdf):
            with open(big_pdf, "rb") as handle:
                big_texture = handle.read()
            check(b"/JBIG2Decode" in big_texture,
                  "large sparse scan is stored as JBIG2Decode")
            check(b"/CCITTFaxDecode" not in big_texture,
                  "large sparse scan is not double-encoded as CCITT")
            big_back = os.path.join(work, "scan-big-back.png")
            result = run(binary, ["convert", big_pdf, "--to", "png", "-o", big_back])
            check(result.returncode == 0, "jbig2 pdf converts back to png")
            if os.path.exists(big_back):
                with open(big_back, "rb") as handle:
                    big_decoded = png_decode_gray8(handle.read())
                check(big_decoded[0] == big_width and big_decoded[1] == big_height,
                      "jbig2 round-trip dimensions")
                check(big_decoded[2] == bytes(big_pixels),
                      "jbig2 round trip is pixel exact")

    # 33. PDF/A profiles are exposed for 1b, 2b and 3b.

    for profile, part in (("pdf/a-1b", b"1"), ("pdf/a-2b", b"2"),
                          ("pdf/a-3b", b"3")):
        target = os.path.join(work, "profile-%s.pdf" % part.decode())
        result = run(binary, ["convert", docx_path, "--to", "pdf", "--profile",
                              profile, "-o", target])
        check(result.returncode == 0, "profile %s exits 0" % profile)
        if os.path.exists(target):
            with open(target, "rb") as handle:
                texture = handle.read()
            check(b"<pdfaid:part>" + part + b"</pdfaid:part>" in texture,
                  "profile %s writes its pdfaid part" % profile)
            check(b"/OutputIntent" in texture,
                  "profile %s writes an output intent" % profile)

    if not png_write:
        print("skip: image-png writer is not registered")
    else:
        # 34. JBIG2 symbol dictionary + text region decode through the CLI.

        symbol_width, symbol_height = 132, 14
        symbol_stream = bytes.fromhex(SYMBOL_JBIG2_HEX)
        symbol_expected = bytes.fromhex(SYMBOL_PBM_HEX)
        symbol_pdf = os.path.join(work, "jbig2-symbol.pdf")
        with open(symbol_pdf, "wb") as handle:
            handle.write(build_jbig2_pdf_bytes(symbol_stream, symbol_width,
                                               symbol_height))
        symbol_png = os.path.join(work, "jbig2-symbol.png")
        result = run(binary, ["convert", symbol_pdf, "--to", "png",
                              "-o", symbol_png])
        check(result.returncode == 0, "symbol-dict pdf converts to png")
        if os.path.exists(symbol_png):
            with open(symbol_png, "rb") as handle:
                decoded = png_decode_gray8(handle.read())
            check(decoded[0] == symbol_width and decoded[1] == symbol_height,
                  "symbol-dict png dimensions")
            stride = (symbol_width + 7) // 8
            packed = bytearray(stride * symbol_height)
            for y in range(symbol_height):
                for x in range(symbol_width):
                    if decoded[2][y * symbol_width + x] < 128:
                        packed[y * stride + x // 8] |= 0x80 >> (x % 8)
            check(bytes(packed) == symbol_expected,
                  "symbol-dict text region decodes pixel exactly")

    if FAILURES:
        print("%d CLI check(s) failed" % len(FAILURES))
        return 1
    print("quirewise_cli_smoke: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

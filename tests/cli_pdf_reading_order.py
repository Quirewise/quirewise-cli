"""CLI regression: PDF reading order, semantic text, images and fidelity.

Usage: python cli_pdf_reading_order.py <path-to-quirewise.exe> <work-dir>

Covers the consumer side of the PDF provider's Flow projection:
  * logical reading order beats content-stream paint order;
  * searchable text: hidden duplicates are emitted once, hidden-only text
    is not emitted, and the loss is reported;
  * TeX word glue (TJ displacement) keeps word spaces while kerning stays tight;
  * reading-order roles reach the streaming targets (headings in Markdown, paragraphs
    joined with spaces);
  * real images are figure blocks in Flow and real image blocks in Fixed; the
    Fixed fidelity view still carries synthetic glyph images unless asked not
    to, and --no-glyph-images decouples text from glyph images;
  * convert --to pdf is byte-identical for an unmodified full document;
  * the PDF writer embeds 8-bit/16-bit/alpha PNGs through the Quirewise::Png
    package and the read-back keeps one real image;
  * the provider advertises both Fixed and Flow read views.
"""

import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib

FAILURES = []


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print("FAIL: " + message)


def run(binary, args, stdin=None):
    return subprocess.run(
        [binary] + args,
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def build_pdf(content, image=False):
    """Single-page PDF with Helvetica (and an optional 1x1 RGB image)."""
    resources = b"/Font << /F1 5 0 R >>"
    if image:
        resources += b" /XObject << /Im0 6 0 R >>"
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
           b"/Resources << " + resources + b" >> /Contents 4 0 R >>",
        4: b"<< /Length %d >>\nstream\n" % len(content) + content
           + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
           b"/Encoding /WinAnsiEncoding >>",
    }
    if image:
        objects[6] = (b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 "
                      b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>"
                      b"\nstream\n\xff\x00\x00\nendstream")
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


def png_chunk(kind, payload):
    body = kind + payload
    return (struct.pack(">I", len(payload)) + body +
            struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))


def make_png(width, height, bit_depth, color_type, rows):
    header = struct.pack(">IIBBBBB", width, height, bit_depth, color_type,
                         0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) +
            png_chunk(b"IDAT", zlib.compress(rows, 9)) +
            png_chunk(b"IEND", b""))


def parse_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def flow_blocks(document):
    sections = document["views"]["flow"]["sections"]
    return [block for section in sections for block in section["blocks"]]


def fixed_blocks(document):
    pages = document["views"]["fixed"]["pages"]
    return [block for page in pages for block in page["blocks"]]


def block_text(block):
    return "".join(run.get("text", "") for run in block.get("runs", []))


def main():
    if len(sys.argv) < 3:
        print("usage: cli_pdf_reading_order.py <quirewise> <work-dir>")
        return 2
    binary = sys.argv[1]
    work = sys.argv[2]
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work, exist_ok=True)

    def write_pdf(name, content, image=False):
        path = os.path.join(work, name)
        with open(path, "wb") as handle:
            handle.write(build_pdf(content, image=image))
        return path

    def convert(source, target, name, extra=None):
        out = os.path.join(work, name)
        args = ["convert", source, "--to", target, "-o", out]
        if extra:
            args += extra
        result = run(binary, args)
        return result, out

    # 1. TeX word glue and kerning stay distinct on the Flow path.
    words = write_pdf(
        "tex_words.pdf",
        b"BT /F1 10 Tf 72 700 Td [(Hello)-333(World)] TJ ET\n")
    result, out = convert(words, "txt", "tex_words.txt")
    check(result.returncode == 0, "tex words convert exits 0")
    if os.path.exists(out):
        with open(out, "rb") as handle:
            text = handle.read()
        check(text == b"Hello World\n", "tex word gap becomes one space: %r" % text)
    kerning = write_pdf(
        "tex_kerning.pdf",
        b"BT /F1 10 Tf 72 700 Td [(Ker)-50(ning) 120(AV)] TJ ET\n")
    result, out = convert(kerning, "txt", "tex_kerning.txt")
    check(result.returncode == 0, "tex kerning convert exits 0")
    if os.path.exists(out):
        with open(out, "rb") as handle:
            text = handle.read()
        check(text == b"KerningAV\n" or text == b"Kerning AV\n",
              "tight TJ stays inside the word: %r" % text)

    # 2. Reading order: the left column is painted after the right column but
    #    read first; lines of one paragraph join with a space.
    columns = write_pdf(
        "columns.pdf",
        b"BT /F1 12 Tf 320 700 Td (Right column painted first) Tj ET\n"
        b"BT /F1 12 Tf 72 700 Td (Left column painted second and) Tj ET\n"
        b"BT /F1 12 Tf 72 686 Td (read first) Tj ET\n"
        b"BT /F1 12 Tf 320 686 Td (Right second line) Tj ET\n")
    result, out = convert(columns, "txt", "columns.txt")
    check(result.returncode == 0, "columns convert exits 0")
    if os.path.exists(out):
        with open(out, "rb") as handle:
            text = handle.read()
        check(b"Left column" in text and b"Right column" in text,
              "both columns extracted: %r" % text)
        check(text.find(b"Left column") < text.find(b"Right column"),
              "left column follows reading order: %r" % text)
    result = run(binary, ["read", columns, "--json"])
    check(result.returncode == 0, "columns read --json exits 0")
    if result.returncode == 0:
        document = json.loads(result.stdout.decode("utf-8"))
        fixed = document["views"].get("fixed")
        flow = document["views"].get("flow")
        check(fixed is not None and flow is not None,
              "read --json exposes Fixed and Flow views")
        paragraphs = [block_text(block) for block in flow_blocks(document)]
        joined = "\n".join(paragraphs)
        check(joined.find("Left column") < joined.find("Right column"),
              "Flow block order is reading order: %r" % joined)

    # 3. Hidden duplicate layer: emitted once; hidden-only text is dropped and
    #    reported as a loss, not silently dropped.
    hidden = write_pdf(
        "hidden.pdf",
        b"BT /F1 12 Tf 72 700 Td (COPY) Tj ET\n"
        b"BT /F1 12 Tf 3 Tr 72 700 Td (COPY) Tj ET\n"
        b"BT /F1 12 Tf 3 Tr 72 680 Td (GHOST) Tj ET\n")
    result, out = convert(hidden, "txt", "hidden.txt")
    check(result.returncode == 0, "hidden convert exits 0")
    if os.path.exists(out):
        with open(out, "rb") as handle:
            text = handle.read()
        check(text.count(b"COPY") == 1, "hidden duplicate is emitted once: %r" % text)
        check(b"GHOST" not in text, "hidden-only text is not searchable: %r" % text)
    check(b"text/" in result.stderr and b"loss:" in result.stderr,
          "hidden text loss reaches CLI diagnostics: %r" % result.stderr)
    result = run(binary, ["read", hidden, "--json"])
    check(result.returncode == 0, "hidden read --json exits 0")
    if result.returncode == 0:
        document = json.loads(result.stdout.decode("utf-8"))
        losses = document.get("losses", [])
        check(any(loss.get("feature") == "text" for loss in losses),
              "IR JSON reports the text loss: %r" % losses)
        text = "".join(block_text(block) for block in flow_blocks(document))
        check(text.count("COPY") == 1 and "GHOST" not in text,
              "Flow text is clean: %r" % text)

    # 4. Roles reach Markdown: a numbered heading maps to a heading block, and
    #    a wrapped body paragraph joins its lines.
    roles = write_pdf(
        "roles.pdf",
        b"BT /F1 18 Tf 72 720 Td (1 Introduction) Tj ET\n"
        b"BT /F1 10 Tf 72 690 Td (Body line one) Tj ET\n"
        b"BT /F1 10 Tf 72 676 Td (and line two.) Tj ET\n")
    result, out = convert(roles, "md", "roles.md")
    check(result.returncode == 0, "roles md convert exits 0")
    if os.path.exists(out):
        with open(out, "r", encoding="utf-8") as handle:
            markdown = handle.read()
        check("# 1 Introduction" in markdown or "## 1 Introduction" in markdown,
              "numbered heading becomes Markdown heading: %r" % markdown)
        check("Body line one and line two." in markdown,
              "wrapped paragraph is joined in Markdown: %r" % markdown)
    result = run(binary, ["read", roles, "--json"])
    if result.returncode == 0:
        document = json.loads(result.stdout.decode("utf-8"))
        kinds = [block.get("type") for block in flow_blocks(document)]
        check("heading" in kinds, "Flow block kinds include a heading: %r" % kinds)

    # 5. Real images, glyph images and decoupling.
    image_pdf = write_pdf(
        "image.pdf",
        b"BT /F1 12 Tf 72 700 Td (Image page) Tj ET\n"
        b"q 20 0 0 20 120 660 cm /Im0 Do Q\n",
        image=True)
    result, out = convert(image_pdf, "txt", "image.txt")
    check(result.returncode == 0, "image text convert exits 0")
    if os.path.exists(out):
        with open(out, "rb") as handle:
            check(b"Image page" in handle.read(), "image page text extracted")
    result = run(binary, ["read", image_pdf, "--json", "--no-glyph-images"])
    check(result.returncode == 0, "image read --json exits 0")
    if result.returncode == 0:
        document = json.loads(result.stdout.decode("utf-8"))
        fixed_images = [block for block in fixed_blocks(document)
                        if block.get("type") == "image"]
        figures = [block for block in flow_blocks(document)
                   if block.get("type") == "figure"]
        check(len(fixed_images) == 1,
              "no-glyph-images keeps exactly the real image: %d" % len(fixed_images))
        check(len(figures) == 1,
              "Flow has exactly one figure for the real image: %d" % len(figures))
    result = run(binary, ["read", image_pdf, "--json"])
    if result.returncode == 0:
        document = json.loads(result.stdout.decode("utf-8"))
        fixed_images = [block for block in fixed_blocks(document)
                        if block.get("type") == "image"]
        figures = [block for block in flow_blocks(document)
                   if block.get("type") == "figure"]
        check(len(figures) == 1, "default Flow still has one figure")
        check(len(fixed_images) >= 1, "default Fixed keeps fidelity images")

    # 6. Fidelity target: converting an unmodified full PDF is byte-identical.
    fidelity = write_pdf(
        "fidelity.pdf",
        b"BT /F1 12 Tf 72 700 Td (Keep every byte) Tj ET\n"
        b"q 20 0 0 20 120 660 cm /Im0 Do Q\n",
        image=True)
    result, out = convert(fidelity, "pdf", "fidelity.out.pdf")
    check(result.returncode == 0, "pdf fidelity convert exits 0")
    if os.path.exists(out):
        with open(fidelity, "rb") as handle:
            source_bytes = handle.read()
        with open(out, "rb") as handle:
            target_bytes = handle.read()
        check(hashlib.sha256(source_bytes).digest() ==
              hashlib.sha256(target_bytes).digest(),
              "convert --to pdf is byte-identical for the full document")

    # 7. PNG package consumption through the PDF writer: 8-bit RGB,
    #    16-bit RGB and straight-alpha RGBA PNGs embed as one real image each.
    pngs = {
        "rgb8.png": make_png(2, 1, 8, 2, b"\x00\xff\x00\x00\x00\x00\xff"),
        "rgb16.png": make_png(1, 1, 16, 2, b"\x00\xff\xff\x00\x00\x80\x00"),
        "rgba8.png": make_png(1, 1, 8, 6, b"\x00\xff\x00\x00\x80"),
    }
    for name, payload in pngs.items():
        path = os.path.join(work, name)
        with open(path, "wb") as handle:
            handle.write(payload)
        result, pdf_out = convert(path, "pdf", name + ".pdf")
        check(result.returncode == 0,
              "%s embeds into PDF: %r" % (name, result.stderr))
        if result.returncode != 0 or not os.path.exists(pdf_out):
            continue
        result = run(binary, ["read", pdf_out, "--json", "--no-glyph-images"])
        check(result.returncode == 0, "%s PDF reads back: %r" % (name, result.stderr))
        if result.returncode == 0:
            document = json.loads(result.stdout.decode("utf-8"))
            fixed_images = [block for block in fixed_blocks(document)
                            if block.get("type") == "image"]
            figures = [block for block in flow_blocks(document)
                       if block.get("type") == "figure"]
            check(len(fixed_images) == 1 and len(figures) == 1,
                  "%s round-trip keeps one image (%d fixed, %d flow)" %
                  (name, len(fixed_images), len(figures)))

    # 8. Provider advertisement: PDF reads both views.
    result = run(binary, ["--capabilities"])
    check(result.returncode == 0, "--capabilities exits 0")
    if result.returncode == 0:
        capabilities = json.loads(result.stdout.decode("utf-8"))
        pdf = [entry for entry in capabilities["providers"]
               if entry["id"] == "pdf"]
        check(len(pdf) == 1, "pdf provider is listed once")
        if pdf:
            views = pdf[0]["read"]["views"]
            check("fixed" in views and "flow" in views,
                  "pdf read advertises fixed+flow: %r" % views)

    if FAILURES:
        print("cli_pdf_reading_order: %d failure(s)" % len(FAILURES))
        return 1
    print("cli_pdf_reading_order: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

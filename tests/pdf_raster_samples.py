"""Synthetic, redistributable PDF samples for PDF->image rasterization tests.

Every document is generated here from deterministic byte strings; no private
document is embedded. Two small public-domain-style test font programs are
reused from the public Apache-2.0 quirewise-pdf-sdk raster fixtures so the samples
exercise embedded CFF and Type0/CID text with the same locked rasterizer:

* ``CFF``: the 80-byte "QwScaleTest" Type1C program from
  ``raster/tests/data/pdf/glyph-cff-scale.pdf``.
* ``TTF``: the 824-byte "QwStrokeTest" TrueType program from
  ``raster/tests/data/pdf/glyph-winding.pdf``.

The samples map to the failure classes reproduced in the CLI audit:
text, mixed text+image, true blank page, Type0/CID text, Form XObject content,
annotation appearance, Gouraud mesh, hidden OCG layer, invisible Type3 text,
CropBox page, rotated page, and a multi-page document for page selection.
"""
import os

CFF_HEX = (
    "01000401000101010c51775363616c6554657374"
    "000101011b1e1c3f8b8b1e5c4f8b8b0c07efeffa18fa1805c20f8bdb12c511"
    "00000000000022000201010411fa7c0efa7cefef15f9b4f9b4fdb4070e"
)
CFF = bytes.fromhex(CFF_HEX)

TTF_HEX = (
    "00010000000a0080000300204f532f3274e0a2f80000012800000060636d6170c09d6519"
    "000001940000004c676c7966ec660a84000001ec000000846865616431894272000000ac"
    "000000366868656107d1044e000000e400000024686d747804b000c8000001880000000c"
    "6c6f63610049006a000001e00000000c6d6178700008000a00000108000000206e616d65"
    "df87c29b0000027000000087706f737462c95881000002f80000003d0001000000010000"
    "6077af3b5f0f3cf5000303e800000000e7457ed500000000e7457ed50064006403840384"
    "0000000300020000000000000001000003e80000000003e8006400640384000100000000"
    "000000000000000000000001000100000005000800020000000000020000000000000000"
    "0000000000000000000303e8019000050004000000000000000000000000000000000000"
    "0000000000000000000000000000000000000801000000000000000000003f3f3f3f0000"
    "300253e303e80000000003e8000000000000000000000000000000000020000003e80000"
    "00640064006400640000000200000003000000140003000100000014000400380000000a"
    "00080002000230024e00534153e3ffff000030024e00534153e3ffffd001b204acc0ac1f"
    "000100000000000000000000000000000014002800350042000200640064038403840003"
    "000700001335211501113311640320fe0cc80190c8c8fed40320fce00002006400640384"
    "03840003000700003711211127112111640320c8fe70640320fce0c80190fe7000010064"
    "0064038403840003000036102010640320640320fce00001006401f4038401f800030000"
    "1335211564032001f404040000000006004e0001000000000001000c0000000100000000"
    "00020007000c0001000000000006000c0000000300010409000100180013000300010409"
    "0002000e002b00030001040900060018001351775374726f6b6554657374526567756c61"
    "7200510077005300740072006f006b006500540065007300740052006500670075006c00"
    "610072000002000000000000000000000000000000000000000000000000000000000000"
    "00050000010200dd010301040563726f7373056375727665047468696e000000"
)
TTF = bytes.fromhex(TTF_HEX)


def pdf_bytes(objects):
    """Builds a classic-xref PDF from {object_number: body_bytes}."""
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref = len(out)
    highest = max(objects)
    out += b"xref\n0 %d\n" % (highest + 1)
    for number in range(highest + 1):
        if number in offsets:
            out += b"%010d 00000 n \n" % offsets[number]
        else:
            out += b"0000000000 65535 f \n"
    out += (b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (highest + 1, xref))
    return bytes(out)


def stream_obj(data):
    return b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def image_object(width, height, data):
    return (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8 "
            b"/Length %d >>\nstream\n" % (width, height, len(data)) +
            data + b"\nendstream")


def text_content(text, x=72, y=700, size=72):
    return b"BT /F1 %d Tf %d %d Td (%s) Tj ET\n" % (size, x, y, text)


def embedded_font_objects(first):
    """Returns (font, descriptor, font file) using the 80-byte CFF program."""
    font = (b"<< /Type /Font /Subtype /Type1 /BaseFont /QwScaleTest "
            b"/FontDescriptor %d 0 R /Encoding /WinAnsiEncoding "
            b"/FirstChar 65 /LastChar 65 /Widths [1000] >>" % (first + 1))
    descriptor = (b"<< /Type /FontDescriptor /FontName /QwScaleTest "
                  b"/Flags 32 /FontBBox [0 0 1000 1000] /ItalicAngle 0 "
                  b"/Ascent 1000 /Descent 0 /CapHeight 900 /StemV 80 "
                  b"/FontFile3 %d 0 R >>" % (first + 2))
    fontfile = (b"<< /Subtype /Type1C /Length %d >>\nstream\n" % len(CFF) +
                CFF + b"\nendstream")
    return font, descriptor, fontfile


def ttf_stream():
    return (b"<< /Length1 %d /Length %d >>\nstream\n" % (len(TTF), len(TTF)) +
            TTF + b"\nendstream")


def _gray_image(width, height, mode):
    rows = bytearray()
    for y in range(height):
        for x in range(width):
            if mode == "quadrant":
                if y < height // 2 and x < width // 2:
                    rows.append(0)
                elif y < height // 2:
                    rows.append(85)
                elif x < width // 2:
                    rows.append(170)
                else:
                    rows.append(255)
            else:
                ink = (x // 7 + y // 3) % 4 == 0 or (x * y) % 53 == 0
                rows.append(0 if ink else 255)
    return bytes(rows)


def make_text_embedded():
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(text_content(b"AAAA", 72, 700, 72)),
        5: embedded_font_objects(5)[0],
        6: embedded_font_objects(5)[1],
        7: embedded_font_objects(5)[2],
    })


def make_mixed_embedded():
    content = (b"q 128 0 0 128 72 440 cm /Im0 Do Q\n" +
               text_content(b"AAAA", 72, 700, 48))
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> "
            b"/XObject << /Im0 8 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(content),
        5: embedded_font_objects(5)[0],
        6: embedded_font_objects(5)[1],
        7: embedded_font_objects(5)[2],
        8: image_object(32, 32, _gray_image(32, 32, "quadrant")),
    })


def make_blank():
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << >> /Contents 4 0 R >>"),
        4: stream_obj(b""),
    })


def make_type0_text():
    """Pure Type0/CID text with the embedded TrueType program."""
    content = b"BT /F1 36 Tf 10 20 Td <0001000200030004> Tj ET\n"
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 120 80] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 8 0 R >>"),
        4: (b"<< /Type /Font /Subtype /Type0 /BaseFont /QwStrokeTest "
            b"/Encoding /Identity-H /DescendantFonts [5 0 R] >>"),
        5: (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /QwStrokeTest "
            b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
            b"/Supplement 0 >> /FontDescriptor 6 0 R /CIDToGIDMap /Identity "
            b"/DW 1000 >>"),
        6: (b"<< /Type /FontDescriptor /FontName /QwStrokeTest /Flags 4 "
            b"/FontBBox [0 0 1000 1000] /ItalicAngle 0 /Ascent 1000 "
            b"/Descent 0 /CapHeight 900 /StemV 80 /FontFile2 7 0 R >>"),
        7: ttf_stream(),
        8: stream_obj(content),
    })


def make_form_only():
    """Page content only invokes a Form XObject holding a fill and CFF text."""
    form_content = (b"0 0 1 rg 10 10 40 30 re f\n"
                    b"BT /F1 24 Tf 20 50 Td (AA) Tj ET\n")
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 120 80] "
            b"/Resources << /XObject << /Fm0 8 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(b"q 1 0 0 1 0 0 cm /Fm0 Do Q\n"),
        5: embedded_font_objects(5)[0],
        6: embedded_font_objects(5)[1],
        7: embedded_font_objects(5)[2],
        8: (b"<< /Type /XObject /Subtype /Form /BBox [0 0 120 80] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Length %d >>\n"
            b"stream\n" % len(form_content) + form_content + b"\nendstream"),
    })


def make_annotation():
    """Empty page content; only a Square annotation appearance is visible."""
    appearance = b"0 0 1 rg 1 1 38 28 re f\n"
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 60] "
            b"/Annots [5 0 R] /Contents 4 0 R >>"),
        4: stream_obj(b""),
        5: (b"<< /Type /Annot /Subtype /Square /Rect [10 10 50 40] "
            b"/AP << /N 6 0 R >> >>"),
        6: (b"<< /Type /XObject /Subtype /Form /BBox [0 0 40 30] "
            b"/Resources << >> /Length %d >>\nstream\n" % len(appearance) +
            appearance + b"\nendstream"),
    })


def make_mesh():
    """Single Gouraud mesh shading; the payload matches mesh-gouraud.pdf."""
    payload = bytes.fromhex("000000ff000000200000ff000000200000ff")
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] "
            b"/Resources << /Shading << /M1 5 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(b"/M1 sh\n"),
        5: (b"<< /ShadingType 4 /ColorSpace /DeviceRGB "
            b"/BitsPerCoordinate 8 /BitsPerComponent 8 /BitsPerFlag 8 "
            b"/Decode [0 255 0 255 0 1 0 1 0 1] /Length %d >>\nstream\n"
            % len(payload) + payload + b"\nendstream"),
    })


def make_ocg_hidden():
    """Hidden red OCG square plus a visible blue square."""
    content = (b"/OC /MC0 BDC 1 0 0 rg 0 0 50 50 re f EMC "
               b"0 0 1 rg 60 0 50 50 re f\n")
    return pdf_bytes({
        1: (b"<< /Type /Catalog /Pages 2 0 R /OCProperties "
            b"<< /OCGs [5 0 R] /D << /OFF [5 0 R] >> >> >>"),
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 120 60] "
            b"/Resources << /Properties << /MC0 5 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(content),
        5: b"<< /Type /OCG /Name (Hidden layer) >>",
    })


def make_invisible_type3():
    """Type3 text drawn with text rendering mode 3 (invisible)."""
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 60] "
            b"/Resources << /Font << /F3 4 0 R >> >> /Contents 6 0 R >>"),
        4: (b"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 1 1] "
            b"/FontMatrix [1 0 0 1 0 0] /CharProcs << /A 5 0 R >> "
            b"/Encoding << /Type /Encoding /Differences [65 /A] >> "
            b"/FirstChar 65 /LastChar 65 /Widths [500] /Resources << >> >>"),
        5: stream_obj(b"0 0 1 1 re f"),
        6: stream_obj(b"BT /F3 12 Tf 3 Tr 10 10 Td (A) Tj ET\n"),
    })


def make_cropbox():
    """MediaBox 200x120 with CropBox 20,10..180,110 (a 160x100 page)."""
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 120] "
            b"/CropBox [20 10 180 110] /Resources << >> /Contents 4 0 R >>"),
        4: stream_obj(b"0 0 1 rg 40 30 60 40 re f\n"),
    })


def make_rotate90():
    """Landscape 120x80 page rotated 90 degrees; the left strip is painted."""
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 120 80] "
            b"/Rotate 90 /Resources << >> /Contents 4 0 R >>"),
        4: stream_obj(b"0 0 1 rg 0 0 40 80 re f\n"),
    })


def make_multipage():
    """Page 1 Type0 text (no image blocks), page 2 CFF text, page 3 scan image.

    The old image-block route skipped page 1 (Type0 text emitted no raster
    blocks) and selected a later image; the raster route must render the first
    selected page instead.
    """
    page1 = (b"BT /F1 36 Tf 10 20 Td <0001000200030004> Tj ET\n")
    page2 = text_content(b"AAAA", 300, 300, 72)
    scan = _gray_image(128, 64, "scan")
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 3 /Kids [3 0 R 9 0 R 11 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(page1),
        5: b"<< /Type /Font /Subtype /Type0 /BaseFont /QwStrokeTest "
           b"/Encoding /Identity-H /DescendantFonts [6 0 R] >>",
        6: (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /QwStrokeTest "
            b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
            b"/Supplement 0 >> /FontDescriptor 7 0 R /CIDToGIDMap /Identity "
            b"/DW 1000 >>"),
        7: (b"<< /Type /FontDescriptor /FontName /QwStrokeTest /Flags 4 "
            b"/FontBBox [0 0 1000 1000] /ItalicAngle 0 /Ascent 1000 "
            b"/Descent 0 /CapHeight 900 /StemV 80 /FontFile2 8 0 R >>"),
        8: ttf_stream(),
        9: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 14 0 R >> >> /Contents 10 0 R >>"),
        10: stream_obj(page2),
        11: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 128 64] "
             b"/Resources << /XObject << /Im0 12 0 R >> >> /Contents 13 0 R >>"),
        12: image_object(128, 64, scan),
        13: stream_obj(b"q 128 0 0 64 0 0 cm /Im0 Do Q\n"),
        14: embedded_font_objects(14)[0],
        15: embedded_font_objects(14)[1],
        16: embedded_font_objects(14)[2],
    }
    # Object 13 is the third page's content stream above; the embedded CFF font
    # starts at 14 so it cannot collide with it.
    return pdf_bytes(objects)


def make_scan_only():
    """128x64 page containing a single full-page 128x64 gray image."""
    return pdf_bytes({
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 128 64] "
            b"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>"),
        4: stream_obj(b"q 128 0 0 64 0 0 cm /Im0 Do Q\n"),
        5: image_object(128, 64, _gray_image(128, 64, "scan")),
    })


BUILDERS = {
    "text-embedded": make_text_embedded,
    "mixed-embedded": make_mixed_embedded,
    "blank": make_blank,
    "type0-text": make_type0_text,
    "form-only": make_form_only,
    "annotation": make_annotation,
    "mesh": make_mesh,
    "ocg-hidden": make_ocg_hidden,
    "invisible-type3": make_invisible_type3,
    "cropbox": make_cropbox,
    "rotate90": make_rotate90,
    "multipage": make_multipage,
    "scan-128x64": make_scan_only,
}


def build_samples(out_dir):
    """Writes every sample into out_dir and returns {name: path}."""
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for name, builder in sorted(BUILDERS.items()):
        path = os.path.join(out_dir, name + ".pdf")
        with open(path, "wb") as handle:
            handle.write(builder())
        paths[name] = path
    return paths

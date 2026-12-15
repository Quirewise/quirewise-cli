#!/usr/bin/env python3
"""Command-line regression for PDF page rasterization to image targets.

Usage: python cli_pdf_raster.py <path-to-quirewise> <work-dir>

Covers the previously failing classes: Type0/CID text, Form XObject content,
annotation appearances, mesh shading, hidden OCG content, invisible text,
CropBox and rotated page geometry, true blank pages, multi-page default page
selection and --pages, plus invalid pages and unsupported inputs. Assertions
decode the PNG and check exact dimensions, known ink regions, known blank
regions and representative pixel values; file existence or a global non-white
count is never enough.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
import pdf_raster_samples  # noqa: E402

FAILURES = []


def check(condition, message):
    if not condition:
        FAILURES.append(message)
        print("FAIL: " + message)


def run(binary, args):
    return subprocess.run([binary] + args, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE)


def png_encode_gray8(width, height, pixels):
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


def png_decode_rgb8(data):
    """Decodes 8-bit gray/RGB/gray-alpha/RGBA PNGs into (w, h, rgb bytes)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    position = 8
    width = height = depth = color_type = interlace = 0
    idat = bytearray()
    while position + 12 <= len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        payload = data[position + 8:position + 8 + length]
        if kind == b"IHDR":
            width, height, depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", payload[:13])
        elif kind == b"IDAT":
            idat.extend(payload)
        elif kind == b"IEND":
            break
        position += 12 + length
    if depth != 8 or interlace != 0:
        raise ValueError("unsupported PNG depth/interlace")
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError("unsupported PNG color type %d" % color_type)
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    previous = bytearray(stride)
    rgb = bytearray(width * height * 3)
    offset = 0
    for y in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset:offset + stride])
        offset += stride
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            up_left = previous[i - channels] if i >= channels else 0
            if filter_type == 0:
                value = line[i]
            elif filter_type == 1:
                value = (line[i] + left) & 0xFF
            elif filter_type == 2:
                value = (line[i] + up) & 0xFF
            elif filter_type == 3:
                value = (line[i] + ((left + up) // 2)) & 0xFF
            elif filter_type == 4:
                probe = left + up - up_left
                pa, pb, pc = abs(probe - left), abs(probe - up), abs(probe - up_left)
                predictor = left if pa <= pb and pa <= pc else (
                    up if pb <= pc else up_left)
                value = (line[i] + predictor) & 0xFF
            else:
                raise ValueError("bad PNG filter")
            line[i] = value
        previous = line
        start = y * width * 3
        if channels == 1:
            for x in range(width):
                value = line[x]
                rgb[start + x * 3:start + x * 3 + 3] = bytes((value, value, value))
        elif channels == 3:
            rgb[start:start + width * 3] = line
        elif channels == 2:
            for x in range(width):
                value = line[x * 2]
                rgb[start + x * 3:start + x * 3 + 3] = bytes((value, value, value))
        else:
            for x in range(width):
                rgb[start + x * 3:start + x * 3 + 3] = line[x * 4:x * 4 + 3]
    return width, height, bytes(rgb)


def pixel(image, x, y):
    width, _, rgb = image
    index = (y * width + x) * 3
    return rgb[index], rgb[index + 1], rgb[index + 2]


def is_white(image, x, y):
    r, g, b = pixel(image, x, y)
    return r >= 250 and g >= 250 and b >= 250


def region_ink(image, x0, y0, x1, y1):
    """Returns (non-white count, inclusive bbox) inside [x0,x1) x [y0,y1)."""
    width, height, _ = image
    x0 = max(0, x0)
    y0 = max(0, y0)
    x1 = min(width, x1)
    y1 = min(height, y1)
    count = 0
    bbox = None
    for y in range(y0, y1):
        for x in range(x0, x1):
            if not is_white(image, x, y):
                count += 1
                if bbox is None:
                    bbox = [x, y, x, y]
                else:
                    if x < bbox[0]:
                        bbox[0] = x
                    if y < bbox[1]:
                        bbox[1] = y
                    if x > bbox[2]:
                        bbox[2] = x
                    if y > bbox[3]:
                        bbox[3] = y
    return count, bbox


def whole_ink(image):
    width, height, _ = image
    return region_ink(image, 0, 0, width, height)


def check_blank_region(image, x0, y0, x1, y1, label):
    count, _ = region_ink(image, x0, y0, x1, y1)
    check(count == 0, "%s: expected blank region [%d,%d,%d,%d], got %d ink pixels"
          % (label, x0, y0, x1, y1, count))


def check_ink_region(image, x0, y0, x1, y1, minimum, label):
    count, bbox = region_ink(image, x0, y0, x1, y1)
    check(count >= minimum,
          "%s: expected at least %d ink pixels in [%d,%d,%d,%d], got %d (bbox %r)"
          % (label, minimum, x0, y0, x1, y1, count, bbox))
    return count, bbox


def convert(binary, work, samples, name, out_name=None, extra=None):
    source = samples[name]
    target = "png"
    out = os.path.join(work, out_name or (name + ".png"))
    if os.path.exists(out):
        os.remove(out)
    args = ["convert", source, "--to", target, "-o", out]
    if extra:
        args.extend(extra)
    result = run(binary, args)
    return result, out


def decode_output(result, out, label):
    check(result.returncode == 0,
          "%s: convert exits 0 (got %d, stderr %r)" %
          (label, result.returncode, result.stderr.decode("utf-8", "replace")))
    if not os.path.isfile(out):
        check(False, "%s: output PNG was written" % label)
        return None
    try:
        with open(out, "rb") as handle:
            return png_decode_rgb8(handle.read())
    except Exception as exc:  # noqa: BLE001 - regression test
        check(False, "%s: PNG decodes: %r" % (label, exc))
        return None


def main():
    if len(sys.argv) != 3:
        print("usage: cli_pdf_raster.py <quirewise executable> <work dir>")
        return 2
    binary = sys.argv[1]
    work = sys.argv[2]
    if os.path.isdir(work):
        shutil.rmtree(work)
    os.makedirs(work)

    samples = pdf_raster_samples.build_samples(os.path.join(work, "samples"))

    # 1. Pure text with an embedded CFF font. Dimensions, ink and blank areas.
    result, out = convert(binary, work, samples, "text-embedded")
    image = decode_output(result, out, "text-embedded")
    if image:
        check((image[0], image[1]) == (612, 792),
              "text-embedded: letter page is 612x792 (got %dx%d)" % image[:2])
        count, bbox = check_ink_region(image, 60, 45, 370, 100, 4000,
                                       "text-embedded text box")
        check(bbox is not None and abs(bbox[0] - 79) <= 2 and
              abs(bbox[2] - 352) <= 2,
              "text-embedded: text starts and ends at the expected columns (%r)" % (bbox,))
        check_blank_region(image, 430, 0, 612, 160, "text-embedded top-right")
        check_blank_region(image, 0, 400, 360, 792, "text-embedded lower-left")
        check_blank_region(image, 380, 140, 612, 792, "text-embedded right margin")
        r, g, b = pixel(image, 90, 75)
        check(max(r, g, b) < 128, "text-embedded: text pixels are dark")

    # 2. Mixed text and image: both regions, exact quadrant samples, blank areas.
    result, out = convert(binary, work, samples, "mixed-embedded")
    image = decode_output(result, out, "mixed-embedded")
    if image:
        check((image[0], image[1]) == (612, 792),
              "mixed-embedded: page is 612x792 (got %dx%d)" % image[:2])
        check_ink_region(image, 70, 60, 280, 100, 1500,
                         "mixed-embedded text box")
        check_ink_region(image, 72, 224, 200, 352, 11000,
                         "mixed-embedded image box")
        check(pixel(image, 80, 240) == (0, 0, 0),
              "mixed-embedded: top-left image quadrant is black (got %r)" %
              (pixel(image, 80, 240),))
        r, g, b = pixel(image, 160, 240)
        check(abs(r - 85) <= 3 and abs(g - 85) <= 3 and abs(b - 85) <= 3,
              "mixed-embedded: top-right image quadrant is mid gray (got %r)" %
              ((r, g, b),))
        r, g, b = pixel(image, 80, 320)
        check(abs(r - 170) <= 3 and abs(g - 170) <= 3 and abs(b - 170) <= 3,
              "mixed-embedded: bottom-left image quadrant is light gray (got %r)" %
              ((r, g, b),))
        check(is_white(image, 160, 320),
              "mixed-embedded: bottom-right image quadrant is white")
        check_blank_region(image, 360, 0, 612, 160, "mixed-embedded top-right")
        check_blank_region(image, 0, 380, 360, 792, "mixed-embedded lower-left")
        check_blank_region(image, 380, 160, 612, 700, "mixed-embedded right")

    # 3. True blank page must stay a blank page of the page size.
    result, out = convert(binary, work, samples, "blank")
    image = decode_output(result, out, "blank")
    if image:
        check((image[0], image[1]) == (612, 792),
              "blank: page is 612x792 (got %dx%d)" % image[:2])
        count, bbox = whole_ink(image)
        check(count == 0, "blank: no ink pixels (got %d, bbox %r)" % (count, bbox))

    # 4. Type0/CID text: previously failed with image/no_image_block.
    result, out = convert(binary, work, samples, "type0-text")
    image = decode_output(result, out, "type0-text")
    if image:
        check((image[0], image[1]) == (120, 80),
              "type0-text: page is 120x80 (got %dx%d)" % image[:2])
        check_ink_region(image, 5, 20, 118, 62, 1000, "type0-text ink box")
        check_blank_region(image, 0, 0, 120, 20, "type0-text top margin")
        check_blank_region(image, 0, 64, 120, 80, "type0-text bottom margin")
        check_blank_region(image, 0, 25, 10, 60, "type0-text left margin")

    # 5. Form XObject content: previously failed with image/no_image_block.
    result, out = convert(binary, work, samples, "form-only")
    image = decode_output(result, out, "form-only")
    if image:
        check((image[0], image[1]) == (120, 80),
              "form-only: page is 120x80 (got %dx%d)" % image[:2])
        check_ink_region(image, 5, 15, 70, 75, 1000, "form-only form content")
        check_blank_region(image, 75, 0, 120, 80, "form-only right margin")
        check_blank_region(image, 0, 0, 120, 12, "form-only top margin")

    # 6. Annotation appearance: previously failed with image/no_image_block.
    result, out = convert(binary, work, samples, "annotation")
    image = decode_output(result, out, "annotation")
    if image:
        check((image[0], image[1]) == (100, 60),
              "annotation: page is 100x60 (got %dx%d)" % image[:2])
        check_ink_region(image, 10, 20, 50, 50, 900,
                         "annotation appearance box")
        check_blank_region(image, 0, 0, 100, 16, "annotation top margin")
        check_blank_region(image, 55, 0, 100, 60, "annotation right margin")

    # 7. Mesh shading: previously failed with image/no_image_block.
    result, out = convert(binary, work, samples, "mesh")
    image = decode_output(result, out, "mesh")
    if image:
        check((image[0], image[1]) == (200, 200),
              "mesh: page is 200x200 (got %dx%d)" % image[:2])
        check_ink_region(image, 0, 160, 40, 200, 200, "mesh ink corner")
        check_blank_region(image, 60, 0, 200, 160, "mesh blank field")

    # 8. Hidden OCG layer must not appear; the visible square must.
    result, out = convert(binary, work, samples, "ocg-hidden")
    image = decode_output(result, out, "ocg-hidden")
    if image:
        check((image[0], image[1]) == (120, 60),
              "ocg-hidden: page is 120x60 (got %dx%d)" % image[:2])
        check_blank_region(image, 0, 10, 50, 60, "ocg-hidden hidden square")
        count, _ = check_ink_region(image, 60, 10, 110, 60, 2000,
                                    "ocg-hidden visible square")
        check(count <= 2600, "ocg-hidden: hidden square adds no pixels (%d)" % count)
        r, g, b = pixel(image, 80, 30)
        check(b > 200 and r < 60, "ocg-hidden: visible square is blue")

    # 9. Invisible Type3 text must not be painted.
    result, out = convert(binary, work, samples, "invisible-type3")
    image = decode_output(result, out, "invisible-type3")
    if image:
        check((image[0], image[1]) == (100, 60),
              "invisible-type3: page is 100x60 (got %dx%d)" % image[:2])
        count, _ = whole_ink(image)
        check(count == 0, "invisible-type3: no ink pixels (got %d)" % count)

    # 10. CropBox defines the raster extent; MediaBox is 200x120.
    result, out = convert(binary, work, samples, "cropbox")
    image = decode_output(result, out, "cropbox")
    if image:
        check((image[0], image[1]) == (160, 100),
              "cropbox: CropBox 160x100 defines the size (got %dx%d)" % image[:2])
        count, _ = check_ink_region(image, 18, 38, 82, 82, 2000, "cropbox blue box")
        check(count <= 2500, "cropbox: blue box stays inside the CropBox (%d)" % count)
        check_blank_region(image, 0, 0, 160, 35, "cropbox top")
        check_blank_region(image, 85, 0, 160, 100, "cropbox right")

    # 11. /Rotate 90 swaps dimensions and rotates content placement.
    result, out = convert(binary, work, samples, "rotate90")
    image = decode_output(result, out, "rotate90")
    if image:
        check((image[0], image[1]) == (80, 120),
              "rotate90: rotated page is 80x120 (got %dx%d)" % image[:2])
        count, _ = check_ink_region(image, 0, 0, 80, 45, 2500,
                                    "rotate90 rotated strip")
        check(count <= 3400, "rotate90: rotated strip covers the top (%d)" % count)
        check_blank_region(image, 0, 50, 80, 120, "rotate90 lower area")

    # 12. Full-page scan PDFs remain pixel exact.
    result, out = convert(binary, work, samples, "scan-128x64")
    image = decode_output(result, out, "scan-128x64")
    if image:
        check((image[0], image[1]) == (128, 64),
              "scan-128x64: size stays 128x64 (got %dx%d)" % image[:2])
        expected = pdf_raster_samples._gray_image(128, 64, "scan")
        mismatches = 0
        for y in range(64):
            for x in range(128):
                r, g, b = pixel(image, x, y)
                if not (r == expected[y * 128 + x] == g == b):
                    mismatches += 1
        check(mismatches == 0,
              "scan-128x64: raster is pixel exact (%d mismatches)" % mismatches)

    # 13. Multi-page default page selection and --pages.
    # Page 1: Type0 text (bottom-left), page 2: CFF text (upper-middle),
    # page 3: 128x64 scan image.
    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-default.png")
    image = decode_output(result, out, "multipage default")
    if image:
        check((image[0], image[1]) == (612, 792),
              "multipage default: renders page 1 at 612x792 (got %dx%d)" % image[:2])
        check_ink_region(image, 5, 725, 180, 788, 1200,
                         "multipage default: page 1 Type0 text")
        check_blank_region(image, 290, 440, 600, 505,
                           "multipage default: page 2 text is not shown")
        check_blank_region(image, 0, 0, 612, 400,
                           "multipage default: no page 3 image content")

    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-pages-2.png",
                          extra=["--pages", "2-2"])
    image = decode_output(result, out, "multipage --pages 2-2")
    if image:
        check((image[0], image[1]) == (612, 792),
              "multipage --pages 2-2: page 2 is 612x792 (got %dx%d)" % image[:2])
        check_ink_region(image, 290, 440, 600, 505, 2000,
                         "multipage --pages 2-2: page 2 text")
        check_blank_region(image, 5, 725, 180, 788,
                           "multipage --pages 2-2: page 1 text is not shown")

    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-pages-3.png",
                          extra=["--pages", "3-3"])
    image = decode_output(result, out, "multipage --pages 3-3")
    if image:
        check((image[0], image[1]) == (128, 64),
              "multipage --pages 3-3: page 3 image is 128x64 (got %dx%d)" % image[:2])
        check(whole_ink(image)[0] > 2000, "multipage --pages 3-3: image has ink")

    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-pages-2-3.png",
                          extra=["--pages", "2-3"])
    image = decode_output(result, out, "multipage --pages 2-3")
    if image:
        check((image[0], image[1]) == (612, 792),
              "multipage --pages 2-3: first selected page is page 2 (got %dx%d)" % image[:2])
        check_ink_region(image, 290, 440, 600, 505, 2000,
                         "multipage --pages 2-3: page 2 text")

    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-pages-2-open.png",
                          extra=["--pages", "2-"])
    image = decode_output(result, out, "multipage --pages 2-")
    if image:
        check((image[0], image[1]) == (612, 792),
              "multipage --pages 2-: first selected page is page 2 (got %dx%d)" % image[:2])
        check_ink_region(image, 290, 440, 600, 505, 2000,
                         "multipage --pages 2-: page 2 text")

    # Invalid page numbers must fail cleanly and leave no output file.
    for pages in ("4-4", "9-9"):
        result, out = convert(binary, work, samples, "multipage",
                              out_name="multipage-invalid-%s.png" % pages,
                              extra=["--pages", pages])
        check(result.returncode == 2,
              "multipage --pages %s: out-of-range exits 2 (got %d)" %
              (pages, result.returncode))
        check(b"convert/page_range" in result.stderr,
              "multipage --pages %s: reports convert/page_range" % pages)
        check(not os.path.exists(out),
              "multipage --pages %s: leaves no output file" % pages)
    for pages in ("0-1", "3-1"):
        result, out = convert(binary, work, samples, "multipage",
                              out_name="multipage-malformed-%s.png" % pages,
                              extra=["--pages", pages])
        check(result.returncode == 2,
              "multipage --pages %s: malformed range exits 2 (got %d)" %
              (pages, result.returncode))
        check(not os.path.exists(out),
              "multipage --pages %s: leaves no output file" % pages)

    # --limits max_pages is still enforced before rasterization.
    result, out = convert(binary, work, samples, "multipage",
                          out_name="multipage-pages-budget.png",
                          extra=["--limits", "max_pages=1"])
    check(result.returncode == 6,
          "multipage --limits max_pages=1: exits 6 (got %d)" % result.returncode)
    check(b"pdf/page_budget" in result.stderr,
          "multipage --limits max_pages=1: reports pdf/page_budget")
    check(not os.path.exists(out),
          "multipage --limits max_pages=1: leaves no output file")

    # 14. View/profile/target contract is preserved.
    result, out = convert(binary, work, samples, "text-embedded",
                          out_name="view-flow.png",
                          extra=["--view", "flow"])
    check(result.returncode == 3,
          "image target --view flow: exits 3 (got %d)" % result.returncode)
    check(b"write/view_not_accepted" in result.stderr,
          "image target --view flow: reports write/view_not_accepted")
    check(not os.path.exists(out), "image target --view flow: leaves no output")

    result, out = convert(binary, work, samples, "text-embedded",
                          out_name="view-fixed.png",
                          extra=["--view", "fixed"])
    decode_output(result, out, "image target --view fixed")

    out = os.path.join(work, "unknown-target.png")
    if os.path.exists(out):
        os.remove(out)
    result = run(binary, ["convert", samples["text-embedded"], "--to",
                          "unknownfmt", "-o", out])
    check(result.returncode == 3,
          "unknown target exits 3 (got %d)" % result.returncode)
    check(b"write/unsupported_target" in result.stderr,
          "unknown target reports write/unsupported_target")
    check(not os.path.exists(out), "unknown target leaves no output")

    # 15. Non-PDF image input still works through the generic convert path.
    pixels = bytearray(8 * 6)
    for y in range(6):
        for x in range(8):
            pixels[y * 8 + x] = 0 if (x + y) % 3 == 0 else 255
    small_png = os.path.join(work, "small.png")
    with open(small_png, "wb") as handle:
        handle.write(png_encode_gray8(8, 6, pixels))
    image_out = os.path.join(work, "small-back.png")
    result = run(binary, ["convert", small_png, "--to", "png", "-o", image_out])
    check(result.returncode == 0,
          "png -> png exits 0 (got %d)" % result.returncode)
    if os.path.isfile(image_out):
        with open(image_out, "rb") as handle:
            back = png_decode_rgb8(handle.read())
        check((back[0], back[1]) == (8, 6),
              "png -> png keeps 8x6 (got %dx%d)" % back[:2])
        mismatches = 0
        for y in range(6):
            for x in range(8):
                r, g, b = pixel(back, x, y)
                expected = pixels[y * 8 + x]
                if not (r == g == b == expected):
                    mismatches += 1
        check(mismatches == 0, "png -> png is pixel exact (%d mismatches)" % mismatches)

    # 16. Text input to an image target still fails as unsupported.
    text_in = os.path.join(work, "plain.txt")
    with open(text_in, "w", encoding="utf-8", newline="") as handle:
        handle.write("not an image\n")
    text_out = os.path.join(work, "text-to-png.png")
    result = run(binary, ["convert", text_in, "--to", "png", "-o", text_out])
    check(result.returncode == 3,
          "text -> png exits 3 (got %d)" % result.returncode)
    check(b"convert/incompatible_views" in result.stderr,
          "text -> png reports convert/incompatible_views")
    check(not os.path.exists(text_out), "text -> png leaves no output")

    # 17. A damaged PDF fails cleanly; --repair opens it and reports repairs.
    with open(samples["text-embedded"], "rb") as handle:
        payload = handle.read()
    marker = payload.rfind(b"startxref\n")
    damaged = (payload[:marker + len(b"startxref\n")] + b"0" +
               payload[payload.rfind(b"\n%%EOF"):])
    damaged_pdf = os.path.join(work, "damaged.pdf")
    with open(damaged_pdf, "wb") as handle:
        handle.write(damaged)
    damaged_out = os.path.join(work, "damaged.png")
    result = run(binary, ["convert", damaged_pdf, "--to", "png", "-o",
                          damaged_out])
    check(result.returncode == 4,
          "damaged pdf -> png exits 4 (got %d)" % result.returncode)
    check(not os.path.exists(damaged_out),
          "damaged pdf -> png leaves no output file")
    result = run(binary, ["convert", damaged_pdf, "--to", "png", "--repair",
                          "R1", "-o", damaged_out])
    check(result.returncode == 0,
          "damaged pdf --repair R1 -> png exits 0 (got %d)" % result.returncode)
    check(b"pdf/repaired" in result.stderr,
          "damaged pdf --repair R1 reports pdf/repaired")
    if os.path.isfile(damaged_out):
        with open(damaged_out, "rb") as handle:
            repaired = png_decode_rgb8(handle.read())
        check((repaired[0], repaired[1]) == (612, 792),
              "repaired pdf raster is 612x792 (got %dx%d)" % repaired[:2])
        check_ink_region(repaired, 60, 45, 370, 100, 4000,
                         "repaired pdf text box")
    else:
        check(False, "damaged pdf --repair R1 produced output")

    # 18. Other target formats and the JSON report still work.
    txt_out = os.path.join(work, "text-embedded.txt")
    result = run(binary, ["convert", samples["text-embedded"], "--to", "txt",
                          "-o", txt_out])
    check(result.returncode == 0,
          "pdf -> txt exits 0 (got %d)" % result.returncode)
    if os.path.isfile(txt_out):
        with open(txt_out, "rb") as handle:
            check(b"AAAA" in handle.read(), "pdf -> txt keeps the text")
    else:
        check(False, "pdf -> txt produced output")

    json_out = os.path.join(work, "report.png")
    result = run(binary, ["convert", samples["text-embedded"], "--to", "png",
                          "-o", json_out, "--json"])
    check(result.returncode == 0,
          "pdf -> png --json exits 0 (got %d)" % result.returncode)
    try:
        report = json.loads(result.stdout.decode("utf-8"))
        check(report.get("status_name") == "OK",
              "json report status is OK: %r" % (report.get("status"),))
        metrics = report.get("metrics", {})
        check(metrics.get("bytes_read") ==
              os.path.getsize(samples["text-embedded"]),
              "json report bytes_read matches input: %r" % (metrics,))
        check(metrics.get("pages") == 1, "json report pages is 1: %r" % (metrics,))
        check(metrics.get("blocks") == 1, "json report blocks is 1: %r" % (metrics,))
        check(metrics.get("bytes_written", 0) > 0,
              "json report bytes_written is set: %r" % (metrics,))
        check(report.get("losses") == [],
              "raster path reports no loss entries: %r" % (report.get("losses"),))
    except Exception as exc:  # noqa: BLE001 - regression test
        check(False, "pdf -> png --json report parses: %r" % (exc,))

    # 18. Overwrite / atomic sink behavior is unchanged.
    existing = os.path.join(work, "existing.png")
    with open(existing, "wb") as handle:
        handle.write(b"keep")
    result = run(binary, ["convert", samples["blank"], "--to", "png", "-o",
                          existing])
    check(result.returncode == 5,
          "existing output exits 5 (got %d)" % result.returncode)
    check(b"io/exists" in result.stderr, "existing output reports io/exists")
    with open(existing, "rb") as handle:
        check(handle.read() == b"keep", "existing output is not replaced")
    result = run(binary, ["convert", samples["blank"], "--to", "png", "-o",
                          existing, "--overwrite"])
    check(result.returncode == 0,
          "--overwrite replaces the output (got %d)" % result.returncode)
    try:
        with open(existing, "rb") as handle:
            replaced = png_decode_rgb8(handle.read())
        check((replaced[0], replaced[1]) == (612, 792),
              "overwritten output is the blank 612x792 page")
    except Exception as exc:  # noqa: BLE001 - regression test
        check(False, "overwritten output decodes: %r" % (exc,))

    if FAILURES:
        print("%d CLI raster check(s) failed" % len(FAILURES))
        return 1
    print("quirewise_cli_pdf_raster: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

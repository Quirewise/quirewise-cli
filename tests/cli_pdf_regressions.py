"""CLI regressions for M2 PDF output fixes.

Usage: python cli_pdf_regressions.py <path-to-quirewise> <work-dir>

Covers two preserved pre-M2 failures:

* Explicit PDF/A profiles on raw PDF input used to exit 0 and return the
  original non-PDF/A bytes. The CLI must exit 3 (unsupported), name the
  stable ``pdf/pdfa_passthrough_unsupported`` diagnostic, leave no output
  artifact (and not replace an existing target), and leave the input
  untouched. Default no-profile passthrough stays byte-identical, unknown or
  mis-targeted profiles keep their usage diagnostics, and ``--view flow``
  still generates a real PDF/A document.
* A two-item Markdown list used to draw the marker 11pt below the body and
  start the first item's body at the page margin (x=72) instead of the
  hanging body indent (x=88). Marker and first body line must share one
  baseline, every body line of an item uses x=88, and reading the PDF back
  preserves ``bullet, item 1, bullet, item 2`` order.

The historical W3C dummy and RFC 2616 PDFs are used when the PDF fixture
directory is reachable (integrated checkout); a small generated raw PDF
always exercises the same rejection path.
"""

import hashlib
import json
import os
import re
import subprocess
import sys

FAILURES = []
HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE_CANDIDATES = [
    os.environ.get("QUIREWISE_PDF_FIXTURES", ""),
    os.path.join(HERE, "..", "..", "..", "libraries", "quirewise-pdf", "tests",
                 "fixtures"),
    os.path.join(HERE, "..", "..", "libraries", "quirewise-pdf", "tests",
                 "fixtures"),
    os.path.join(HERE, "..", "quirewise-pdf", "tests", "fixtures"),
]
W3C_SHA256 = "3df79d34abbca99308e79cb94461c1893582604d68329a41fd4bec1885e6adb4"
RFC_SHA256 = "4b992042e3a18f1bb8cebbd0916c66b89b4ab179d75d552a85f48f83a222e631"
PROFILES = ("pdf/a-1b", "pdf/a-2b", "pdf/a-3b")
TEXT_OPERATOR = re.compile(
    rb"BT /F(\d+) ([0-9.]+) Tf ([0-9.]+) ([0-9.]+) Td \((.*?)\) Tj ET", re.S)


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


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_simple_pdf(content):
    """One-page Helvetica PDF with the given uncompressed content stream."""
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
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


def fixture_dir():
    for candidate in FIXTURE_CANDIDATES:
        if candidate and os.path.isdir(candidate):
            w3c = os.path.join(candidate, "simple-tounicode.pdf")
            rfc = os.path.join(candidate, "real", "pdf", "rfc2616.pdf")
            if os.path.isfile(w3c) and os.path.isfile(rfc):
                return candidate
    return None


def text_ops(pdf):
    ops = []
    for match in TEXT_OPERATOR.finditer(pdf):
        ops.append({
            "font": match.group(1).decode("ascii"),
            "size": float(match.group(2)),
            "x": float(match.group(3)),
            "y": float(match.group(4)),
            "text": match.group(5),
        })
    return ops


def no_temp_files(work):
    leftovers = [name for name in os.listdir(work) if ".qwtmp-" in name]
    check(not leftovers,
          "failed operations leave no temporary files: %r" % (leftovers,))


def check_raw_pdfa_rejection(binary, work, fixtures):
    """Six W3C/RFC requests plus generated raw input must be rejected."""
    cases = []
    if fixtures is not None:
        w3c = os.path.join(fixtures, "simple-tounicode.pdf")
        rfc = os.path.join(fixtures, "real", "pdf", "rfc2616.pdf")
        check(sha256_file(w3c) == W3C_SHA256,
              "W3C dummy fixture has the historical digest")
        check(sha256_file(rfc) == RFC_SHA256,
              "RFC 2616 fixture has the historical digest")
        cases.append(("w3c", w3c))
        cases.append(("rfc", rfc))
    else:
        print("note: historical PDF fixtures not reachable; using generated PDF")
    generated = os.path.join(work, "raw-generated.pdf")
    with open(generated, "wb") as handle:
        handle.write(build_simple_pdf(
            b"BT /F1 12 Tf 72 720 Td (raw source) Tj ET\n"))
    cases.append(("generated", generated))

    for label, path in cases:
        original = open(path, "rb").read()
        original_sha = hashlib.sha256(original).hexdigest()
        for profile in PROFILES:
            tag = profile.replace("/", "-")
            target = os.path.join(work, "%s-%s.pdf" % (label, tag))
            if os.path.exists(target):
                os.remove(target)
            result = run(binary, [
                "convert", path, "--format", "pdf", "--to", "pdf",
                "--profile", profile, "-o", target,
            ])
            check(result.returncode == 3,
                  "%s %s exits 3 (unsupported), got %d: %r"
                  % (label, profile, result.returncode,
                     result.stderr.decode("utf-8", "replace")))
            check(b"pdf/pdfa_passthrough_unsupported" in result.stderr,
                  "%s %s names pdf/pdfa_passthrough_unsupported" % (label, profile))
            check(not os.path.exists(target),
                  "%s %s leaves no output artifact" % (label, profile))
            check(open(path, "rb").read() == original,
                  "%s %s leaves the input unchanged" % (label, profile))
            check(sha256_file(path) == original_sha,
                  "%s %s keeps the input digest" % (label, profile))
        # Default passthrough stays byte-identical.
        default_target = os.path.join(work, "%s-default.pdf" % label)
        if os.path.exists(default_target):
            os.remove(default_target)
        result = run(binary, [
            "convert", path, "--format", "pdf", "--to", "pdf",
            "-o", default_target,
        ])
        check(result.returncode == 0,
              "%s default passthrough exits 0: %r"
              % (label, result.stderr.decode("utf-8", "replace")))
        if os.path.exists(default_target):
            with open(default_target, "rb") as handle:
                check(handle.read() == original,
                      "%s default passthrough is byte-identical" % label)
        else:
            check(False, "%s default passthrough writes a file" % label)

    # JSON report carries the stable code and the unsupported status.
    json_target = os.path.join(work, "w3c-json.pdf")
    if os.path.exists(json_target):
        os.remove(json_target)
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "pdf",
        "--profile", "pdf/a-2b", "-o", json_target, "--json",
    ])
    check(result.returncode == 3, "JSON profile rejection exits 3")
    check(not os.path.exists(json_target), "JSON profile rejection writes nothing")
    try:
        report = json.loads(result.stdout.decode("utf-8"))
        check(report.get("status") == -5,
              "JSON report status is QW_STATUS_ERR_UNSUPPORTED (-5)")
        error = report.get("error") or {}
        check(error.get("code") == "pdf/pdfa_passthrough_unsupported",
              "JSON error code is pdf/pdfa_passthrough_unsupported")
        check("PDF/A" in (error.get("message") or ""),
              "JSON error message explains the PDF/A passthrough restriction")
    except Exception as exc:  # noqa: BLE001 - diagnostic
        check(False, "JSON report parses: %r" % (exc,))

    # Explicit Fixed view takes the same raw passthrough path.
    fixed_target = os.path.join(work, "w3c-fixed-profile.pdf")
    if os.path.exists(fixed_target):
        os.remove(fixed_target)
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "pdf",
        "--view", "fixed", "--profile", "pdf/a-1b", "-o", fixed_target,
    ])
    check(result.returncode == 3, "--view fixed with PDF/A exits 3")
    check(b"pdf/pdfa_passthrough_unsupported" in result.stderr,
          "--view fixed with PDF/A names pdf/pdfa_passthrough_unsupported")
    check(not os.path.exists(fixed_target),
          "--view fixed with PDF/A leaves no artifact")

    # A failed overwrite must keep the existing target bytes.
    keep = os.path.join(work, "keep-existing.pdf")
    with open(keep, "wb") as handle:
        handle.write(b"KEEP-ME")
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "pdf",
        "--profile", "pdf/a-3b", "-o", keep, "--overwrite",
    ])
    check(result.returncode == 3, "failed PDF/A overwrite exits 3")
    if os.path.exists(keep):
        with open(keep, "rb") as handle:
            check(handle.read() == b"KEEP-ME",
                  "failed PDF/A overwrite keeps the existing target")
    else:
        check(False, "failed PDF/A overwrite did not remove the target")

    # Usage diagnostics are unchanged for an unknown profile and a non-PDF
    # target.
    bad_target = os.path.join(work, "w3c-bad-profile.pdf")
    if os.path.exists(bad_target):
        os.remove(bad_target)
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "pdf",
        "--profile", "invalid", "-o", bad_target,
    ])
    check(result.returncode == 2, "unknown profile exits 2")
    check(b"error: unknown profile 'invalid' (supported: pdf/a-1b, pdf/a-2b, "
          b"pdf/a-3b)" in result.stderr,
          "unknown profile keeps its exact diagnostic")
    check(not os.path.exists(bad_target), "unknown profile leaves no artifact")

    wrong_target = os.path.join(work, "w3c-profile-txt.txt")
    if os.path.exists(wrong_target):
        os.remove(wrong_target)
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "txt",
        "--profile", "pdf/a-2b", "-o", wrong_target,
    ])
    check(result.returncode == 2, "PDF/A profile with txt target exits 2")
    check(b"error: profile 'pdf/a-2b' is only valid for the pdf target"
          in result.stderr,
          "mis-targeted profile keeps its exact diagnostic")
    check(not os.path.exists(wrong_target),
          "mis-targeted profile leaves no artifact")

    # Flow regeneration is still a real PDF/A path (not the raw passthrough).
    flow_target = os.path.join(work, "w3c-flow-pdfa2b.pdf")
    if os.path.exists(flow_target):
        os.remove(flow_target)
    result = run(binary, [
        "convert", cases[0][1], "--format", "pdf", "--to", "pdf",
        "--view", "flow", "--profile", "pdf/a-2b", "-o", flow_target,
    ])
    check(result.returncode == 0,
          "--view flow with PDF/A generates a document: %r"
          % (result.stderr.decode("utf-8", "replace"),))
    if os.path.exists(flow_target):
        flow_bytes = open(flow_target, "rb").read()
        source_bytes = open(cases[0][1], "rb").read()
        check(flow_bytes != source_bytes,
              "Flow PDF/A output is not a copy of the raw source")
        check(b"/OutputIntents" in flow_bytes,
              "Flow PDF/A output has an output intent")
        check(b"/Metadata" in flow_bytes,
              "Flow PDF/A output has an XMP metadata object")
        check(b"<pdfaid:part>2</pdfaid:part>" in flow_bytes,
              "Flow PDF/A output identifies part 2")
        check(b"/FontFile2" in flow_bytes,
              "Flow PDF/A output embeds its font")
    else:
        check(False, "Flow PDF/A output file exists")

    no_temp_files(work)


def parse_lines(ops):
    """Groups word-level text operations by baseline, in stream order."""
    lines = []
    index = 0
    while index < len(ops):
        end = index
        while end < len(ops) and abs(ops[end]["y"] - ops[index]["y"]) < 0.005:
            end += 1
        lines.append(ops[index:end])
        index = end
    return lines


def check_two_item_list(binary, work):
    markdown = os.path.join(work, "list-two.md")
    with open(markdown, "w", encoding="utf-8", newline="") as handle:
        handle.write("- One\n- Two\n")
    pdf = os.path.join(work, "list-two.pdf")
    if os.path.exists(pdf):
        os.remove(pdf)
    result = run(binary, ["convert", markdown, "--format", "md", "--to", "pdf",
                          "-o", pdf])
    check(result.returncode == 0,
          "two-item list converts: %r"
          % (result.stderr.decode("utf-8", "replace"),))
    if not os.path.exists(pdf):
        check(False, "two-item list PDF exists")
        return
    pdf_bytes = open(pdf, "rb").read()
    ops = text_ops(pdf_bytes)
    check(len(ops) == 4,
          "two-item list emits marker/body for two items (got %d ops)" % len(ops))
    if len(ops) == 4:
        marker1, body1, marker2, body2 = ops
        check(marker1["text"] == b"\x95" and marker2["text"] == b"\x95",
              "two-item list markers are bullets")
        check(body1["text"] == b"One" and body2["text"] == b"Two",
              "two-item list bodies are One then Two in Flow order")
        check(marker1["x"] == 72.0, "first marker x is 72pt")
        check(marker1["y"] == body1["y"],
              "first marker and body share a baseline (%r != %r)"
              % (marker1["y"], body1["y"]))
        check(body1["x"] == 88.0, "first body line x is the 88pt indent")
        check(marker2["x"] == 72.0, "second marker x is 72pt")
        check(marker2["y"] == body2["y"],
              "second marker and body share a baseline (%r != %r)"
              % (marker2["y"], body2["y"]))
        check(body2["x"] == 88.0, "second body line x is the 88pt indent")
        check(marker1["y"] > marker2["y"],
              "second item is below the first item")
        check(marker1["font"] == "8" and body1["font"] == "8",
              "two-item list uses the embedded font")

    # Readback order: the reader must see bullet, item 1, bullet, item 2.
    read = run(binary, ["read", pdf, "--format", "pdf", "--json"])
    check(read.returncode == 0,
          "two-item list reads back: %r"
          % (read.stderr.decode("utf-8", "replace"),))
    if read.returncode == 0:
        try:
            document = json.loads(read.stdout.decode("utf-8"))
            flat = []
            for section in document["views"]["flow"]["sections"]:
                for block in section["blocks"]:
                    for text_run in block.get("runs", []):
                        flat.append(text_run["text"])
            check(flat == ["\u2022", "One", "\u2022", "Two"],
                  "two-item list reads back in Flow order: %r" % (flat,))
        except Exception as exc:  # noqa: BLE001 - diagnostic
            check(False, "two-item list readback JSON parses: %r" % (exc,))

    # A wrapped first item keeps the body indent on every continuation line.
    long_md = os.path.join(work, "list-long.md")
    long_text = ("Alpha beta gamma delta epsilon zeta eta theta iota kappa "
                 "lambda mu nu xi omicron pi rho sigma tau upsilon phi chi "
                 "psi omega " * 2).strip()
    with open(long_md, "w", encoding="utf-8", newline="") as handle:
        handle.write("- " + long_text + "\n- Second item\n")
    long_pdf = os.path.join(work, "list-long.pdf")
    if os.path.exists(long_pdf):
        os.remove(long_pdf)
    result = run(binary, ["convert", long_md, "--format", "md", "--to", "pdf",
                          "-o", long_pdf])
    check(result.returncode == 0,
          "wrapped list converts: %r"
          % (result.stderr.decode("utf-8", "replace"),))
    if os.path.exists(long_pdf):
        long_ops = text_ops(open(long_pdf, "rb").read())
        lines = parse_lines(long_ops)
        check(len(lines) >= 3,
              "wrapped first item produces continuation lines (got %d)"
              % len(lines))
        bullets = 0
        saw_second = False
        for line in lines:
            bodies = [op for op in line
                      if op["text"] not in (b"\x95", b" ")]
            line_bullets = [op for op in line if op["text"] == b"\x95"]
            check(bool(bodies), "list line carries body text")
            if not bodies:
                continue
            check(min(op["x"] for op in bodies) == 88.0,
                  "every list body line starts at x=88 (got %r)"
                  % (min(op["x"] for op in bodies),))
            if line_bullets:
                bullets += 1
                check(len(line_bullets) == 1,
                      "one marker per marked list line")
                check(line_bullets[0]["x"] == 72.0, "marker stays at x=72")
                check(line_bullets[0]["y"] == bodies[0]["y"],
                      "marker and body share the line baseline")
                if bullets == 2:
                    check(" ".join(op["text"].decode("ascii") for op in bodies)
                          == "Second item",
                          "second list item reads as 'Second item'")
                    saw_second = True
            else:
                check(bullets == 1 and not saw_second,
                      "only the first item wraps without a marker")
        check(bullets == 2, "wrapped list has exactly two markers")
        check(saw_second, "wrapped list reaches the second item")
    else:
        check(False, "wrapped list PDF exists")

    no_temp_files(work)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    binary = sys.argv[1]
    work = os.path.abspath(sys.argv[2])
    os.makedirs(work, exist_ok=True)
    fixtures = fixture_dir()
    if fixtures is not None:
        print("historical fixtures: " + fixtures)
    check_raw_pdfa_rejection(binary, work, fixtures)
    check_two_item_list(binary, work)
    if FAILURES:
        print("%d PDF CLI regression check(s) failed" % len(FAILURES))
        return 1
    print("cli_pdf_regressions: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

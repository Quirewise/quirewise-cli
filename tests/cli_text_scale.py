"""Scale regression for read --text: many string literals must stay linear.

Builds a medium text document, converts it to PDF, then extracts the text
back. A quadratic literal allocation (the 0.14.0 bug) made this take minutes;
the current implementation stays well under a second for this size, so a
generous 15 s ceiling still catches regressions without being flaky.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: cli_text_scale.py <quirewise> <work dir>")
        return 2
    binary = sys.argv[1]
    work = Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    source = work / "scale.txt"
    paragraphs = [f"Paragraph {i:05d}: the quick brown fox jumps over the lazy dog. " * 4
                  for i in range(600)]
    source.write_text("\n\n".join(paragraphs), encoding="utf-8")
    pdf = work / "scale.pdf"
    converted = subprocess.run([binary, "convert", str(source), "--to", "pdf",
                                "-o", str(pdf), "--overwrite"],
                               capture_output=True, text=True)
    if converted.returncode != 0:
        print(f"convert failed: {converted.stderr.strip()}")
        return 1
    output = work / "scale-out.txt"
    started = time.perf_counter()
    extracted = subprocess.run([binary, "read", str(pdf), "--text", "-o",
                                str(output), "--overwrite"],
                               capture_output=True, text=True)
    elapsed = time.perf_counter() - started
    if extracted.returncode != 0:
        print(f"read --text failed: {extracted.stderr.strip()}")
        return 1
    text = output.read_text(encoding="utf-8")
    if "Paragraph 00000" not in text or "Paragraph 00599" not in text:
        print("extracted text is missing the first or last paragraph")
        return 1
    if elapsed > 15.0:
        print(f"read --text took {elapsed:.1f}s for {len(paragraphs)} paragraphs")
        return 1
    no_glyph = work / "scale-noglyph.json"
    started = time.perf_counter()
    json_run = subprocess.run([binary, "read", str(pdf), "--json",
                               "--no-glyph-images", "-o", str(no_glyph),
                               "--overwrite"],
                              capture_output=True, text=True)
    json_elapsed = time.perf_counter() - started
    if json_run.returncode != 0:
        print(f"read --json --no-glyph-images failed: "
              f"{json_run.stderr.strip()}")
        return 1
    payload = no_glyph.read_bytes()
    if b'"type": "image"' in payload:
        print("no-glyph JSON still contains image blocks")
        return 1
    if len(payload) > 64 * 1024 * 1024:
        print(f"no-glyph JSON is unexpectedly large: {len(payload)} bytes")
        return 1
    print(f"cli_text_scale: ok ({elapsed:.2f}s text, "
          f"{json_elapsed:.2f}s no-glyph json, {len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

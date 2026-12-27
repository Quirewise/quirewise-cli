"""Cross-check migrate sources, targets, carriers and unknown extensions.

Usage: migration_matrix.py CLI MIGRATE [--flow] [--report PATH]

The optional JSON report records each cell's expected acceptance/rejection,
process exit code, diagnostic text and output digest. It contains no paths
outside the temporary directory.
"""
from pathlib import Path
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile

args = sys.argv[1:]
flow = "--flow" in args
if flow:
    args.remove("--flow")
report_path = None
if "--report" in args:
    index = args.index("--report")
    report_path = Path(args[index + 1])
    del args[index:index + 2]
if len(args) != 2:
    raise SystemExit("usage: migration_matrix.py CLI MIGRATE [--flow] [--report PATH]")
cli = Path(args[0])
tool = Path(args[1])


def sha256(data):
    return hashlib.sha256(data).hexdigest()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    cells = []
    serial = 0

    def child_env():
        env = os.environ.copy()
        env.pop("QUIREWISE_MIGRATE_TEST_FAIL", None)
        return env

    def run_cell(cell_id, data, source, target, *opts):
        global serial
        serial += 1
        src = root / ("%03d.in" % serial)
        dst = root / ("%03d.out" % serial)
        src.write_bytes(data)
        proc = subprocess.run(
            [str(tool), source, target, str(src), str(dst), *opts],
            capture_output=True,
            env=child_env(),
        )
        assert src.read_bytes() == data, cell_id
        assert not list(root.glob("*.qwpart-*")), cell_id
        return proc, dst

    def accept(cell_id, rule, data, source, target, *opts):
        proc, dst = run_cell(cell_id, data, source, target, *opts)
        stderr = proc.stderr.decode("utf-8", "replace")
        assert proc.returncode == 0 and dst.is_file(), (cell_id, proc.returncode, stderr)
        output = dst.read_bytes()
        cells.append({
            "id": cell_id,
            "rule": rule,
            "source": source,
            "target": target,
            "options": list(opts),
            "expected": "accept",
            "exit": proc.returncode,
            "diagnostic": stderr,
            "input_bytes": len(data),
            "output_bytes": len(output),
            "input_sha256": sha256(data),
            "output_sha256": sha256(output),
            "identical": output == data,
        })
        return output

    def reject(cell_id, rule, data, source, target, markers, *opts):
        proc, dst = run_cell(cell_id, data, source, target, *opts)
        stderr = proc.stderr.decode("utf-8", "replace")
        raw = proc.stderr
        assert proc.returncode != 0 and not dst.exists(), (cell_id, proc.returncode, stderr)
        for marker in markers:
            expected = marker.encode() if isinstance(marker, str) else marker
            assert expected in raw, (cell_id, marker, stderr)
        cells.append({
            "id": cell_id,
            "rule": rule,
            "source": source,
            "target": target,
            "options": list(opts),
            "expected": "reject",
            "exit": proc.returncode,
            "diagnostic": stderr,
            "input_bytes": len(data),
            "input_sha256": sha256(data),
            "output_created": False,
        })
        return proc.returncode

    plain = root / "source.txt"
    plain.write_bytes("Alpha\n\n\u4e2d\u6587\n".encode())
    # Run with a relative source name so the generated v1 JSON (including its
    # recorded source name) and all matrix digests are reproducible.
    cli_args = [str(cli), "read", plain.name, "--format", "txt", "--json"]
    obj = json.loads(subprocess.check_output(cli_args, cwd=root))
    obj["future_property"] = {"opaque": "\u03bb", "kept": [None, 1, True]}
    v1 = (json.dumps(obj, ensure_ascii=False, indent=3) + "\r\n").encode()

    # 3 x 3 canonical cross-product: source format x target format.
    qwir = accept("v1-qwir", "upgrade", v1, "v1", "qwir")
    assert qwir.startswith(b"qwir 0.1;") and b"JsonV1@1" in qwir
    qwb = accept("v1-qwb", "upgrade", v1, "v1", "qwb")
    assert qwb.startswith(b"QWIRBIN\0") and qwb != qwir
    accept("v1-v1", "carrier-copy", v1, "v1", "v1")
    accept("qwir-qwir-copy", "idempotent", qwir, "qwir", "qwir")
    accept("qwb-qwb-copy", "idempotent", qwb, "qwb", "qwb")
    replay_text = accept("v1-qwir-replay", "downgrade", qwir, "qwir", "v1")
    assert replay_text == v1
    replay_binary = accept("v1-qwb-replay", "downgrade", qwb, "qwb", "v1")
    assert replay_binary == v1
    future_minor = bytearray(qwb)
    struct.pack_into("<H", future_minor, 10, 2)
    future_minor = bytes(future_minor)
    assert accept("future-minor-copy", "minor-copy", future_minor, "qwb", "qwb") == future_minor
    reject("future-minor-v1", "extension", future_minor, "qwb", "v1", ["unsupported/extension"])
    reject("future-minor-qwir", "extension", future_minor, "qwb", "qwir", ["unsupported/extension"])
    repacked = accept("qwir-qwb", "upgrade", qwir, "qwir", "qwb")
    assert accept("qwir-qwb-replay", "cross-reader", repacked, "qwb", "v1") == v1
    direct_back = accept("qwir-qwb-revision1", "downgrade-no-loss", repacked, "qwb", "qwir")
    assert direct_back.startswith(b"qwir 0.1;")
    assert accept("qwir-qwb-revision1-replay", "cross-reader", direct_back, "qwir", "v1") == v1
    downgraded = accept("qwb-qwir-lossy", "downgrade-lossy", qwb, "qwb", "qwir", "--allow-loss")
    assert downgraded.startswith(b"qwir 0.1;")
    assert accept("qwb-qwir-replay", "cross-reader", downgraded, "qwir", "v1") == v1
    reject("qwb-qwir-default", "downgrade", qwb, "qwb", "qwir", ["loss/revision: 2 becomes 1 in text"])

    # Unknown optional capability and optional chunk: byte-preserving same
    # carrier, refusal for lossy cross-carrier conversion even with consent.
    caps = bytearray(qwb)
    struct.pack_into("<I", caps, 20, 0x200)
    caps = bytes(caps)
    assert accept("optional-cap-same", "optional-preserve", caps, "qwb", "qwb") == caps
    extra = bytearray(qwb[:72] + bytes(32) + qwb[72:] + b"opaque")
    struct.pack_into("<Q", extra, 24, len(extra))
    struct.pack_into("<I", extra, 32, 2)
    struct.pack_into("<Q", extra, 48, 104)
    struct.pack_into("<IIQQQ", extra, 72, 91, 0, len(extra) - 6, 6, 123)
    extra = bytes(extra)
    assert accept("optional-chunk-same", "optional-preserve", extra, "qwb", "qwb") == extra
    for name, payload in (("optional-cap", caps), ("optional-chunk", extra)):
        for target in ("v1", "qwir"):
            reject(name + "-to-" + target, "optional-loss", payload, "qwb", target,
                   ["unsupported/extension"], "--allow-loss")
    retired = bytearray(qwb)
    struct.pack_into("<Q", retired, 80, 9)
    retired = bytes(retired)
    assert accept("retired-id-same", "optional-preserve", retired, "qwb", "qwb") == retired
    reject("retired-id-v1", "canonical-text", retired, "qwb", "v1", ["unsupported/extension"], "--allow-loss")
    reject("retired-id-qwir", "canonical-text", retired, "qwb", "qwir", ["unsupported/extension"], "--allow-loss")

    # Unknown required capabilities/chunks must fail in every direction.
    required_cap = bytearray(qwb)
    struct.pack_into("<I", required_cap, 16, 0x201)
    required_cap = bytes(required_cap)
    for target in ("v1", "qwir", "qwb"):
        reject("required-cap-" + target, "required-reject", required_cap, "qwb", target,
               ["qwir/", "status=13"], "--allow-loss")
    required_chunk = bytearray(extra)
    struct.pack_into("<I", required_chunk, 76, 1)
    required_chunk = bytes(required_chunk)
    for target in ("v1", "qwir", "qwb"):
        reject("required-chunk-" + target, "required-reject", required_chunk, "qwb", target,
               ["qwir/", "status=13"], "--allow-loss")
    reject("unknown-dialect-v1", "unknown-dialect", qwir.replace(b"JsonV1", b"Future"),
           "qwir", "v1", ["qwir/type_mismatch", "status=8", "line=6", "column=13"])
    reject("unknown-dialect-qwb", "unknown-dialect", qwir.replace(b"JsonV1", b"Future"),
           "qwir", "qwb", ["qwir/type_mismatch", "status=8", "line=6", "column=13"])
    reject("future-text-version", "future-version", qwir.replace(b"qwir 0.1", b"qwir 9.0"),
           "qwir", "qwb", ["qwir/version", "status=2", "line=1", "column=6"])
    future_major = bytearray(qwb)
    struct.pack_into("<H", future_major, 8, 1)
    reject("future-binary-major", "future-version", bytes(future_major),
           "qwb", "v1", ["qwir/version", "status=2", "offset=0"])
    reject("future-binary-type", "unknown-dialect", qwb.replace(b"JsonV1", b"Future"),
           "qwb", "v1", ["qwir/unsupported", "status=13", "offset=174"])
    reject("corrupt-v1", "corrupt", b"{", "v1", "qwb", ["json/", "location="])
    reject("truncated-qwb", "corrupt", qwb[:-1], "qwb", "v1", ["qwir/", "offset="])
    before = reject("budget-v1-encode", "limit", v1, "v1", "qwb",
                    ["qwir/budget", "status=4", "building binary output"],
                    "--ir-budget=4096")
    assert before == 1
    # Budget thresholds differ between the Flow-enabled and carrier-only
    # binaries; --flow identifies the linked build tested by this run.
    if flow:
        reject("budget-qwir-decode", "limit", qwir, "qwir", "qwb",
               ["qwir/budget", "status=4", "tokenizing text"], "--ir-budget=2048")
        reject("budget-qwb-decode", "limit", qwb, "qwb", "v1",
               ["qwir/budget", "status=4", "adding object"], "--ir-budget=2048")
    else:
        # The carrier-only text has no Flow dialect module/properties, so its
        # format-work budget thresholds differ from the Flow-enabled build.
        reject("budget-qwir-decode", "limit", qwir, "qwir", "qwb",
               ["qwir/budget", "status=4", "setting property 'payload'"],
               "--ir-budget=4096")
        reject("budget-qwb-decode", "limit", qwb, "qwb", "v1",
               ["qwir/budget", "status=4", "decoding binary bytes"],
               "--ir-budget=2048")
    reject("usage-unknown-format", "usage", v1, "v2", "qwb", ["usage:"])
    reject("usage-zero-budget", "usage", v1, "v1", "qwb", ["usage:"], "--ir-budget=0")
    reject("usage-overflow-budget", "usage", v1, "v1", "qwb", ["usage:"], "--ir-budget=18446744073709551616")

    flow_cells = 0
    if flow:
        obj["future"] = {"text": "Alpha", "runs": [{"text": "Alpha"}]}
        runs = obj["views"]["flow"]["sections"][0]["blocks"][0]["runs"]
        runs[0]["unknown"] = {"text": "Alpha", "opaque": ["\\", "\u03bb", None]}
        raw = (json.dumps(obj, indent=3, ensure_ascii=False) + "\r\n").encode()
        projection = accept("flow-v1-qwir", "editable-upgrade", raw, "v1", "qwir", "--editable-text")
        assert b"org.quirewise.txt:Run@1" in projection and b"org.quirewise.legacy:JsonV1@1" in projection
        assert accept("flow-qwir-v1", "editable-downgrade", projection, "qwir", "v1") == raw
        packed = accept("flow-v1-qwb", "editable-upgrade", raw, "v1", "qwb", "--editable-text")
        assert accept("flow-qwb-v1", "editable-downgrade", packed, "qwb", "v1") == raw
        assert accept("flow-qwb-qwb", "idempotent", packed, "qwb", "qwb") == packed
        reject("flow-qwb-qwir", "downgrade", packed, "qwb", "qwir", ["loss/revision"])
        lossy = accept("flow-qwb-qwir-loss", "downgrade-lossy", packed, "qwb", "qwir", "--allow-loss")
        assert accept("flow-loss-v1", "editable-downgrade", lossy, "qwir", "v1") == raw
        replacement = 'Edited "\u4e2d\u6587"\\end'
        token = json.dumps(replacement, ensure_ascii=False).encode()
        assert projection.count(b'"Alpha"') == 1
        edited = projection.replace(b'"Alpha"', token)
        expected = raw.replace(b'"Alpha"', token, 1)
        rebuilt = accept("flow-edit-qwir-v1", "editable-roundtrip", edited, "qwir", "v1")
        assert rebuilt == expected
        edited_bin = accept("flow-edit-qwir-qwb", "editable-upgrade", edited, "qwir", "qwb")
        assert accept("flow-edit-qwb-v1", "editable-downgrade", edited_bin, "qwb", "v1") == expected
        reject("flow-edit-flags", "only-run-text", projection.replace(b"flags = 0", b"flags = 1", 1),
               "qwir", "v1", ["unsupported/"], "--allow-loss")
        reject("flow-edit-order", "only-run-text", projection.replace(b"order = 0", b"order = 1", 1),
               "qwir", "v1", ["unsupported/"], "--allow-loss")
        reject("flow-edit-source-bytes", "only-run-text",
               projection.replace(b"source_bytes = ", b"source_bytes = 1", 1),
               "qwir", "v1", ["unsupported/"], "--allow-loss")
        reject("flow-edit-id", "only-run-text", projection.replace(b"@run-1", b"@moved"),
               "qwir", "v1", ["unsupported/"], "--allow-loss")
        reject("usage-editable-text-same", "usage", raw, "v1", "v1", ["usage:"], "--editable-text")
        reject("flow-editable-same", "usage", raw, "v1", "v1", ["usage:"], "--editable-text")
        flow_cells = len(cells)

    accepted = [cell for cell in cells if cell["expected"] == "accept"]
    rejected = [cell for cell in cells if cell["expected"] == "reject"]
    assert len(accepted) == (27 if flow else 17), len(accepted)
    assert len(rejected) == (35 if flow else 28), len(rejected)
    for cell in accepted:
        print("ACCEPT %-28s %s -> %s exit=%d bytes=%d sha256=%s" % (
            cell["id"], cell["source"], cell["target"], cell["exit"],
            cell["output_bytes"], cell["output_sha256"][:16]))
    for cell in rejected:
        first = cell["diagnostic"].strip().splitlines()[0] if cell["diagnostic"].strip() else ""
        print("REJECT %-28s %s -> %s exit=%d %s" % (
            cell["id"], cell["source"], cell["target"], cell["exit"], first))
    summary = {
        "schema": 1,
        "tool": {"name": tool.name, "sha256": sha256(tool.read_bytes())},
        "cli_sha256": sha256(cli.read_bytes()),
        "flow_enabled": bool(flow),
        "accepted": len(accepted),
        "rejected": len(rejected),
        "total": len(cells),
        "cells": cells,
    }
    if report_path is not None:
        report_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("migration matrix passed: %d cells (%d accepted, %d rejected, flow=%s)" % (
        len(cells), len(accepted), len(rejected), flow))

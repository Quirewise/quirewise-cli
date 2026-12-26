"""Exercise the optional v1 carrier using the regular CLI as a v1 producer."""
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile

cli, tool = sys.argv[1:]
if not __debug__:
    raise RuntimeError("migration assertions require a non-optimized Python interpreter")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "source.txt"
    source.write_bytes("Alpha\n\n\u4e2d\u6587\n".encode())
    obj = json.loads(subprocess.check_output([cli, "read", source, "--format", "txt", "--json"]))
    obj["future_property"] = {"opaque": "\u03bb", "kept": [None, 1, True]}
    legacy = (json.dumps(obj, ensure_ascii=False, indent=3) + "\r\n").encode()
    serial = 0

    def run(data, origin, target, error=None, dest=None, permit=False, budget=None):
        global serial
        serial += 1
        path = root / ("input-%d" % serial)
        path.write_bytes(data)
        output = root / ("result-%d" % serial) if not dest else (path if dest == "self" else dest)
        previous = output.read_bytes() if output.exists() else None
        args = [tool, origin, target, path, output]
        if permit:
            args.append("--allow-loss")
        if budget is not None:
            args.append("--ir-budget=" + str(budget))
        p = subprocess.run(args, capture_output=True)
        assert path.read_bytes() == data
        assert not list(root.glob("*.qwpart-*"))
        if error:
            assert p.returncode and error in p.stderr, (args, p.returncode, p.stderr)
            assert (output.read_bytes() if output.exists() else None) == previous
            return None
        assert p.returncode == 0 and output.is_file(), (args, p.stderr)
        if permit:
            assert b"loss/" in p.stderr
        return output.read_bytes()

    text = run(legacy, "v1", "qwir")
    binary = run(legacy, "v1", "qwb")
    assert b"org.quirewise.legacy:JsonV1@1" in text and binary[:8] == b"QWIRBIN\0"
    for kind, payload in [("v1", legacy), ("qwir", text), ("qwb", binary)]:
        assert run(payload, kind, kind) == payload
        assert run(payload, kind, "v1") == legacy
    assert run(run(text, "qwir", "qwb"), "qwb", "v1") == legacy
    run(binary, "qwb", "qwir", b"loss/revision")
    converted = run(binary, "qwb", "qwir", permit=True)
    assert run(converted, "qwir", "v1") == legacy
    run(legacy, "v1", "qwb", b"output/", dest="self")
    protected = root / "protected"
    protected.write_bytes(b"keep")
    run(legacy, "v1", "qwir", b"output/", dest=protected)
    run(b"{", "v1", "qwb", b"json/")
    obj["schema_version"] = "2.0"
    run(json.dumps(obj).encode(), "v1", "qwb", b"json/schema_version")
    run(binary[:-1], "qwb", "v1", b"offset=")
    run(legacy, "v1", "qwb", b"status=4", budget=1)
    run(text, "qwir", "qwb", b"status=4", budget=1)
    run(binary, "qwb", "v1", b"status=4", budget=1)
    run(legacy, "v1", "qwb", b"usage:", budget=0)
    run(legacy, "v1", "qwb", b"usage:", budget=2**64)
    caps = bytearray(binary)
    struct.pack_into("<I", caps, 20, 0x200)
    assert run(caps, "qwb", "qwb") == caps
    run(caps, "qwb", "qwir", b"unsupported/", permit=True)
    struct.pack_into("<I", caps, 16, 0x201)
    run(caps, "qwb", "v1", b"status=13")
    # A valid graph can retain retired object IDs. Text would reset them.
    retired = bytearray(binary)
    struct.pack_into("<Q", retired, 80, 9)
    assert run(retired, "qwb", "qwb") == retired
    run(retired, "qwb", "qwir", b"unsupported/", permit=True)
    run(retired, "qwb", "v1", b"unsupported/")
    run(text.replace(b"@legacy", b"@different"), "qwir", "v1", b"unsupported/")
    run(text.replace(b"JsonV1", b"Future"), "qwir", "v1", b"line=")
    run(text.replace(b"qwir 0.1", b"qwir 9.0"), "qwir", "qwb", b"line=")
    run(binary.replace(b"JsonV1", b"Future"), "qwb", "v1", b"offset=")
    run(text.replace(legacy.hex().encode(), b"7b").replace(legacy.hex().upper().encode(), b"7b"),
        "qwir", "v1", b"json/")
    # Append an opaque directory entry after the single graph record.
    assert struct.unpack_from("<I", binary, 32) == (1,)
    extra = bytearray(binary[:72] + bytes(32) + binary[72:] + b"opaque")
    struct.pack_into("<Q", extra, 24, len(extra))
    struct.pack_into("<I", extra, 32, 2)
    struct.pack_into("<Q", extra, 48, 104)
    struct.pack_into("<IIQQQ", extra, 72, 91, 0, len(extra)-6, 6, 123)
    assert run(extra, "qwb", "qwb") == extra
    run(extra, "qwb", "v1", b"unsupported/")
    run(extra, "qwb", "qwir", b"unsupported/", permit=True)
    struct.pack_into("<I", extra, 76, 1)
    run(extra, "qwb", "qwb", b"offset=")
    print("migration cases passed:", serial)

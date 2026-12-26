"""D1 cancellation/allocation fault injection for quirewise-migrate.

The test executable is built with QUIREWISE_MIGRATE_TEST_HOOKS=ON.  Every
failure must preserve the input and an existing destination byte-for-byte,
leave an absent destination absent, and remove its staging file.
"""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile

cli, tool = sys.argv[1:]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def invoke(args, fault=None):
    env = os.environ.copy()
    if fault is None:
        env.pop("QUIREWISE_MIGRATE_TEST_FAIL", None)
    else:
        env["QUIREWISE_MIGRATE_TEST_FAIL"] = fault
    return subprocess.run([tool] + args, env=env, capture_output=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source = root / "source.txt"
    source.write_bytes("Alpha\n\n\u4e2d\u6587\n".encode())
    obj = json.loads(
        subprocess.check_output(
            [cli, "read", str(source), "--format", "txt", "--json"]
        )
    )
    obj["future_property"] = {"opaque": "\u03bb", "kept": [None, 1, True]}
    legacy = (json.dumps(obj, ensure_ascii=False, indent=3) + "\r\n").encode()
    legacy_large_obj = json.loads(legacy)
    legacy_large_obj["future_property"]["blob"] = "x" * 70000
    legacy_large = (
        json.dumps(legacy_large_obj, ensure_ascii=False, separators=(",", ":"))
        + "\n"
    ).encode()

    text_path = root / "base.qwir"
    binary_path = root / "base.qwb"
    base_input = root / "base.json"
    base_input.write_bytes(legacy)
    p = invoke(["v1", "qwir", str(base_input), str(text_path)])
    assert p.returncode == 0, p.stderr
    p = invoke(["v1", "qwb", str(base_input), str(binary_path)])
    assert p.returncode == 0, p.stderr
    text = text_path.read_bytes()
    binary = binary_path.read_bytes()

    # Exercise more than one chunk write and byte-exact recovery.
    large_in = root / "large.json"
    large_text = root / "large.qwir"
    large_back = root / "large.back.json"
    large_in.write_bytes(legacy_large)
    p = invoke(["v1", "qwir", str(large_in), str(large_text)])
    assert p.returncode == 0, p.stderr
    assert large_text.stat().st_size > 131072, large_text.stat().st_size
    p = invoke(["qwir", "v1", str(large_text), str(large_back)])
    assert p.returncode == 0, p.stderr
    assert large_back.read_bytes() == legacy_large
    print("large chunked write/recovery bytes=%d" % large_text.stat().st_size)

    cases = [
        ("v1-qwir", "v1", "qwir", legacy, []),
        ("qwir-qwb", "qwir", "qwb", text, []),
        ("qwb-qwir", "qwb", "qwir", binary, ["--allow-loss"]),
    ]
    faults = [
        ("cancel:read", 8, b"input read was cancelled"),
        ("alloc:read", 1, b"input/read: memory allocation failed"),
        ("cancel:convert", 8, b"conversion was cancelled"),
        ("alloc:convert", 1, b"qwir/"),
        ("cancel:write", 8, b"output/write_cancelled"),
        ("alloc:write", 1, b"output/write_alloc"),
        ("cancel:prepublish", 8, b"output/prepublish_cancelled"),
        ("alloc:prepublish", 1, b"output/prepublish_alloc"),
    ]
    serial = 0
    for case_name, origin, target, payload, extra in cases:
        for fault, expected_exit, marker in faults:
            for existing in (False, True):
                serial += 1
                stem = "%03d-%s-%s-%s" % (
                    serial,
                    case_name,
                    fault.replace(":", "-"),
                    "existing" if existing else "absent",
                )
                input_path = root / (stem + ".in")
                output_path = root / (stem + ".out")
                sentinel = ("protected-%03d-" % serial).encode() + bytes(range(64))
                input_path.write_bytes(payload)
                if existing:
                    output_path.write_bytes(sentinel)
                before_input = input_path.read_bytes()
                before_output = output_path.read_bytes() if existing else None
                before_staging = sorted(
                    p.name for p in root.glob(output_path.name + ".qwpart-*")
                )
                p = invoke(
                    [origin, target, str(input_path), str(output_path)]
                    + extra,
                    fault,
                )
                diagnostic = p.stderr.decode("utf-8", "replace")
                assert p.returncode == expected_exit, (
                    stem,
                    p.returncode,
                    expected_exit,
                    diagnostic,
                )
                assert marker.lower() in p.stderr.lower(), (
                    stem,
                    marker,
                    diagnostic,
                )
                assert input_path.read_bytes() == before_input, stem
                assert digest(input_path.read_bytes()) == digest(before_input)
                if existing:
                    assert output_path.read_bytes() == before_output, stem
                else:
                    assert not output_path.exists(), stem
                assert sorted(
                    p.name for p in root.glob(output_path.name + ".qwpart-*")
                ) == before_staging, stem
                assert not list(root.glob("*.qwpart-*")), stem
            print(
                "fault %-18s on %-8s exit=%d absent+existing preserved"
                % (fault, case_name, expected_exit)
            )

    # A successful run with the hook variable present but without a matching
    # token is unaffected; after failed runs a clean output still succeeds.
    output = root / "after-faults.qwir"
    p = invoke(["v1", "qwir", str(base_input), str(output)], "cancel:not-a-stage")
    assert p.returncode == 0, p.stderr
    back = root / "after-faults.json"
    p = invoke(["qwir", "v1", str(output), str(back)])
    assert p.returncode == 0 and back.read_bytes() == legacy
    print("migration fault cases passed:", serial)

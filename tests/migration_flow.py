"""Verify opt-in Flow projection, constrained edits and byte-preserving downgrade."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

if not __debug__:
    raise RuntimeError("assertions required")
cli, tool = sys.argv[1:]
serial = 0
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)

    def convert(data, origin, target, *opts, error=None):
        global serial
        serial += 1
        src, dst = root / "input", root / str(serial)
        src.write_bytes(data)
        p = subprocess.run([tool, origin, target, src, dst, *opts], capture_output=True)
        assert src.read_bytes() == data and not list(root.glob("*.qwpart-*"))
        if error:
            assert p.returncode != 0 and error in p.stderr and not dst.exists(), p.stderr
            return
        assert p.returncode == 0, p.stderr
        return dst.read_bytes()

    for fmt, source in [("txt", "Alpha\n\nBeta\n"), ("md", "# Alpha\n\n- **Beta** [link](https://example.org)\n  - nested\n")]:
        path = root / ("source." + fmt)
        path.write_bytes(source.encode())
        obj = json.loads(subprocess.check_output([cli, "read", path, "--format", fmt, "--json"]))
        obj["future"] = {"text": "Alpha", "runs": [{"text": "Alpha"}]}
        runs = obj["views"]["flow"]["sections"][0]["blocks"][0]["runs"]
        runs[0]["unknown"] = {"text": "Alpha", "opaque": ["\\", "\u03bb", None]}
        raw = (json.dumps(obj, indent=3, ensure_ascii=False) + "\r\n").encode()
        text = convert(raw, "v1", "qwir", "--editable-text")
        assert b"org.quirewise.txt:Run@1" in text and b"org.quirewise.legacy:JsonV1@1" in text
        assert convert(text, "qwir", "v1") == raw
        binary = convert(raw, "v1", "qwb", "--editable-text")
        assert convert(binary, "qwb", "v1") == raw
        assert convert(binary, "qwb", "qwb") == binary
        convert(binary, "qwb", "qwir", error=b"loss/revision")
        assert convert(convert(binary, "qwb", "qwir", "--allow-loss"), "qwir", "v1") == raw
        assert text.count(b'"Alpha"') == 1
        replacement = 'Edited "\u4e2d\u6587"\\end'
        token = json.dumps(replacement, ensure_ascii=False).encode()
        edited = text.replace(b'"Alpha"', token)
        expected = raw.replace(b'"Alpha"', token, 1)
        assert convert(edited, "qwir", "v1") == expected
        packed = convert(edited, "qwir", "qwb")
        assert convert(packed, "qwb", "v1") == expected
        assert convert(convert(packed, "qwb", "qwir"), "qwir", "v1") == expected
        multi = edited.replace(b'"Beta"', b'"New\\nline"')
        assert multi != edited
        assert convert(multi, "qwir", "v1") == expected.replace(b'"Beta"', b'"New\\u000aline"', 1)
        for key in (b'flags = 0', b'order = 0', b'source_bytes = '):
            changed = text.replace(key, key + b'1', 1)
            assert changed != text
            convert(changed, "qwir", "v1", "--allow-loss", error=b"unsupported/")
        stripped = text[:text.index(b"module txt")] + text[text.index(b"module main"):]
        convert(stripped, "qwir", "v1", "--allow-loss", error=b"unsupported/")
        repeated = raw.replace(b'"Beta"', b'"Alpha"')
        projection = convert(repeated, "v1", "qwir", "--editable-text")
        assert projection.count(b'"Alpha"') == 2
        changed = projection.replace(b'"Alpha"', b'"X"', 1)
        assert convert(changed, "qwir", "v1") == repeated.replace(b'"Alpha"', b'"X"', 1)
        if fmt == "md":
            assert b'level = 2' in text and b'flags = 1' in text
            changed = text.replace(b'https://example.org', b'https://example.net')
            assert changed != text
            convert(changed, "qwir", "v1", "--allow-loss", error=b"unsupported/")
        convert(raw, "v1", "qwir", "--editable-text", "--editable-text", error=b"usage:")
        convert(text.replace(b'@run-1', b'@moved'), "qwir", "v1", "--allow-loss", error=b"unsupported/")
        convert(raw, "v1", "qwb", "--editable-text", "--ir-budget=1", error=b"status=4")
        convert(raw, "v1", "v1", "--editable-text", error=b"usage:")
        convert(text, "qwir", "v1", "--editable-text", error=b"usage:")
        obj["source"]["format"] = "epub"
        convert(json.dumps(obj).encode(), "v1", "qwir", "--editable-text", error=b"unsupported/")
    print("editable Flow cases passed:", serial)

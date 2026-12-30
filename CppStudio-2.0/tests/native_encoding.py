"""Run with the 2.0 extension built. Optional argument: stable encoding_service.py."""
from pathlib import Path
from dataclasses import asdict
import importlib.util
import random
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import cppstudio_native as rust
import encoding_service as active


def reference():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(active.__file__)
    spec = importlib.util.spec_from_file_location("reference_codec", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module._native = None
    return module


def result(engine, data):
    text, info = engine.decode_document(data)
    output = []
    assert engine.encode_document(text, info, data, text) == data
    for codec in ("utf-8", "utf-8-bom", "gbk"):
        try:
            output.append(engine.encode_as(text, engine.target_info(codec, info)))
        except UnicodeEncodeError as exc:
            output.append((exc.start, exc.end, exc.reason))
    return asdict(info), text, output, engine.gbk_outside_report(text)


def main():
    ref = reference()
    assert active._native is rust
    for code in range(65536):
        raw = code.to_bytes(2, "big")
        try:
            expected = raw.decode("gbk")
        except UnicodeDecodeError:
            expected = None
        assert rust.decode_body(raw, "gbk") == expected, hex(code)
        if not 0xd800 <= code <= 0xdfff:
            try:
                encoded = chr(code).encode("gbk")
            except UnicodeEncodeError:
                encoded = None
            assert rust.encode_body(chr(code), "gbk") == encoded, hex(code)
    print("PASS 65536 byte pairs, 63488 Unicode BMP scalar values")
    rng = random.Random(42)
    samples = [b"", b"\r", b"\n", b"\x00", b"\xef\xbb\xbf\xff", b"\xc2",
               b"\xff\xfeX\x00\r\x00\n\x00", b"\xfe\xff\x00X\x00\n"]
    samples.extend(f.read_bytes() for f in (ROOT / "tests/fixtures/encoding").glob("*") if f.is_file())
    samples.extend(rng.randbytes(rng.randrange(0, 110)) for _ in range(2000))
    line = b'// ' + '中🙂'.encode() + '国'.encode('gbk') + b'\r\n'
    samples.extend(b"a" * n + line for n in (16380, 16383, 16384, 16385, 32768))
    for i, data in enumerate(samples):
        assert active.analyze_segments(data) == ref.analyze_segments(data), i
        assert result(active, data) == result(ref, data), i
    print("PASS", len(samples), "segment/metadata/decode/encode comparisons")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "测试 🙂.cpp"
        path.write_bytes(line)
        assert rust.read_bytes(path) == line
        path.unlink()
        try:
            rust.read_bytes(path)
        except OSError:
            pass
        else:
            raise AssertionError("missing file")
    data = line * 12000
    for engine in (ref, active):
        start = time.perf_counter()
        text, info = engine.decode_document(data)
        print(engine.__name__, len(data), "bytes", round((time.perf_counter()-start)*1000, 2), "ms")
        assert text == "// 中🙂国\n" * 12000


if __name__ == "__main__":
    main()

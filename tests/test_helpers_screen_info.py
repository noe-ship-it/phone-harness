"""Tests for screen_info(), image_point(), and tap_image_point() without Quartz (#282).

    python -m unittest tests.test_helpers_screen_info
"""
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("PHONE_HARNESS_TELEMETRY", "0")


def _write_png(path: Path, width: int, height: int) -> None:
    """Write a minimal valid PNG header + IHDR + IEND with the given dimensions."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b""))


class TestScreenInfoWithoutQuartz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.png_path = Path(self.tmp.name) / "capture.png"

    def _patch_send(self, helpers, handler):
        saved = helpers.send
        helpers.send = handler
        self.addCleanup(setattr, helpers, "send", saved)

    def test_screen_info_reads_png_dimensions_without_ocr_or_quartz(self):
        from phone_harness import helpers

        _write_png(self.png_path, 1080, 2340)
        bounds = {"x": 0, "y": 0, "w": 1080, "h": 2340}

        def fake_send(op, **kw):
            if op == "screen.capture":
                return str(self.png_path), bounds
            if op == "focus.probe":
                return (True, "android")
            raise AssertionError(f"unexpected op: {op}")

        self._patch_send(helpers, fake_send)

        with mock.patch.dict(sys.modules, {"phone_harness.ocr": None, "Quartz": None}):
            info = helpers.screen_info()

        self.assertEqual(info, {
            "window": bounds,
            "frontmost": True,
            "img_px": [1080, 2340],
        })

    def test_image_point_and_tap_image_point_scale_from_png_without_quartz(self):
        from phone_harness import helpers

        # 2x Retina-style capture: 800x1600 image mapped onto 400x800 window at (100, 50)
        _write_png(self.png_path, 800, 1600)
        bounds = {"x": 100, "y": 50, "w": 400, "h": 800}
        taps = []

        def fake_send(op, **kw):
            if op == "screen.capture":
                return str(self.png_path), bounds
            if op == "focus.probe":
                return (False, None)
            if op == "input.tap":
                taps.append((kw["x"], kw["y"]))
                return None
            raise AssertionError(f"unexpected op: {op}")

        self._patch_send(helpers, fake_send)

        with mock.patch.dict(sys.modules, {"phone_harness.ocr": None, "Quartz": None}):
            pt = helpers.image_point(400, 800)
            self.assertEqual(pt, (300.0, 450.0))

            res = helpers.tap_image_point(200, 400)
            self.assertEqual(res, {
                "image": {"x": 200, "y": 400},
                "screen": {"x": 200.0, "y": 250.0},
            })
            self.assertEqual(taps, [(200.0, 250.0)])

    def test_non_png_without_quartz_raises_runtime_error(self):
        from phone_harness import helpers

        bad_path = Path(self.tmp.name) / "not-a-png.bin"
        bad_path.write_bytes(b"not a png at all")

        def fake_send(op, **kw):
            if op == "screen.capture":
                return str(bad_path), {"x": 0, "y": 0, "w": 100, "h": 200}
            if op == "focus.probe":
                return (True, None)
            raise AssertionError(f"unexpected op: {op}")

        self._patch_send(helpers, fake_send)

        with mock.patch.dict(sys.modules, {"phone_harness.ocr": None, "Quartz": None}):
            with self.assertRaises(RuntimeError):
                helpers.screen_info()


if __name__ == "__main__":
    unittest.main()

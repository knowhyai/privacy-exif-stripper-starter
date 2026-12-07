from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from rename_preview import plan_names
from strip_metadata import PNG_SIGNATURE, process_image


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def jpeg_segment(marker, payload):
    return bytes([0xFF, marker]) + struct.pack(">H", len(payload) + 2) + payload


class ImageTests(unittest.TestCase):
    def test_jpeg_strips_app_segments_and_preserves_other_bytes(self):
        sample = (ROOT / "samples/with-metadata.jpg").read_bytes()
        baseline, kinds = process_image(sample)
        self.assertEqual(kinds, ["EXIF/GPS"])
        markers = (
            jpeg_segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0sample")
            + jpeg_segment(0xE1, b"http://ns.adobe.com/xmp/extension/\0sample")
            + jpeg_segment(0xED, b"Photoshop 3.0\0sample")
        )
        clean, kinds = process_image(sample[:2] + markers + sample[2:])
        self.assertEqual(kinds, ["XMP", "XMP", "IPTC/Photoshop", "EXIF/GPS"])
        self.assertEqual(clean, baseline)
        self.assertEqual(process_image(clean), (clean, []))

    def test_rejects_marker_only_and_truncated_jpeg(self):
        sample = (ROOT / "samples/with-metadata.jpg").read_bytes()
        for data in (bytes.fromhex("ff d8 ff d9"), sample[:-1], sample[:-2], sample + b"trailing"):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                process_image(data)

    def test_png_strips_all_text_exif_and_timestamp_chunks(self):
        header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 3, 0, 0, 0))
        image_chunks = b"".join((
            png_chunk(b"gAMA", struct.pack(">I", 45455)),
            png_chunk(b"cHRM", struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)),
            png_chunk(b"sRGB", b"\0"),
            png_chunk(b"pHYs", struct.pack(">IIB", 2835, 2835, 1)),
            png_chunk(b"PLTE", b"\xff\0\0"),
            png_chunk(b"tRNS", b"\x80"),
            png_chunk(b"IDAT", zlib.compress(b"\0\0")),
        ))
        text_chunks = b"".join((
            png_chunk(b"tEXt", b"Author\0Example Author"),
            png_chunk(b"tEXt", b"Comment\0Example Comment"),
            png_chunk(b"zTXt", b"Software\0\0" + zlib.compress(b"Example Editor")),
            png_chunk(b"iTXt", b"Description\0\0\0\0\0An example caption"),
            png_chunk(b"eXIf", b"II*\0\x08\0\0\0\0\0\0\0\0\0"),
        ))
        timestamp = png_chunk(b"tIME", struct.pack(">H5B", 2026, 12, 7, 1, 2, 3))
        end = png_chunk(b"IEND", b"")
        original = PNG_SIGNATURE + header + text_chunks + image_chunks + timestamp + end
        stripped, kinds = process_image(original)
        self.assertEqual(
            kinds,
            ["PNG tEXt", "PNG tEXt", "PNG zTXt", "PNG iTXt",
             "EXIF/GPS", "PNG timestamp"],
        )
        self.assertEqual(stripped, PNG_SIGNATURE + header + image_chunks + end)

    def test_cli_reports_and_removes_generic_png_text(self):
        sample = (ROOT / "samples/with-metadata.png").read_bytes()
        text_chunk = png_chunk(b"tEXt", b"Author\0Example Author")
        original = sample[:-12] + text_chunk + sample[-12:]
        with tempfile.TemporaryDirectory() as work:
            image = Path(work) / "input.png"
            image.write_bytes(original)
            clean_dir = Path(work) / "clean"
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/strip_metadata.py"), str(image),
                 "--output-dir", str(clean_dir)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Removed 2 metadata blocks", result.stdout)
            self.assertEqual(image.read_bytes(), original)
            expected, _ = process_image(sample)
            self.assertEqual((clean_dir / image.name).read_bytes(), expected)

    def test_rejects_bad_png_crc_and_invalid_raster(self):
        sample = (ROOT / "samples/with-metadata.png").read_bytes()
        for broken in (sample[:-2], sample[:-1] + b"\0"):
            with self.assertRaises(ValueError):
                process_image(broken)
        header = png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
        for raster in (b"\0", b"\x05\xff", b"\0\xff\xff"):
            with self.subTest(raster=raster), self.assertRaises(ValueError):
                process_image(PNG_SIGNATURE + header + png_chunk(b"IDAT", zlib.compress(raster))
                              + png_chunk(b"IEND", b""))

    def test_in_place_changes_only_valid_file(self):
        with tempfile.TemporaryDirectory() as work:
            valid = Path(work) / "valid.png"
            invalid = Path(work) / "bad.jpg"
            shutil.copyfile(ROOT / "samples/with-metadata.png", valid)
            invalid.write_bytes(bytes.fromhex("ff d8 ff d9"))
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/strip_metadata.py"), "--in-place", str(valid), str(invalid)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertEqual(process_image(valid.read_bytes())[1], [])
            self.assertEqual(invalid.read_bytes(), bytes.fromhex("ff d8 ff d9"))


class RenameTests(unittest.TestCase):
    def test_dry_run(self):
        directory = ROOT / "samples/rename"
        original = sorted(directory.iterdir())
        self.assertEqual(plan_names(directory, re.compile(r"IMG_(\d+)"), r"Photo-\1"), [
            ("IMG_0001.txt", "Photo-0001.txt"), ("IMG_0002.txt", "Photo-0002.txt"),
        ])
        self.assertEqual(sorted(directory.iterdir()), original)

    def test_rejects_collisions_and_path_changes(self):
        directory = ROOT / "samples/rename"
        for replacement in ("fixed", "../outside", ""):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                plan_names(directory, re.compile(".+"), replacement)

    def test_portable_case_matching(self):
        directory = ROOT / "samples/rename"
        self.assertEqual(plan_names(directory, re.compile("IMG"), "img"), [
            ("IMG_0001.txt", "img_0001.txt"), ("IMG_0002.txt", "img_0002.txt"),
        ])
        with self.assertRaisesRegex(ValueError, "filename collision"):
            plan_names(directory, re.compile("IMG_0001"), "img_0002")

#!/usr/bin/env python3
"""Inspect or remove JPEG metadata and all PNG text, EXIF, and timestamp chunks."""

import argparse
import os
import stat
import sys
import tempfile
import zlib
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_METADATA = {
    b"tEXt": "PNG tEXt",
    b"zTXt": "PNG zTXt",
    b"iTXt": "PNG iTXt",
    b"eXIf": "EXIF/GPS",
    b"tIME": "PNG timestamp",
}
SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
PNG_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}


def jpeg_metadata(marker, payload):
    if marker == 0xE1:
        if payload.startswith(b"Exif\x00\x00"):
            return "EXIF/GPS"
        if payload.startswith((b"http://ns.adobe.com/xap/1.0/\x00", b"http://ns.adobe.com/xmp/extension/\x00")):
            return "XMP"
    if marker == 0xED and payload.startswith((b"Photoshop 3.0\x00", b"Adobe_Photoshop2.5:", b"IPTC")):
        return "IPTC/Photoshop"
    return None


def jpeg_scan_end(data, start):
    offset = start
    has_data = False
    while offset < len(data):
        marker_start = data.find(b"\xff", offset)
        if marker_start == -1:
            break
        has_data |= marker_start > offset
        offset = marker_start + 1
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset == len(data):
            break
        marker = data[offset]
        if marker == 0:
            has_data = True
        elif not 0xD0 <= marker <= 0xD7:
            if not has_data:
                raise ValueError("JPEG scan has no image data")
            return marker_start
        offset += 1
    raise ValueError("truncated JPEG scan")


def process_jpeg(data):
    output = [data[:2]]
    removed = []
    offset = 2
    frame_components = set()
    scans = 0
    while offset < len(data):
        start = offset
        if data[offset] != 0xFF:
            raise ValueError("expected a JPEG marker")
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset == len(data):
            raise ValueError("truncated JPEG marker")
        marker = data[offset]
        offset += 1
        if marker == 0xD9:
            if not scans or offset != len(data):
                raise ValueError("JPEG requires image data and an end marker at the end of the file")
            return b"".join(output) + data[start:offset], removed
        if marker == 0x01:
            output.append(data[start:offset])
            continue
        if marker < 0xC0 or 0xD0 <= marker <= 0xD8:
            raise ValueError(f"unexpected JPEG marker FF{marker:02X}")
        size = int.from_bytes(data[offset:offset + 2], "big")
        end = offset + size
        if size < 2 or end > len(data):
            raise ValueError("invalid or truncated JPEG segment")
        payload = data[offset + 2:end]
        if marker in SOF_MARKERS:
            if len(payload) < 6 or not all(
                int.from_bytes(payload[index:index + 2], "big") for index in (1, 3)
            ):
                raise ValueError("invalid JPEG frame dimensions")
            count = payload[5]
            frame_components = set(payload[6::3])
            if not count or len(payload) != 6 + 3 * count or len(frame_components) != count:
                raise ValueError("invalid JPEG frame components")
        if marker == 0xDA:
            if not payload or not payload[0] or len(payload) != 4 + 2 * payload[0]:
                raise ValueError("invalid JPEG scan header")
            components = set(payload[1:-3:2])
            if len(components) != payload[0] or not components <= frame_components:
                raise ValueError("JPEG scan references invalid frame components")
            end = jpeg_scan_end(data, end)
            scans += 1
        kind = jpeg_metadata(marker, payload)
        if kind:
            removed.append(kind)
        else:
            output.append(data[start:end])
        offset = end
    raise ValueError("missing JPEG end marker")


def png_raster_layout(width, height, bits_per_pixel, interlace):
    passes = [(0, 0, 1, 1)]
    if interlace:
        passes = [(0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
                  (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)]
    for x, y, dx, dy in passes:
        if x < width and y < height:
            columns = (width - x + dx - 1) // dx
            rows = (height - y + dy - 1) // dy
            yield rows, 1 + (columns * bits_per_pixel + 7) // 8


class PngRaster:
    def __init__(self, layout):
        self.layout = iter(layout)
        self.rows, self.row_size = next(self.layout, (0, 0))
        self.position = 0
        self.decoder = zlib.decompressobj()

    def add(self, payload):
        try:
            while payload:
                block = self.decoder.decompress(payload, 65536)
                payload = self.decoder.unconsumed_tail
                if self.decoder.unused_data:
                    raise ValueError("extra data after the PNG image stream")
                offset = 0
                while offset < len(block):
                    if not self.rows:
                        raise ValueError("PNG image data exceeds its dimensions")
                    if self.position == 0 and block[offset] > 4:
                        raise ValueError("invalid PNG row filter")
                    length = min(self.row_size - self.position, len(block) - offset)
                    offset += length
                    self.position += length
                    if self.position == self.row_size:
                        self.position = 0
                        self.rows -= 1
                        if self.rows == 0:
                            self.rows, self.row_size = next(self.layout, (0, 0))
        except zlib.error as error:
            raise ValueError(f"invalid PNG compressed image data: {error}") from None

    def finish(self):
        if not self.decoder.eof or self.rows:
            raise ValueError("truncated PNG image data")


def process_png(data):
    output = [PNG_SIGNATURE]
    removed = []
    offset = len(PNG_SIGNATURE)
    idat_seen = False
    idat_closed = False
    palette = False
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        end = offset + 12 + size
        if size > 0x7FFFFFFF or end > len(data):
            raise ValueError("invalid or truncated PNG chunk length")
        kind = data[offset + 4:offset + 8]
        if not all(65 <= byte <= 90 or 97 <= byte <= 122 for byte in kind) or kind[2] & 32:
            raise ValueError("invalid PNG chunk name")
        payload = data[offset + 8:end - 4]
        crc = int.from_bytes(data[end - 4:end], "big")
        if zlib.crc32(payload, zlib.crc32(kind)) != crc:
            raise ValueError(f"bad PNG CRC for {kind.decode('ascii')}")
        if offset == len(PNG_SIGNATURE):
            if kind != b"IHDR" or size != 13:
                raise ValueError("PNG must start with a 13-byte IHDR")
            width = int.from_bytes(payload[:4], "big")
            height = int.from_bytes(payload[4:8], "big")
            depth, color, compression, filtering, interlace = payload[8:]
            if not 0 < width < 2**31 or not 0 < height < 2**31:
                raise ValueError("invalid PNG dimensions")
            if depth not in PNG_DEPTHS.get(color, ()) or compression or filtering or interlace not in (0, 1):
                raise ValueError("unsupported PNG image header")
            raster = PngRaster(png_raster_layout(width, height, depth * PNG_CHANNELS[color], interlace))
        elif kind == b"IHDR":
            raise ValueError("duplicate PNG image header")
        if not kind[0] & 32 and kind not in (b"IHDR", b"PLTE", b"IDAT", b"IEND"):
            raise ValueError(f"unknown critical PNG chunk {kind.decode('ascii')}")
        if kind == b"PLTE":
            if palette or idat_seen or color in (0, 4) or not 0 < size <= 768 or size % 3:
                raise ValueError("invalid PNG palette")
            if color == 3 and size // 3 > 2**depth:
                raise ValueError("PNG palette exceeds its bit depth")
            palette = True
        if kind == b"IDAT":
            if idat_closed or (color == 3 and not palette):
                raise ValueError("invalid PNG image chunk order")
            idat_seen = True
            raster.add(payload)
        elif idat_seen:
            idat_closed = True
        if kind == b"IEND":
            if size or not idat_seen or end != len(data):
                raise ValueError("PNG requires image data and an empty IEND at the end of the file")
            raster.finish()
            return b"".join(output) + data[offset:end], removed
        metadata = PNG_METADATA.get(kind)
        if metadata:
            removed.append(metadata)
        else:
            output.append(data[offset:end])
        offset = end
    raise ValueError("truncated PNG or missing IEND")


def process_image(data):
    if data.startswith(b"\xff\xd8"):
        return process_jpeg(data)
    if data.startswith(PNG_SIGNATURE):
        return process_png(data)
    raise ValueError("expected a JPEG or PNG file signature")


def save_image(target, data, mode, replace):
    descriptor, temporary = tempfile.mkstemp(dir=target.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        if replace:
            os.chmod(temporary, mode)
            os.replace(temporary, target)
        else:
            os.link(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path, help="JPEG or PNG file paths")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--in-place", action="store_true", help="replace each source file")
    action.add_argument("-o", "--output-dir", type=Path, help="write copies with the original filenames")
    args = parser.parse_args()
    try:
        if args.output_dir is not None:
            names = [os.path.normcase(image.name) for image in args.images]
            if len(set(names)) != len(names):
                raise ValueError("output filenames must be distinct")
            if any((args.output_dir / name).exists() for name in names):
                raise ValueError("an output file already exists")
            args.output_dir.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    failed = False
    for image in args.images:
        try:
            if args.in_place and image.is_symlink():
                raise ValueError("in-place mode requires a regular file path")
            file_status = image.stat()
            if not stat.S_ISREG(file_status.st_mode):
                raise ValueError("expected a regular file")
            cleaned, metadata = process_image(image.read_bytes())
            if args.in_place and metadata:
                save_image(image, cleaned, stat.S_IMODE(file_status.st_mode), replace=True)
            if args.output_dir is not None:
                save_image(args.output_dir / image.name, cleaned, None, replace=False)
            verb = "Removed" if args.in_place or args.output_dir is not None else "Found"
            kinds = ", ".join(metadata) if metadata else "none"
            print(f"{image.name}: {verb} {len(metadata)} metadata blocks ({kinds})")
        except (OSError, ValueError) as error:
            failed = True
            print(f"Error: {image}: {error}", file=sys.stderr)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

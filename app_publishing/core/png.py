import struct
from dataclasses import dataclass

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ALPHA_COLOR_TYPES = (4, 6)


class PngError(Exception):
    pass


@dataclass(frozen=True)
class PngInfo:
    width: int
    height: int
    bit_depth: int
    color_type: int
    has_transparency_chunk: bool

    @property
    def has_alpha(self):
        return self.color_type in ALPHA_COLOR_TYPES or self.has_transparency_chunk


def read_png_info(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(PNG_SIGNATURE):
        raise PngError("not a PNG file")
    if data[12:16] != b"IHDR":
        raise PngError("missing IHDR chunk")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    return PngInfo(width, height, bit_depth, color_type, has_transparency_chunk=b"tRNS" in data[:4096])

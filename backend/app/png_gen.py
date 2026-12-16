"""零依赖 PNG 生成器（模拟图片服务使用）。

生成带种子渐变与简单图案的 PNG，避免引入 Pillow 等重依赖，
也避免依赖系统字体（drawtext 在部分平台缺字体）。
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def render_png(path: Path, width: int = 512, height: int = 512, seed: int = 0) -> None:
    """写入 RGB PNG：对角渐变 + 种子决定的色相/条纹。"""
    hue = seed % 360
    stripes = (seed // 360) % 5
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter type 0
        for x in range(width):
            t = (x + y) / (width + height)
            r = int(255 * (0.35 + 0.65 * t) * (0.6 + 0.4 * abs((seed >> 2) % 7 - 3) / 3))
            g = int(255 * (0.25 + 0.5 * t) * (0.6 + 0.4 * abs((seed >> 5) % 5 - 2) / 2))
            b = int(255 * (0.3 + 0.6 * (1 - t)) * (0.6 + 0.4 * abs((seed >> 8) % 9 - 4) / 4))
            if (x // (width // (stripes + 1))) % 2 == 0:
                r, g, b = min(255, r + 30), min(255, g + 30), min(255, b + 30)
            rows += bytes((r & 255, g & 255, b & 255))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)

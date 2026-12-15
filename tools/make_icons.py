"""Regenerate the PWA PNG icons (stdlib only): python tools/make_icons.py"""
import math
import struct
import zlib
from pathlib import Path

BG, RING, HAND = (15, 23, 42), (56, 189, 248), (248, 250, 252)


def png(size, scale, rounded):
    rows = []
    c = size / 2
    r = size * 0.29 * scale
    w = size * 0.0625 * scale
    corner = size * 0.1875
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            px = (*BG, 255)
            if rounded:
                dx, dy = abs(x + 0.5 - c) - (c - corner), abs(y + 0.5 - c) - (c - corner)
                if dx > 0 and dy > 0 and math.hypot(dx, dy) > corner:
                    px = (0, 0, 0, 0)
            d = math.hypot(x + 0.5 - c, y + 0.5 - c)
            if px[3] and abs(d - r) <= w / 2:
                px = (*RING, 255)
            u, v = (x + 0.5 - c) / scale, (y + 0.5 - c) / scale
            hand = (abs(u) <= size * 0.03 and -size * 0.195 <= v <= 0) or (
                0 <= u <= size * 0.14 and abs(v - u * 0.6) <= size * 0.03
            )
            if px[3] and hand:
                px = (*HAND, 255)
            row += bytes(px)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


out = Path(__file__).resolve().parent.parent / "src/cronbot/dashboard/icons"
out.mkdir(parents=True, exist_ok=True)
(out / "icon-192.png").write_bytes(png(192, 1.0, True))
(out / "icon-512.png").write_bytes(png(512, 1.0, True))
(out / "maskable-512.png").write_bytes(png(512, 0.7, False))
print("icons written to", out)

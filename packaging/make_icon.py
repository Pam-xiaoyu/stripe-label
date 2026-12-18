"""生成程序图标 ``src/stripe_label/assets/icon.ico``（深色圆底 + 一条亮带和绿色中心线 + 一个黄色控制点）。

    python packaging/make_icon.py

只用 numpy 和 OpenCV，画在 4 倍大小的画布上再缩小，得到抗锯齿的边缘。
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "stripe_label" / "assets" / "icon.ico"

BG = (30, 30, 30, 255)            # #1e1e1e（BGR）
BAND = (236, 240, 245, 210)      # 条纹亮带（半透明）
LINE = (176, 201, 78, 255)       # #4ec9b0 标注线
PIN = (102, 216, 255, 255)       # #ffd866 控制点


def render(size: int) -> bytes:
    s = size * 4
    img = np.zeros((s, s, 4), np.uint8)
    cv2.circle(img, (s // 2, s // 2), int(s * 0.47), BG, -1, cv2.LINE_AA)
    xs = np.arange(s)
    ys = (s * 0.56 + s * 0.10 * np.sin(xs / s * 2.0 * np.pi * 1.1)).astype(np.int32)
    pts = np.stack([xs, ys], axis=1).reshape(-1, 1, 2)
    cv2.polylines(img, [pts], False, BAND, max(1, int(s * 0.11)), cv2.LINE_AA)
    cv2.polylines(img, [pts], False, LINE, max(1, int(s * 0.034)), cv2.LINE_AA)
    x0 = int(s * 0.70)
    cv2.circle(img, (x0, int(ys[x0])), max(1, int(s * 0.055)), PIN, -1, cv2.LINE_AA)
    small = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", small)
    assert ok
    return buf.tobytes()


def main() -> int:
    sizes = (16, 24, 32, 48, 64, 128, 256)
    pngs = [render(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries, data = b"", b""
    for s, png in zip(sizes, pngs):
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        data += png
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(header + entries + data)
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes) with sizes {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

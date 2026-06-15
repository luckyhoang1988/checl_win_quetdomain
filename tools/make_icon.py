"""Sinh icon app (assets/checkwin.ico) — khiên + dấu check, tông xanh dark theme.

Chạy 1 lần khi cần đổi icon: .venv\\Scripts\\python tools\\make_icon.py
Cần Pillow (requirements-build.txt). File .ico được commit, build không cần chạy lại.
"""
from pathlib import Path

from PIL import Image, ImageDraw

BLUE = (45, 125, 210)       # #2d7dd2 — hợp dark theme của app
BLUE_DARK = (30, 90, 160)
WHITE = (245, 248, 252)

SIZES = [16, 24, 32, 48, 64, 128, 256]
BASE = 256  # vẽ ở 256 rồi thu nhỏ — nét hơn vẽ từng size


def draw_shield(d: ImageDraw.ImageDraw, s: int):
    # Thân khiên: nửa trên chữ nhật bo, nửa dưới thu nhọn về đáy
    w = s
    top, side, mid, bottom = 0.08 * w, 0.12 * w, 0.55 * w, 0.95 * w
    shield = [
        (0.5 * w, top),          # đỉnh giữa
        (w - side, 0.20 * w),    # vai phải
        (w - side, mid),
        (0.5 * w, bottom),       # mũi khiên
        (side, mid),
        (side, 0.20 * w),        # vai trái
    ]
    d.polygon(shield, fill=BLUE, outline=BLUE_DARK, width=max(1, w // 32))
    # Dấu check
    stroke = max(2, w // 9)
    d.line(
        [(0.30 * w, 0.48 * w), (0.45 * w, 0.64 * w), (0.72 * w, 0.30 * w)],
        fill=WHITE, width=stroke, joint="curve",
    )


def main():
    base = Image.new("RGBA", (BASE, BASE), (0, 0, 0, 0))
    draw_shield(ImageDraw.Draw(base), BASE)

    out = Path(__file__).resolve().parents[1] / "assets" / "checkwin.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    base.save(out, format="ICO", sizes=[(n, n) for n in SIZES])
    # ASCII-only: console Windows mặc định cp1252 không in được tiếng Việt
    print(f"Wrote {out} ({out.stat().st_size} bytes, sizes={SIZES})")


if __name__ == "__main__":
    main()

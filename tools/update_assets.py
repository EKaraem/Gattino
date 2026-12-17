#!/usr/bin/env python3
"""One-shot asset updates for Gattino: star, yellow MEOW, new pose frames, BG clean."""

from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SPRITES = ROOT / "sprites"
STAR_SRC = Path(
    r"C:\Users\enas.karaem\.cursor\projects\d-HITACHI\assets\star_sticker.jpg"
)

YELLOW = (255, 220, 40)
YELLOW_OUTLINE = (200, 150, 10)
WHITE = (255, 255, 255)

PALETTES = {
    "orange": {
        "fur": (220, 120, 40),
        "fur2": (180, 90, 30),
        "fur3": (240, 160, 80),
        "stripe": (150, 70, 20),
        "bib": (250, 245, 235),
        "eye": (80, 180, 70),
        "nose": (240, 140, 150),
        "outline": (60, 35, 20),
        "paw": (250, 245, 235),
        "inner_ear": (240, 160, 160),
    },
    "black": {
        "fur": (25, 25, 28),
        "fur2": (45, 45, 50),
        "fur3": (70, 70, 75),
        "stripe": (15, 15, 18),
        "bib": (245, 245, 245),
        "eye": (180, 210, 60),
        "nose": (200, 120, 130),
        "outline": (5, 5, 8),
        "paw": (35, 35, 40),
        "inner_ear": (90, 60, 70),
    },
}


def _near_black(r: int, g: int, b: int) -> bool:
    return r <= 45 and g <= 45 and b <= 45 and max(r, g, b) - min(r, g, b) <= 18


def _near_white(r: int, g: int, b: int, thr: int = 245) -> bool:
    return r >= thr and g >= thr and b >= thr


def recolor_meow_text(path: Path) -> None:
    """Turn near-black MEOW letters inside the white bubble into yellow."""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    px = img.load()

    # Seed bubble: bright white-ish blobs in upper half, not edge-connected bg only
    bubble = bytearray(w * h)
    q: list[tuple[int, int]] = []
    for y in range(0, int(h * 0.55)):
        for x in range(w):
            r, g, b = px[x, y]
            # interior of speech bubble is near-white but not pure canvas edge flood
            if r >= 248 and g >= 248 and b >= 248:
                # likely bubble or bg — mark candidates that have a dark neighbor (letter)
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and _near_black(*px[nx, ny]):
                        i = y * w + x
                        if not bubble[i]:
                            bubble[i] = 1
                            q.append((x, y))
                        break

    # Grow bubble region through near-white
    qi = 0
    while qi < len(q):
        x, y = q[qi]
        qi += 1
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if not (0 <= nx < w and 0 <= ny < h):
                continue
            i = ny * w + nx
            if bubble[i]:
                continue
            r, g, b = px[nx, ny]
            if r >= 235 and g >= 235 and b >= 235:
                bubble[i] = 1
                q.append((nx, ny))

    # Recolor near-black pixels adjacent to bubble white (letters)
    changed = 0
    for y in range(h):
        for x in range(w):
            if not _near_black(*px[x, y]):
                continue
            # Must touch bubble white
            touch = False
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1), (x - 1, y - 1), (x + 1, y + 1)):
                if 0 <= nx < w and 0 <= ny < h and bubble[ny * w + nx]:
                    touch = True
                    break
            if not touch:
                continue
            # Avoid recoloring cat outline: letters sit in upper portion and are small clusters
            if y > int(h * 0.58):
                continue
            px[x, y] = YELLOW
            changed += 1

    # Soft outline on yellow for readability (darken yellow-adjacent near-black leftovers)
    if changed < 80:
        # Fallback: upper-left quadrant dark-on-white → yellow
        for y in range(int(h * 0.08), int(h * 0.42)):
            for x in range(int(w * 0.05), int(w * 0.55)):
                r, g, b = px[x, y]
                if not _near_black(r, g, b):
                    continue
                neigh_w = 0
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and _near_white(*px[nx, ny], 240):
                        neigh_w += 1
                if neigh_w >= 2:
                    px[x, y] = YELLOW
                    changed += 1

    img.save(path, quality=95)
    print(f"  meow yellow: {path.relative_to(ROOT)} ({changed} px)")


def whiten_muddy_background(path: Path) -> None:
    """Edge-flood muddy/parchment backgrounds to pure white; keep dark fur."""
    img = Image.open(path).convert("RGB")
    w, h = img.size
    px = img.load()
    mark = bytearray(w * h)
    q: list[tuple[int, int]] = []

    def is_bg(r: int, g: int, b: int) -> bool:
        # Protect dark fur / eyes / outlines
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        if lum < 140:
            return False
        # Near-white
        if r >= 230 and g >= 230 and b >= 230:
            return True
        # Muddy tan / gray / parchment (low-mid saturation, mid-high lum)
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / max(1, mx)
        if lum >= 150 and sat <= 0.35:
            return True
        if lum >= 165 and sat <= 0.45 and b < r and b < g:
            return True  # brownish
        return False

    def seed(x: int, y: int) -> None:
        i = y * w + x
        if mark[i]:
            return
        if is_bg(*px[x, y]):
            mark[i] = 1
            q.append((x, y))

    for x in range(w):
        seed(x, 0)
        seed(x, h - 1)
    for y in range(h):
        seed(0, y)
        seed(w - 1, y)

    qi = 0
    while qi < len(q):
        x, y = q[qi]
        qi += 1
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if mark[i]:
                    continue
                if is_bg(*px[nx, ny]):
                    mark[i] = 1
                    q.append((nx, ny))

    n = sum(1 for v in mark if v)
    if n == 0:
        return
    for y in range(h):
        for x in range(w):
            if mark[y * w + x]:
                px[x, y] = WHITE
    img.save(path, quality=95)
    print(f"  whitened: {path.relative_to(ROOT)} ({n} px)")


def install_star() -> None:
    out_dir = SPRITES / "star"
    out_dir.mkdir(parents=True, exist_ok=True)
    src = STAR_SRC
    if not src.exists():
        # Procedural fallback
        img = Image.new("RGB", (256, 256), WHITE)
        draw = ImageDraw.Draw(img)
        cx, cy, r = 128, 128, 90
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = r if i % 2 == 0 else r * 0.42
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        draw.polygon(pts, fill=(255, 200, 40), outline=(160, 100, 20))
        img.save(out_dir / "star_01.jpg", quality=95)
        print("  star: procedural fallback")
        return

    im = Image.open(src).convert("RGB")
    # Ensure white bg
    w, h = im.size
    px = im.load()
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r >= 240 and g >= 240 and b >= 240:
                px[x, y] = WHITE
    im = im.resize((512, 512), Image.Resampling.NEAREST)
    im.save(out_dir / "star_01.jpg", quality=95)
    # Remove old door from UI usage (keep file but we stop referencing it)
    print(f"  star installed → {out_dir / 'star_01.jpg'}")


# ---------------------------------------------------------------------------
# Procedural pixel cats for new states
# ---------------------------------------------------------------------------

def _blank(size: int = 512) -> Image.Image:
    return Image.new("RGB", (size, size), WHITE)


def _disk(draw: ImageDraw.ImageDraw, xy, r, fill, outline=None):
    x, y = xy
    draw.ellipse([x - r, y - r, x + r, y + r], fill=fill, outline=outline)


def _draw_sit_body(draw, pal, cx, cy, scale=1.0, mouth_open=False, look=(0, -1), paw_lick=False, yawn=False, bat=False):
    s = scale
    o = pal["outline"]
    # body
    _disk(draw, (cx, cy + int(40 * s)), int(90 * s), pal["fur"], o)
    # head
    hx, hy = cx + int(look[0] * 8 * s), cy - int(70 * s) + int(look[1] * 10 * s)
    _disk(draw, (hx, hy), int(55 * s), pal["fur"], o)
    # ears
    ear_dx = int(28 * s)
    for side in (-1, 1):
        ex = hx + side * ear_dx
        ey = hy - int(48 * s)
        draw.polygon(
            [(ex, ey - int(22 * s)), (ex - int(16 * s), ey + int(10 * s)), (ex + int(16 * s), ey + int(10 * s))],
            fill=pal["fur"],
            outline=o,
        )
        draw.polygon(
            [(ex, ey - int(10 * s)), (ex - int(8 * s), ey + int(6 * s)), (ex + int(8 * s), ey + int(6 * s))],
            fill=pal["inner_ear"],
        )
    # eyes
    ey = hy - int(5 * s) + int(look[1] * 4)
    for side in (-1, 1):
        ex = hx + side * int(18 * s) + int(look[0] * 4)
        if yawn:
            draw.line([(ex - 8, ey), (ex + 8, ey)], fill=o, width=max(2, int(3 * s)))
        else:
            _disk(draw, (ex, ey), int(9 * s), pal["eye"], o)
            _disk(draw, (ex + int(look[0] * 2), ey + int(look[1] * 2)), int(4 * s), (10, 10, 10))
    # nose
    _disk(draw, (hx, hy + int(12 * s)), int(5 * s), pal["nose"], o)
    # mouth
    my = hy + int(28 * s)
    if yawn:
        draw.ellipse([hx - 18, my - 8, hx + 18, my + 28], fill=(40, 20, 30), outline=o)
        draw.ellipse([hx - 10, my + 8, hx + 10, my + 22], fill=(230, 120, 140))
    elif mouth_open:
        draw.ellipse([hx - 14, my - 4, hx + 14, my + 18], fill=(40, 20, 30), outline=o)
        draw.ellipse([hx - 8, my + 4, hx + 8, my + 14], fill=(230, 120, 140))
    else:
        draw.arc([hx - 12, my - 4, hx + 12, my + 10], 20, 160, fill=o, width=2)
    # bib
    _disk(draw, (cx, cy + int(10 * s)), int(28 * s), pal["bib"])
    # tail
    tx0, ty0 = cx + int(70 * s), cy + int(30 * s)
    for i in range(6):
        _disk(draw, (tx0 + int(i * 12 * s), ty0 - int(i * 8 * s)), int(12 * s), pal["fur"] if i % 2 == 0 else pal["stripe"], o)
    # paws
    if paw_lick:
        _disk(draw, (cx - int(20 * s), cy + int(50 * s)), int(18 * s), pal["paw"], o)
        # raised paw to mouth
        _disk(draw, (hx - int(10 * s), hy + int(20 * s)), int(16 * s), pal["paw"], o)
        draw.line([(hx - 10, hy + 20), (cx - 20, cy + 40)], fill=pal["fur2"], width=max(4, int(8 * s)))
    elif bat:
        _disk(draw, (cx + int(50 * s), cy + int(10 * s)), int(18 * s), pal["paw"], o)
        _disk(draw, (cx - int(35 * s), cy + int(70 * s)), int(16 * s), pal["paw"], o)
        _disk(draw, (cx + int(10 * s), cy + int(75 * s)), int(16 * s), pal["paw"], o)
    else:
        _disk(draw, (cx - int(35 * s), cy + int(95 * s)), int(18 * s), pal["paw"], o)
        _disk(draw, (cx + int(25 * s), cy + int(95 * s)), int(18 * s), pal["paw"], o)


def _draw_side_walk(draw, pal, cx, cy, frame: int, airborne=False, crouch=False):
    o = pal["outline"]
    body_y = cy + (12 if crouch else 0) - (30 if airborne else 0)
    draw.ellipse([cx - 70, body_y - 35, cx + 80, body_y + 45], fill=pal["fur"], outline=o)
    # head
    hx, hy = cx + 75, body_y - 25
    _disk(draw, (hx, hy), 42, pal["fur"], o)
    draw.polygon([(hx + 10, hy - 50), (hx - 5, hy - 20), (hx + 30, hy - 20)], fill=pal["fur"], outline=o)
    draw.polygon([(hx + 35, hy - 45), (hx + 20, hy - 18), (hx + 50, hy - 18)], fill=pal["fur"], outline=o)
    _disk(draw, (hx + 12, hy - 5), 8, pal["eye"], o)
    _disk(draw, (hx + 14, hy - 5), 3, (10, 10, 10))
    _disk(draw, (hx + 18, hy + 8), 4, pal["nose"])
    # legs alternating
    phase = frame % 2
    legs = [
        (cx - 40, body_y + 40, phase == 0),
        (cx - 5, body_y + 40, phase == 1),
        (cx + 30, body_y + 40, phase == 0),
        (cx + 55, body_y + 35, phase == 1),
    ]
    for lx, ly, up in legs:
        ly2 = ly - (18 if up and not airborne else 0) - (10 if airborne else 0)
        draw.rectangle([lx - 8, ly2 - 25, lx + 8, ly2 + 20], fill=pal["fur2"], outline=o)
        _disk(draw, (lx, ly2 + 18), 10, pal["paw"], o)
    # tail
    for i in range(5):
        _disk(draw, (cx - 80 - i * 10, body_y - 10 - i * 6), 10, pal["fur"] if i % 2 else pal["stripe"], o)


def make_frames(pack: str, state: str, n: int) -> list[Image.Image]:
    pal = PALETTES[pack]
    frames: list[Image.Image] = []

    for i in range(n):
        img = _blank(512)
        draw = ImageDraw.Draw(img)
        cx, cy = 256, 270
        t = i / max(1, n - 1)

        if state == "clean":
            _draw_sit_body(draw, pal, cx, cy, paw_lick=True, look=(0, -1 if i % 2 else 0))
            if i >= 2:
                _disk(draw, (cx - 15, cy - 80), 14, pal["paw"], pal["outline"])
        elif state == "yawn":
            if i == 0:
                _draw_sit_body(draw, pal, cx, cy, yawn=False, mouth_open=False, look=(0, -1))
            elif i < n - 1:
                _draw_sit_body(draw, pal, cx, cy, yawn=True, mouth_open=True, look=(0, -1))
            else:
                _draw_sit_body(draw, pal, cx, cy, yawn=False, mouth_open=True, look=(0, 0))
        elif state == "look_up":
            look = (0, -2) if i > 0 else (0, -1)
            _draw_sit_body(draw, pal, cx, cy - int(10 * t), look=look)
        elif state == "jump":
            if i == 0:
                _draw_side_walk(draw, pal, cx, cy + 20, 0, crouch=True)
            elif i == 1:
                _draw_side_walk(draw, pal, cx, cy - 40, 1, airborne=True)
            elif i == 2:
                _draw_side_walk(draw, pal, cx + 10, cy - 90, 0, airborne=True)
            else:
                _draw_side_walk(draw, pal, cx + 5, cy - 10, 1, airborne=False)
        elif state == "play":
            if i == 0:
                _draw_sit_body(draw, pal, cx, cy + 15, look=(1, 0))
            elif i == 1:
                _draw_side_walk(draw, pal, cx, cy + 10, 0, crouch=True)
            elif i == 2:
                _draw_side_walk(draw, pal, cx + 30, cy - 50, 1, airborne=True)
            else:
                _draw_sit_body(draw, pal, cx + 20, cy, bat=True, look=(1, 0))
        elif state == "play_together":
            _draw_sit_body(
                draw,
                pal,
                cx - 20 + i * 8,
                cy,
                bat=(i > 0),
                look=(1, -0.5),
                mouth_open=(i == 1),
            )
        else:
            _draw_sit_body(draw, pal, cx, cy)

        frames.append(img)
    return frames


def save_state_frames(pack: str, state: str, n: int) -> None:
    if pack == "orange":
        folder = SPRITES / state
    else:
        folder = SPRITES / "black" / state
    folder.mkdir(parents=True, exist_ok=True)
    frames = make_frames(pack, state, n)
    for i, im in enumerate(frames, start=1):
        path = folder / f"{state}_{i:02d}.jpg"
        im.save(path, quality=95)
        print(f"  wrote {path.relative_to(ROOT)}")


def main() -> None:
    print("== star ==")
    install_star()

    print("== meow yellow ==")
    for pack_path in [SPRITES / "meow", SPRITES / "black" / "meow"]:
        for name in ("meow_02.jpg", "meow_03.jpg"):
            p = pack_path / name
            if p.exists():
                recolor_meow_text(p)

    print("== whiten black backgrounds ==")
    black_root = SPRITES / "black"
    if black_root.exists():
        for p in sorted(black_root.rglob("*.jpg")):
            whiten_muddy_background(p)

    print("== new states ==")
    specs = {
        "clean": 4,
        "yawn": 3,
        "look_up": 3,
        "jump": 4,
        "play": 4,
        "play_together": 3,
    }
    for pack in ("orange", "black"):
        for state, n in specs.items():
            save_state_frames(pack, state, n)

    print("done.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""
Gattino — always-on-top Windows desktop pets (orange tabby + optional black cat).

Uses tkinter (stdlib) + Pillow for white→chroma-key transparency.
Transparent / empty pixels click through; the cat itself receives clicks.
Optional pynput global mouse listener detects double-clicks anywhere above a cat (reach / wake).
Orange starts on launch; click/double-click the golden star to summon the black cat.
Right-click a cat to quit. Cats hop between monitors only when they reach a screen edge.
"""

from __future__ import annotations

import json
import math
import random
import sys
import threading
import time
from collections import deque
from pathlib import Path

try:
    from PIL import Image, ImageTk
except ImportError:
    print("Pillow is required. Run: pip install -r requirements.txt")
    sys.exit(1)

import tkinter as tk

try:
    from pynput import mouse as pynput_mouse
except ImportError:
    pynput_mouse = None  # type: ignore

# ---------------------------------------------------------------------------
# Paths & display
# ---------------------------------------------------------------------------

def _bundle_root() -> Path:
    """Asset root: PyInstaller extract dir when frozen, else this script's folder."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def _writable_root() -> Path:
    """Writable root for frame cache (next to the .exe when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = _bundle_root()
SPRITES_DIR = ROOT / "sprites"
SPRITES_JSON = ROOT / "sprites.json"
CACHE_DIR = _writable_root() / ".cache" / "frames"

DISPLAY_SIZE = 96  # one size for all cat states (sit/walk/sleep/pet/meow/reach/wake/…)
STAR_SIZE = 56  # px tall/wide for bottom-left golden star sticker
STAR_PATH = SPRITES_DIR / "star" / "star_01.jpg"
TELEPORT_SOUND = SPRITES_DIR / "sound" / "dbz_teleport.mp3"
CHROMA = (1, 0, 1)  # near-black magenta; unlikely in cat art
CHROMA_HEX = "#010001"
MAGENTA_KEY = (255, 0, 255)  # optional sprite backdrop for clean keying
WHITE_THRESHOLD = 245  # RGB channels all >= this → background candidate
CACHE_TAG = "v19"  # bump when preprocessing / sprite pack changes
# Seal 1–2px outline gaps so white bib/muzzle stay enclosed (not edge-flooded)
BODY_CLOSE_PASSES = 2
# Fringe cleanup: dilate keyed background into near-white outside the body
FRINGE_THRESHOLD = 230  # slightly looser than WHITE_THRESHOLD for edge mop-up
FRINGE_DILATE_PASSES = 2
# Peel near-white stuck in outline notches (protected by morph-close) at chroma edge
PERIMETER_PEEL_PASSES = 2

# Facing may flip during walk/chase only; locked for these until the action ends.
FACING_LOCKED_STATES = frozenset({
    "sleep", "wake", "pet", "meow", "reach", "cling", "fall",
    "clean", "yawn", "look_up", "jump", "play", "play_together",
})
AIRBORNE_STATES = frozenset({"cling", "fall", "jump"})
ONESHOT_IDLE_STATES = frozenset({
    "pet", "reach", "meow", "sleep", "wake", "cling", "fall",
    "clean", "yawn", "look_up", "jump", "play", "play_together",
})

# Drag → cling / fall (continuous slide while clinging, then freefall)
TOP_CLING_FRAC = 0.20  # release in top 20% of work area → cling-slide then fall
FLOOR_SNAP_EPS = 6.0  # px: treat as on-floor if within this of floor Y
DRAG_THRESHOLD_PX = 6.0  # move this far before press counts as a drag
CLING_SLIDE_SPEED = 0.85  # px/tick while clinging (~50 px/s slow hold-and-slide)
FALL_SPEED = 3.6  # px/tick after cling_05 / mid-air drop (~215 px/s freefall)
CLING_SLIDE_FRAC = 0.78  # most of drop: cling hold + release; rest freefall
# cling_01 hold for this fraction of cling-slide progress; then 02…05 split the rest
CLING_HOLD_FRAC = 0.80
# Cumulative ends for frames 0…4 (progress < end[i] → show frame i).
# Frame 0 must own [0, CLING_HOLD_FRAC) — do not shift this by +1.
CLING_FRAME_ENDS = (0.80, 0.85, 0.90, 0.95, 1.00)

# Claw scratch marks left while holding/sliding (short-lived, click-through)
CLAW_MARK_INTERVAL_PX = 26  # spawn along path every N px of descent
CLAW_MARK_SIZE = 18
CLAW_MARK_FADE_MS = 1500
CLAW_MARK_FADE_STEPS = 8

# Dragon Ball–style instant-transmission vanish (3-phase vertical line silhouette)
VANISH_LINE = (0, 0, 0)  # solid black, 1px vertical strokes
VANISH_PAD = 8  # px above/below so line tips can poke past silhouette
VANISH_PHASE_FRAMES = (4, 5, 5)  # phasing → ghost → dissipate
VANISH_STEP_MS = 45  # 14 × 45 ≈ 0.63s total

FOLLOW_DISTANCE = 48  # while chasing: start walking when cursor farther than this
ARRIVE_DISTANCE = 28  # stop walking when this close
WALK_SPEED = 3.2  # px per tick (~60 Hz → ~190 px/s)

# Intermittent chase: sit ignoring mouse, then chase bursts (more readable follow)
CHASE_IDLE_MIN_S = 6.0
CHASE_IDLE_MAX_S = 16.0
CHASE_BURST_MIN_S = 5.0
CHASE_BURST_MAX_S = 11.0
CHASE_NEAR_RADIUS = 200  # big mouse motion nearby can trigger chase early
CHASE_MOTION_PX = 55

# Random wander along the floor
WANDER_IDLE_MIN_S = 10.0
WANDER_IDLE_MAX_S = 22.0
WANDER_ARRIVE = 10.0

NAP_IDLE_MIN_S = 22.0
NAP_IDLE_MAX_S = 48.0
MEOW_MIN_S = 18.0
MEOW_MAX_S = 45.0

# Occasional idle animations
CLEAN_MIN_S = 14.0
CLEAN_MAX_S = 32.0
YAWN_MIN_S = 16.0
YAWN_MAX_S = 40.0
LOOK_UP_MIN_S = 12.0
LOOK_UP_MAX_S = 28.0
JUMP_MIN_S = 22.0
JUMP_MAX_S = 48.0
PLAY_MIN_S = 18.0
PLAY_MAX_S = 42.0
PLAY_TOGETHER_MIN_S = 20.0
PLAY_TOGETHER_MAX_S = 50.0
# Cross-monitor hop only when the cat reaches the left/right work-area edge
EDGE_HOP_PX = 28
EDGE_HOP_COOLDOWN_S = 8.0
# When multi-monitor, fraction of wanders that aim at a horizontal edge
WANDER_EDGE_BIAS = 0.45

# On-screen jump arc / play pounce (position motion while oneshot frames play)
JUMP_ARC_HEIGHT_PX = 42.0
JUMP_ARC_FORWARD_PX = 18.0
PLAY_POUNCE_FORWARD_PX = 56.0
PLAY_POUNCE_HEIGHT_PX = 22.0

DOUBLE_CLICK_MS = 350
TICK_MS = 16  # ~60 FPS movement / schedule loop


# ---------------------------------------------------------------------------
# Windows helpers
# ---------------------------------------------------------------------------

def get_work_area() -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) of the primary monitor work area."""
    monitors = get_monitor_work_areas()
    if monitors:
        return monitors[0]
    root = tk.Tk()
    root.withdraw()
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    root.destroy()
    return 0, 0, w, h


def get_monitor_work_areas() -> list[tuple[int, int, int, int]]:
    """
    Return work-area rects for each monitor: (left, top, right, bottom).
    Primary first when detectable; empty list if enumeration fails.
    Uses Win32 EnumDisplayMonitors + GetMonitorInfoW (rcWork = usable floor).
    """
    if sys.platform != "win32":
        return []

    import ctypes
    from ctypes import wintypes

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    MonitorEnumProc = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(RECT),
        wintypes.LPARAM,
    )

    found: list[tuple[tuple[int, int, int, int], bool]] = []

    def _cb(hmon, _hdc, _lprect, _lparam):  # type: ignore[no-untyped-def]
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r = info.rcWork
            primary = bool(info.dwFlags & 1)  # MONITORINFOF_PRIMARY
            found.append(
                (
                    (int(r.left), int(r.top), int(r.right), int(r.bottom)),
                    primary,
                )
            )
        return 1

    # Keep a strong reference — EnumDisplayMonitors can fail if the callback is GC'd.
    _enum_cb = MonitorEnumProc(_cb)
    try:
        ok = user32.EnumDisplayMonitors(None, None, _enum_cb, 0)
        if not ok and not found:
            found.clear()
    except Exception:
        found.clear()

    if not found:
        # Fallback: primary work area only (SPI_GETWORKAREA)
        rect = RECT()
        if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return [
                (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            ]
        return []

    found.sort(key=lambda t: (not t[1], t[0][0], t[0][1]))
    return [r for r, _primary in found]


def pick_adjacent_monitor(
    current: tuple[int, int, int, int],
    monitors: list[tuple[int, int, int, int]],
    direction: int | None = None,
    *,
    require_side: bool = False,
) -> tuple[int, int, int, int] | None:
    """
    Pick another monitor's work area.
    direction: -1 prefer left of current, +1 prefer right, None = any other.
    require_side: if True with a direction, only return a monitor on that side
    (no random fallback) — used for edge-walk hops.
    Returns None if no suitable monitor exists.
    """
    others = [m for m in monitors if m != current]
    if not others:
        # Current rect may be stale after a refresh — match by overlap / nearest
        cx = (current[0] + current[2]) / 2
        cy = (current[1] + current[3]) / 2
        others = [
            m
            for m in monitors
            if not (m[0] <= cx < m[2] and m[1] <= cy < m[3])
        ]
    if not others:
        return None

    left, _top, right, _bottom = current
    if direction is not None and direction < 0:
        left_of = [
            m for m in others if m[2] <= left + 32 or (m[0] + m[2]) / 2 < left
        ]
        if left_of:
            # Closest neighbor to the left (largest right edge among left monitors)
            return max(left_of, key=lambda m: m[2])
        if require_side:
            return None
    if direction is not None and direction > 0:
        right_of = [
            m for m in others if m[0] >= right - 32 or (m[0] + m[2]) / 2 > right
        ]
        if right_of:
            return min(right_of, key=lambda m: m[0])
        if require_side:
            return None
    return random.choice(others)


def _hwnd_for_tk(widget: tk.Misc) -> int:
    """Resolve the Win32 HWND for a Tk window (handles wrapper parent)."""
    import ctypes

    wid = int(widget.winfo_id())
    parent = ctypes.windll.user32.GetParent(wid)
    return parent or wid


def _set_window_click_through(widget: tk.Misc) -> None:
    """Make a top-level window ignore mouse hits (marks don't block clicks)."""
    if sys.platform != "win32":
        return
    import ctypes

    GWL_EXSTYLE = -20
    WS_EX_LAYERED = 0x00080000
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    hwnd = _hwnd_for_tk(widget)
    user32 = ctypes.windll.user32
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(
        hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
    )


def make_claw_mark_image(seed: int | None = None) -> Image.Image:
    """Tiny pixel claw scratches (2–3 short diagonals) on chroma background."""
    rng = random.Random(seed if seed is not None else random.randrange(1 << 30))
    s = CLAW_MARK_SIZE
    img = Image.new("RGB", (s, s), CHROMA)
    px = img.load()
    # Dark brown/gray scratches — match pixel pet aesthetic
    colors = ((42, 32, 28), (55, 40, 34), (28, 22, 20))
    n_lines = rng.randint(2, 3)
    for li in range(n_lines):
        color = colors[li % len(colors)]
        x0 = 2 + li * 5 + rng.randint(0, 2)
        y0 = 2 + rng.randint(0, 3)
        length = rng.randint(7, 11)
        # Slight diagonal down-right (or mirror)
        dx, dy = (1, 1) if rng.random() < 0.7 else (1, 0)
        for t in range(length):
            x = x0 + t * dx
            y = y0 + t * dy
            if 0 <= x < s and 0 <= y < s:
                px[x, y] = color
            # 1px thickness bump
            if 0 <= x < s and 0 <= y + 1 < s and rng.random() < 0.55:
                px[x, y + 1] = color
    return img


# ---------------------------------------------------------------------------
# Image preprocessing
# ---------------------------------------------------------------------------

def _near_white(r: int, g: int, b: int, thr: int = WHITE_THRESHOLD) -> bool:
    return r >= thr and g >= thr and b >= thr


def _is_key_magenta(r: int, g: int, b: int) -> bool:
    """Hot magenta / fuchsia backdrop used by authored sprites."""
    return r >= 230 and b >= 230 and g <= 40


def _is_muddy_background(r: int, g: int, b: int) -> bool:
    """True for parchment / tan / gray studio backdrops — never dark fur."""
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    if lum < 140:
        return False
    if _near_white(r, g, b, 230):
        return True
    mx, mn = max(r, g, b), min(r, g, b)
    sat = (mx - mn) / max(1, mx)
    if lum >= 150 and sat <= 0.35:
        return True
    if lum >= 165 and sat <= 0.48 and b <= r and b <= g:
        return True
    return False


def _whiten_edge_muddy(img: Image.Image) -> None:
    """In-place: edge-flood muddy/near-white → pure white. Protects black fur."""
    pixels = img.load()
    w, h = img.size
    mark = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def try_seed(x: int, y: int) -> None:
        i = y * w + x
        if mark[i]:
            return
        r, g, b = pixels[x, y][:3]
        if _is_muddy_background(r, g, b):
            mark[i] = 1
            q.append((x, y))

    for x in range(w):
        try_seed(x, 0)
        try_seed(x, h - 1)
    for y in range(h):
        try_seed(0, y)
        try_seed(w - 1, y)

    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if mark[i]:
                    continue
                r, g, b = pixels[nx, ny][:3]
                if _is_muddy_background(r, g, b):
                    mark[i] = 1
                    q.append((nx, ny))

    for y in range(h):
        row = y * w
        for x in range(w):
            if mark[row + x]:
                if img.mode == "RGBA":
                    pixels[x, y] = (255, 255, 255, 255)
                else:
                    pixels[x, y] = (255, 255, 255)


def _fit_to_display(img: Image.Image, size: int) -> Image.Image:
    """
    Uniform contain-scale of the full frame onto size×size.
    Letterbox onto CHROMA (not white) so later floods cannot leak through padding.
    """
    w, h = img.size
    if w <= 0 or h <= 0:
        return Image.new("RGBA", (size, size), (*CHROMA, 255))

    scale = min(size / w, size / h)
    nw = max(1, min(size, int(round(w * scale))))
    nh = max(1, min(size, int(round(h * scale))))
    scaled = img.resize((nw, nh), Image.Resampling.NEAREST)

    canvas = Image.new("RGBA", (size, size), (*CHROMA, 255))
    ox = (size - nw) // 2
    oy = (size - nh) // 2
    canvas.paste(scaled, (ox, oy), scaled if scaled.mode == "RGBA" else None)
    return canvas


def _is_bg_key_pixel(r: int, g: int, b: int, *, use_magenta: bool) -> bool:
    if use_magenta:
        return _is_key_magenta(r, g, b)
    return _near_white(r, g, b)


def _count_border_magenta(img: Image.Image) -> int:
    pixels = img.load()
    w, h = img.size
    n = 0
    for x in range(w):
        for y in (0, h - 1):
            r, g, b = pixels[x, y][:3]
            if _is_key_magenta(r, g, b):
                n += 1
    for y in range(h):
        for x in (0, w - 1):
            r, g, b = pixels[x, y][:3]
            if _is_key_magenta(r, g, b):
                n += 1
    return n


def _solid_body_mask(img: Image.Image, *, use_magenta: bool) -> bytearray:
    """1 where pixel is opaque non-backdrop ink (fur/outline/eyes), else 0."""
    pixels = img.load()
    w, h = img.size
    body = bytearray(w * h)
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a < 128:
                continue
            if use_magenta and _is_key_magenta(r, g, b):
                continue
            if not use_magenta and _near_white(r, g, b):
                continue
            body[y * w + x] = 1
    return body


def _dilate_mask(mask: bytearray, w: int, h: int, passes: int) -> bytearray:
    cur = bytearray(mask)
    for _ in range(passes):
        nxt = bytearray(cur)
        for y in range(h):
            row = y * w
            for x in range(w):
                if not cur[row + x]:
                    continue
                for nx, ny in (
                    (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1),
                    (x - 1, y - 1), (x + 1, y - 1), (x - 1, y + 1), (x + 1, y + 1),
                ):
                    if 0 <= nx < w and 0 <= ny < h:
                        nxt[ny * w + nx] = 1
        cur = nxt
    return cur


def _erode_mask(mask: bytearray, w: int, h: int, passes: int) -> bytearray:
    cur = bytearray(mask)
    for _ in range(passes):
        nxt = bytearray(w * h)
        for y in range(h):
            row = y * w
            for x in range(w):
                if not cur[row + x]:
                    continue
                ok = True
                for nx, ny in (
                    (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1),
                    (x - 1, y - 1), (x + 1, y - 1), (x - 1, y + 1), (x + 1, y + 1),
                ):
                    if not (0 <= nx < w and 0 <= ny < h) or not cur[ny * w + nx]:
                        ok = False
                        break
                if ok:
                    nxt[row + x] = 1
        cur = nxt
    return cur


def _morph_close_mask(mask: bytearray, w: int, h: int, passes: int) -> bytearray:
    """Dilate then erode; seals small outline gaps. Always keeps original ink."""
    if passes <= 0:
        return bytearray(mask)
    closed = _erode_mask(_dilate_mask(mask, w, h, passes), w, h, passes)
    for i in range(w * h):
        if mask[i]:
            closed[i] = 1
    return closed


def _filled_interior_mask(body: bytearray, w: int, h: int) -> bytearray:
    """
    Body plus enclosed holes (bib/muzzle). Exterior connected to the image
    border through non-body pixels is excluded — unlike a convex hull, open
    under-belly / leg gaps stay exterior.
    """
    exterior = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def seed(x: int, y: int) -> None:
        i = y * w + x
        if body[i] or exterior[i]:
            return
        exterior[i] = 1
        q.append((x, y))

    for x in range(w):
        seed(x, 0)
        seed(x, h - 1)
    for y in range(h):
        seed(0, y)
        seed(w - 1, y)

    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if body[i] or exterior[i]:
                    continue
                exterior[i] = 1
                q.append((nx, ny))

    filled = bytearray(w * h)
    for i in range(w * h):
        if not exterior[i]:
            filled[i] = 1
    return filled


def _flood_chroma_background(
    img: Image.Image,
    *,
    use_magenta: bool = False,
    protect: bytearray | None = None,
) -> None:
    """
    Edge-flood background key color → CHROMA.
    If protect is set (filled silhouette), never key those pixels — keeps
    enclosed white fur without a convex-hull restore that re-paints halos.
    """
    pixels = img.load()
    w, h = img.size
    mark = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def try_seed(x: int, y: int) -> None:
        i = y * w + x
        if mark[i] or (protect is not None and protect[i]):
            return
        r, g, b, a = pixels[x, y]
        if a < 128 or _is_bg_key_pixel(r, g, b, use_magenta=use_magenta):
            mark[i] = 1
            q.append((x, y))

    for x in range(w):
        try_seed(x, 0)
        try_seed(x, h - 1)
    for y in range(h):
        try_seed(0, y)
        try_seed(w - 1, y)

    while q:
        x, y = q.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                i = ny * w + nx
                if mark[i] or (protect is not None and protect[i]):
                    continue
                r, g, b, a = pixels[nx, ny]
                if a < 128 or _is_bg_key_pixel(r, g, b, use_magenta=use_magenta):
                    mark[i] = 1
                    q.append((nx, ny))

    for y in range(h):
        row = y * w
        for x in range(w):
            if mark[row + x]:
                pixels[x, y] = (*CHROMA, 255)


def _clean_outside_fringe(img: Image.Image, interior: bytearray) -> None:
    """
    Dilate chroma into near-white / muddy fringe outside the filled silhouette.
    Catches JPG anti-alias leftovers that edge-flood at WHITE_THRESHOLD missed.
    """
    pixels = img.load()
    w, h = img.size
    marked = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    for y in range(h):
        row = y * w
        for x in range(w):
            if pixels[x, y][:3] == CHROMA:
                marked[row + x] = 1
                q.append((x, y))

    def is_fringe(r: int, g: int, b: int) -> bool:
        return _is_light_edge_fringe(r, g, b)

    for _ in range(FRINGE_DILATE_PASSES):
        nxt: deque[tuple[int, int]] = deque()
        while q:
            x, y = q.popleft()
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if not (0 <= nx < w and 0 <= ny < h):
                    continue
                i = ny * w + nx
                if marked[i] or interior[i]:
                    continue
                r, g, b, a = pixels[nx, ny]
                if a < 128 or is_fringe(r, g, b):
                    marked[i] = 1
                    nxt.append((nx, ny))
        q = nxt

    for y in range(h):
        row = y * w
        for x in range(w):
            if marked[row + x] and not interior[row + x]:
                pixels[x, y] = (*CHROMA, 255)


def _is_light_edge_fringe(r: int, g: int, b: int) -> bool:
    """Near-white, muddy studio, or pale JPG anti-alias that reads as a halo on dark desktops."""
    if _near_white(r, g, b, FRINGE_THRESHOLD) or _is_muddy_background(r, g, b):
        return True
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mx, mn = max(r, g, b), min(r, g, b)
    sat = (mx - mn) / max(1, mx)
    # pale peach / gray AA outside the dark outline (not saturated orange fur)
    return lum >= 185 and sat <= 0.58 and mn >= 95


def _peel_perimeter_white(img: Image.Image) -> None:
    """
    Remove light fringe pixels that touch chroma. Morph-close can protect white
    stuck in outline notches; bib/muzzle sit deeper and stay (not chroma-adjacent).
    """
    pixels = img.load()
    w, h = img.size
    for _ in range(PERIMETER_PEEL_PASSES):
        to_clear: list[tuple[int, int]] = []
        for y in range(h):
            for x in range(w):
                r, g, b, a = pixels[x, y]
                if a < 128 or (r, g, b) == CHROMA:
                    continue
                if not _is_light_edge_fringe(r, g, b):
                    continue
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                    if 0 <= nx < w and 0 <= ny < h and pixels[nx, ny][:3] == CHROMA:
                        to_clear.append((x, y))
                        break
        if not to_clear:
            break
        for x, y in to_clear:
            pixels[x, y] = (*CHROMA, 255)


def preprocess_frame(src: Path, size: int, pack_id: str = "") -> Image.Image:
    """
    Load sprite, edge-flood background → chroma, letterbox onto chroma canvas.
    For white-backed art: morph-close the solid body, fill interior holes, and
    protect that silhouette during flood so bib/muzzle stay — without a convex
    hull restore (that re-painted exterior/under-belly halos). Magenta-backed
    sprites key on magenta instead.
    """
    img = Image.open(src).convert("RGBA")
    max_src = max(size * 4, 256)
    if max(img.size) > max_src:
        img.thumbnail((max_src, max_src), Image.Resampling.NEAREST)

    use_magenta = _count_border_magenta(img) >= max(8, (img.size[0] + img.size[1]) // 4)
    if not use_magenta:
        _whiten_edge_muddy(img)

    w, h = img.size
    protect: bytearray | None = None
    if not use_magenta:
        body = _solid_body_mask(img, use_magenta=False)
        # Orange white fur needs gap sealing; black packs still benefit from
        # fringe protection via the same filled silhouette.
        passes = BODY_CLOSE_PASSES if pack_id == "orange" else max(1, BODY_CLOSE_PASSES - 1)
        closed = _morph_close_mask(body, w, h, passes)
        protect = _filled_interior_mask(closed, w, h)

    _flood_chroma_background(img, use_magenta=use_magenta, protect=protect)
    if protect is not None:
        _clean_outside_fringe(img, protect)
        _peel_perimeter_white(img)

    img = _fit_to_display(img, size)

    rgb = Image.new("RGB", img.size, CHROMA)
    px = rgb.load()
    src_px = img.load()
    for y in range(size):
        for x in range(size):
            r, g, b, a = src_px[x, y]
            if a < 128 or (r, g, b) == CHROMA or _is_key_magenta(r, g, b):
                px[x, y] = CHROMA
            else:
                px[x, y] = (r, g, b)
    return rgb


def load_or_cache(src: Path, size: int, pack_id: str = "") -> Image.Image:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    pack = pack_id or "shared"
    key = f"{pack}_{src.stem}_{size}_flood{WHITE_THRESHOLD}_{CACHE_TAG}.png"
    cached = CACHE_DIR / key
    if cached.exists() and cached.stat().st_mtime >= src.stat().st_mtime:
        return Image.open(cached).convert("RGB")
    processed = preprocess_frame(src, size, pack_id=pack)
    processed.save(cached)
    return processed


# ---------------------------------------------------------------------------
# Teleport SFX + vanish helpers
# ---------------------------------------------------------------------------

def play_teleport_sound() -> None:
    """Play dbz_teleport.mp3 when vanish starts. Fail soft if missing/unavailable."""
    if not TELEPORT_SOUND.is_file():
        return

    def _worker() -> None:
        path = str(TELEPORT_SOUND.resolve())
        # Prefer pygame (reliable MP3 on Windows)
        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=22050, size=-16, channels=2, buffer=512)
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                time.sleep(0.04)
            return
        except Exception:
            pass
        # Fallback: WPF MediaPlayer via PowerShell (MP3-capable, no extra pip)
        if sys.platform == "win32":
            try:
                import subprocess

                uri = TELEPORT_SOUND.resolve().as_uri()
                ps = (
                    "Add-Type -AssemblyName presentationCore; "
                    "$m = New-Object System.Windows.Media.MediaPlayer; "
                    f"$m.Open([Uri]'{uri}'); $m.Volume = 1; $m.Play(); "
                    "Start-Sleep -Milliseconds 900"
                )
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen(
                    [
                        "powershell",
                        "-NoProfile",
                        "-WindowStyle",
                        "Hidden",
                        "-Command",
                        ps,
                    ],
                    creationflags=flags,
                )
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True).start()


def _opaque_column_runs(src: Image.Image) -> list[list[tuple[int, int]]]:
    """Per-x list of (y0, y1) inclusive runs of non-chroma (silhouette) pixels."""
    w, h = src.size
    px = src.load()
    cols: list[list[tuple[int, int]]] = []
    for x in range(w):
        runs: list[tuple[int, int]] = []
        y = 0
        while y < h:
            if px[x, y][:3] == CHROMA:
                y += 1
                continue
            y0 = y
            while y < h and px[x, y][:3] != CHROMA:
                y += 1
            runs.append((y0, y - 1))
        cols.append(runs)
    return cols


def _paint_vanish_lines(
    frame: Image.Image,
    runs_by_x: list[list[tuple[int, int]]],
    y_offset: int,
    *,
    density: float,
    length_frac: float,
    extend_px: int,
    rng: random.Random,
) -> None:
    """Draw sharp 1px vertical black segments within silhouette columns."""
    px = frame.load()
    _w, h = frame.size
    for x, runs in enumerate(runs_by_x):
        if not runs or rng.random() > density:
            continue
        for y0, y1 in runs:
            run_h = y1 - y0 + 1
            if run_h <= 0:
                continue
            # Dense phases: several jagged pieces per column run
            n_seg = 1 if density < 0.45 else max(1, min(4, run_h // 6))
            for _ in range(n_seg):
                seg_h = max(1, int(run_h * length_frac * rng.uniform(0.35, 1.0)))
                top = y0 + y_offset - (extend_px if rng.random() < 0.35 else 0)
                bot = y1 + y_offset + (extend_px if rng.random() < 0.35 else 0)
                span = max(1, bot - top + 1)
                start = top + rng.randint(0, max(0, span - seg_h))
                end = min(h - 1, start + seg_h - 1)
                start = max(0, start)
                for y in range(start, end + 1):
                    px[x, y] = VANISH_LINE


def build_vanish_frame(
    src: Image.Image,
    runs_by_x: list[list[tuple[int, int]]],
    phase: int,
    phase_t: float,
    step: int,
) -> Image.Image:
    """
    Build one vanish frame.
    phase 0: cat visible + sparse phasing lines
    phase 1: cat gone; dense vertical silhouette ghost
    phase 2: sparse/short lines dissipating
    """
    w, h = src.size
    pad = VANISH_PAD
    out_h = h + pad * 2
    frame = Image.new("RGB", (w, out_h), CHROMA)
    y_off = pad
    rng = random.Random(0xDB20 + step * 97 + phase * 13)

    if phase == 0:
        frame.paste(src, (0, y_off))
        density = 0.12 + 0.18 * phase_t
        length_frac = 0.25 + 0.2 * phase_t
        extend = 2 + int(2 * phase_t)
    elif phase == 1:
        # Dense silhouette made of vertical strokes (no cat pixels)
        density = 0.72 + 0.22 * (1.0 - abs(phase_t - 0.5) * 2.0)  # peak mid-phase
        length_frac = 0.55 + 0.35 * (1.0 - phase_t * 0.3)
        extend = 3
    else:
        # Dissipate: fewer, shorter strokes
        density = max(0.04, 0.28 * (1.0 - phase_t))
        length_frac = max(0.12, 0.4 * (1.0 - phase_t))
        extend = 1

    _paint_vanish_lines(
        frame,
        runs_by_x,
        y_off,
        density=density,
        length_frac=length_frac,
        extend_px=extend,
        rng=rng,
    )
    return frame


# ---------------------------------------------------------------------------
# Sprite bank
# ---------------------------------------------------------------------------

class SpriteBank:
    def __init__(self, pack_meta: dict, pack_id: str, default_size: int = DISPLAY_SIZE):
        self.meta = pack_meta
        self.pack_id = pack_id
        self.default_size = default_size
        self.frames: dict[str, list[tuple[Image.Image, Image.Image, int]]] = {}
        # each entry: (facing_right PIL, facing_left PIL, duration_ms)

        states = pack_meta.get("states", {})
        for name, state in states.items():
            folder = ROOT / state["folder"]
            entries: list[tuple[Image.Image, Image.Image, int]] = []
            default_dur = int(state.get("frame_duration_ms", 160))
            for fr in state["frames"]:
                path = folder / fr["file"]
                if not path.exists():
                    raise FileNotFoundError(f"Missing sprite: {path}")
                right = load_or_cache(path, default_size, pack_id=pack_id)
                left = right.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                dur = int(fr.get("duration_ms", default_dur))
                entries.append((right, left, dur))
            self.frames[name] = entries

    def size_for(self, state: str) -> int:
        # Uniform cat size; star uses STAR_SIZE outside SpriteBank.
        return self.default_size

    def get(self, state: str, index: int, facing_right: bool) -> tuple[Image.Image, int]:
        bank = self.frames[state]
        idx = index % len(bank)
        right, left, dur = bank[idx]
        return (right if facing_right else left), dur

    def count(self, state: str) -> int:
        return len(self.frames[state])

    def loops(self, state: str) -> bool:
        return bool(self.meta["states"][state].get("loop", False))


# ---------------------------------------------------------------------------
# One desktop pet (sprite-pack parameterized)
# ---------------------------------------------------------------------------

class CatBuddy:
    """Independent pet window + AI, driven by a sprite pack (orange / black)."""

    def __init__(
        self,
        app: "GattinoApp",
        pack_id: str,
        pack_meta: dict,
        *,
        master: tk.Misc | None = None,
        x_offset: float = 0.0,
    ):
        self.app = app
        self.pack_id = pack_id
        self.bank = SpriteBank(pack_meta, pack_id=pack_id)
        self.work = app.work

        if master is None:
            self.win = tk.Tk()
        else:
            self.win = tk.Toplevel(master)

        self.win.title(f"Gattino_{pack_id}")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.wm_attributes("-transparentcolor", CHROMA_HEX)
        except tk.TclError:
            pass
        self.win.configure(bg=CHROMA_HEX)

        self.canvas = tk.Label(
            self.win,
            bg=CHROMA_HEX,
            borderwidth=0,
            highlightthickness=0,
        )
        self.canvas.pack()

        self.state = "sit"
        left, top, right, bottom = self.work
        size = self._sprite_size()
        self.x = float((left + right) // 2 - size // 2 + x_offset)
        self.y = float(bottom - size - 4)
        self._place_window()
        self.frame_i = 0
        self.facing_right = True
        self.photo: ImageTk.PhotoImage | None = None
        self._last_pil: Image.Image | None = None
        self.frame_deadline = 0.0
        self._drop_start_y = 0.0
        self._cling_end_y = 0.0
        self._last_claw_y = 0.0
        self._claw_marks: list[dict] = []
        self._quitting = False
        self._alive = True

        now = time.monotonic()
        self.idle_since = now
        self.next_nap_at = now + random.uniform(NAP_IDLE_MIN_S, NAP_IDLE_MAX_S)
        self.next_meow_at = now + random.uniform(MEOW_MIN_S, MEOW_MAX_S)
        self.next_chase_at = now + random.uniform(CHASE_IDLE_MIN_S, CHASE_IDLE_MAX_S)
        self.next_wander_at = now + random.uniform(WANDER_IDLE_MIN_S, WANDER_IDLE_MAX_S)
        self.next_clean_at = now + random.uniform(CLEAN_MIN_S, CLEAN_MAX_S)
        self.next_yawn_at = now + random.uniform(YAWN_MIN_S, YAWN_MAX_S)
        self.next_look_up_at = now + random.uniform(LOOK_UP_MIN_S, LOOK_UP_MAX_S)
        self.next_jump_at = now + random.uniform(JUMP_MIN_S, JUMP_MAX_S)
        self.next_play_at = now + random.uniform(PLAY_MIN_S, PLAY_MAX_S)
        self.next_play_together_at = now + random.uniform(
            PLAY_TOGETHER_MIN_S, PLAY_TOGETHER_MAX_S
        )
        self._pending_monitor_hop = False
        self._pending_hop_dest: tuple[int, int, int, int] | None = None
        self._pending_hop_direction: int | None = None  # -1 left, +1 right, None any
        self._next_edge_hop_at = 0.0
        # Smooth arc while jump/play oneshot frames advance: {t0,duration,x0,y0,dx,height}
        self._arc_motion: dict | None = None

        # Movement intent: None | "chase" | "wander" | "play_approach"
        self.move_mode: str | None = None
        self.chase_until = 0.0
        self.wander_target_x: float | None = None
        self.play_target_x: float | None = None
        self._prev_cursor: tuple[int, int] | None = None

        self._last_click_t = 0.0
        self._click_job: str | None = None
        self._pending_actions: deque[str] = deque()
        self._actions_lock = threading.Lock()

        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self._drag_offset: tuple[float, float] | None = None
        self._drag_origin: tuple[float, float] | None = None
        self._did_drag = False
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        # Right-click → quit whole app (DBZ vanish)
        self.canvas.bind("<Button-3>", lambda _e: self.app.request_quit())
        self.win.protocol("WM_DELETE_WINDOW", self.app.request_quit)

        self._show_frame()
        self.win.after(TICK_MS, self._tick)

    # -- window placement ---------------------------------------------------

    def _sprite_size(self, state: str | None = None) -> int:
        return self.bank.size_for(self.state if state is None else state)

    def _place_window(self) -> None:
        left, top, right, bottom = self.work
        size = self._sprite_size()
        # Keep sub-pixel x/y so slow cling slide (0.85 px/tick) actually advances.
        self.x = float(max(left, min(self.x, right - size)))
        self.y = float(max(top, min(self.y, bottom - size)))
        self.win.geometry(f"{size}x{size}+{int(self.x)}+{int(self.y)}")

    def _floor_y(self, state: str | None = None) -> float:
        _, _, _, bottom = self.work
        return float(bottom - self._sprite_size(state) - 4)

    def _reanchor_for_size_change(self, old_size: int, new_size: int) -> None:
        """Keep feet on the floor and roughly the same horizontal center."""
        if old_size == new_size:
            return
        self.x += (old_size - new_size) / 2.0
        self.y = self._floor_y()

    def _cat_bounds(self) -> tuple[float, float, float, float]:
        """Return (left, top, right, bottom) of the cat window in screen coords."""
        size = self._sprite_size()
        return self.x, self.y, self.x + size, self.y + size

    # -- frames -------------------------------------------------------------

    def _show_frame(self) -> None:
        if self._quitting or not self._alive:
            return
        img, dur = self.bank.get(self.state, self.frame_i, self.facing_right)
        self._last_pil = img
        self.photo = ImageTk.PhotoImage(img)
        self.canvas.configure(image=self.photo)
        self.frame_deadline = time.monotonic() + dur / 1000.0

    def _advance_frame(self) -> None:
        # Cling frames are driven by slide progress in _update_cling_fall, not the timer
        if self.state == "cling":
            return

        now = time.monotonic()
        if now < self.frame_deadline:
            return

        n = self.bank.count(self.state)
        if self.bank.loops(self.state):
            self.frame_i = (self.frame_i + 1) % n
            self._show_frame()
            return

        # One-shot animation finished
        if self.frame_i + 1 >= n:
            if self.state == "fall":
                # Loop tumble until feet hit the floor (landing handled in _update_cling_fall)
                if self.y < self._floor_y() - 1.0:
                    self.frame_i = 0
                    self._show_frame()
                else:
                    self._land_sit()
            elif self.state == "jump":
                self._finish_jump()
            elif self.state in ("play", "play_together"):
                self._arc_motion = None
                self.y = self._floor_y()
                self._set_state("sit")
            else:
                self._set_state("sit")
        else:
            self.frame_i += 1
            self._show_frame()

    def _set_state(self, new_state: str, *, reset_idle: bool = True) -> None:
        if new_state not in self.bank.frames:
            return
        old_size = self._sprite_size()
        self.state = new_state
        self.frame_i = 0
        self._reanchor_for_size_change(old_size, self._sprite_size())
        # Clear wander target when leaving walk via sit/oneshot; chase mode may
        # intentionally sit mid-burst until chase_until expires.
        if new_state == "sit" and self.move_mode in ("wander", "play_approach"):
            self.move_mode = None
            self.wander_target_x = None
            self.play_target_x = None
        if new_state in ONESHOT_IDLE_STATES:
            self.move_mode = None
            self.wander_target_x = None
            self.play_target_x = None
        if new_state not in ("jump", "play", "play_together"):
            self._arc_motion = None
        if reset_idle and new_state == "sit":
            self.idle_since = time.monotonic()
            self.next_nap_at = self.idle_since + random.uniform(NAP_IDLE_MIN_S, NAP_IDLE_MAX_S)
            self.next_wander_at = self.idle_since + random.uniform(
                WANDER_IDLE_MIN_S, WANDER_IDLE_MAX_S
            )
            self.next_chase_at = self.idle_since + random.uniform(
                CHASE_IDLE_MIN_S, CHASE_IDLE_MAX_S
            )
        self._show_frame()
        self._place_window()

    def _land_sit(self) -> None:
        """Snap to floor and return to idle sit after a fall."""
        self.y = self._floor_y()
        self._set_state("sit")

    @staticmethod
    def _ease_in_out(t: float) -> float:
        t = max(0.0, min(1.0, t))
        return t * t * (3.0 - 2.0 * t)

    def _state_duration_s(self, state: str) -> float:
        n = self.bank.count(state)
        total_ms = 0
        for i in range(n):
            _img, dur = self.bank.get(state, i, True)
            total_ms += int(dur)
        return max(0.25, total_ms / 1000.0)

    def _begin_arc_motion(self, *, forward_px: float, height_px: float, duration_s: float) -> None:
        """Ease-in-out horizontal slide + parabolic hop while oneshot frames play."""
        floor = self._floor_y()
        sign = 1.0 if self.facing_right else -1.0
        self.y = floor
        self._arc_motion = {
            "t0": time.monotonic(),
            "duration": max(0.2, duration_s),
            "x0": self.x,
            "y0": floor,
            "dx": sign * forward_px,
            "height": height_px,
        }

    def _update_arc_motion(self) -> None:
        m = self._arc_motion
        if not m or self.state not in ("jump", "play", "play_together"):
            return
        t = (time.monotonic() - m["t0"]) / m["duration"]
        t = max(0.0, min(1.0, t))
        u = self._ease_in_out(t)
        self.x = m["x0"] + m["dx"] * u
        # Parabola peaking at mid-hop (smooth with eased u)
        arc = 4.0 * u * (1.0 - u)
        self.y = m["y0"] - m["height"] * arc
        self._place_window()

    def _finish_jump(self) -> None:
        """After jump frames: edge-only monitor teleport if queued, then sit on floor."""
        self._arc_motion = None
        if self._pending_monitor_hop:
            self._pending_monitor_hop = False
            self._teleport_to_other_monitor()
        self._pending_hop_dest = None
        self._pending_hop_direction = None
        self.y = self._floor_y()
        self._set_state("sit")

    def _start_monitor_jump(
        self,
        *,
        direction: int | None = None,
        dest: tuple[int, int, int, int] | None = None,
        force_hop: bool = False,
    ) -> bool:
        """
        Begin jump oneshot with an on-screen arc.
        Cross-monitor teleport only when force_hop/dest (edge reach) — never random.
        """
        if "jump" not in self.bank.frames:
            return False
        if self.state in AIRBORNE_STATES or self.state == "jump":
            return False

        self.app.refresh_monitors()
        monitors = self.app.monitors
        hop = False
        chosen: tuple[int, int, int, int] | None = None
        if len(monitors) >= 2:
            if dest is not None and dest in monitors and dest != self.work:
                chosen = dest
                hop = True
            elif force_hop:
                chosen = pick_adjacent_monitor(self.work, monitors, direction)
                hop = chosen is not None

        self._pending_monitor_hop = hop
        self._pending_hop_dest = chosen
        self._pending_hop_direction = direction
        # Clear walk intent so jump owns the cat until frames finish
        self.move_mode = None
        self.wander_target_x = None
        self.play_target_x = None
        self._set_state("jump", reset_idle=False)
        # Edge hops still play the arc; teleport snaps afterward in _finish_jump
        fwd = JUMP_ARC_FORWARD_PX if not hop else JUMP_ARC_FORWARD_PX * 0.35
        self._begin_arc_motion(
            forward_px=fwd,
            height_px=JUMP_ARC_HEIGHT_PX,
            duration_s=self._state_duration_s("jump"),
        )
        return True

    def _start_play_pounce(self, state: str = "play") -> bool:
        """Play / play_together oneshot with a smooth pounce path."""
        if state not in self.bank.frames:
            return False
        self.move_mode = None
        self.wander_target_x = None
        self.play_target_x = None
        self._set_state(state, reset_idle=False)
        self._begin_arc_motion(
            forward_px=PLAY_POUNCE_FORWARD_PX,
            height_px=PLAY_POUNCE_HEIGHT_PX,
            duration_s=self._state_duration_s(state),
        )
        return True

    def _teleport_to_other_monitor(self) -> None:
        """Move this cat onto another monitor's work-area floor if one exists."""
        self.app.refresh_monitors()
        monitors = self.app.monitors
        if len(monitors) < 2:
            return

        dest = self._pending_hop_dest
        if dest is None or dest not in monitors:
            dest = pick_adjacent_monitor(
                self.work, monitors, self._pending_hop_direction
            )
        if dest is None:
            return

        direction = self._pending_hop_direction
        self.work = dest
        left, _top, right, bottom = dest
        size = self._sprite_size()
        # Arrive from the side we jumped toward (always an edge hop)
        if direction is not None and direction < 0:
            # Land near the right edge of the destination (came from the right)
            self.x = float(right - size - 12 - random.randint(0, 60))
            self.facing_right = False
        elif direction is not None and direction > 0:
            self.x = float(left + 12 + random.randint(0, 60))
            self.facing_right = True
        else:
            self.x = float(left + 12 + random.randint(0, 60))
            self.facing_right = True
        self.x = float(max(left, min(self.x, right - size)))
        self.y = float(bottom - size - 4)
        self._place_window()
        self._next_edge_hop_at = time.monotonic() + EDGE_HOP_COOLDOWN_S

    # -- input --------------------------------------------------------------

    def _abort_cling_to_fall(self) -> None:
        """Skip remaining cling let-go frames and freefall from current Y."""
        if self.state != "cling":
            return
        floor_y = self._floor_y()
        if self.y >= floor_y - 0.5:
            self._land_sit()
            return
        self._set_state("fall", reset_idle=False)

    def _on_press(self, event: tk.Event) -> None:
        # Don't start a new drag mid cling/fall (quit still works via right-click)
        if self.state in AIRBORNE_STATES:
            self._drag_offset = None
            self._drag_origin = None
            self._did_drag = False
            # Any cling frame (cling_01…05): click aborts cling and freefalls from current Y
            if self.state == "cling":
                self._cancel_pending_click()
                self._abort_cling_to_fall()
            return
        self._drag_offset = (event.x_root - self.x, event.y_root - self.y)
        self._drag_origin = (self.x, self.y)
        self._did_drag = False
        now = time.monotonic()
        # Defer single-click so double-click can cancel it
        if self._click_job is not None:
            self.win.after_cancel(self._click_job)
            self._click_job = None
        delay = max(1, DOUBLE_CLICK_MS)
        self._click_job = self.win.after(delay, self._fire_single_click)
        self._last_click_t = now

    def _fire_single_click(self) -> None:
        self._click_job = None
        if self._did_drag or self.state in AIRBORNE_STATES:
            return
        if self.state == "sleep":
            self._set_state("wake", reset_idle=False)
        elif self.state == "sit":
            self.frame_i = 0
            self._show_frame()

    def _on_double(self, event: tk.Event) -> None:
        """Double-click on the cat → wake if sleeping, else pet."""
        if self._click_job is not None:
            self.win.after_cancel(self._click_job)
            self._click_job = None
        if self.state in AIRBORNE_STATES:
            return
        if self.state == "sleep":
            self._queue_action("wake")
        else:
            self._queue_action("pet")

    def _cancel_pending_click(self) -> None:
        if self._click_job is not None:
            try:
                self.win.after_cancel(self._click_job)
            except Exception:
                pass
            self._click_job = None

    def _on_drag(self, event: tk.Event) -> None:
        if self._drag_offset is None:
            return
        ox, oy = self._drag_offset
        new_x = float(event.x_root - ox)
        _left, top, _right, _bottom = self.work
        floor_y = self._floor_y()
        desired = float(event.y_root - oy)
        new_y = min(desired, floor_y)
        new_y = max(float(top), new_y)

        if not self._did_drag and self._drag_origin is not None:
            ox0, oy0 = self._drag_origin
            if math.hypot(new_x - ox0, new_y - oy0) >= DRAG_THRESHOLD_PX:
                self._did_drag = True
                self._cancel_pending_click()
                self.move_mode = None
                self.wander_target_x = None
                # Carry as sit so oneshots don't keep playing while held
                if self.state != "sit":
                    self._set_state("sit", reset_idle=False)

        self.x = new_x
        self.y = new_y
        self._place_window()
        if self._did_drag:
            self.idle_since = time.monotonic()

    def _on_release(self, _event: tk.Event) -> None:
        if self._drag_offset is None:
            return
        self._drag_offset = None
        self._drag_origin = None
        if not self._did_drag:
            return
        self._cancel_pending_click()
        self._begin_drop()

    def _top_cling_y(self) -> float:
        """Y at or above this (window top) counts as 'top of screen' for cling."""
        left, top, right, bottom = self.work
        work_h = max(1.0, float(bottom - top))
        return float(top) + work_h * TOP_CLING_FRAC

    def _begin_cling_slide(self) -> None:
        """Start cling-slide: cling_01 for most of the drop, then quick release → fall."""
        floor_y = self._floor_y()
        self._drop_start_y = self.y
        drop = max(1.0, floor_y - self.y)
        self._cling_end_y = self.y + drop * CLING_SLIDE_FRAC
        self._last_claw_y = self.y - CLAW_MARK_INTERVAL_PX  # spawn one mark immediately
        self._set_state("cling", reset_idle=False)
        # Force cling_01 on entry (progress mapping owns frames after this)
        self.frame_i = 0
        self._show_frame()

    def _cling_frame_for_progress(self, progress: float) -> int:
        """Map 0…1 cling-slide progress → frame index."""
        n = self.bank.count("cling")
        if n <= 1:
            return 0
        p = max(0.0, min(1.0, float(progress)))
        # Hard guard: never leave cling_01 before the hold fraction
        if p < CLING_HOLD_FRAC:
            return 0
        ends = CLING_FRAME_ENDS
        for i in range(min(n, len(ends))):
            if p < ends[i]:
                return i
        return n - 1

    def _begin_drop(self) -> None:
        """After a real drag-release: cling-slide→fall, fall only, or sit on floor."""
        self.move_mode = None
        self.wander_target_x = None
        floor_y = self._floor_y()
        if self.y <= self._top_cling_y():
            self._begin_cling_slide()
            return
        if self.y < floor_y - FLOOR_SNAP_EPS:
            self._set_state("fall", reset_idle=False)
            return
        self.y = floor_y
        self._set_state("sit")

    def _queue_action(self, action: str) -> None:
        with self._actions_lock:
            self._pending_actions.append(action)

    def _drain_actions(self) -> None:
        if self._quitting:
            return
        while True:
            with self._actions_lock:
                if not self._pending_actions:
                    return
                action = self._pending_actions.popleft()
            if action == "wake":
                if self.state == "sleep":
                    self.move_mode = None
                    self.wander_target_x = None
                    self._set_state("wake", reset_idle=False)
            elif action == "pet":
                if self.state in AIRBORNE_STATES:
                    continue
                if self.state == "sleep":
                    self.move_mode = None
                    self.wander_target_x = None
                    self._set_state("wake", reset_idle=False)
                elif self.state != "pet":
                    self.move_mode = None
                    self.wander_target_x = None
                    self._set_state("pet", reset_idle=False)
            elif action == "reach":
                if self.state in AIRBORNE_STATES:
                    continue
                # Never reach while sleeping — wake instead
                if self.state == "sleep":
                    self.move_mode = None
                    self.wander_target_x = None
                    self._set_state("wake", reset_idle=False)
                elif self.state not in ("reach", "pet", "wake"):
                    self.move_mode = None
                    self.wander_target_x = None
                    self._set_state("reach", reset_idle=False)

    # -- vanish (per-cat; app coordinates shutdown) -------------------------

    def begin_vanish(self, *, play_sfx: bool, on_done) -> None:
        """Play instant-transmission vanish, then call on_done."""
        if self._quitting:
            on_done()
            return
        self._quitting = True
        self._cancel_pending_click()
        src = self._last_pil
        if src is None:
            self._destroy_window()
            on_done()
            return

        if play_sfx:
            play_teleport_sound()

        pad = VANISH_PAD * 2
        left, top, right, bottom = self.work
        size = src.size[0]
        wx = int(max(left, min(self.x, right - size)))
        wy = int(max(top, min(self.y - VANISH_PAD, bottom - size - pad)))
        try:
            self.win.geometry(f"{size}x{size + pad}+{wx}+{wy}")
        except tk.TclError:
            self._destroy_window()
            on_done()
            return

        runs = _opaque_column_runs(src)
        total = sum(VANISH_PHASE_FRAMES)
        self._vanish_step(0, src, runs, total, on_done)

    def _vanish_step(
        self,
        step: int,
        src: Image.Image,
        runs: list[list[tuple[int, int]]],
        total: int,
        on_done,
    ) -> None:
        """3-phase DBZ vanish: phasing lines → silhouette ghost → dissipate."""
        if step >= total:
            self._destroy_window()
            on_done()
            return

        # Map flat step → (phase, t within phase)
        acc = 0
        phase = 0
        local = step
        for pi, n in enumerate(VANISH_PHASE_FRAMES):
            if step < acc + n:
                phase = pi
                local = step - acc
                break
            acc += n
        phase_frames = max(1, VANISH_PHASE_FRAMES[phase])
        phase_t = local / max(1, phase_frames - 1) if phase_frames > 1 else 1.0

        frame = build_vanish_frame(src, runs, phase, phase_t, step)
        self.photo = ImageTk.PhotoImage(frame)
        try:
            self.canvas.configure(image=self.photo)
            self.win.after(
                VANISH_STEP_MS,
                lambda: self._vanish_step(step + 1, src, runs, total, on_done),
            )
        except tk.TclError:
            self._destroy_window()
            on_done()

    def _destroy_window(self) -> None:
        self._alive = False
        self._clear_claw_marks()
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    # -- AI / movement ------------------------------------------------------

    def _cursor(self) -> tuple[int, int]:
        return self.win.winfo_pointerx(), self.win.winfo_pointery()

    def _buddy_center(self) -> tuple[float, float]:
        size = self._sprite_size()
        return self.x + size / 2, self.y + size / 2

    def _busy_oneshot(self) -> bool:
        return self.state in FACING_LOCKED_STATES

    def _set_facing(self, facing_right: bool) -> None:
        """Walk/chase may flip; oneshots + cling/fall keep facing until done."""
        if self.state in FACING_LOCKED_STATES:
            return
        self.facing_right = facing_right

    def _update_cling_fall(self) -> None:
        """Cling_01 slide → quick cling_02…05 release → freefall to floor."""
        if self.state == "cling":
            floor_y = self._floor_y()
            cling_end = min(self._cling_end_y, floor_y)
            self.y = min(self.y + CLING_SLIDE_SPEED, cling_end)
            self._place_window()

            span = max(1.0, cling_end - self._drop_start_y)
            progress = min(1.0, max(0.0, (self.y - self._drop_start_y) / span))
            frame = self._cling_frame_for_progress(progress)
            if frame != self.frame_i:
                self.frame_i = frame
                self._show_frame()

            # Scratch marks while holding / early slip (not during final release)
            if frame <= 1 and (self.y - self._last_claw_y) >= CLAW_MARK_INTERVAL_PX:
                self._spawn_claw_mark()
                self._last_claw_y = self.y

            if self.y >= cling_end - 0.5:
                if self.y >= floor_y - 0.5:
                    self._land_sit()
                else:
                    self._set_state("fall", reset_idle=False)
            return
        if self.state == "fall":
            floor_y = self._floor_y()
            self.y = min(self.y + FALL_SPEED, floor_y)
            self._place_window()
            if self.y >= floor_y - 0.5:
                self._land_sit()

    # -- claw scratch marks (cling trail) -----------------------------------

    def _spawn_claw_mark(self) -> None:
        """Leave a short-lived pixel scratch near the cat's front paws."""
        if self._quitting:
            return
        size = self._sprite_size()
        # Front paws sit near the top of the cling sprite
        paw_y = self.y + size * 0.06
        # Two paw clusters → slight horizontal jitter around upper body
        for side in (-1, 1):
            mx = self.x + size * (0.45 + side * 0.18) - CLAW_MARK_SIZE / 2
            my = paw_y - CLAW_MARK_SIZE / 2 + random.uniform(-2, 2)
            self._create_claw_mark_window(mx, my)

    def _create_claw_mark_window(self, x: float, y: float) -> None:
        try:
            win = tk.Toplevel(self.win)
        except tk.TclError:
            return
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        try:
            win.wm_attributes("-transparentcolor", CHROMA_HEX)
        except tk.TclError:
            pass
        win.configure(bg=CHROMA_HEX)
        label = tk.Label(win, bg=CHROMA_HEX, borderwidth=0, highlightthickness=0)
        label.pack()
        img = make_claw_mark_image()
        photo = ImageTk.PhotoImage(img)
        label.configure(image=photo)
        ix, iy = int(x), int(y)
        win.geometry(f"{CLAW_MARK_SIZE}x{CLAW_MARK_SIZE}+{ix}+{iy}")
        win.update_idletasks()
        try:
            _set_window_click_through(win)
        except Exception:
            pass

        entry = {"win": win, "photo": photo, "label": label, "step": 0}
        self._claw_marks.append(entry)
        step_ms = max(30, CLAW_MARK_FADE_MS // CLAW_MARK_FADE_STEPS)
        self.win.after(step_ms, lambda e=entry: self._fade_claw_mark(e, step_ms))

    def _fade_claw_mark(self, entry: dict, step_ms: int) -> None:
        if self._quitting:
            return
        entry["step"] += 1
        step = entry["step"]
        win = entry.get("win")
        if win is None:
            return
        try:
            if not win.winfo_exists():
                self._drop_claw_entry(entry)
                return
            # Fade whole overlay (chroma stays invisible); then destroy
            alpha = max(0.0, 1.0 - step / float(CLAW_MARK_FADE_STEPS))
            try:
                win.attributes("-alpha", alpha)
            except tk.TclError:
                pass
            if step >= CLAW_MARK_FADE_STEPS or alpha <= 0.05:
                self._destroy_claw_mark(entry)
                return
            self.win.after(step_ms, lambda e=entry: self._fade_claw_mark(e, step_ms))
        except tk.TclError:
            self._drop_claw_entry(entry)

    def _destroy_claw_mark(self, entry: dict) -> None:
        win = entry.get("win")
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
        self._drop_claw_entry(entry)

    def _drop_claw_entry(self, entry: dict) -> None:
        try:
            self._claw_marks.remove(entry)
        except ValueError:
            pass

    def _clear_claw_marks(self) -> None:
        for entry in list(self._claw_marks):
            self._destroy_claw_mark(entry)
        self._claw_marks.clear()

    def _maybe_start_chase(self) -> None:
        """Occasionally enter a short chase burst; never always-follow."""
        if self.state != "sit" or self.move_mode is not None:
            return
        now = time.monotonic()
        cx, cy = self._cursor()
        bx, by = self._buddy_center()

        trigger = False
        if now >= self.next_chase_at:
            trigger = True
        else:
            # Early trigger: cursor near + moved a lot
            if self._prev_cursor is not None:
                px, py = self._prev_cursor
                moved = math.hypot(cx - px, cy - py)
                near = math.hypot(cx - bx, cy - by) <= CHASE_NEAR_RADIUS
                if near and moved >= CHASE_MOTION_PX and random.random() < 0.35:
                    trigger = True

        if trigger:
            self.move_mode = "chase"
            self.chase_until = now + random.uniform(CHASE_BURST_MIN_S, CHASE_BURST_MAX_S)
            self.next_chase_at = self.chase_until + random.uniform(
                CHASE_IDLE_MIN_S, CHASE_IDLE_MAX_S
            )

    def _maybe_start_wander(self) -> None:
        if self.state != "sit" or self.move_mode is not None:
            return
        now = time.monotonic()
        if now < self.next_wander_at:
            return
        left, _, right, _ = self.work
        margin = 8
        walk_w = self.bank.size_for("walk")
        min_x = left + margin
        max_x = max(min_x + 1, right - walk_w - margin)
        # Bias toward edges when another monitor exists so edge-hops are noticeable
        if (
            len(self.app.monitors) >= 2
            and random.random() < WANDER_EDGE_BIAS
        ):
            if random.random() < 0.5:
                target = float(min_x)
            else:
                target = float(max_x)
        else:
            target = float(random.randint(min_x, max_x))
        # Skip tiny hops
        if abs(target - self.x) < 40:
            self.next_wander_at = now + random.uniform(WANDER_IDLE_MIN_S, WANDER_IDLE_MAX_S)
            return
        self.move_mode = "wander"
        self.wander_target_x = target
        self._set_facing(target > self.x)
        self._set_state("walk", reset_idle=False)

    def _maybe_edge_monitor_hop(self) -> bool:
        """
        If walking/sitting at the far left/right of the current work area and
        another monitor exists on that side, start a jump onto that screen.
        """
        if self.state not in ("walk", "sit"):
            return False
        if self._pending_monitor_hop or self.state == "jump":
            return False
        now = time.monotonic()
        if now < self._next_edge_hop_at:
            return False
        if "jump" not in self.bank.frames:
            return False

        self.app.refresh_monitors()
        if len(self.app.monitors) < 2:
            return False

        left, _, right, _ = self.work
        size = self._sprite_size()
        near_left = self.x <= left + EDGE_HOP_PX
        near_right = self.x + size >= right - EDGE_HOP_PX
        if not near_left and not near_right:
            return False

        direction = -1 if near_left else 1
        # Prefer the side we're facing / walking toward when both edges somehow apply
        if near_left and near_right:
            direction = -1 if not self.facing_right else 1
        elif near_left and self.facing_right and self.move_mode == "wander":
            # Walking away from left edge — don't hop yet
            return False
        elif near_right and not self.facing_right and self.move_mode == "wander":
            return False

        dest = pick_adjacent_monitor(
            self.work, self.app.monitors, direction, require_side=True
        )
        if dest is None:
            return False

        self._next_edge_hop_at = now + EDGE_HOP_COOLDOWN_S
        self.next_jump_at = now + random.uniform(JUMP_MIN_S, JUMP_MAX_S)
        return self._start_monitor_jump(direction=direction, dest=dest, force_hop=True)

    def _step_horizontal(self, dx: float) -> None:
        dist = abs(dx)
        if dist <= 0:
            return
        step = min(WALK_SPEED, dist)
        self._set_facing(dx > 0)
        self.x += math.copysign(step, dx)
        self.y = self._floor_y()
        self._place_window()

    def _update_movement(self) -> None:
        if self._busy_oneshot():
            return

        now = time.monotonic()
        self._maybe_start_chase()
        self._maybe_start_wander()
        self._maybe_start_play_together()

        if self.move_mode == "chase":
            if now >= self.chase_until:
                self.move_mode = None
                if self.state == "walk":
                    self._set_state("sit")
                return

            cx, _cy = self._cursor()
            bx, _by = self._buddy_center()
            dx = cx - bx
            dist = abs(dx)

            if self.state == "walk":
                if dist <= ARRIVE_DISTANCE:
                    # Stay in chase mode but sit until cursor moves away again
                    self._set_state("sit", reset_idle=False)
                    # Keep chase_until so we may walk again if cursor moves
                    self.move_mode = "chase"
                    return
                self._step_horizontal(dx)
                self.idle_since = now
                if self._maybe_edge_monitor_hop():
                    return
                return

            if self.state == "sit" and dist > FOLLOW_DISTANCE:
                self._set_facing(dx > 0)
                self._set_state("walk", reset_idle=False)
            return

        if self.move_mode == "wander":
            if self.wander_target_x is None:
                self.move_mode = None
                if self.state == "walk":
                    self._set_state("sit")
                return
            dx = self.wander_target_x - self.x
            if abs(dx) <= WANDER_ARRIVE:
                self.move_mode = None
                self.wander_target_x = None
                # Arrived at edge → try hop to adjacent monitor
                if self._maybe_edge_monitor_hop():
                    return
                self._set_state("sit")
                return
            if self.state != "walk":
                self._set_state("walk", reset_idle=False)
            self._step_horizontal(dx)
            self.idle_since = now
            if self._maybe_edge_monitor_hop():
                return
            return

        if self.move_mode == "play_approach":
            if self.play_target_x is None:
                self.move_mode = None
                if self.state == "walk":
                    self._set_state("sit")
                return
            dx = self.play_target_x - self.x
            if abs(dx) <= 36:
                self.move_mode = None
                self.play_target_x = None
                if "play_together" in self.bank.frames:
                    self._start_play_pounce("play_together")
                elif "play" in self.bank.frames:
                    self._start_play_pounce("play")
                else:
                    self._set_state("sit")
                return
            if self.state != "walk":
                self._set_state("walk", reset_idle=False)
            self._step_horizontal(dx)
            self.idle_since = now
            return

        # Idle: ignore mouse until next chase burst
        if self.state == "walk":
            self._set_state("sit")

    def _maybe_start_play_together(self) -> None:
        if self.state != "sit" or self.move_mode is not None:
            return
        if "play_together" not in self.bank.frames and "play" not in self.bank.frames:
            return
        now = time.monotonic()
        if now < self.next_play_together_at:
            return
        buddy = self.app.other_pet(self)
        if buddy is None or not buddy._alive or buddy._quitting:
            self.next_play_together_at = now + random.uniform(
                PLAY_TOGETHER_MIN_S, PLAY_TOGETHER_MAX_S
            )
            return
        if buddy.state not in ("sit", "walk") or buddy.move_mode not in (None, "wander"):
            self.next_play_together_at = now + 4.0
            return
        # Walk toward each other on the same work area if possible
        if buddy.work != self.work:
            self.next_play_together_at = now + 8.0
            return
        mid = (self.x + buddy.x) / 2.0
        self.move_mode = "play_approach"
        self.play_target_x = mid - 20
        buddy.move_mode = "play_approach"
        buddy.play_target_x = mid + 20
        buddy.next_play_together_at = now + random.uniform(
            PLAY_TOGETHER_MIN_S, PLAY_TOGETHER_MAX_S
        )
        self.next_play_together_at = now + random.uniform(
            PLAY_TOGETHER_MIN_S, PLAY_TOGETHER_MAX_S
        )
        self._set_facing(self.play_target_x > self.x)
        buddy._set_facing(buddy.play_target_x > buddy.x)

    def _maybe_idle_anim(self) -> None:
        if self.state != "sit" or self.move_mode is not None:
            return
        now = time.monotonic()
        # Priority: nap > meow > clean > yawn > look_up > play > jump
        if now >= self.next_nap_at:
            self._set_state("sleep", reset_idle=False)
            return
        if now >= self.next_meow_at and "meow" in self.bank.frames:
            self._set_state("meow", reset_idle=False)
            self.next_meow_at = now + random.uniform(MEOW_MIN_S, MEOW_MAX_S)
            return
        if now >= self.next_clean_at and "clean" in self.bank.frames:
            self._set_state("clean", reset_idle=False)
            self.next_clean_at = now + random.uniform(CLEAN_MIN_S, CLEAN_MAX_S)
            return
        if now >= self.next_yawn_at and "yawn" in self.bank.frames:
            self._set_state("yawn", reset_idle=False)
            self.next_yawn_at = now + random.uniform(YAWN_MIN_S, YAWN_MAX_S)
            return
        if now >= self.next_look_up_at and "look_up" in self.bank.frames:
            self._set_state("look_up", reset_idle=False)
            self.next_look_up_at = now + random.uniform(LOOK_UP_MIN_S, LOOK_UP_MAX_S)
            return
        if now >= self.next_play_at and "play" in self.bank.frames:
            self._start_play_pounce("play")
            self.next_play_at = now + random.uniform(PLAY_MIN_S, PLAY_MAX_S)
            return
        if now >= self.next_jump_at and "jump" in self.bank.frames:
            # On-screen hop only; cross-monitor jump is edge-triggered elsewhere
            direction = 1 if self.facing_right else -1
            self._start_monitor_jump(direction=direction, force_hop=False)
            self.next_jump_at = now + random.uniform(JUMP_MIN_S, JUMP_MAX_S)

    def _tick(self) -> None:
        if self._quitting or not self._alive:
            return
        try:
            self._drain_actions()
            self._update_cling_fall()
            self._update_arc_motion()
            self._update_movement()
            self._maybe_idle_anim()
            self._advance_frame()
            self._prev_cursor = self._cursor()
        except tk.TclError:
            return
        if not self._quitting and self._alive:
            self.win.after(TICK_MS, self._tick)


# ---------------------------------------------------------------------------
# App: orange on launch, star summons black, shared quit / mouse
# ---------------------------------------------------------------------------

class GattinoApp:
    def __init__(self):
        with open(SPRITES_JSON, encoding="utf-8") as f:
            self.meta = json.load(f)

        packs = self.meta.get("packs")
        if not packs or "orange" not in packs:
            raise SystemExit("sprites.json missing packs.orange")

        self.monitors = get_monitor_work_areas() or [get_work_area()]
        self.work = self.monitors[0]
        print(
            f"Gattino: {len(self.monitors)} monitor work area(s) — "
            + (", ".join(f"{m[2] - m[0]}x{m[3] - m[1]}@{m[0]},{m[1]}" for m in self.monitors))
        )
        self._quitting = False
        self._vanish_pending = 0

        # Hidden coordinator root so either cat can vanish without killing the other
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Gattino")
        self.root.protocol("WM_DELETE_WINDOW", self.request_quit)

        self.orange = CatBuddy(
            self, "orange", packs["orange"], master=self.root, x_offset=-56.0
        )
        self.black: CatBuddy | None = None
        self._packs = packs

        self.star_win: tk.Toplevel | None = None
        self.star_photo: ImageTk.PhotoImage | None = None

        self._mouse_listener = None
        self._global_last_click_t = 0.0

        self._setup_star()
        self._start_global_mouse()

    def refresh_monitors(self) -> list[tuple[int, int, int, int]]:
        """Re-enumerate Win32 work areas (hot-plug / DPI changes)."""
        areas = get_monitor_work_areas() or [get_work_area()]
        self.monitors = areas
        # Keep primary work ref for star placement; cats keep their own self.work
        if self.work not in areas:
            self.work = areas[0]
        return areas

    def pets(self) -> list[CatBuddy]:
        out = [self.orange]
        if self.black is not None and self.black._alive:
            out.append(self.black)
        return out

    def other_pet(self, pet: CatBuddy) -> CatBuddy | None:
        for other in self.pets():
            if other is not pet and other._alive and not other._quitting:
                return other
        return None

    # -- golden star sticker (bottom-left) — summons black cat --------------

    def _setup_star(self) -> None:
        """Always-on-top star at work-area bottom-left; click summons black cat."""
        if not STAR_PATH.exists():
            print(
                f"Star sprite missing ({STAR_PATH}) — summon via code only; "
                "quit via right-click."
            )
            return
        star_img = load_or_cache(STAR_PATH, STAR_SIZE, pack_id="star")
        self.star_win = tk.Toplevel(self.root)
        self.star_win.title("Gattino_star")
        self.star_win.overrideredirect(True)
        self.star_win.attributes("-topmost", True)
        try:
            self.star_win.wm_attributes("-transparentcolor", CHROMA_HEX)
        except tk.TclError:
            pass
        self.star_win.configure(bg=CHROMA_HEX)
        star_label = tk.Label(
            self.star_win,
            bg=CHROMA_HEX,
            borderwidth=0,
            highlightthickness=0,
        )
        star_label.pack()
        self.star_photo = ImageTk.PhotoImage(star_img)
        star_label.configure(image=self.star_photo)

        left, top, right, bottom = self.work
        dx = left + 10
        dy = bottom - STAR_SIZE - 4
        dy = max(top + 8, min(dy, bottom - STAR_SIZE - 4))
        self.star_win.geometry(f"{STAR_SIZE}x{STAR_SIZE}+{dx}+{dy}")

        star_label.bind("<Button-1>", lambda _e: self.summon_black())
        star_label.bind("<Double-Button-1>", lambda _e: self.summon_black())
        self.star_win.protocol("WM_DELETE_WINDOW", lambda: None)

    def _star_bounds(self) -> tuple[float, float, float, float] | None:
        if self.star_win is None:
            return None
        try:
            dx = float(self.star_win.winfo_x())
            dy = float(self.star_win.winfo_y())
        except tk.TclError:
            return None
        return dx, dy, dx + STAR_SIZE, dy + STAR_SIZE

    def summon_black(self) -> None:
        """Star click: spawn black cat beside orange, or soft no-op if already here."""
        if self._quitting:
            return
        if "black" not in self._packs:
            print("sprites.json missing packs.black")
            return
        if self.black is not None and self.black._alive:
            # Soft "already here": brief pet on black if idle-ish
            if self.black.state in ("sit", "sleep"):
                self.black._queue_action("pet" if self.black.state == "sit" else "wake")
            return

        # Spawn on the same work area as orange, slightly to the right
        spawn_work = self.orange.work
        left, _top, right, _bottom = spawn_work
        size = DISPLAY_SIZE
        center_x = (left + right) // 2 - size // 2
        desired_x = self.orange.x + self.orange._sprite_size() + 24
        self.black = CatBuddy(
            self,
            "black",
            self._packs["black"],
            master=self.root,
            x_offset=float(desired_x - center_x),
        )
        self.black.work = spawn_work
        self.black.y = self.black._floor_y()
        self.black._place_window()

    # -- global mouse (reach above nearest cat) -----------------------------

    def _start_global_mouse(self) -> None:
        if pynput_mouse is None:
            print(
                "pynput not installed — double-click above cat (reach) disabled. "
                "Run: pip install -r requirements.txt"
            )
            return

        def on_click(x: float, y: float, button: object, pressed: bool) -> None:
            if not pressed:
                return
            if button != pynput_mouse.Button.left:
                return
            now = time.monotonic()
            dt = (now - self._global_last_click_t) * 1000.0
            self._global_last_click_t = now
            if dt > DOUBLE_CLICK_MS or dt <= 0:
                return
            # Double-click detected at (x, y)
            self._handle_global_double_click(int(x), int(y))

        self._mouse_listener = pynput_mouse.Listener(on_click=on_click)
        self._mouse_listener.daemon = True
        self._mouse_listener.start()

    def _handle_global_double_click(self, cx: int, cy: int) -> None:
        if self._quitting:
            return
        # Star double-click summons (tk handler); ignore here.
        sb = self._star_bounds()
        if sb is not None:
            sl, st, sr, sbottom = sb
            if sl <= cx <= sr and st <= cy <= sbottom:
                return

        # Prefer the nearest cat whose window contains the click (tk handles pet/wake)
        # or whose top is below the click Y (reach / wake).
        candidates: list[tuple[float, CatBuddy]] = []
        for pet in self.pets():
            if pet._quitting or not pet._alive:
                continue
            left, top, right, bottom = pet._cat_bounds()
            if left <= cx <= right and top <= cy <= bottom:
                return  # cat window handles pet/wake
            if cy < top:
                # Distance to horizontal center of cat
                bx = (left + right) / 2.0
                candidates.append((abs(cx - bx), pet))

        if not candidates:
            return
        candidates.sort(key=lambda t: t[0])
        target = candidates[0][1]
        if target.state == "sleep":
            target._queue_action("wake")
        else:
            target._queue_action("reach")

    def _stop_mouse_listener(self) -> None:
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None

    # -- quit ---------------------------------------------------------------

    def request_quit(self) -> None:
        """Vanish all cats + SFX, then exit. Star does not call this."""
        if self._quitting:
            return
        self._quitting = True
        self._stop_mouse_listener()

        # Hide star immediately
        if self.star_win is not None:
            try:
                self.star_win.withdraw()
            except tk.TclError:
                pass

        pets = [p for p in self.pets() if p._alive and not p._quitting]
        if not pets:
            self._shutdown()
            return

        self._vanish_pending = len(pets)
        # One SFX for the group
        play_sfx_first = True
        for pet in pets:
            sfx = play_sfx_first
            play_sfx_first = False
            pet.begin_vanish(play_sfx=sfx, on_done=self._on_pet_vanished)

    def _on_pet_vanished(self) -> None:
        self._vanish_pending -= 1
        if self._vanish_pending <= 0:
            self._shutdown()

    def _shutdown(self) -> None:
        self._stop_mouse_listener()
        if self.star_win is not None:
            try:
                self.star_win.destroy()
            except tk.TclError:
                pass
            self.star_win = None
        # Destroy any remaining pet windows, then root
        for pet in list(self.pets()):
            if pet._alive:
                try:
                    pet._destroy_window()
                except Exception:
                    pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        try:
            self.root.mainloop()
        finally:
            self._stop_mouse_listener()


def main() -> None:
    if not SPRITES_JSON.exists():
        print(f"Missing {SPRITES_JSON}")
        sys.exit(1)
    GattinoApp().run()


if __name__ == "__main__":
    main()

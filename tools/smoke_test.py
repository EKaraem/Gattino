#!/usr/bin/env python3
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gattino import (  # noqa: E402
    CACHE_TAG,
    STAR_PATH,
    STAR_SIZE,
    SpriteBank,
    get_monitor_work_areas,
    load_or_cache,
    pick_adjacent_monitor,
)

CHROMA = (1, 0, 1)


def opaque_height(img) -> int:
    px = img.load()
    w, h = img.size
    miny, maxy = h, -1
    for y in range(h):
        for x in range(w):
            if px[x, y] != CHROMA:
                miny = min(miny, y)
                maxy = max(maxy, y)
                break
    if maxy < 0:
        return 0
    return maxy - miny + 1


def main() -> None:
    with open(ROOT / "sprites.json", encoding="utf-8") as f:
        meta = json.load(f)

    for pack_id, pack in meta["packs"].items():
        bank = SpriteBank(pack, pack_id=pack_id)
        print(pack_id, "states", len(bank.frames), sorted(bank.frames.keys()))
        for st in ("sit", "walk", "cling", "jump", "clean", "meow", "play"):
            right, _ = bank.get(st, 0, True)
            left, _ = bank.get(st, 0, False)
            oh = opaque_height(right)
            assert right.size == left.size
            assert opaque_height(left) == oh
            print(f"  {st}: {right.size} opaque_h={oh}")

    star = load_or_cache(STAR_PATH, STAR_SIZE, pack_id="star")
    print("star", star.size, "cache", CACHE_TAG)

    monitors = get_monitor_work_areas()
    print(f"monitors: {len(monitors)}")
    for i, (l, t, r, b) in enumerate(monitors):
        print(f"  [{i}] work=({l},{t})-({r},{b}) size={r - l}x{b - t}")
    assert len(monitors) >= 1, "expected at least one work area"
    if len(monitors) >= 2:
        dest = pick_adjacent_monitor(
            monitors[0], monitors, direction=1, require_side=True
        )
        dest_l = pick_adjacent_monitor(
            monitors[0], monitors, direction=-1, require_side=True
        )
        any_hop = pick_adjacent_monitor(monitors[0], monitors)
        print(f"  adjacent from primary right (require)→ {dest}")
        print(f"  adjacent from primary left (require)→ {dest_l}")
        print(f"  any other from primary→ {any_hop}")
        assert any_hop is not None
        assert dest is not None or dest_l is not None
    else:
        assert pick_adjacent_monitor(monitors[0], monitors) is None
        print("  single monitor: in-place jump only (no hop dest)")

    print("OK")


if __name__ == "__main__":
    main()

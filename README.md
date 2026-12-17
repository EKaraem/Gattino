# Gattino — Orange + Black Desktop Pets

Windows always-on-top desktop buddies built from the sprite packs in `sprites/`.

**Orange tabby** (launches by default): white chest/muzzle (“bib”), **normal-sized** green eyes, pink nose, ringed/striped tail.

**Black cat** (joins via the star): jet-black fur, light yellow-green eyes, optional faint white chin — same poses/animations as orange under `sprites/black/`.

**Walk** uses **two** frames with alternating lead forelegs. **All cat states** share one **96px** display size (content is letterboxed to a uniform scale when caching). Facing flip is only for walk/chase left/right — oneshots keep facing locked. **Drag** a cat: release near the top → **cling slide** + claw marks → freefall; **click while clinging** to abort and fall; release mid-air → fall only; drop on the floor → sit.

A small **golden star** sits at the **bottom-left** of the work area. **Click or double-click the star to summon the black cat** (does **not** quit). If black is already out, star is a soft no-op (may briefly pet/wake them).

**Quit:** **right-click either cat** for a Dragon Ball–style **3-phase instant-transmission vanish** plus `sprites/sound/dbz_teleport.mp3` (both cats vanish together).

**After updating sprites or code, fully quit the pet and relaunch** so new frames and the `_v17` cache are used.

---

## How to run (Windows)

### Option A — executable (no Python typing)

If `dist\Gattino.exe` already exists, double-click it (or `run_exe.bat`).

To build the exe (one-time):

```bat
cd d:\HITACHI\Docs\Gattino
build_exe.bat
```

Output: `d:\HITACHI\Docs\Gattino\dist\Gattino.exe`  
Windowed (no black console). First launch may create `.cache\frames\` next to the exe.

> **Note:** Windows Defender / antivirus may scan a new one-file PyInstaller exe on first run (slow start or a SmartScreen prompt). Prefer “More info → Run anyway” if you built it yourself. Keep `sprites/` bundled inside the exe — you do not need a separate sprites folder next to the exe.

### Option B — Python

**Requirements:** Python 3.10+ with tkinter (included in the official Windows installer).

```bat
cd d:\HITACHI\Docs\Gattino
python -m pip install -r requirements.txt
python gattino.py
```

Or double-click `run.bat` (installs deps if needed, then launches).

**Controls**

| Input | Action |
|-------|--------|
| Idle most of the time | Each cat sits near the bottom; ignores the mouse |
| Occasional chase burst | Walks toward the cursor (clearer / more frequent follow) |
| Random wander | Sometimes walks to a random spot along the bottom |
| Idle a while | Nap, clean/groom, yawn, look up, solo play, jump |
| Both cats out | Sometimes walk toward each other → play together |
| Multi-monitor | Reach the left/right edge of the current screen → jump anim → teleport to the adjacent monitor. Idle jumps are on-screen hops only (no random monitor switch) |
| Single click while sleeping | Wake → sit |
| Single click while awake | Light acknowledgment |
| **Double-click on a cat while awake** | **Pet** |
| **Double-click anywhere on the screen above a cat while awake** | **Reach up / lean on glass** (nearest cat; needs `pynput`) |
| **Double-click on a cat or above while sleeping** | **Wake** |
| **Click / double-click the golden star (bottom-left)** | **Summon black cat** (no-op / soft acknowledge if already present) |
| Random timer | Meow (baked-in **yellow MEOW** bubble) |
| **Drag** a cat | Move freely; release near **top** → cling + claw marks → freefall; mid-air → fall; floor → sit |
| **Click while clinging** | Abort cling → **fall** |
| **Right-click either cat** | **Quit** — 3-phase vanish + teleport SFX (both pets) |

The windows stay above the taskbar (work area), always on top. Near-white sprite backgrounds are chroma-keyed so the cats float; empty areas click through when the OS supports `-transparentcolor`.

> **Reach note:** Double-click *above* a cat (Y above that cat’s top edge) triggers reach on the nearest eligible cat while awake. While sleeping, the same double-click wakes that cat instead. Clicks on a cat itself pet when awake, or wake when sleeping. Clicks on the star summon black (not reach/pet/wake/quit).

> **Quit note:** Quitting plays `sprites/sound/dbz_teleport.mp3` as a short (~0.5–0.8s) **3-phase** instant-transmission vanish starts on each present cat: (1) cat still visible with sparse vertical black lines, (2) cat gone — dense 1px vertical strokes form a silhouette ghost, (3) lines thin out and fade, then the app exits. Sound fails soft if the MP3 or mixer is unavailable (visual + quit still run).

> **Summon note:** Orange starts alone. Use the star to call the black cat; both run independent AI (idle, walk, nap, pet, meow, reach, drag cling/fall, clean/yawn/look_up/jump/play).

---

## Folder layout

```
Gattino/
├── README.md
├── gattino.py            # CatBuddy + GattinoApp (dual pets, star summon, vanish quit)
├── run.bat
├── run_exe.bat
├── build_exe.bat
├── requirements.txt
├── requirements-dev.txt
├── sprites.json          # packs.orange + packs.black → frames + durations
├── tools/update_assets.py
├── sprites/
│   ├── sit/ … fall/      # orange pack (sprites/{state}/)
│   ├── clean/ yawn/ look_up/ jump/ play/ play_together/
│   ├── black/            # black pack (sprites/black/{state}/)
│   ├── star/             # bottom-left summon star sticker
│   └── sound/            # dbz_teleport.mp3 (quit vanish SFX)
├── dist/Gattino.exe
└── .cache/frames/        # auto-created processed PNGs (_v17)
```

### Sprite list (frame counts)

| State | Orange folder | Black folder | Frames |
|-------|---------------|--------------|--------|
| Sit / idle | `sprites/sit/` | `sprites/black/sit/` | 4 |
| Walk | `sprites/walk/` | `sprites/black/walk/` | 2 |
| Sleep | `sprites/sleep/` | `sprites/black/sleep/` | 4 |
| Wake | `sprites/wake/` | `sprites/black/wake/` | 4 |
| Pet | `sprites/pet/` | `sprites/black/pet/` | 4 |
| Meow | `sprites/meow/` | `sprites/black/meow/` | 4 (yellow MEOW on 02–03) |
| Reach | `sprites/reach/` | `sprites/black/reach/` | 5 |
| Cling | `sprites/cling/` | `sprites/black/cling/` | 5 (claws visible) |
| Fall | `sprites/fall/` | `sprites/black/fall/` | 6 |
| Clean / groom | `sprites/clean/` | `sprites/black/clean/` | 4 |
| Yawn | `sprites/yawn/` | `sprites/black/yawn/` | 3 |
| Look up | `sprites/look_up/` | `sprites/black/look_up/` | 3 |
| Jump | `sprites/jump/` | `sprites/black/jump/` | 4 |
| Play | `sprites/play/` | `sprites/black/play/` | 8 |
| Play together | `sprites/play_together/` | `sprites/black/play_together/` | 6 |
| Star | `sprites/star/` | — | 1 |

**Total per pack: 66 animation frames** + shared star. Manifest: `sprites.json` → `packs.orange` / `packs.black`.

> **Format note:** Source frames are **`.jpg`** (white or magenta backdrops). The app **protects** the filled silhouette, **edge-floods** backdrop → chroma `#010001`, peels fringe, and letterboxes onto a **chroma** canvas at 96×96. Cache key `_v19`. Delete `.cache/frames/` after sprite updates if needed.

### Facing direction

- **Walk** frames face **right**. For leftward movement the app mirrors horizontally.
- Sit / pet / meow / wake / reach / new oneshots keep the same facing as the last walk direction.

---

## Behaviors

| Trigger | Behavior |
|---------|----------|
| Launch | Orange cat only |
| **Star click / double-click** | Summon black cat (soft no-op if already present) |
| Default | Sit idle; **does not** constantly follow the mouse |
| Occasional timer / nearby cursor motion | Short **chase** burst (more frequent / longer) |
| Random timer | **Wander** / **nap** / **meow** / **clean** / **yawn** / **look_up** / **play** / **jump** |
| Both cats present | Sometimes **play together** (approach + anim) |
| Idle jump | On-screen arc hop (Y/X) while jump frames play — does **not** change monitors |
| Walk/sit at far left/right edge + 2+ monitors | Jump anim + arc → teleport to the **adjacent** screen |
| Solo play / play together | Approach (together) then **ease-in-out pounce** path synced to 8 / 6 frames |
| **Double-click on cat** | **Pet** (or wake if sleeping) |
| **Double-click above cat** | **Reach** (or wake if sleeping) |
| **Drag-release near top** | Cling slide → freefall |
| **Right-click either cat** | Vanish → quit |

### Sound

- **Quit / teleport:** `sprites/sound/dbz_teleport.mp3` when vanish starts.
- Meow SFX is still a placeholder (optional later: short `.wav`/`.ogg` on `meow_02`).

---

## Architecture

- `CatBuddy` — one pet window + AI, parameterized by sprite pack (`orange` / `black`).
- `GattinoApp` — hidden Tk root, shared star + global mouse listener, quit coordination, monitor list.
- Orange starts on launch; black joins via star as a second independent instance.

---

## Size guidance

- **All cat states:** **96×96** px (letterboxed content scale in cache).
- Star sticker: **56×56** px, fixed at the **bottom-left** of the primary work area.
- Y is anchored to the bottom of the current monitor’s Windows **work area** (above the taskbar).

---

## Animation timings

Loaded from `sprites.json` (same durations for orange and black packs):

- **Walk:** 2 frames @ ~120 ms/frame
- **Sit idle:** long hold on `sit_01`, short blink on `sit_02`, then ear/tail twitch
- **Sleep:** ~320–400 ms/frame loop
- **Wake / pet / meow:** 4 frames once → sit (`meow_02`–`meow_03` show **yellow MEOW** bubble)
- **Reach:** 5 frames once → sit
- **Clean / yawn / look_up:** oneshots → sit
- **Jump:** 4 frames + on-screen arc (~0.5s); edge reach may teleport after
- **Play:** 8 frames @ ~90–110 ms + pounce arc; **play_together:** 6 frames + pounce after approach
- **Cling → fall:** ~78% cling-slide then freefall; click while clinging aborts to freefall
- **Quit vanish:** ~0.5–0.8s three-phase line silhouette, then exit

---

## White → transparent

1. Optional muddy edge backgrounds are whitened (protects dark fur). Magenta-backed sprites key on magenta instead.
2. Build a solid-body mask, morph-close small outline gaps, and fill enclosed holes (bib/muzzle) — **not** a convex hull (that re-painted under-belly / halo blobs).
3. **Edge flood only** from image borders through near-white (or magenta) → chroma `#010001`, skipping the protected silhouette so interior white fur is never keyed.
4. Dilate/peel near-white fringe outside the silhouette (and outline-notch whites that touch chroma).
5. Letterbox onto a **chroma** canvas (not white) at 96×96 so padding cannot re-open a flood into white fur.
6. Tk’s `-transparentcolor` makes chroma pixels invisible and click-through on Windows.

---

## Status

Runnable desktop pets (`gattino.py` or `dist\Gattino.exe`). Dual packs in `sprites.json`. Cache key `_v19`. **Quit fully (right-click a cat) and relaunch after updates.**

# Gattino  Desktop Pets

Windows always-on-top desktop buddies built from the sprite packs in `sprites/`.

**Orange cat** (launches by default): white chest/muzzle (“bib”), **normal-sized** green eyes, pink nose, ringed/striped tail.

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
 
 

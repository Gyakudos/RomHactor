# RomHactor

**Version:** 001.000.000.2026 (Major.Minor.Sub.Year)

A multi-game ROM modding and **native-port** toolkit (Windows-first). First targets: **Mega Man Legends 1 & 2 (PS1, US)**.

> **You must provide your own legally obtained ROM/disc image.** RomHactor does **not** include or distribute copyrighted game data.

## Two variants (same codebase, two modes)

| Variant | Purpose |
|---|---|
| **RomHactor Run** | Import your own ROM and (as the engine matures) run it as a **native Windows port** (no emulator). Today: detection + extraction + project pipeline scaffold. |
| **RomHactor Rebuild** | Mod/build toolkit: inspect/extract assets, apply edits, and (planned) rebuild a bootable image. Also the workspace for creating new content / "Legends 3" on the shared engine. |

## Current status (foundation)
- Native Windows GUI (tkinter, no extra deps) with **Run** and **Rebuild** modes
- PS1 disc image reader for **BIN/CUE** (`MODE2/2352`) and ISO (2048)
- ISO9660/XA filesystem extraction
- Game detection/profile system (MML1/MML2 US profiles)
- Project manifest workflow (`romhactor.project.json`)

**Not implemented yet (planned):** per-game format tools (textures/models/scripts/maps), bootable image rebuild, and the native port runtime/engine.

## Requirements
- Windows + Python 3.11+ (`py -3`)

## Run the GUI
```powershell
# Rebuild (modding/tools) variant
py -3 -m romhactor --variant rebuild
# or
.\run_rebuild.ps1

# Run (native-port) variant
py -3 -m romhactor --variant run
# or
.\run_port.ps1
```

CLI (foundation):
```powershell
py -3 -m rombuilder.cli games
py -3 -m rombuilder.cli detect "C:\path\to\Mega Man Legends (USA).cue"
py -3 -m rombuilder.cli extract "C:\path\to\Mega Man Legends (USA).cue" -o .\extracted\mml1
```

## How "Run" (native port) is meant to work
1. User selects their own legally obtained MML1/MML2 disc image.
2. RomHactor detects the game and extracts/converts assets into a project.
3. The native Windows runtime/engine loads those assets (no emulator, no original EXE executed as-is).
4. The same engine/toolchain becomes the base for MML2 and for building a new Legends 3 project.

> This is a reverse-engineering/engine project in progress. The GUI and asset pipeline are the foundation; the native runtime comes next.

## Repo layout
- `romhactor/` - GUI + app entry (Run/Rebuild variants)
- `romhactor/core/` - disc/image IO and core utilities
- `romhactor/games/` - per-game profiles and (later) format handlers
- `rombuilder/` - existing CLI/foundation modules
- `run_port.ps1` / `run_rebuild.ps1` - Windows launchers

## Legal / safety
- No ROMs, ISOs, BIN/CUE files, BIOS files, or extracted game assets are committed.
- Users must supply their own legally obtained game media.
- `.gitignore` blocks common ROM/disc/archive/extracted paths.


## Native Player & Controller Config
- **RomHactorPlayer.exe** (`romhactor_player_entry.py`) boots a prepared project straight into the native Windows player window (no builder UI).
- **Controller Config** button in the player lets you bind PS1 buttons (Up/Down/Left/Right, Triangle/Circle/Cross/Square, L1/R1/L2/R2, Start/Select) to keyboard keys, with live joystick/gamepad detection. Settings are saved to `controls.json` inside the project folder.
- **Create Desktop Shortcut** (RomHactor Run) now points to `RomHactorPlayer.exe` (when present) so double-clicking the desktop icon launches the player for that project.

Current player stage: native host window, input bindings, and CD audio playback. Full game rendering/gameplay requires the native engine module for the specific title.

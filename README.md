# RomBuilder

A multi-game ROM modding toolkit (Windows-first), with **Mega Man Legends 1/2 (PS1, NA)** as the first supported targets.

> **You must provide your own legally obtained ROM/disc image.** This project does **not** include or distribute any copyrighted game data.

## Current status (v0.1 - foundation)
- PS1 disc image reader for **BIN/CUE** (`MODE2/2352`) and ISO (2048)
- ISO9660/XA filesystem extraction
- Game detection/profile system (MML1/MML2 US profiles included)
- CLI for inspecting and extracting disc contents

## Requirements
- Windows (developed/tested here) with Python 3.11+ (`py -3`)

## Quick start
```powershell
# List supported game profiles
py -3 -m rombuilder.cli games

# Detect a disc image
py -3 -m rombuilder.cli detect "C:\path\to\Mega Man Legends (USA).cue"

# Inspect disc contents
py -3 -m rombuilder.cli info "C:\path\to\Mega Man Legends (USA).cue"

# Extract the data-track filesystem
py -3 -m rombuilder.cli extract "C:\path\to\Mega Man Legends (USA).cue" -o .\extracted\mml1
```

## Project direction
1. **Modding foundation:** extract -> understand formats -> edit -> repack/rebuild bootable image.
2. **Native Windows tool/GUI:** a standalone Windows app (no emulator) for browsing/editing/building projects.
3. **Native ports / new game:** reverse-engineer assets/formats to power a native MML1/MML2 runtime and, long-term, a Legends 3 project built on the same engine/tools.

## Supported (initial)
| Profile | Game | Platform | Region | Serial |
|---|---|---|---|---|
| `mml1-ps1-us` | Mega Man Legends | PS1 | US | SLUS-00603 |
| `mml2-ps1-us` | Mega Man Legends 2 | PS1 | US | SLUS-01140 |

## Legal / safety
- Do not commit ROMs, ISOs, BIN/CUE files, extracted game assets, or any copyrighted material.
- This repo contains tools/specs/code only. See `.gitignore` for guarded file types.

## Repo layout
- `rombuilder/core/` - disc/image IO and core utilities
- `rombuilder/games/` - per-game profiles and (later) format handlers
- `rombuilder/cli.py` - CLI entry point

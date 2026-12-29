from __future__ import annotations
from pathlib import Path
from .base import GameProfile
from .mml1 import MML1_PS1_US
from .mml2 import MML2_PS1_US
from ..core.ps1_disc import DiscImage, collect_files

# Registry of known games. Add new profiles here (or via plugins later).
PROFILES: list[GameProfile] = [
    MML1_PS1_US,
    MML2_PS1_US,
]


def list_profiles() -> list[GameProfile]:
    return list(PROFILES)


def detect_game(image_path: str | Path) -> tuple[GameProfile | None, dict]:
    """Open a disc image and return (best_matching_profile, info_dict)."""
    with DiscImage(image_path) as disc:
        pvd, items = collect_files(disc)
        files = [p for p, r in items if not r.is_dir]
        # collect serial-like filenames (SLUS_###.##)
        serials = []
        for p in files:
            name = p.rsplit("/", 1)[-1].upper()
            if name.startswith(("SLUS_", "SLES_", "SLPS_", "SCUS_", "SCES_", "SLPM_")):
                serials.append(name.replace("_", "-", 1).replace("_", "."))
                serials.append(name)
        info = {
            "image": str(disc.source),
            "data_track": str(disc.data_path),
            "mode": disc.mode,
            "sector_size": disc.sector_size,
            "system_id": pvd["system_id"],
            "volume_id": pvd["volume_id"],
            "file_count": len(files),
            "serial_candidates": serials,
        }
        best: GameProfile | None = None
        best_score = 0
        for prof in PROFILES:
            score = prof.matches(system_id=pvd["system_id"], volume_id=pvd["volume_id"], serials=serials)
            if score > best_score:
                best, best_score = prof, score
        # require a meaningful match
        if best_score < 50:
            return None, info
        info["match_score"] = best_score
        return best, info

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class GameProfile:
    """Describes a supported game so the core tools can handle it generically."""
    id: str                      # short stable id, e.g. "mml1"
    name: str                    # display name
    platform: str                # "ps1", "ps2", etc.
    regions: list[str] = field(default_factory=list)
    serials: list[str] = field(default_factory=list)   # e.g. SLUS-00603
    volume_ids: list[str] = field(default_factory=list) # ISO volume label
    notes: str = ""

    def matches(self, *, system_id: str = "", volume_id: str = "", serials: list[str] | None = None) -> int:
        """Return a confidence score (higher = better match)."""
        score = 0
        vid = (volume_id or "").strip().upper()
        for v in self.volume_ids:
            if vid == v.upper():
                score += 100
            elif v.upper() in vid:
                score += 50
        found = {s.upper().replace("_", "-").replace(".", "-") for s in (serials or [])}
        for s in self.serials:
            if s.upper().replace("_", "-").replace(".", "-") in found:
                score += 100
        # system id is generic (PLAYSTATION) so low weight
        if system_id and self.platform == "ps1" and "PLAYSTATION" in system_id.upper():
            score += 1
        return score

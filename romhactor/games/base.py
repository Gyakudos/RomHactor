from __future__ import annotations
from dataclasses import dataclass, field

@dataclass
class GameProfile:
    id: str
    name: str
    platform: str
    regions: list[str] = field(default_factory=list)
    serials: list[str] = field(default_factory=list)
    volume_ids: list[str] = field(default_factory=list)
    notes: str = ""

    def matches(self, *, system_id: str = "", volume_id: str = "", serials: list[str] | None = None) -> int:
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
        if system_id and self.platform == "ps1" and "PLAYSTATION" in system_id.upper():
            score += 1
        return score

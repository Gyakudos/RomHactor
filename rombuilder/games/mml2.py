from __future__ import annotations
from .base import GameProfile

MML2_PS1_US = GameProfile(
    id="mml2-ps1-us",
    name="Mega Man Legends 2 (PS1, US)",
    platform="ps1",
    regions=["US"],
    serials=["SLUS-01140"],
    volume_ids=["MEGAMAN_LEGENDS2"],
    notes=(
        "NA PS1 release. Data track is standard ISO9660/XA (MODE2/2352). "
        "Main executable: SLUS_011.40. Game data under DAT/ and COMMON/."
    ),
)

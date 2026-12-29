from __future__ import annotations
from .base import GameProfile

MML1_PS1_US = GameProfile(
    id="mml1-ps1-us",
    name="Mega Man Legends (PS1, US)",
    platform="ps1",
    regions=["US"],
    serials=["SLUS-00603"],
    volume_ids=["MEGAMAN_LEGENDS"],
    notes=(
        "NA PS1 release. Data track is standard ISO9660/XA (MODE2/2352). "
        "Main executable: SLUS_006.03 / ROCK_NEO.EXE. Game data under CDDATA/DAT/."
    ),
)

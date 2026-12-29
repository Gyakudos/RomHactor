from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path

SECTOR_RAW = 2352
SECTOR_USER = 2048
USER_OFFSET = 24  # MODE2/Form1 user-data offset inside a 2352-byte sector


@dataclass
class Track:
    number: int
    mode: str
    file: str
    index01_lba: int = 0


def parse_cue(cue_path: Path) -> list[Track]:
    tracks: list[Track] = []
    cur_file = None
    cur_track = None
    for raw in cue_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if line.upper().startswith("FILE "):
            m = re.search(r'"(.*)"', line)
            if m:
                cur_file = m.group(1)
        elif line.upper().startswith("TRACK "):
            parts = line.split()
            num = int(parts[1])
            mode = parts[2].upper() if len(parts) > 2 else ""
            cur_track = Track(number=num, mode=mode, file=cur_file or "")
            tracks.append(cur_track)
        elif line.upper().startswith("INDEX 01") and cur_track is not None:
            _, _, ts = line.split()
            m, s, f = (int(x) for x in ts.split(":"))
            cur_track.index01_lba = m * 60 * 75 + s * 75 + f
    return tracks


def resolve_image(image_path: Path) -> tuple[Path, list[Track]]:
    p = Path(image_path)
    cue = p if p.suffix.lower() == ".cue" else p.with_suffix(".cue")
    tracks = parse_cue(cue) if cue.exists() else []
    return (cue if cue.exists() else p), tracks


def track_path(cue_or_image: Path, track: Track) -> Path:
    """Resolve a track's BIN file relative to the CUE/image."""
    base = cue_or_image.parent if cue_or_image.suffix.lower() == ".cue" else cue_or_image.parent
    if track.file:
        cand = base / track.file
        if cand.exists():
            return cand
    return cue_or_image




def export_audio_track_as_wav(bin_path: Path, wav_path: Path) -> int:
    """Export a raw CD-DA (2352-byte sector) audio BIN as a WAV file.
    Returns the number of audio bytes written."""
    import shutil as _shutil
    data_size = bin_path.stat().st_size
    if bin_path.suffix.lower() == ".wav":
        _shutil.copy2(bin_path, wav_path)
        return data_size
    with open(bin_path, "rb") as f, open(wav_path, "wb") as out:
        out.write(b"RIFF")
        out.write(struct.pack("<I", 36 + data_size))
        out.write(b"WAVEfmt ")
        out.write(struct.pack("<IHHIIHH", 16, 1, 2, 44100, 44100 * 4, 4, 16))
        out.write(b"data")
        out.write(struct.pack("<I", data_size))
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
    return data_size

class DiscImage:
    """Read-only access to a PS1 data track (BIN/CUE or raw ISO)."""

    def __init__(self, image_path: str | Path):
        self.source = Path(image_path)
        self.cue_path, self.tracks = resolve_image(self.source)
        self.track1 = next((t for t in self.tracks if t.number == 1), None)
        self.data_path = self._data_path()
        self.mode = (self.track1.mode if self.track1 else self._guess_mode())
        self.sector_size, self.user_offset = self._layout()
        self._fh = open(self.data_path, "rb")

    def _data_path(self) -> Path:
        if self.track1:
            p = track_path(self.cue_path, self.track1)
            if p.exists():
                return p
        return self.source

    def all_tracks(self) -> list[dict]:
        """Return info for all tracks declared in the CUE (including missing ones)."""
        out = []
        for t in self.tracks:
            p = track_path(self.cue_path, t)
            out.append({
                "number": t.number,
                "mode": t.mode,
                "file": t.file,
                "path": str(p),
                "exists": p.exists(),
                "size": p.stat().st_size if p.exists() else 0,
                "index01_lba": t.index01_lba,
                "is_audio": t.mode.upper() == "AUDIO",
                "is_data": "MODE" in t.mode.upper() or "ISO" in t.mode.upper(),
            })
        # No CUE case: expose the single image as track 1
        if not out:
            out.append({
                "number": 1, "mode": self.mode, "file": self.data_path.name,
                "path": str(self.data_path), "exists": self.data_path.exists(),
                "size": self.data_path.stat().st_size if self.data_path.exists() else 0,
                "index01_lba": 0, "is_audio": False, "is_data": True,
            })
        return out

    def _guess_mode(self) -> str:
        size = self.source.stat().st_size
        if size % SECTOR_RAW == 0:
            return "MODE2/2352"
        if size % SECTOR_USER == 0:
            return "ISO2048"
        return "UNKNOWN"

    def _layout(self) -> tuple[int, int]:
        m = self.mode.upper()
        if "2352" in m:
            return SECTOR_RAW, USER_OFFSET
        if "2048" in m or m == "ISO2048":
            return SECTOR_USER, 0
        size = self.data_path.stat().st_size
        if size % SECTOR_RAW == 0:
            return SECTOR_RAW, USER_OFFSET
        return SECTOR_USER, 0

    @property
    def sector_count(self) -> int:
        return self.data_path.stat().st_size // self.sector_size

    def read_sector_user(self, lba: int) -> bytes:
        off = lba * self.sector_size + self.user_offset
        self._fh.seek(off)
        data = self._fh.read(SECTOR_USER)
        if len(data) != SECTOR_USER:
            raise EOFError(f"short sector read at LBA {lba} ({len(data)} bytes)")
        return data

    def read_sectors(self, lba: int, count: int) -> bytes:
        if count <= 0:
            return b""
        # fast path for contiguous reads
        return b"".join(self.read_sector_user(lba + i) for i in range(count))

    def read_user_bytes(self, lba: int, size: int) -> bytes:
        if size <= 0:
            return b""
        sectors = (size + SECTOR_USER - 1) // SECTOR_USER
        return self.read_sectors(lba, sectors)[:size]

    def close(self) -> None:
        self._fh.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()


def both_u16(buf: bytes, off: int) -> int:
    return struct.unpack_from("<H", buf, off)[0]


def both_u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


@dataclass
class DirRecord:
    lba: int
    size: int
    flags: int
    name: str

    @property
    def is_dir(self) -> bool:
        return bool(self.flags & 0x02)


def parse_dir_records(data: bytes) -> list[DirRecord]:
    out: list[DirRecord] = []
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:
            next_boundary = ((pos // SECTOR_USER) + 1) * SECTOR_USER
            if next_boundary <= pos:
                break
            pos = next_boundary
            continue
        rec = data[pos : pos + length]
        if len(rec) < 33:
            break
        name_len = rec[32]
        name = rec[33 : 33 + name_len]
        if name_len == 1 and name in (b"\x00", b"\x01"):
            pos += length
            continue
        name_s = name.decode("ascii", errors="ignore").split(";")[0].strip()
        if name_s:
            out.append(
                DirRecord(
                    lba=both_u32(rec, 2),
                    size=both_u32(rec, 10),
                    flags=rec[25],
                    name=name_s,
                )
            )
        pos += length
    return out


def read_pvd(disc: DiscImage) -> dict:
    for lba in range(16, 64):
        sec = disc.read_sector_user(lba)
        vd_type = sec[0]
        if sec[1:6] != b"CD001":
            continue
        if vd_type == 1:
            root = sec[156 : 156 + 34]
            return {
                "system_id": sec[8:40].decode("ascii", errors="ignore").strip(),
                "volume_id": sec[40:72].decode("ascii", errors="ignore").strip(),
                "volume_sectors": both_u32(sec, 80),
                "root_lba": both_u32(root, 2),
                "root_size": both_u32(root, 10),
            }
        if vd_type == 255:
            break
    raise RuntimeError("Primary Volume Descriptor not found (not a PS1/ISO9660 data track?)")


def read_directory(disc: DiscImage, lba: int, size: int) -> list[DirRecord]:
    return parse_dir_records(disc.read_user_bytes(lba, size))


def walk_iso(disc: DiscImage, lba: int, size: int, base: str = ""):
    for rec in read_directory(disc, lba, size):
        path = f"{base}/{rec.name}" if base else rec.name
        yield path, rec
        if rec.is_dir and rec.lba != lba:
            yield from walk_iso(disc, rec.lba, rec.size, path)


def collect_files(disc: DiscImage) -> tuple[dict, list[tuple[str, DirRecord]]]:
    pvd = read_pvd(disc)
    items = list(walk_iso(disc, pvd["root_lba"], pvd["root_size"]))
    return pvd, items


def sanitize_name(name: str) -> str:
    bad = '<>:"\\|?*'
    out = "".join("_" if c in bad else c for c in name)
    return out.rstrip(" .") or "_"

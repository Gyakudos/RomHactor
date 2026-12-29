from __future__ import annotations

import argparse
import os
import struct
from dataclasses import dataclass
from pathlib import Path


SECTOR_RAW = 2352
SECTOR_USER = 2048
USER_OFFSET = 24  # MODE2 Form1: 16 sync/header + 8 subheader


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
            # FILE "name" BINARY
            start = line.find('"')
            end = line.rfind('"')
            if start != -1 and end > start:
                cur_file = line[start + 1 : end]
        elif line.upper().startswith("TRACK "):
            parts = line.split()
            # TRACK 01 MODE2/2352
            num = int(parts[1])
            mode = parts[2] if len(parts) > 2 else ""
            cur_track = Track(number=num, mode=mode.upper(), file=cur_file or "")
            tracks.append(cur_track)
        elif line.upper().startswith("INDEX 01") and cur_track is not None:
            parts = line.split()
            ts = parts[2]  # mm:ss:ff
            m, s, f = (int(x) for x in ts.split(":"))
            cur_track.index01_lba = m * 60 * 75 + s * 75 + f
    return tracks


def cue_for_image(image_path: Path) -> Path | None:
    if image_path.suffix.lower() == ".cue":
        return image_path
    # common: same name .cue
    cand = image_path.with_suffix(".cue")
    if cand.exists():
        return cand
    # look for cue next to bin
    for p in image_path.parent.glob("*.cue"):
        return p
    return None


class DiscImage:
    def __init__(self, image_path: Path):
        self.image_path = image_path
        self.cue_path = cue_for_image(image_path)
        self.tracks = parse_cue(self.cue_path) if self.cue_path else []
        self.track1 = self._resolve_track1()
        self.mode = (self.track1.mode if self.track1 else self._guess_mode())
        self.sector_size, self.user_offset = self._layout()
        self.fh = open(self.track1_path(), "rb")

    def _resolve_track1(self) -> Track | None:
        for t in self.tracks:
            if t.number == 1:
                return t
        return None

    def track1_path(self) -> Path:
        if self.track1 and self.track1.file:
            p = (self.cue_path.parent / self.track1.file) if self.cue_path else (self.image_path.parent / self.track1.file)
            if p.exists():
                return p
        return self.image_path

    def _guess_mode(self) -> str:
        size = self.image_path.stat().st_size
        if size % SECTOR_RAW == 0:
            return "MODE2/2352"
        if size % SECTOR_USER == 0:
            return "ISO2048"
        return "UNKNOWN"

    def _layout(self) -> tuple[int, int]:
        m = self.mode
        if "2352" in m:
            return SECTOR_RAW, USER_OFFSET
        if "2048" in m or m == "ISO2048":
            return SECTOR_USER, 0
        # fallback: detect by file size
        size = self.track1_path().stat().st_size
        if size % SECTOR_RAW == 0:
            return SECTOR_RAW, USER_OFFSET
        return SECTOR_USER, 0

    def close(self) -> None:
        self.fh.close()

    def read_sector_user(self, lba: int) -> bytes:
        off = lba * self.sector_size + self.user_offset
        self.fh.seek(off)
        data = self.fh.read(SECTOR_USER)
        if len(data) != SECTOR_USER:
            raise EOFError(f"short sector read at LBA {lba} (got {len(data)} bytes)")
        return data

    def read_sectors(self, lba: int, count: int) -> bytes:
        return b"".join(self.read_sector_user(lba + i) for i in range(count))


def both_u16(buf: bytes, off: int) -> int:
    # ISO9660 both-endian: LE then BE
    return struct.unpack_from("<H", buf, off)[0]


def both_u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


@dataclass
class DirRecord:
    lba: int
    size: int
    flags: int
    name: str
    is_dir: bool


def parse_dir_records(data: bytes) -> list[DirRecord]:
    out: list[DirRecord] = []
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:
            # move to next sector boundary or end
            next_boundary = ((pos // SECTOR_USER) + 1) * SECTOR_USER
            if next_boundary <= pos or next_boundary >= len(data):
                break
            pos = next_boundary
            continue
        rec = data[pos : pos + length]
        if len(rec) < 33:
            break
        ext_attr_len = rec[1]
        lba = both_u32(rec, 2)
        size = both_u32(rec, 10)
        flags = rec[25]
        name_len = rec[32]
        name = rec[33 : 33 + name_len]
        # decode name
        if name_len == 1 and name in (b"\x00", b"\x01"):
            pos += length
            continue  # . or ..
        try:
            name_s = name.decode("ascii", errors="ignore")
        except Exception:
            name_s = ""
        # strip version ;1 and XA padding
        name_s = name_s.split(";")[0].strip()
        if not name_s:
            pos += length
            continue
        is_dir = bool(flags & 0x02)
        out.append(DirRecord(lba=lba, size=size, flags=flags, name=name_s, is_dir=is_dir))
        pos += length
    return out


def read_directory(disc: DiscImage, lba: int, size: int) -> list[DirRecord]:
    sectors = (size + SECTOR_USER - 1) // SECTOR_USER
    data = disc.read_sectors(lba, sectors)[:size]
    return parse_dir_records(data)


def walk_iso(disc: DiscImage, root_lba: int, root_size: int, base: str = ""):
    for rec in read_directory(disc, root_lba, root_size):
        path = f"{base}/{rec.name}" if base else rec.name
        yield path, rec
        if rec.is_dir:
            # avoid loops; basic sanity
            if rec.lba == root_lba:
                continue
            yield from walk_iso(disc, rec.lba, rec.size, path)


def read_pvd(disc: DiscImage) -> dict:
    # Volume descriptors start at LBA 16
    for i in range(16, 32):
        sec = disc.read_sector_user(i)
        vd_type = sec[0]
        ident = sec[1:6]
        if ident != b"CD001":
            continue
        if vd_type == 1:  # Primary Volume Descriptor
            sys_id = sec[8:40].decode("ascii", errors="ignore").strip()
            vol_id = sec[40:72].decode("ascii", errors="ignore").strip()
            vol_space = both_u32(sec, 80)
            # root directory record at 156, length 34
            root_rec = sec[156 : 156 + 34]
            root_lba = both_u32(root_rec, 2)
            root_size = both_u32(root_rec, 10)
            return {
                "system_id": sys_id,
                "volume_id": vol_id,
                "volume_sectors": vol_space,
                "root_lba": root_lba,
                "root_size": root_size,
            }
        if vd_type == 255:
            break
    raise RuntimeError("Primary Volume Descriptor not found (is this a valid PS1 data track?)")


def cmd_info(args: argparse.Namespace) -> int:
    disc = DiscImage(Path(args.image))
    try:
        pvd = read_pvd(disc)
        print(f"Image:       {disc.image_path}")
        print(f"Track 1:     {disc.track1_path().name}")
        print(f"Mode:        {disc.mode} (sector={disc.sector_size}, user_offset={disc.user_offset})")
        print(f"System ID:   {pvd['system_id']}")
        print(f"Volume ID:   {pvd['volume_id']}")
        print(f"Volume size: {pvd['volume_sectors']} sectors ({pvd['volume_sectors'] * SECTOR_USER} bytes)")
        print()
        files = []
        for path, rec in walk_iso(disc, pvd["root_lba"], pvd["root_size"]):
            files.append((path, rec))
        dirs = [p for p, r in files if r.is_dir]
        regs = [p for p, r in files if not r.is_dir]
        print(f"Directories: {len(dirs)}")
        print(f"Files:       {len(regs)}")
        print()
        print("Top-level / key files:")
        shown = 0
        for path, rec in files:
            if "/" not in path:
                kind = "<DIR>" if rec.is_dir else f"{rec.size:>10} B"
                print(f"  {kind:>12}  {path}")
                shown += 1
        # show some interesting files
        interesting = [p for p, r in files if not r.is_dir and any(p.upper().endswith(ext) for ext in ('.EXE', '.DAT', '.BIN', '.ARC', '.PAK', '.TIM', '.TMD'))]
        if interesting:
            print()
            print("Sample game files:")
            for p in interesting[:20]:
                rec = next(r for path, r in files if path == p)
                print(f"  {rec.size:>10} B  {p}")
        return 0
    finally:
        disc.close()


def sanitize_name(name: str) -> str:
    # keep it simple for Windows
    bad = '<>:"\\|?*'
    out = "".join("_" if c in bad else c for c in name)
    return out.strip().strip(".")


def cmd_extract(args: argparse.Namespace) -> int:
    disc = DiscImage(Path(args.image))
    out_dir = Path(args.out)
    try:
        pvd = read_pvd(disc)
        count = 0
        total = 0
        for path, rec in walk_iso(disc, pvd["root_lba"], pvd["root_size"]):
            safe_parts = [sanitize_name(p) for p in path.split("/")]
            dest = out_dir.joinpath(*safe_parts)
            if rec.is_dir:
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            sectors = (rec.size + SECTOR_USER - 1) // SECTOR_USER
            data = disc.read_sectors(rec.lba, sectors)[: rec.size] if rec.size > 0 else b""
            dest.write_bytes(data)
            count += 1
            total += rec.size
            if count % 50 == 0:
                print(f"  extracted {count} files...")
        print(f"Extracted {count} files ({total} bytes) to {out_dir}")
        return 0
    finally:
        disc.close()


def main() -> int:
    ap = argparse.ArgumentParser(description="PS1 ROM tool (MML/MML2) - inspect and extract disc images.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="Show disc info and file listing summary")
    p_info.add_argument("image", help="Path to .cue or .bin/.img/.iso")
    p_info.set_defaults(func=cmd_info)

    p_ext = sub.add_parser("extract", help="Extract ISO9660 filesystem from the data track")
    p_ext.add_argument("image", help="Path to .cue or .bin/.img/.iso")
    p_ext.add_argument("-o", "--out", required=True, help="Output directory")
    p_ext.set_defaults(func=cmd_extract)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

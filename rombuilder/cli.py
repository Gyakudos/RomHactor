from __future__ import annotations

import argparse
from pathlib import Path

from rombuilder.core.ps1_disc import DiscImage, collect_files, sanitize_name
from rombuilder.games import detect_game, list_profiles


def cmd_games(args: argparse.Namespace) -> int:
    profiles = list_profiles()
    print(f"Supported game profiles ({len(profiles)}):")
    for p in profiles:
        serials = ", ".join(p.serials) or "-"
        print(f"  - {p.id:14}  {p.name}  [{serials}]")
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    prof, info = detect_game(args.image)
    print(f"Image:      {info['image']}")
    print(f"Data track: {Path(info['data_track']).name}")
    print(f"Mode:       {info['mode']} (sector={info['sector_size']})")
    print(f"System ID:  {info['system_id']}")
    print(f"Volume ID:  {info['volume_id']}")
    print(f"Files:      {info['file_count']}")
    if info.get("serial_candidates"):
        uniq = sorted(set(info["serial_candidates"]))
        print(f"Serials:    {', '.join(uniq[:6])}")
    print()
    if prof:
        print(f"Detected:   {prof.name}  (profile: {prof.id}, score={info.get('match_score')})")
        if prof.notes:
            print(f"Notes:      {prof.notes}")
    else:
        print("Detected:   UNKNOWN (no matching profile). The disc can still be extracted as a generic PS1 image.")
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    with DiscImage(args.image) as disc:
        pvd, items = collect_files(disc)
        files = [(p, r) for p, r in items if not r.is_dir]
        dirs = [(p, r) for p, r in items if r.is_dir]
        print(f"Image:      {disc.source}")
        print(f"Data track: {disc.data_path.name}")
        print(f"Mode:       {disc.mode} (sector={disc.sector_size}, user_offset={disc.user_offset})")
        print(f"System ID:  {pvd['system_id']}")
        print(f"Volume ID:  {pvd['volume_id']}")
        print(f"Volume:     {pvd['volume_sectors']} sectors ({pvd['volume_sectors'] * 2048} bytes)")
        print(f"Dirs:       {len(dirs)}")
        print(f"Files:      {len(files)}")
        print()
        print("Top-level entries:")
        for path, rec in items:
            if "/" not in path:
                kind = "<DIR>" if rec.is_dir else f"{rec.size:>10} B"
                print(f"  {kind:>12}  {path}")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    with DiscImage(args.image) as disc:
        pvd, items = collect_files(disc)
        count = 0
        total = 0
        for path, rec in items:
            dest = out_dir.joinpath(*[sanitize_name(p) for p in path.split("/")])
            if rec.is_dir:
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = disc.read_user_bytes(rec.lba, rec.size)
            dest.write_bytes(data)
            count += 1
            total += len(data)
            if count % 100 == 0:
                print(f"  extracted {count} files...")
        print(f"Extracted {count} files ({total} bytes) -> {out_dir}")
        return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="rombuilder", description="RomBuilder - multi-game ROM modding toolkit (PS1 first).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("games", help="List supported game profiles")
    p.set_defaults(func=cmd_games)

    p = sub.add_parser("detect", help="Detect which supported game a disc image is")
    p.add_argument("image", help="Path to .cue/.bin/.img/.iso")
    p.set_defaults(func=cmd_detect)

    p = sub.add_parser("info", help="Show disc/volume info and file counts")
    p.add_argument("image", help="Path to .cue/.bin/.img/.iso")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("extract", help="Extract the data-track filesystem to a folder")
    p.add_argument("image", help="Path to .cue/.bin/.img/.iso")
    p.add_argument("-o", "--out", required=True, help="Output directory")
    p.set_defaults(func=cmd_extract)

    return ap


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

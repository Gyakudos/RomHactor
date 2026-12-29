"""Standalone RomHactor Player launcher (boots straight into the game project)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from romhactor.gui.player import launch_player


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="romhactor-player", description="RomHactor native Windows player")
    p.add_argument("project", nargs="?", default=None, help="Project folder to boot")
    args = p.parse_args(argv)
    project = Path(args.project) if args.project else (Path.cwd() / "projects")
    launch_player(project)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

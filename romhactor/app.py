from __future__ import annotations

import argparse
import sys

from .variants import get_variant, REBUILD, RUN


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="romhactor", description="RomHactor - ROM modding / native-port toolkit")
    p.add_argument("--variant", choices=[RUN.key, REBUILD.key], default=REBUILD.key, help="Which RomHactor variant to launch")
    p.add_argument("--project", default=None, help="Project folder to load on startup")
    p.add_argument("--launch", action="store_true", help="Auto-open the native player for --project (Run mode)")
    p.add_argument("--version", action="store_true", help="Show version and exit")
    return p


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    ns = parser.parse_args(args)
    if ns.version:
        from . import __version__
        print(__version__)
        return 0
    from .gui.app import run_gui
    run_gui(ns.variant, project_dir=ns.project, auto_launch=ns.launch)
    return 0


def main_run() -> int:
    from .gui.app import run_gui
    run_gui(RUN.key)
    return 0


def main_rebuild() -> int:
    from .gui.app import run_gui
    run_gui(REBUILD.key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

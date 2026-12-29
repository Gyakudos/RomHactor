from __future__ import annotations
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Variant:
    key: str          # "run" | "rebuild"
    title: str
    tagline: str


RUN = Variant(
    key="run",
    title="RomHactor Run",
    tagline="Import your legally owned ROM and run it natively on Windows (no emulator).",
)

REBUILD = Variant(
    key="rebuild",
    title="RomHactor Rebuild",
    tagline="Build, mod, and extend games with tools (MML1/MML2 first).",
)

VARIANTS = {v.key: v for v in (RUN, REBUILD)}


def get_variant(name: str | None) -> Variant:
    if not name:
        return REBUILD
    key = name.strip().lower()
    if key not in VARIANTS:
        raise SystemExit(f"Unknown variant '{name}'. Expected one of: {', '.join(VARIANTS)}")
    return VARIANTS[key]


def variant_from_argv(argv: list[str] | None = None) -> Variant:
    """Parse --variant <run|rebuild> from argv (lightweight, no deps)."""
    args = list(sys.argv[1:] if argv is None else argv)
    for i, a in enumerate(args):
        if a == "--variant" and i + 1 < len(args):
            return get_variant(args[i + 1])
        if a.startswith("--variant="):
            return get_variant(a.split("=", 1)[1])
    return REBUILD

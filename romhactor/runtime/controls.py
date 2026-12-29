from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
from pathlib import Path


PS1_BUTTONS = [
    "UP", "DOWN", "LEFT", "RIGHT",
    "TRIANGLE", "CIRCLE", "CROSS", "SQUARE",
    "L1", "R1", "L2", "R2",
    "START", "SELECT",
]

DEFAULT_BINDINGS = {
    "UP": "Up",
    "DOWN": "Down",
    "LEFT": "Left",
    "RIGHT": "Right",
    "TRIANGLE": "w",
    "CIRCLE": "e",
    "CROSS": "d",
    "SQUARE": "s",
    "L1": "q",
    "R1": "r",
    "L2": "a",
    "R2": "f",
    "START": "Return",
    "SELECT": "Shift_L",
}


class JOYINFOEX(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("dwXpos", wintypes.DWORD), ("dwYpos", wintypes.DWORD),
        ("dwZpos", wintypes.DWORD), ("dwRpos", wintypes.DWORD),
        ("dwUpos", wintypes.DWORD), ("dwVpos", wintypes.DWORD),
        ("dwButtons", wintypes.DWORD), ("dwButtonNumber", wintypes.DWORD),
        ("dwPOV", wintypes.DWORD), ("dwReserved1", wintypes.DWORD),
        ("dwReserved2", wintypes.DWORD),
    ]


def joy_state(joy_id: int = 0) -> JOYINFOEX | None:
    try:
        winmm = ctypes.windll.winmm
    except Exception:
        return None
    ji = JOYINFOEX()
    ji.dwSize = ctypes.sizeof(JOYINFOEX)
    ji.dwFlags = 0xFF
    ret = winmm.joyGetPosEx(joy_id, ctypes.byref(ji))
    if ret != 0:
        return None
    return ji


def detect_joysticks(max_n: int = 4) -> list[int]:
    found = []
    try:
        winmm = ctypes.windll.winmm
    except Exception:
        return found
    # check joyGetDevCaps via position probe
    for i in range(max_n):
        ji = JOYINFOEX()
        ji.dwSize = ctypes.sizeof(JOYINFOEX)
        ji.dwFlags = 0xFF
        if winmm.joyGetPosEx(i, ctypes.byref(ji)) == 0:
            found.append(i)
    return found


def joy_buttons_pressed(ji: JOYINFOEX) -> list[int]:
    out = []
    for i in range(min(32, int(ji.dwButtonNumber))):
        if ji.dwButtons & (1 << i):
            out.append(i)
    return out


def joy_pov_dirs(ji: JOYINFOEX) -> list[str]:
    """Return dpad directions based on POV (0=up, 9000=right, 18000=down, 27000=left)."""
    pov = int(ji.dwPOV)
    dirs = []
    if pov == 0xFFFF:
        return dirs
    if 31500 <= pov or pov <= 4500:
        dirs.append("UP")
    if 4500 < pov < 13500:
        dirs.append("RIGHT")
    if 13500 <= pov < 22500:
        dirs.append("DOWN")
    if 22500 <= pov < 31500:
        dirs.append("LEFT")
    return dirs


def load_bindings(project_dir: Path) -> dict:
    path = Path(project_dir) / "controls.json"
    if not path.exists():
        return dict(DEFAULT_BINDINGS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        merged = dict(DEFAULT_BINDINGS)
        for k in PS1_BUTTONS:
            if k in data and isinstance(data[k], str):
                merged[k] = data[k]
        return merged
    except Exception:
        return dict(DEFAULT_BINDINGS)


def save_bindings(project_dir: Path, bindings: dict) -> Path:
    path = Path(project_dir) / "controls.json"
    clean = {k: str(bindings.get(k, DEFAULT_BINDINGS[k])) for k in PS1_BUTTONS}
    path.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    return path

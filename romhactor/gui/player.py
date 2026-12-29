from __future__ import annotations

import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

from ..runtime.controls import (
    PS1_BUTTONS,
    DEFAULT_BINDINGS,
    load_bindings,
    save_bindings,
    detect_joysticks,
    joy_state,
    joy_buttons_pressed,
    joy_pov_dirs,
)

try:
    import winsound
except Exception:  # non-Windows fallback
    winsound = None


class PlayerWindow(tk.Toplevel):
    """Native Windows project player (game host shell).

    Boots a prepared RomHactor project on Windows:
    - Shows a game-style boot screen / canvas
    - Plays CD audio tracks natively (WAV)
    - Configures controller bindings (keyboard + joystick/gamepad)
    - Provides the input/runtime interface the native game engine will plug into

    Current stage: host/input/audio foundation (gameplay engine module pending).
    """

    def __init__(self, master: tk.Tk, project_dir: Path, standalone: bool = False):
        super().__init__(master)
        self.title("RomHactor Player")
        self.geometry("960x680")
        self.minsize(820, 600)
        self.project_dir = Path(project_dir)
        self.manifest = {}
        self.extract_manifest = {}
        self._audio_playing: str | None = None
        self.bindings = load_bindings(self.project_dir)
        self.pressed_keys: set[str] = set()
        self.pressed_joy: set[str] = set()
        self._tick_job = None
        self.standalone = standalone

        self._build_ui()
        self._load_project()
        self._bind_keys()

    # ---------------- UI ----------------
    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        hdr = ttk.Frame(self, padding=10)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.columnconfigure(1, weight=1)
        ttk.Label(hdr, text="RomHactor Player", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w")
        self.game_title_var = tk.StringVar(value="Loading project...")
        ttk.Label(hdr, textvariable=self.game_title_var, font=("Segoe UI", 11)).grid(row=0, column=1, sticky="w", padx=(12, 0))

        bar = ttk.Frame(self, padding=(10, 0, 10, 0))
        bar.grid(row=1, column=0, sticky="ew")
        ttk.Button(bar, text="▶ Start", command=self.start_game).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(bar, text="⏹ Stop", command=self.stop_game).grid(row=0, column=1, padx=(0, 12))
        ttk.Button(bar, text="Controller Config", command=self.open_controller_config).grid(row=0, column=2, padx=(0, 6))
        ttk.Button(bar, text="Audio / Tracks", command=self.play_selected).grid(row=0, column=3, padx=(0, 6))
        ttk.Button(bar, text="Stop Audio", command=self.stop_audio).grid(row=0, column=4, padx=(0, 12))
        ttk.Button(bar, text="Refresh Project", command=self._load_project).grid(row=0, column=5)

        paned = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        paned.grid(row=2, column=0, sticky="nsew", padx=10, pady=10)

        left = ttk.Frame(paned, padding=4)
        right = ttk.Frame(paned, padding=4)
        paned.add(left, weight=3)
        paned.add(right, weight=2)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        right.rowconfigure(3, weight=1)

        # Game canvas (native render surface placeholder -> future framebuffer/canvas)
        self.canvas = tk.Canvas(left, background="#0b1020", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas_text = self.canvas.create_text(350, 200, text="Booting...", fill="white", font=("Segoe UI", 18, "bold"), justify="center")
        self.canvas_sub = self.canvas.create_text(350, 280, text="", fill="#a8b3cf", font=("Consolas", 11), justify="center", width=620)
        self.canvas.bind("<Configure>", self._resize_canvas)

        ttk.Label(right, text="Tracks / CD Audio (native Windows WAV)").grid(row=0, column=0, sticky="w")
        self.track_list = tk.Listbox(right, height=8, exportselection=False)
        self.track_list.grid(row=1, column=0, sticky="nsew")
        self.track_list.bind("<Double-Button-1>", lambda e: self.play_selected())

        ttk.Label(right, text="Controls (live preview)").grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.controls_text = tk.Text(right, height=10, font=("Consolas", 9), wrap="word")
        self.controls_text.grid(row=3, column=0, sticky="nsew")
        self._refresh_controls_text()

        bottom = ttk.Frame(self, padding=(10, 0, 10, 10))
        bottom.grid(row=3, column=0, sticky="ew")
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(bottom, textvariable=self.status_var).grid(row=0, column=0, sticky="w")

    def _resize_canvas(self, event) -> None:
        self.canvas.coords(self.canvas_text, max(50, event.width / 2), max(60, event.height / 2 - 40))
        self.canvas.coords(self.canvas_sub, max(50, event.width / 2), max(100, event.height / 2 + 20))
        self.canvas.itemconfig(self.canvas_sub, width=max(200, event.width - 60))

    def _bind_keys(self) -> None:
        self.bind("<KeyPress>", self._on_key_press)
        self.bind("<KeyRelease>", self._on_key_release)
        self.focus_set()

    def _on_key_press(self, event) -> None:
        self.pressed_keys.add(event.keysym)

    def _on_key_release(self, event) -> None:
        self.pressed_keys.discard(event.keysym)

    def _tick_input(self) -> None:
        # poll joystick for live preview & future engine input
        self.pressed_joy = set()
        joysticks = detect_joysticks()
        if joysticks:
            ji = joy_state(joysticks[0])
            if ji:
                for b in joy_buttons_pressed(ji):
                    self.pressed_joy.add(f"joy{b}")
                for d in joy_pov_dirs(ji):
                    self.pressed_joy.add(f"dpad:{d}")
        self._update_controls_preview()
        self._tick_job = self.after(100, self._tick_input)

    # ---------------- Project / engine host ----------------
    def _load_project(self) -> None:
        self.manifest = self._read_json(self.project_dir / "romhactor.project.json")
        self.extract_manifest = self._read_json(self.project_dir / "romhactor.extract.json")
        if not self.extract_manifest:
            self.extract_manifest = self._read_json(self.project_dir / "extracted" / "_extract_manifest.json")

        game = self.manifest.get("detected_name") or self.extract_manifest.get("volume_id") or "Unknown game"
        profile = self.manifest.get("detected_profile") or "-"
        self.game_title_var.set(f"{game}  ({profile})")

        self.track_list.delete(0, "end")
        tracks = self._collect_tracks()
        self._tracks = tracks
        for t in tracks:
            label = f"Track {t.get('number')}: {Path(t.get('path','')).name}"
            self.track_list.insert("end", label)
        if not tracks:
            self.track_list.insert("end", "(No tracks exported yet - run Extract All.)")

        self._render_boot_screen(game, profile)
        self.status_var.set(f"Project loaded: {self.project_dir}")

    def _render_boot_screen(self, game: str, profile: str) -> None:
        sub = (
            f"Project: {self.project_dir}\n"
            f"Profile: {profile}\n"
            f"Tracks available: {len(getattr(self, '_tracks', []))}\n\n"
            "Native Windows player host is running.\n"
            "Controller configuration is ready via 'Controller Config'.\n\n"
            "NOTE: The native game engine (PS1 gameplay runtime) for this profile\n"
            "is not implemented yet - this host plays extracted CD audio and routes inputs."
        )
        self.canvas.itemconfig(self.canvas_text, text=game)
        self.canvas.itemconfig(self.canvas_sub, text=sub)

    def start_game(self) -> None:
        game = self.manifest.get("detected_name") or self.extract_manifest.get("volume_id") or "Game"
        # Launch the runtime host loop for this project.
        self.canvas.itemconfig(self.canvas_text, text=game)
        sub = (
            "Starting native runtime host...\n\n"
            "Input: live (keyboard + controller, see Controls panel)\n"
            "Audio: ready\n\n"
            "Status: engine module not yet attached for this profile.\n"
            "This is the host that the native MML1/MML2 engine will boot inside."
        )
        self.canvas.itemconfig(self.canvas_sub, text=sub)
        self.status_var.set("Native player host running (engine module pending).")
        if self._tick_job is None:
            self._tick_input()
        # start playing audio track 2 if available so boot feels alive
        if self._tracks:
            for t in self._tracks:
                if (t.get("number") == 2):
                    try:
                        self.play_track(t)
                        break
                    except Exception:
                        pass
            else:
                self.play_track(self._tracks[0])

    def stop_game(self) -> None:
        if self._tick_job is not None:
            try:
                self.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None
        self.stop_audio()
        self.status_var.set("Stopped.")

    def _update_controls_preview(self) -> None:
        lines = []
        for b in PS1_BUTTONS:
            kb = self.bindings.get(b, DEFAULT_BINDINGS[b])
            active = "PRESSED" if kb in self.pressed_keys else "       "
            lines.append(f"{b:<10} {kb:<12} [{active}]")
        self.controls_text.delete("1.0", "end")
        self.controls_text.insert("1.0", "\n".join(lines))

    def _refresh_controls_text(self) -> None:
        self._update_controls_preview()

    # ---------------- Controller config ----------------
    def open_controller_config(self) -> None:
        win = tk.Toplevel(self)
        win.title("Controller Configuration")
        win.geometry("520x560")
        win.transient(self)
        win.grab_set()

        ttk.Label(win, text="Keyboard / Controller Mapping", font=("Segoe UI", 12, "bold"), padding=10).grid(row=0, column=0, sticky="w")
        ttk.Label(win, text="Double-click a row to bind a keyboard key. Joystick buttons are detected live on the right.", padding=(10, 0)).grid(row=1, column=0, sticky="w")

        frame = ttk.Frame(win, padding=10)
        frame.grid(row=2, column=0, sticky="nsew")
        win.columnconfigure(0, weight=1)
        win.rowconfigure(2, weight=1)
        frame.columnconfigure(1, weight=1)

        kb_vars = {}
        rows = []
        for i, btn in enumerate(PS1_BUTTONS):
            ttk.Label(frame, text=btn).grid(row=i, column=0, sticky="w", pady=3)
            var = tk.StringVar(value=self.bindings.get(btn, DEFAULT_BINDINGS[btn]))
            kb_vars[btn] = var
            entry = ttk.Entry(frame, textvariable=var, width=16)
            entry.grid(row=i, column=1, sticky="w", padx=10, pady=3)
            rows.append((btn, var, entry))

        # capture binding helper
        def capture(btn, var, entry):
            win.grab_set()
            hint = ttk.Label(win, text=f"Press a keyboard key for {btn}... (Esc cancels)")
            hint.grid(row=3, column=0, sticky="ew")
            def on_key(ev):
                if ev.keysym != "Escape":
                    var.set(ev.keysym)
                hint.destroy()
                win.unbind("<KeyPress>")
                win.focus_set()
                return "break"
            win.bind("<KeyPress>", on_key)

        for btn, var, entry in rows:
            entry.bind("<Button-1>", lambda e, b=btn, v=var, en=entry: capture(b, v, en))
            entry.bind("<Key>", lambda e: "break")  # use capture handler

        joy_frame = ttk.LabelFrame(win, text="Joystick / Gamepad (live)", padding=8)
        joy_frame.grid(row=2, column=2, sticky="nsew", padx=(0, 10), pady=(0, 10))
        joy_var = tk.StringVar(value="Polling...")
        ttk.Label(joy_frame, textvariable=joy_var, font=("Consolas", 9), justify="left").grid(row=0, column=0, sticky="nw")

        def poll_joy():
            if not win.winfo_exists():
                return
            js = detect_joysticks()
            if not js:
                joy_var.set("No joystick detected.\nKeyboard bindings work regardless.")
            else:
                ji = joy_state(js[0])
                if ji is None:
                    joy_var.set(f"Joystick {js[0]} not available.")
                else:
                    btns = joy_buttons_pressed(ji)
                    pov = int(ji.dwPOV)
                    joy_var.set(f"Joystick #{js[0]}\nPOV: {pov}\nButtons: {', '.join(map(str, btns)) or '-'}")
            win.after(100, poll_joy)
        poll_joy()

        btns = ttk.Frame(win, padding=10)
        btns.grid(row=4, column=0, sticky="ew")
        def save_and_close():
            new_b = dict(self.bindings)
            for btn, var in kb_vars.items():
                val = var.get().strip() or DEFAULT_BINDINGS[btn]
                new_b[btn] = val
            self.bindings = new_b
            path = save_bindings(self.project_dir, self.bindings)
            self._refresh_controls_text()
            self.status_var.set(f"Saved controller bindings -> {path}")
            win.destroy()
        ttk.Button(btns, text="Save", command=save_and_close).pack(side="left", padx=(0, 8))
        def reset_default():
            for btn, var, _ in rows:
                var.set(DEFAULT_BINDINGS[btn])
        ttk.Button(btns, text="Defaults", command=reset_default).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Cancel", command=win.destroy).pack(side="left")

    # ---------------- Audio ----------------
    def play_selected(self) -> None:
        sel = self.track_list.curselection()
        if not sel:
            messagebox.showinfo("Player", "Select a track to play.")
            return
        idx = int(sel[0])
        if idx >= len(getattr(self, "_tracks", [])):
            return
        self.play_track(self._tracks[idx])

    def play_track(self, track: dict) -> None:
        path = Path(track.get("path", ""))
        if not path.exists():
            messagebox.showerror("Player", f"Track file not found: {path}")
            return
        if winsound is None:
            messagebox.showerror("Player", "Audio playback requires Windows.")
            return
        try:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            self._audio_playing = str(path)
            self.status_var.set(f"Playing audio: {path.name}")
        except Exception as e:
            messagebox.showerror("Player", f"Could not play audio: {e}")

    def stop_audio(self) -> None:
        if winsound is not None:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        self._audio_playing = None

    # ---------------- Helpers ----------------
    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _collect_tracks(self) -> list[dict]:
        tracks = []
        for t in self.extract_manifest.get("tracks", []):
            if t.get("wav") and Path(t["wav"]).exists():
                tracks.append({"number": t.get("number"), "mode": t.get("mode","AUDIO"), "path": t["wav"], "kind": "wav"})
        tracks_dir = self.project_dir / "tracks"
        if tracks_dir.exists():
            for p in sorted(tracks_dir.glob("*.wav")):
                if not any(x.get("path") == str(p) for x in tracks):
                    num = None
                    name = p.stem.lower()
                    if name.startswith("track"):
                        try:
                            num = int("".join(ch for ch in name[5:] if ch.isdigit()) or "0")
                        except Exception:
                            pass
                    tracks.append({"number": num, "mode": "AUDIO", "path": str(p), "kind": "wav"})
        tracks.sort(key=lambda t: (999 if t.get("number") is None else int(t["number"]), t["path"]))
        return tracks

    def _on_close(self) -> None:
        self.stop_game()
        self.destroy()

    def destroy(self) -> None:
        try:
            self.stop_game()
        except Exception:
            pass
        super().destroy()


def launch_player(project_dir: str | Path) -> None:
    """Launch the player as its own top-level window (used for standalone builds)."""
    root = tk.Tk()
    root.withdraw()
    win = PlayerWindow(root, Path(project_dir), standalone=True)
    win.protocol("WM_DELETE_WINDOW", lambda: (root.destroy(), win.destroy()))
    root.mainloop()

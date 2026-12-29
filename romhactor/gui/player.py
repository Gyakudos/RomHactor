from __future__ import annotations

import json
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

try:
    import winsound
except Exception:  # non-Windows fallback
    winsound = None


class PlayerWindow(tk.Toplevel):
    """Native Windows project player shell.

    Current capabilities:
    - Load a prepared RomHactor project
    - Play exported CD audio tracks (WAV) natively via winsound
    - Show project/game info and extracted asset summary

    This is the foundation for the future native gameplay runtime (no emulator).
    """

    def __init__(self, master: tk.Tk, project_dir: Path):
        super().__init__(master)
        self.title("RomHactor - Native Player (Windows)")
        self.geometry("900x620")
        self.minsize(760, 520)
        self.project_dir = Path(project_dir)
        self.manifest = {}
        self.extract_manifest = {}
        self._audio_playing: str | None = None

        self._build_ui()
        self._load_project()

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        hdr = ttk.Frame(self, padding=10)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.columnconfigure(1, weight=1)
        ttk.Label(hdr, text="RomHactor Native Player", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w")
        ttk.Label(hdr, text="Windows-native project playback shell (no emulator)", foreground="#555").grid(row=0, column=1, sticky="w", padx=(10, 0))

        infof = ttk.LabelFrame(self, text="Project", padding=10)
        infof.grid(row=1, column=0, sticky="ew", padx=10)
        infof.columnconfigure(1, weight=1)
        self.lbl_project = ttk.Label(infof, text=str(self.project_dir))
        self.lbl_project.grid(row=0, column=0, columnspan=2, sticky="w")
        self.lbl_game = ttk.Label(infof, text="Game: -")
        self.lbl_game.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.lbl_status = ttk.Label(infof, text="Status: -")
        self.lbl_status.grid(row=1, column=1, sticky="w", pady=(4, 0), padx=(16, 0))

        body = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        body.grid(row=2, column=0, sticky="nsew", padx=10, pady=10)

        left = ttk.Frame(body, padding=4)
        right = ttk.Frame(body, padding=4)
        body.add(left, weight=2)
        body.add(right, weight=3)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        ttk.Label(left, text="Tracks / Audio").grid(row=0, column=0, sticky="w")
        self.track_list = tk.Listbox(left, height=12, exportselection=False)
        self.track_list.grid(row=1, column=0, sticky="nsew")
        tscroll = ttk.Scrollbar(left, orient="vertical", command=self.track_list.yview)
        tscroll.grid(row=1, column=1, sticky="ns")
        self.track_list.configure(yscrollcommand=tscroll.set)

        btns = ttk.Frame(left)
        btns.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(btns, text="Play Selected", command=self.play_selected).grid(row=0, column=0, padx=(0, 6))
        ttk.Button(btns, text="Stop Audio", command=self.stop_audio).grid(row=0, column=1, padx=(0, 6))
        ttk.Button(btns, text="Refresh", command=self._load_project).grid(row=0, column=2)

        self.audio_status = tk.StringVar(value="Audio: stopped")
        ttk.Label(left, textvariable=self.audio_status, foreground="#444").grid(row=3, column=0, sticky="w", pady=(8, 0))

        ttk.Label(right, text="Project details / assets").grid(row=0, column=0, sticky="w")
        self.details = tk.Text(right, wrap="word", font=("Consolas", 9))
        self.details.grid(row=1, column=0, sticky="nsew")
        dscroll = ttk.Scrollbar(right, orient="vertical", command=self.details.yview)
        dscroll.grid(row=1, column=1, sticky="ns")
        self.details.configure(yscrollcommand=dscroll.set)

        note = ttk.Label(
            self,
            text="Note: Full native gameplay for MML1/MML2 requires the in-progress engine/reimplementation. "
                 "This player natively loads your project and plays extracted CD audio/assets on Windows (no emulator).",
            foreground="#8a4b00",
            padding=(10, 0, 10, 10),
            wraplength=860,
            justify="left",
        )
        note.grid(row=3, column=0, sticky="ew")

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _load_project(self) -> None:
        self.manifest = self._read_json(self.project_dir / "romhactor.project.json")
        self.extract_manifest = self._read_json(self.project_dir / "romhactor.extract.json")
        if not self.extract_manifest:
            self.extract_manifest = self._read_json(self.project_dir / "extracted" / "_extract_manifest.json")

        game = self.manifest.get("detected_name") or self.extract_manifest.get("volume_id") or "Unknown game"
        profile = self.manifest.get("detected_profile") or "-"
        status = self.manifest.get("status") or ("extracted" if self.extract_manifest else "no project manifest")
        self.lbl_game.config(text=f"Game: {game} ({profile})")
        self.lbl_status.config(text=f"Status: {status}")

        self.track_list.delete(0, "end")
        tracks = self._collect_tracks()
        self._tracks = tracks
        for t in tracks:
            label = f"Track {t.get('number')}: {t.get('mode','?')} - {Path(t.get('path','')).name}"
            if t.get("kind") == "wav":
                label += " [WAV/native]"
            self.track_list.insert("end", label)
        if not tracks:
            self.track_list.insert("end", "(No tracks found. Run Extract in the main app.)")

        lines = []
        lines.append(f"Project folder: {self.project_dir}")
        lines.append(f"Game: {game}")
        lines.append(f"Profile: {profile}")
        lines.append(f"Manifest: {'yes' if self.manifest else 'no'}")
        lines.append(f"Extract manifest: {'yes' if self.extract_manifest else 'no'}")
        if self.extract_manifest:
            lines.append(f"Source image: {self.extract_manifest.get('source_image','-')}")
            lines.append(f"Extracted files: {self.extract_manifest.get('file_count','-')}")
            lines.append(f"Total bytes: {self.extract_manifest.get('total_bytes','-')}")
            lines.append(f"System ID: {self.extract_manifest.get('system_id','-')}")
            lines.append(f"Volume ID: {self.extract_manifest.get('volume_id','-')}")
        # extracted asset summary
        extracted = self.project_dir / "extracted"
        if extracted.exists():
            files = [p for p in extracted.rglob('*') if p.is_file()]
            lines.append("")
            lines.append(f"Extracted asset files: {len(files)}")
            # show a few top-level dirs/files
            top = sorted([p.name for p in extracted.iterdir()])[:20]
            if top:
                lines.append("Top-level entries:")
                for name in top:
                    lines.append(f"  - {name}")
        lines.append("")
        lines.append("Native playback:")
        lines.append("  - CD audio tracks exported as WAV can be played natively on Windows.")
        lines.append("  - Gameplay runtime/engine is a planned next milestone (reverse-engineered/reimplemented).")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", "\n".join(lines))

    def _collect_tracks(self) -> list[dict]:
        tracks = []
        # from extract manifest
        for t in self.extract_manifest.get("tracks", []):
            # prefer WAV for audio playback
            if t.get("wav") and Path(t["wav"]).exists():
                tracks.append({"number": t.get("number"), "mode": t.get("mode","AUDIO"), "path": t["wav"], "kind": "wav"})
            src = t.get("copied_to") or t.get("source")
            if src and Path(src).exists() and Path(src).suffix.lower() == ".wav":
                # avoid dup
                if not any(x.get("path") == src for x in tracks):
                    tracks.append({"number": t.get("number"), "mode": t.get("mode","AUDIO"), "path": src, "kind": "wav"})
        # also scan tracks dir
        tracks_dir = self.project_dir / "tracks"
        if tracks_dir.exists():
            for p in sorted(tracks_dir.glob("*.wav")):
                if not any(x.get("path") == str(p) for x in tracks):
                    # try parse track number
                    num = None
                    name = p.stem.lower()
                    if name.startswith("track"):
                        try:
                            num = int(''.join(ch for ch in name[5:] if ch.isdigit()) or "0")
                        except Exception:
                            num = None
                    tracks.append({"number": num, "mode": "AUDIO", "path": str(p), "kind": "wav"})
        # sort
        def key(t):
            n = t.get("number")
            return (999 if n is None else int(n), t.get("path",""))
        tracks.sort(key=key)
        return tracks

    def play_selected(self) -> None:
        sel = self.track_list.curselection()
        if not sel:
            messagebox.showinfo("Player", "Select a track to play.")
            return
        idx = int(sel[0])
        if idx >= len(getattr(self, "_tracks", [])):
            return
        track = self._tracks[idx]
        path = Path(track.get("path", ""))
        if not path.exists():
            messagebox.showerror("Player", f"Track file not found: {path}")
            return
        if winsound is None:
            messagebox.showerror("Player", "Audio playback requires Windows (winsound unavailable).")
            return
        if path.suffix.lower() != ".wav":
            messagebox.showinfo("Player", "Only WAV playback is supported natively right now. Export/copy track as WAV.")
            return
        try:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            self._audio_playing = str(path)
            self.audio_status.set(f"Audio: playing {path.name}")
        except Exception as e:
            messagebox.showerror("Player", f"Could not play audio: {e}")

    def stop_audio(self) -> None:
        if winsound is not None:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        self._audio_playing = None
        self.audio_status.set("Audio: stopped")

    def destroy(self) -> None:
        try:
            self.stop_audio()
        except Exception:
            pass
        super().destroy()

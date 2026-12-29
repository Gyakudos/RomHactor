from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .. import __version__
from ..core.ps1_disc import DiscImage, collect_files, sanitize_name, track_path, parse_cue, export_audio_track_as_wav
from ..games import detect_game, list_profiles
from ..variants import RUN, REBUILD, get_variant


APP_NAME = "RomHactor"


def _safe_mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


class RomHactorApp(tk.Tk):
    def __init__(self, variant_key: str = "rebuild", project_dir: str | None = None, auto_launch: bool = False):
        super().__init__()
        self.variant = get_variant(variant_key)
        self.title(f"{self.variant.title} v{__version__}")
        self.geometry("1100x720")
        self.minsize(980, 640)

        self.image_path = tk.StringVar()
        self.track2_path = tk.StringVar()  # optional audio/extra track (e.g. Track 2)
        self.project_dir = tk.StringVar(value=str(Path(project_dir) if project_dir else (Path.cwd() / "projects")))
        self.status_text = tk.StringVar(value="Ready. Select a legally obtained disc image to begin.")
        self.detected_profile = None
        self.detected_info = None
        self._tracks: list[dict] = []
        self._busy = False
        self._queue: queue.Queue = queue.Queue()

        self._build_ui()
        self._poll_queue()

        if project_dir:
            self._load_project_manifest_on_start(Path(project_dir))
        if auto_launch and project_dir:
            self.after(300, lambda: self.run_native_port())

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        header = ttk.Frame(self, padding=(12, 10, 12, 6))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(1, weight=1)

        title = ttk.Label(header, text=self.variant.title, font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, sticky="w")
        badge = ttk.Label(header, text=f"v{__version__}  |  {self.variant.key.upper()} variant", foreground="#555")
        badge.grid(row=0, column=1, sticky="w", padx=(12, 0))

        ttk.Label(header, text=self.variant.tagline).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(
            header,
            text="You must provide your own legally obtained ROM/disc image. RomHactor does not include or distribute game data.",
            foreground="#8a4b00",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(2, 0))

        body = ttk.Frame(self, padding=(12, 0, 12, 8))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(2, weight=1)

        # Source / project selectors
        src = ttk.LabelFrame(body, text="Source ROM / Disc Image (user-supplied)", padding=10)
        src.grid(row=0, column=0, sticky="ew")
        src.columnconfigure(1, weight=1)
        ttk.Label(src, text="Image / CUE:").grid(row=0, column=0, sticky="w")
        ttk.Entry(src, textvariable=self.image_path).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(src, text="Browse...", command=self.browse_image).grid(row=0, column=2)
        ttk.Button(src, text="Detect", command=self.detect_image).grid(row=0, column=3, padx=(6, 0))

        ttk.Label(src, text="Track 2 (audio):").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(src, textvariable=self.track2_path).grid(row=1, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Button(src, text="Browse...", command=self.browse_track2).grid(row=1, column=2, pady=(8, 0))
        ttk.Label(src, text="(auto-filled from CUE)", foreground="#666").grid(row=1, column=3, sticky="w", padx=(6, 0), pady=(8, 0))

        ttk.Label(src, text="Project folder:").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(src, textvariable=self.project_dir).grid(row=2, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Button(src, text="Browse...", command=self.browse_project).grid(row=2, column=2, pady=(8, 0))
        ttk.Button(src, text="Extract All", command=self.extract_image).grid(row=2, column=3, padx=(6, 0), pady=(8, 0))

        # Variant action bar
        actions = ttk.LabelFrame(body, text="Actions", padding=10)
        actions.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        if self.variant.key == RUN.key:
            ttk.Button(actions, text="Prepare Native Port Project", command=self.prepare_native_port).grid(row=0, column=0, padx=(0, 8))
            ttk.Button(actions, text="Build / Run (when available)", command=self.run_native_port).grid(row=0, column=1, padx=(0, 8))
            ttk.Button(actions, text="Create Desktop Shortcut", command=self.create_desktop_shortcut).grid(row=0, column=2, padx=(0, 8))
            ttk.Label(actions, text="Run mode: import ROM, extract assets, play native project. Shortcut boots this project from desktop.").grid(row=0, column=3, sticky="w")
        else:
            ttk.Button(actions, text="New Mod Project", command=self.prepare_mod_project).grid(row=0, column=0, padx=(0, 8))
            ttk.Button(actions, text="Scan Formats (foundation)", command=self.scan_formats).grid(row=0, column=1, padx=(0, 8))
            ttk.Button(actions, text="Rebuild Image (planned)", command=self.rebuild_image).grid(row=0, column=2, padx=(0, 8))
            ttk.Label(actions, text="Rebuild mode: inspect/extract/edit assets and rebuild a playable image.").grid(row=0, column=3, sticky="w")

        # Main panes
        paned = ttk.Panedwindow(body, orient=tk.HORIZONTAL)
        paned.grid(row=2, column=0, sticky="nsew", pady=(8, 0))

        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=3)
        paned.add(right, weight=2)
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        ttk.Label(left, text="Disc / Project Info").grid(row=0, column=0, sticky="w")
        self.info_text = tk.Text(left, wrap="none", height=20, font=("Consolas", 10))
        self.info_text.grid(row=1, column=0, sticky="nsew")
        info_scroll = ttk.Scrollbar(left, orient="vertical", command=self.info_text.yview)
        info_scroll.grid(row=1, column=1, sticky="ns")
        self.info_text.configure(yscrollcommand=info_scroll.set)

        ttk.Label(right, text="Log").grid(row=0, column=0, sticky="w")
        self.log_text = tk.Text(right, wrap="word", height=20, font=("Consolas", 9))
        self.log_text.grid(row=1, column=0, sticky="nsew")
        log_scroll = ttk.Scrollbar(right, orient="vertical", command=self.log_text.yview)
        log_scroll.grid(row=1, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=log_scroll.set)

        # Bottom status + profiles
        bottom = ttk.Frame(body)
        bottom.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        bottom.columnconfigure(1, weight=1)
        ttk.Label(bottom, text="Progress:").grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.progress = ttk.Progressbar(bottom, orient="horizontal", mode="determinate", maximum=100, length=320)
        self.progress.grid(row=0, column=1, sticky="ew")
        self.progress_label = tk.StringVar(value="0%")
        ttk.Label(bottom, textvariable=self.progress_label, width=8).grid(row=0, column=2, sticky="w", padx=(6, 10))
        ttk.Label(bottom, textvariable=self.status_text).grid(row=0, column=3, sticky="w")
        ttk.Button(bottom, text="Show Supported Games", command=self.show_profiles).grid(row=0, column=4, padx=(10, 0))

        self._set_info(self._welcome_text())
        self.log(f"{self.variant.title} started.")
        self.log("No ROM is bundled. Import your own legally obtained disc image.")

    def _load_project_manifest_on_start(self, project: Path) -> None:
        try:
            manifest = project / "romhactor.project.json"
            extract_manifest = project / "romhactor.extract.json"
            data = {}
            if manifest.exists():
                data = json.loads(manifest.read_text(encoding="utf-8"))
            elif extract_manifest.exists():
                data = json.loads(extract_manifest.read_text(encoding="utf-8"))
            if data:
                src = data.get("source_image") or (data.get("info") or {}).get("image")
                if src:
                    self.image_path.set(str(src))
                self.log(f"Loaded project: {project}")
                name = data.get("detected_name") or "Project"
                self._set_info(f"Loaded project\n{'='*72}\nProject: {project}\nGame: {name}\nSource: {src or '-'}\n\nUse 'Build / Run (when available)' to open the native player.")
                self.status_text.set(f"Loaded project: {name}")
        except Exception as e:
            self.log(f"Could not load project manifest: {e}")

    def _welcome_text(self) -> str:
        lines = [
            f"{self.variant.title}",
            "=" * 72,
            self.variant.tagline,
            "",
            "Supported (initial):",
        ]
        for p in list_profiles():
            lines.append(f"  - {p.id}: {p.name} ({', '.join(p.serials)})")
        lines += [
            "",
            "Workflow:",
            "  1. Browse to your own MML1/MML2 BIN/CUE/ISO image.",
            "  2. Click Detect to confirm the game.",
            "  3. Extract files into a project folder.",
        ]
        if self.variant.key == RUN.key:
            lines += [
                "  4. Prepare Native Port Project (creates a project manifest + extracted assets).",
                "  5. Build/Run will use the native runtime when the port engine lands.",
                "",
                "Status: GUI foundation ready. Native port runtime is the next major milestone.",
            ]
        else:
            lines += [
                "  4. Use tools to inspect/edit assets (format tools will be added per game).",
                "  5. Rebuild a bootable modified image (planned milestone).",
                "",
                "Status: GUI foundation ready. Format/rebuild tools are the next milestones.",
            ]
        return "\n".join(lines)

    # ---------- helpers ----------
    def log(self, msg: str) -> None:
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")

    def _set_info(self, msg: str) -> None:
        self.info_text.delete("1.0", "end")
        self.info_text.insert("1.0", msg)

    def set_progress(self, value: float, label: str | None = None) -> None:
        v = max(0.0, min(100.0, float(value)))
        self.progress["value"] = v
        self.progress_label.set(f"{int(v)}%" if label is None else label)

    def set_busy(self, busy: bool, status: str | None = None) -> None:
        self._busy = busy
        if status:
            self.status_text.set(status)
        if busy:
            # indeterminate feel until worker reports; we'll step manually
            pass
        else:
            pass
        self.config(cursor="watch" if busy else "")

    def _run_bg(self, status: str, fn, *args):
        if self._busy:
            messagebox.showinfo(APP_NAME, "An operation is already running.")
            return
        self.set_busy(True, status)
        self.set_progress(0, "0%")
        self.log(status)

        def worker():
            try:
                result = fn(*args)
                self._queue.put(("ok", result))
            except Exception:
                self._queue.put(("err", traceback.format_exc()))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "progress":
                    if isinstance(payload, dict):
                        self.set_progress(payload.get("value", 0), payload.get("label"))
                        if payload.get("status"):
                            self.status_text.set(payload["status"])
                    continue
                self.set_busy(False, "Ready.")
                if kind == "err":
                    self.set_progress(0, "0%")
                    self.log(payload)
                    messagebox.showerror(APP_NAME, "Operation failed. See log for details.")
                else:
                    if isinstance(payload, dict) and payload.get("log"):
                        self.log(payload["log"])
                    if isinstance(payload, dict) and payload.get("info"):
                        self._set_info(payload["info"])
                    if isinstance(payload, dict) and payload.get("status"):
                        self.status_text.set(payload["status"])
                    if isinstance(payload, dict) and "progress" in payload:
                        self.set_progress(payload.get("progress", 100), payload.get("progress_label"))
                    else:
                        self.set_progress(100, "100%")
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _selected_image(self) -> Path:
        p = Path(self.image_path.get().strip().strip('"'))
        if not p:
            raise ValueError("No disc image selected.")
        if not p.exists():
            raise FileNotFoundError(f"Image not found: {p}")
        return p

    def _project_path(self) -> Path:
        p = Path(self.project_dir.get().strip().strip('"'))
        if not p:
            raise ValueError("No project folder selected.")
        return p

    # ---------- actions ----------
    def browse_image(self) -> None:
        path = filedialog.askopenfilename(
            title="Select PS1 disc image (CUE/BIN/ISO)",
            filetypes=[("Disc images", "*.cue *.bin *.iso *.img"), ("All files", "*.*")],
        )
        if path:
            self.image_path.set(path)
            self.log(f"Selected image: {path}")
            self._autofill_tracks(Path(path))

    def browse_track2(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Track 2 / audio track (BIN/WAV)",
            filetypes=[("Track/bin/audio", "*.bin *.wav *.raw"), ("All files", "*.*")],
        )
        if path:
            self.track2_path.set(path)
            self.log(f"Selected track 2: {path}")

    def _autofill_tracks(self, img: Path) -> None:
        """If a CUE is selected (or a sibling CUE exists), auto-fill track 2 path."""
        cue = img if img.suffix.lower() == ".cue" else img.with_suffix(".cue")
        if not cue.exists():
            # look for any cue next to the image
            cues = list(img.parent.glob("*.cue"))
            cue = cues[0] if cues else None
        if not cue or not cue.exists():
            return
        try:
            tracks = parse_cue(cue)
        except Exception:
            return
        # prefer track 2; otherwise first audio/extra track
        t2 = next((t for t in tracks if t.number == 2), None)
        if t2 is None:
            t2 = next((t for t in tracks if t.number != 1), None)
        if t2 and t2.file:
            p = track_path(cue, t2)
            self.track2_path.set(str(p))
            self.log(f"Auto-detected track {t2.number} ({t2.mode}): {p.name}")

    def browse_project(self) -> None:
        path = filedialog.askdirectory(title="Select project folder")
        if path:
            self.project_dir.set(path)

    def _selected_track2(self) -> Path | None:
        raw = self.track2_path.get().strip().strip('"')
        if not raw:
            return None
        p = Path(raw)
        return p if p.exists() else None

    def _all_source_tracks(self, img: Path) -> list[dict]:
        """Resolve all tracks for the selected image, honoring manual track2 override."""
        tracks = []
        try:
            with DiscImage(img) as disc:
                tracks = disc.all_tracks()
        except Exception:
            tracks = []
        manual_t2 = self._selected_track2()
        if manual_t2:
            # replace or add track 2 entry
            found = False
            for t in tracks:
                if t.get("number") == 2:
                    t.update({"file": manual_t2.name, "path": str(manual_t2), "exists": True, "size": manual_t2.stat().st_size, "is_audio": True, "is_data": False, "mode": t.get("mode") or "AUDIO"})
                    found = True
                    break
            if not found:
                tracks.append({"number": 2, "mode": "AUDIO", "file": manual_t2.name, "path": str(manual_t2), "exists": True, "size": manual_t2.stat().st_size, "index01_lba": 0, "is_audio": True, "is_data": False})
        return sorted(tracks, key=lambda x: x.get("number", 999))

    def show_profiles(self) -> None:
        lines = ["Supported game profiles:"]
        for p in list_profiles():
            lines.append(f"- {p.id}: {p.name} [{', '.join(p.serials)}] ({p.platform})")
            if p.notes:
                lines.append(f"    {p.notes}")
        self._set_info("\n".join(lines))

    def detect_image(self) -> None:
        try:
            img = self._selected_image()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        self._run_bg(f"Detecting {img.name}...", self._detect_worker, img)

    def _detect_worker(self, img: Path) -> dict:
        prof, info = detect_game(img)
        self.detected_profile = prof
        self.detected_info = info
        tracks = self._all_source_tracks(img)
        self._tracks = tracks
        lines = [
            "Detection result",
            "=" * 72,
            f"Image:      {info['image']}",
            f"Data track: {Path(info['data_track']).name}",
            f"Mode:       {info['mode']} (sector={info['sector_size']})",
            f"System ID:  {info['system_id']}",
            f"Volume ID:  {info['volume_id']}",
            f"Files:      {info['file_count']}",
            f"Serials:    {', '.join(info.get('serial_candidates', [])[:8]) or '-'}",
            "",
            "Tracks:",
        ]
        if tracks:
            for t in tracks:
                status = "OK" if t.get("exists") else "MISSING"
                size = t.get("size", 0)
                kind = "AUDIO" if t.get("is_audio") else ("DATA" if t.get("is_data") else t.get("mode",""))
                lines.append(f"  Track {t.get('number')}: {kind:<6} {status:<7} {size:>12} B  {t.get('file') or Path(t.get('path','')).name}")
                lines.append(f"           path: {t.get('path')}")
        else:
            lines.append("  (no CUE track info found; treating image as a single data track)")
        lines.append("")
        if prof:
            lines += [
                f"DETECTED:   {prof.name}",
                f"Profile:    {prof.id}",
                f"Platform:   {prof.platform}",
                f"Regions:    {', '.join(prof.regions)}",
                f"Notes:      {prof.notes}",
            ]
        else:
            lines += [
                "DETECTED:   UNKNOWN (no matching profile)",
                "This disc may still be extractable as a generic PS1 ISO9660 image.",
            ]
        return {"info": "\n".join(lines), "log": f"Detection complete: {(prof.name if prof else 'UNKNOWN')} ({len(tracks)} track(s))", "status": f"Detected: {(prof.name if prof else 'UNKNOWN')}"}

    def extract_image(self) -> None:
        try:
            img = self._selected_image()
            project = self._project_path()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        out = project / "extracted"
        if out.exists() and any(out.iterdir()):
            if not messagebox.askyesno(APP_NAME, f"'{out}' is not empty. Extract into it anyway?"):
                return
        self._run_bg(f"Extracting {img.name} (all tracks)...", self._extract_worker, img, project)

    def _extract_worker(self, img: Path, project: Path) -> dict:
        out = project / "extracted"
        tracks_dir = project / "tracks"
        _safe_mkdir(out)
        _safe_mkdir(tracks_dir)

        self._queue.put(("progress", {"value": 2, "label": "2%", "status": "Opening disc image..."}))
        # 1) Extract data track filesystem
        with DiscImage(img) as disc:
            pvd, items = collect_files(disc)
            tracks = disc.all_tracks()
            files = [it for it in items if not it[1].is_dir]
            total_files = max(1, len(files))
            count = 0
            total = 0
            for path, rec in items:
                dest = out.joinpath(*[sanitize_name(p) for p in path.split("/")])
                if rec.is_dir:
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                data = disc.read_user_bytes(rec.lba, rec.size)
                dest.write_bytes(data)
                count += 1
                total += len(data)
                if count % 10 == 0 or count == total_files:
                    pct = 5 + (count / total_files) * 75
                    self._queue.put(("progress", {"value": pct, "label": f"{int(pct)}%", "status": f"Extracting data files... {count}/{total_files}"}))

        # honor manual track2 override when CUE gave no/partial tracks
        merged_tracks = self._all_source_tracks(img) or tracks

        # 2) Copy/export extra tracks (Track 2 audio etc.)
        track_reports = []
        total_tracks = max(1, len(merged_tracks))
        for i, t in enumerate(merged_tracks, start=1):
            pct = 80 + (i - 1) / total_tracks * 18
            self._queue.put(("progress", {"value": pct, "label": f"{int(pct)}%", "status": f"Processing track {t.get('number')}..."}))
            src = Path(t.get("path", ""))
            tnum = t.get("number")
            is_audio = bool(t.get("is_audio"))
            is_data = bool(t.get("is_data"))
            report = {"number": tnum, "mode": t.get("mode"), "source": str(src), "exists": src.exists(), "is_audio": is_audio}
            if not src.exists():
                report["status"] = "missing"
                track_reports.append(report)
                continue
            # copy raw track file
            raw_dest = tracks_dir / src.name
            if src.resolve() != raw_dest.resolve():
                shutil.copy2(src, raw_dest)
            report["copied_to"] = str(raw_dest)
            report["size"] = src.stat().st_size
            # also export audio tracks as WAV for easy use in native port/tooling
            if is_audio:
                wav_dest = tracks_dir / f"track{int(tnum):02d}.wav"
                try:
                    wav_bytes = export_audio_track_as_wav(src, wav_dest)
                    report["wav"] = str(wav_dest)
                    report["wav_bytes"] = wav_bytes
                    report["status"] = "copied+wav"
                except Exception as e:
                    report["wav_error"] = str(e)
                    report["status"] = "copied"
            elif is_data:
                report["status"] = "copied(data)"
            else:
                report["status"] = "copied"
            track_reports.append(report)

        self._queue.put(("progress", {"value": 99, "label": "99%", "status": "Writing manifest..."}))
        manifest = {
            "source_image": str(img),
            "extracted_to": str(out),
            "tracks_dir": str(tracks_dir),
            "file_count": count,
            "total_bytes": total,
            "system_id": pvd["system_id"],
            "volume_id": pvd["volume_id"],
            "tracks": track_reports,
        }
        (project / "romhactor.extract.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (out / "_extract_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        lines = [
            "Extract complete",
            "=" * 72,
            f"Source:     {img}",
            f"Data files: {count} ({total} bytes)",
            f"Extracted:  {out}",
            f"Tracks dir: {tracks_dir}",
            "",
            "Tracks:",
        ]
        for r in track_reports:
            extra = f" -> wav: {Path(r['wav']).name}" if r.get('wav') else ""
            size = r.get('size', 0)
            lines.append(f"  Track {r.get('number')}: {r.get('mode','?'):<8} {r.get('status','?'):<12} {size:>12} B  {Path(r.get('source','')).name}{extra}")
        if not track_reports:
            lines.append("  (no separate track files found)")
        return {"log": f"Extracted {count} data files + {len(track_reports)} track(s) to {project}", "status": f"Extracted {count} files, {len(track_reports)} track(s).", "info": "\n".join(lines), "progress": 100, "progress_label": "100%"}

    # ---------- Run variant ----------
    def prepare_native_port(self) -> None:
        try:
            img = self._selected_image()
            project = self._project_path()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        self._run_bg("Preparing native port project...", self._prepare_native_port_worker, img, project)

    def _prepare_native_port_worker(self, img: Path, project: Path) -> dict:
        prof, info = detect_game(img)
        _safe_mkdir(project)
        extracted = project / "extracted"
        # extract if needed
        if not extracted.exists() or not any(extracted.iterdir()):
            self._extract_worker(img, project)
        manifest = {
            "project_type": "romhactor-run",
            "variant": "run",
            "source_image": str(img),
            "detected_profile": getattr(prof, "id", None),
            "detected_name": getattr(prof, "name", None),
            "info": info,
            "status": "foundation-prepared",
            "pipeline": [
                {"step": "detect_rom", "status": "done"},
                {"step": "extract_assets", "status": "done" if extracted.exists() else "pending"},
                {"step": "analyze_formats", "status": "pending"},
                {"step": "build_native_runtime", "status": "pending"},
                {"step": "package_windows_port", "status": "pending"},
            ],
            "notes": [
                "This project was prepared by RomHactor Run.",
                "No ROM data is stored in the RomHactor source repo.",
                "Native port runtime/engine is under development; this manifest tracks the pipeline.",
            ],
        }
        (project / "romhactor.project.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        lines = [
            "Native port project prepared",
            "=" * 72,
            f"Project:  {project}",
            f"Game:     {getattr(prof, 'name', 'UNKNOWN')}",
            f"Profile:  {getattr(prof, 'id', 'unknown')}",
            f"Source:   {img}",
            "",
            "Pipeline:",
        ]
        for step in manifest["pipeline"]:
            lines.append(f"  [{step['status']:<7}] {step['step']}")
        lines += [
            "",
            "Next (engine milestone): reverse-engineer formats and implement native runtime for this profile.",
            "The 'Build / Run' action will launch the native port once the runtime exists.",
        ]
        return {"info": "\n".join(lines), "log": f"Native port project prepared at {project}", "status": "Native port project prepared (foundation)."}

    def run_native_port(self) -> None:
        project = self._project_path()
        manifest_path = project / "romhactor.project.json"
        extract_manifest = project / "romhactor.extract.json"
        if not manifest_path.exists() and not extract_manifest.exists():
            messagebox.showinfo(APP_NAME, "No prepared project found. Click 'Prepare Native Port Project' (or Extract) first.")
            return
        # Launch the native Windows player shell for the project.
        try:
            from .player import PlayerWindow
            PlayerWindow(self, project)
            self.log(f"Opened native player for project: {project}")
            self.status_text.set("Native player opened.")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Failed to open native player: {e}")
            self.log(f"Failed to open native player: {e}")

    def create_desktop_shortcut(self) -> None:
        try:
            project = self._project_path()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return

        manifest_path = project / "romhactor.project.json"
        extract_manifest = project / "romhactor.extract.json"
        if not manifest_path.exists() and not extract_manifest.exists():
            messagebox.showinfo(APP_NAME, "No prepared project found. Click 'Prepare Native Port Project' (or Extract) first.")
            return

        # Determine game name for shortcut
        data = {}
        try:
            if manifest_path.exists():
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
            elif extract_manifest.exists():
                data = json.loads(extract_manifest.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        game_name = data.get("detected_name") or data.get("volume_id") or "RomHactor Game"
        safe_name = "".join(c for c in game_name if c not in '\\/:*?"<>|').strip() or "RomHactor Game"
        shortcut_name = f"{safe_name} (RomHactor).lnk"

        # Build launch command: boot straight into the player (not the builder window).
        if getattr(sys, "frozen", False):
            here = Path(sys.executable).parent
            player_exe = here / "RomHactorPlayer.exe"
            if player_exe.exists():
                target = str(player_exe)
                arguments = f'"{project}"'
            else:
                target = sys.executable
                arguments = f'--variant run --project "{project}" --launch'
            workdir = str(here)
        else:
            repo_root = Path(__file__).resolve().parents[2]
            # prefer the built standalone player if it exists
            player_exe = repo_root / "dist" / "RomHactorPlayer.exe"
            if player_exe.exists():
                target = str(player_exe)
                arguments = f'"{project}"'
                workdir = str(player_exe.parent)
            else:
                target = sys.executable
                arguments = f'"{repo_root / "romhactor_player_entry.py"}" "{project}"'
                workdir = str(repo_root)

        # Create shortcut via PowerShell/WScript.Shell (no extra deps)
        ps = (
            "param($Name,$Target,$Arguments,$WorkDir,$Icon)\n"
            "$desktop = [Environment]::GetFolderPath('Desktop')\n"
            "$path = Join-Path $desktop $Name\n"
            "$wsh = New-Object -ComObject WScript.Shell\n"
            "$sc = $wsh.CreateShortcut($path)\n"
            "$sc.TargetPath = $Target\n"
            "$sc.Arguments = $Arguments\n"
            "$sc.WorkingDirectory = $WorkDir\n"
            "if ($Icon -and (Test-Path $Icon)) { $sc.IconLocation = $Icon }\n"
            "$sc.Description = 'RomHactor native project launcher'\n"
            "$sc.Save()\n"
            "Write-Output $path\n"
        )
        try:
            ps_path = project / "_create_shortcut.ps1"
            ps_path.write_text(ps, encoding="utf-8")
            cmd = [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ps_path),
                "-Name", shortcut_name,
                "-Target", target,
                "-Arguments", arguments,
                "-WorkDir", workdir,
                "-Icon", target if getattr(sys, "frozen", False) else "",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            try:
                ps_path.unlink(missing_ok=True)
            except Exception:
                pass
            if res.returncode != 0:
                err = (res.stderr or res.stdout or "Unknown error").strip()
                raise RuntimeError(err)
            out_path = (res.stdout or "").strip().splitlines()[-1].strip() if res.stdout else str(Path.home() / "Desktop" / shortcut_name)
            self.log(f"Desktop shortcut created: {out_path}")
            self.log(f"  Target: {target}")
            self.log(f"  Args: {arguments}")
            self.status_text.set("Desktop shortcut created.")
            messagebox.showinfo(APP_NAME, f"Desktop shortcut created:\n{out_path}\n\nThis will open the RomHactor native player for:\n{game_name}\n\nProject: {project}")
        except Exception as e:
            messagebox.showerror(APP_NAME, f"Failed to create desktop shortcut: {e}")
            self.log(f"Failed to create desktop shortcut: {e}")

    # ---------- Rebuild variant ----------
    def prepare_mod_project(self) -> None:
        try:
            img = self._selected_image()
            project = self._project_path()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        self._run_bg("Preparing mod project...", self._prepare_mod_project_worker, img, project)

    def _prepare_mod_project_worker(self, img: Path, project: Path) -> dict:
        prof, info = detect_game(img)
        _safe_mkdir(project)
        manifest = {
            "project_type": "romhactor-rebuild",
            "variant": "rebuild",
            "source_image": str(img),
            "detected_profile": getattr(prof, "id", None),
            "detected_name": getattr(prof, "name", None),
            "info": info,
            "status": "foundation-prepared",
            "tools": {
                "extract": "available",
                "format_scan": "foundation",
                "asset_viewers": "planned",
                "text_script_editor": "planned",
                "model_texture_tools": "planned",
                "rebuild_bootable_image": "planned",
            },
        }
        (project / "romhactor.project.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        lines = [
            "Rebuild/mod project prepared",
            "=" * 72,
            f"Project:  {project}",
            f"Game:     {getattr(prof, 'name', 'UNKNOWN')}",
            f"Profile:  {getattr(prof, 'id', 'unknown')}",
            f"Source:   {img}",
            "",
            "Tool status:",
        ]
        for k, v in manifest["tools"].items():
            lines.append(f"  - {k}: {v}")
        lines += ["", "Use 'Extract Files' to extract the disc filesystem into the project, then format tools can be run on the extracted assets."]
        return {"info": "\n".join(lines), "log": f"Mod project prepared at {project}", "status": "Mod project prepared."}

    def scan_formats(self) -> None:
        # Scan extracted folder if present, else scan image listing
        project = self._project_path()
        extracted = project / "extracted"
        if extracted.exists():
            self._run_bg("Scanning extracted files...", self._scan_extracted_worker, extracted)
            return
        try:
            img = self._selected_image()
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        self._run_bg("Scanning disc image...", self._scan_image_worker, img)

    def _scan_image_worker(self, img: Path) -> dict:
        with DiscImage(img) as disc:
            pvd, items = collect_files(disc)
            files = [p for p, r in items if not r.is_dir]
        return self._format_scan_report(files, source=str(img))

    def _scan_extracted_worker(self, root: Path) -> dict:
        files = []
        for p in root.rglob("*"):
            if p.is_file():
                files.append(p.relative_to(root).as_posix())
        return self._format_scan_report(files, source=str(root))

    def _format_scan_report(self, files: list[str], source: str) -> dict:
        from collections import Counter
        ext = Counter()
        for f in files:
            name = f.rsplit("/", 1)[-1]
            if "." in name:
                ext[name.rsplit(".", 1)[-1].upper()] += 1
            else:
                ext["(no ext)"] += 1
        lines = [
            "Format scan (foundation)",
            "=" * 72,
            f"Source: {source}",
            f"Files:  {len(files)}",
            "",
            "By extension:",
        ]
        for k, v in ext.most_common():
            lines.append(f"  {k:>10}  {v}")
        lines += [
            "",
            "Notes:",
            "- This is a basic extension census. Next step is per-game magic/signature/structure detection",
            "  (TIM textures, archives, scripts, models, maps) for MML1/MML2.",
        ]
        return {"info": "\n".join(lines), "log": f"Scanned {len(files)} files from {source}", "status": "Format scan complete."}

    def rebuild_image(self) -> None:
        messagebox.showinfo(
            APP_NAME,
            "Rebuild is a planned milestone.\n\n"
            "Planned flow:\n"
            "1. Extract original image to a project\n"
            "2. Apply edits (files/tools/patches)\n"
            "3. Repack filesystem and rebuild a bootable PS1 BIN/CUE\n\n"
            "We need the per-game file layout/write constraints first (MML1/MML2)."
        )
        self.log("Rebuild requested: planned milestone (not implemented yet).")


def run_gui(variant: str = "rebuild", project_dir: str | None = None, auto_launch: bool = False) -> None:
    app = RomHactorApp(variant_key=variant, project_dir=project_dir, auto_launch=auto_launch)
    app.mainloop()

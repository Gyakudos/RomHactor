from __future__ import annotations

import json
import os
import queue
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .. import __version__
from ..core.ps1_disc import DiscImage, collect_files, sanitize_name
from ..games import detect_game, list_profiles
from ..variants import RUN, REBUILD, get_variant


APP_NAME = "RomHactor"


def _safe_mkdir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


class RomHactorApp(tk.Tk):
    def __init__(self, variant_key: str = "rebuild"):
        super().__init__()
        self.variant = get_variant(variant_key)
        self.title(f"{self.variant.title} v{__version__}")
        self.geometry("1100x720")
        self.minsize(980, 640)

        self.image_path = tk.StringVar()
        self.project_dir = tk.StringVar(value=str(Path.cwd() / "projects"))
        self.status_text = tk.StringVar(value="Ready. Select a legally obtained disc image to begin.")
        self.detected_profile = None
        self.detected_info = None
        self._busy = False
        self._queue: queue.Queue = queue.Queue()

        self._build_ui()
        self._poll_queue()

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
        ttk.Label(src, text="Image:").grid(row=0, column=0, sticky="w")
        ttk.Entry(src, textvariable=self.image_path).grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Button(src, text="Browse...", command=self.browse_image).grid(row=0, column=2)
        ttk.Button(src, text="Detect", command=self.detect_image).grid(row=0, column=3, padx=(6, 0))

        ttk.Label(src, text="Project folder:").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(src, textvariable=self.project_dir).grid(row=1, column=1, sticky="ew", padx=8, pady=(8, 0))
        ttk.Button(src, text="Browse...", command=self.browse_project).grid(row=1, column=2, pady=(8, 0))
        ttk.Button(src, text="Extract Files", command=self.extract_image).grid(row=1, column=3, padx=(6, 0), pady=(8, 0))

        # Variant action bar
        actions = ttk.LabelFrame(body, text="Actions", padding=10)
        actions.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        if self.variant.key == RUN.key:
            ttk.Button(actions, text="Prepare Native Port Project", command=self.prepare_native_port).grid(row=0, column=0, padx=(0, 8))
            ttk.Button(actions, text="Build / Run (when available)", command=self.run_native_port).grid(row=0, column=1, padx=(0, 8))
            ttk.Label(actions, text="Run mode: imports your ROM, extracts assets, and will feed the native Windows port runtime.").grid(row=0, column=2, sticky="w")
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
        bottom.columnconfigure(0, weight=1)
        ttk.Label(bottom, textvariable=self.status_text).grid(row=0, column=0, sticky="w")
        ttk.Button(bottom, text="Show Supported Games", command=self.show_profiles).grid(row=0, column=1)

        self._set_info(self._welcome_text())
        self.log(f"{self.variant.title} started.")
        self.log("No ROM is bundled. Import your own legally obtained disc image.")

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

    def set_busy(self, busy: bool, status: str | None = None) -> None:
        self._busy = busy
        if status:
            self.status_text.set(status)
        self.config(cursor="watch" if busy else "")

    def _run_bg(self, status: str, fn, *args):
        if self._busy:
            messagebox.showinfo(APP_NAME, "An operation is already running.")
            return
        self.set_busy(True, status)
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
                self.set_busy(False, "Ready.")
                if kind == "err":
                    self.log(payload)
                    messagebox.showerror(APP_NAME, "Operation failed. See log for details.")
                else:
                    if isinstance(payload, dict) and payload.get("log"):
                        self.log(payload["log"])
                    if isinstance(payload, dict) and payload.get("info"):
                        self._set_info(payload["info"])
                    if isinstance(payload, dict) and payload.get("status"):
                        self.status_text.set(payload["status"])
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

    def browse_project(self) -> None:
        path = filedialog.askdirectory(title="Select project folder")
        if path:
            self.project_dir.set(path)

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
        ]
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
        return {"info": "\n".join(lines), "log": f"Detection complete: {(prof.name if prof else 'UNKNOWN')}", "status": f"Detected: {(prof.name if prof else 'UNKNOWN')}"}

    def extract_image(self) -> None:
        try:
            img = self._selected_image()
            out = self._project_path() / "extracted"
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return
        if out.exists() and any(out.iterdir()):
            if not messagebox.askyesno(APP_NAME, f"'{out}' is not empty. Extract into it anyway?"):
                return
        self._run_bg(f"Extracting {img.name}...", self._extract_worker, img, out)

    def _extract_worker(self, img: Path, out: Path) -> dict:
        _safe_mkdir(out)
        with DiscImage(img) as disc:
            pvd, items = collect_files(disc)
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
        manifest = {
            "source_image": str(img),
            "extracted_to": str(out),
            "file_count": count,
            "total_bytes": total,
            "system_id": pvd["system_id"],
            "volume_id": pvd["volume_id"],
        }
        (out / "_extract_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return {"log": f"Extracted {count} files ({total} bytes) to {out}", "status": f"Extracted {count} files.", "info": self.info_text.get("1.0", "end") + f"\n\nLast extract:\n  Files: {count}\n  Bytes: {total}\n  Out:   {out}"}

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
            self._extract_worker(img, extracted)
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
        manifest = project / "romhactor.project.json"
        if not manifest.exists():
            messagebox.showinfo(APP_NAME, "No prepared project found. Click 'Prepare Native Port Project' first.")
            return
        data = json.loads(manifest.read_text(encoding="utf-8"))
        game = data.get("detected_name") or "this game"
        messagebox.showinfo(
            APP_NAME,
            f"Native runtime not built yet for {game}.\n\n"
            "What is ready now:\n"
            "- ROM detection and asset extraction\n"
            "- Project manifest/pipeline scaffold\n\n"
            "Next milestone: implement the native Windows runtime/engine for the detected profile, then this button will build/run it natively (no emulator)."
        )
        self.log("Build/Run requested: native runtime not yet implemented for this profile (foundation stage).")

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


def run_gui(variant: str = "rebuild") -> None:
    app = RomHactorApp(variant_key=variant)
    app.mainloop()

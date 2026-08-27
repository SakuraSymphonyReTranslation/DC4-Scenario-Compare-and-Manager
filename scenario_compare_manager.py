#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime
import os
import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


TITLE_RE = re.compile(r"^@s◆(.*)◆$")
JP_CHAR_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff66-\uff9f]")

LOG_FILE = Path(__file__).resolve().parent / "save_log.txt"


@dataclass
class ScenarioEntry:
    file_name: str
    index: int
    jp: str
    id_text: str
    ref_id_text: str
    target_body: str
    ref_body: str

    @property
    def status(self) -> str:
        value = (self.id_text or "").strip()
        if not value:
            return "Missing"
        if value.strip() == self.jp.strip():
            return "Needs Review"
        return "Translated"


def extract_body(message: str) -> str:
    if not isinstance(message, str):
        return ""
    m = TITLE_RE.match(message)
    if not m:
        return ""
    return m.group(1)


def contains_japanese(text: str) -> bool:
    return bool(JP_CHAR_RE.search(text or ""))


def split_segments(text: str, separator: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []

    parts = [raw]
    sep = separator or ""
    if sep:
        expanded: list[str] = []
        for p in parts:
            expanded.extend(p.split(sep))
        parts = expanded

    expanded2: list[str] = []
    for p in parts:
        expanded2.extend(re.split(r"\s*/\s*", p))

    out: list[str] = []
    for s in expanded2:
        v = s.strip()
        if v:
            out.append(v)
    return out


def guess_jp_body(j_body: str, t_body: str, r_body: str, separator: str) -> str:
    for cand in (j_body, t_body, r_body):
        for seg in split_segments(cand, separator):
            if contains_japanese(seg):
                return seg

    for cand in (j_body, t_body, r_body):
        segs = split_segments(cand, separator)
        if segs:
            return segs[0]
        if (cand or "").strip():
            return cand.strip()
    return ""


def extract_clean_id(value: str, jp: str, separator: str) -> str:
    text = (value or "").strip()
    jp_text = (jp or "").strip()
    if not text:
        return ""

    # Fast path: already plain non-Japanese Indonesian text.
    if not contains_japanese(text):
        return text

    segments = split_segments(text, separator)
    if not segments:
        return ""

    candidates = [s for s in segments if s.strip() != jp_text]
    if not candidates:
        return ""

    non_jp = [s for s in candidates if not contains_japanese(s)]
    if non_jp:
        return non_jp[-1].strip()

    # No non-Japanese segment available -> treat as untranslated
    return ""


def parse_id_from_body(body: str, jp: str, separator: str) -> str:
    body = (body or "").strip()
    jp = (jp or "").strip()
    if not body:
        return ""
    if jp and body == jp:
        return ""
    return extract_clean_id(body, jp, separator).strip()


def normalize_ref_id(ref_body: str, jp: str, separator: str) -> str:
    if not ref_body:
        return ""
    return extract_clean_id(ref_body, jp, separator).strip()


class ScenarioCompareManager(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Scenario Compare and Manager")
        self.geometry("1500x900")
        self.minsize(1200, 760)

        self.entries: list[ScenarioEntry] = []
        self.filtered_indices: list[int] = []
        self.selected_index: int | None = None

        self.file_to_rows: dict[str, list[int]] = {}

        self._build_ui()
        self.apply_theme("Dark")
        self._set_default_paths()
        self.load_data()

    def apply_theme(self, theme_name: str) -> None:
        theme = (theme_name or "Dark").lower()
        style = ttk.Style(self)

        if theme == "dark":
            bg_dark = "#1e1e2e"
            bg_input = "#181825"
            bg_btn = "#313244"
            fg_dark = "#f8f8f2"       # Bright crisp white
            border_col = "#45475a"
            accent_col = "#89b4fa"

            self.configure(bg=bg_dark)
            try:
                style.theme_use("clam")
            except Exception:
                pass

            style.configure(".", background=bg_dark, foreground=fg_dark)
            style.configure("TFrame", background=bg_dark)
            style.configure("TLabelframe", background=bg_dark, foreground=fg_dark, bordercolor=border_col)
            style.configure("TLabelframe.Label", background=bg_dark, foreground=accent_col, font=("", 9, "bold"))
            style.configure("TLabel", background=bg_dark, foreground=fg_dark)
            style.configure("TCheckbutton", background=bg_dark, foreground=fg_dark)
            style.map("TCheckbutton", background=[("active", bg_dark)], foreground=[("active", fg_dark)])

            style.configure("TButton", background=bg_btn, foreground=fg_dark, bordercolor=border_col, padding=3)
            style.map("TButton", background=[("active", "#45475a"), ("pressed", "#585b70")], foreground=[("active", "#ffffff")])

            style.configure("TEntry", fieldbackground=bg_input, foreground=fg_dark, insertcolor=fg_dark, bordercolor=border_col)
            style.map("TEntry", fieldbackground=[("focus", "#1e1e2e")], foreground=[("focus", "#ffffff")])

            style.configure("TCombobox", fieldbackground=bg_input, foreground=fg_dark, selectbackground="#45475a", selectforeground="#ffffff")
            style.map("TCombobox", fieldbackground=[("readonly", bg_input)], foreground=[("readonly", fg_dark)])

            style.configure("Treeview", background=bg_input, fieldbackground=bg_input, foreground=fg_dark, bordercolor=border_col, rowheight=24)
            style.configure("Treeview.Heading", background=bg_btn, foreground=fg_dark, bordercolor=border_col, font=("", 9, "bold"))
            style.map("Treeview", background=[("selected", "#45475a")], foreground=[("selected", "#ffffff")])

            # Text boxes (with disabled state contrast fix)
            for tb in (self.jp_text, self.ref_text, self.id_text):
                try:
                    tb.configure(
                        bg=bg_input,
                        fg=fg_dark,
                        insertbackground=fg_dark,
                        selectbackground="#45475a",
                        selectforeground="#ffffff",
                        disabledbackground=bg_input,
                        disabledforeground="#e0e0e0"
                    )
                except Exception:
                    tb.configure(bg=bg_input, fg=fg_dark, insertbackground=fg_dark)

            # Wide, easy-to-drag Scrollbar for Dark Mode
            style.configure(
                "Vertical.TScrollbar",
                width=20,
                arrowsize=16,
                troughcolor=bg_input,
                background="#45475a",
                bordercolor=bg_dark,
                relief="flat"
            )
            style.map(
                "Vertical.TScrollbar",
                background=[("active", "#585b70"), ("pressed", "#89b4fa")]
            )

            # Neutral high-contrast text for all rows (no green background on translated)
            self.tree.tag_configure("translated", background="#181825", foreground="#f8f8f2")
            self.tree.tag_configure("missing", background="#381c24", foreground="#f8f8f2")
            self.tree.tag_configure("review", background="#362d16", foreground="#f8f8f2")

        else:
            bg_light = "#f5f5f7"
            fg_light = "#1c1c1e"
            bg_input = "#ffffff"
            bg_btn = "#e5e5ea"

            self.configure(bg=bg_light)
            try:
                style.theme_use("vista" if "vista" in style.theme_names() else "default")
            except Exception:
                pass

            style.configure(".", background=bg_light, foreground=fg_light)
            style.configure("TFrame", background=bg_light)
            style.configure("TLabelframe", background=bg_light, foreground=fg_light)
            style.configure("TLabelframe.Label", background=bg_light, foreground="#0066cc", font=("", 9, "bold"))
            style.configure("TLabel", background=bg_light, foreground=fg_light)
            style.configure("TCheckbutton", background=bg_light, foreground=fg_light)

            style.configure("TButton", background=bg_btn, foreground=fg_light, padding=3)
            style.configure("TEntry", fieldbackground=bg_input, foreground=fg_light, insertcolor=fg_light)
            style.configure("TCombobox", fieldbackground=bg_input, foreground=fg_light)

            style.configure("Treeview", background=bg_input, fieldbackground=bg_input, foreground=fg_light, rowheight=22)
            style.configure("Treeview.Heading", font=("", 9, "bold"))
            style.configure("Vertical.TScrollbar", width=20, arrowsize=16)

            for tb in (self.jp_text, self.ref_text, self.id_text):
                try:
                    tb.configure(
                        bg=bg_input,
                        fg=fg_light,
                        insertbackground=fg_light,
                        selectbackground="#0078d4",
                        selectforeground="#ffffff",
                        disabledbackground="#f0f0f0",
                        disabledforeground="#444444"
                    )
                except Exception:
                    tb.configure(bg=bg_input, fg=fg_light, insertbackground=fg_light)

            self.tree.tag_configure("translated", background="#ffffff", foreground="#1c1c1e")
            self.tree.tag_configure("missing", background="#ffe9e9", foreground="#1c1c1e")
            self.tree.tag_configure("review", background="#fff9de", foreground="#1c1c1e")

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=8)
        top.pack(fill=tk.X)

        ttk.Label(top, text="18+ Target JSON:").grid(row=0, column=0, sticky="w")
        self.target_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.target_var, width=110).grid(
            row=0, column=1, sticky="ew", padx=(6, 4)
        )
        ttk.Button(top, text="Browse", command=self.pick_target_dir).grid(row=0, column=2)

        ttk.Label(top, text="JP Base JSON (18+):").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.jp_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.jp_var, width=110).grid(
            row=1, column=1, sticky="ew", padx=(6, 4), pady=(6, 0)
        )
        ttk.Button(top, text="Browse", command=self.pick_jp_dir).grid(row=1, column=2, pady=(6, 0))

        ttk.Label(top, text="ID Reference JSON (all-age):").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.ref_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.ref_var, width=110).grid(
            row=2, column=1, sticky="ew", padx=(6, 4), pady=(6, 0)
        )
        ttk.Button(top, text="Browse", command=self.pick_ref_dir).grid(row=2, column=2, pady=(6, 0))

        options = ttk.Frame(self, padding=(8, 4))
        options.pack(fill=tk.X)

        ttk.Label(options, text="Theme:").pack(side=tk.LEFT)
        self.theme_var = tk.StringVar(value="Dark")
        theme_combo = ttk.Combobox(
            options,
            textvariable=self.theme_var,
            values=["Dark", "Light"],
            width=7,
            state="readonly",
        )
        theme_combo.pack(side=tk.LEFT, padx=(4, 12))
        theme_combo.bind("<<ComboboxSelected>>", lambda _e: self.apply_theme(self.theme_var.get()))

        ttk.Label(options, text="Save Mode:").pack(side=tk.LEFT)
        self.mode_var = tk.StringVar(value="jp_id")
        ttk.Combobox(
            options,
            textvariable=self.mode_var,
            values=["jp_id", "id_only", "jp_only"],
            width=12,
            state="readonly",
        ).pack(side=tk.LEFT, padx=(6, 12))

        ttk.Label(options, text="Separator:").pack(side=tk.LEFT)
        self.separator_var = tk.StringVar(value=" / ")
        ttk.Entry(options, textvariable=self.separator_var, width=8).pack(side=tk.LEFT, padx=(6, 12))

        self.missing_only_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options,
            text="Missing only",
            variable=self.missing_only_var,
            command=self.refresh_tree,
        ).pack(side=tk.LEFT)

        ttk.Label(options, text="Filter (JP/ID):").pack(side=tk.LEFT, padx=(16, 6))
        self.filter_var = tk.StringVar()
        filter_entry = ttk.Entry(options, textvariable=self.filter_var, width=38)
        filter_entry.pack(side=tk.LEFT)
        filter_entry.bind("<KeyRelease>", lambda _e: self.refresh_tree())

        ttk.Button(options, text="Load Data", command=self.load_data).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(options, text="Save To 18+ JSON", command=self.save_all).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(options, text="Auto-fill Missing", command=self.autofill_missing).pack(side=tk.RIGHT, padx=(8, 0))
        ttk.Button(options, text="Export Missing Report", command=self.export_missing_report).pack(side=tk.RIGHT)
        ttk.Button(options, text="View Log", command=self.view_log).pack(side=tk.RIGHT, padx=(0, 8))

        self.stats_var = tk.StringVar(value="No data")
        ttk.Label(self, textvariable=self.stats_var, padding=(10, 0, 10, 8)).pack(fill=tk.X)

        split = ttk.Panedwindow(self, orient=tk.HORIZONTAL)
        split.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        left = ttk.Frame(split)
        split.add(left, weight=3)

        cols = ("file", "idx", "status", "jp", "id", "ref")
        self.tree = ttk.Treeview(left, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("file", text="File")
        self.tree.heading("idx", text="#")
        self.tree.heading("status", text="Status")
        self.tree.heading("jp", text="Japanese")
        self.tree.heading("id", text="Current Indonesian")
        self.tree.heading("ref", text="Reference Indonesian")

        self.tree.column("file", width=110, anchor="w")
        self.tree.column("idx", width=55, anchor="center")
        self.tree.column("status", width=105, anchor="center")
        self.tree.column("jp", width=320, anchor="w")
        self.tree.column("id", width=340, anchor="w")
        self.tree.column("ref", width=340, anchor="w")

        self.tree.tag_configure("missing", background="#ffe9e9")
        self.tree.tag_configure("translated", background="#eaffea")
        self.tree.tag_configure("review", background="#fff9de")

        yscroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", lambda _e: self.apply_current_edit())
        self.tree.bind("<MouseWheel>", lambda e: self.tree.yview_scroll(int(-1 * (e.delta / 120)), "units") if e.delta else None)

        right = ttk.Frame(split, padding=8)
        split.add(right, weight=2)

        ttk.Label(right, text="Selected Entry", font=("", 11, "bold")).pack(anchor="w")
        self.sel_info_var = tk.StringVar(value="-")
        ttk.Label(right, textvariable=self.sel_info_var).pack(anchor="w", pady=(2, 8))

        jp_frame = ttk.LabelFrame(right, text="Japanese (Original)")
        jp_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self.jp_text = tk.Text(jp_frame, height=6, wrap="word")
        self.jp_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self.jp_text.configure(state="disabled")

        ref_frame = ttk.LabelFrame(right, text="Indonesian (Reference)")
        ref_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        self.ref_text = tk.Text(ref_frame, height=5, wrap="word")
        self.ref_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        self.ref_text.configure(state="disabled")

        id_frame = ttk.LabelFrame(right, text="Indonesian (Editable)")
        id_frame.pack(fill=tk.BOTH, expand=True)
        self.id_text = tk.Text(id_frame, height=7, wrap="word")
        self.id_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        btns = ttk.Frame(right)
        btns.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(btns, text="Apply Edit", command=self.apply_current_edit).pack(side=tk.LEFT)
        ttk.Button(btns, text="Use Reference", command=self.use_reference_for_selected).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Clean Selected ID", command=self.clean_selected_translation).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Clean All IDs", command=self.clean_all_translations).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Clear", command=self.clear_selected_translation).pack(side=tk.LEFT, padx=6)
        ttk.Button(btns, text="Prev Missing", command=lambda: self.jump_missing(-1)).pack(side=tk.RIGHT, padx=6)
        ttk.Button(btns, text="Next Missing", command=lambda: self.jump_missing(1)).pack(side=tk.RIGHT)

        self.preview_var = tk.StringVar(value="Preview: -")
        ttk.Label(right, textvariable=self.preview_var, padding=(0, 8, 0, 0)).pack(anchor="w")

        top.columnconfigure(1, weight=1)

    def _set_default_paths(self) -> None:
        here = Path(__file__).resolve().parent
        game_root = here.parents[1]

        target = game_root / "indo json" / "18+ json"
        jp_dir = game_root / "DC4Patch a" / "DC4Patch a" / "dc4_sce" / "json_output"
        ref_dir = game_root / "DC4Patch a" / "DC4Patch a" / "dc4_sce" / "json_patched"

        self.target_var.set(str(target))
        self.jp_var.set(str(jp_dir))
        self.ref_var.set(str(ref_dir))

    def pick_target_dir(self) -> None:
        picked = filedialog.askdirectory(initialdir=self.target_var.get() or ".")
        if picked:
            self.target_var.set(picked)

    def pick_jp_dir(self) -> None:
        picked = filedialog.askdirectory(initialdir=self.jp_var.get() or ".")
        if picked:
            self.jp_var.set(picked)

    def pick_ref_dir(self) -> None:
        picked = filedialog.askdirectory(initialdir=self.ref_var.get() or ".")
        if picked:
            self.ref_var.set(picked)

    def _read_json_entries(self, path: Path) -> list[dict]:
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return []

    def load_data(self) -> None:
        target_dir = Path(self.target_var.get())
        jp_dir = Path(self.jp_var.get())
        ref_dir = Path(self.ref_var.get())
        separator = self.separator_var.get()

        if not target_dir.exists():
            messagebox.showerror("Error", f"Target folder not found:\n{target_dir}")
            return

        entries: list[ScenarioEntry] = []
        file_to_rows: dict[str, list[int]] = {}

        files = sorted(target_dir.glob("sce_*.json"))
        for file_path in files:
            name = file_path.name
            target_rows = self._read_json_entries(file_path)
            jp_rows = self._read_json_entries(jp_dir / name) or target_rows
            ref_rows = self._read_json_entries(ref_dir / name)

            file_to_rows[name] = []
            row_count = max(len(target_rows), len(jp_rows), len(ref_rows))
            for idx in range(row_count):
                t_msg = target_rows[idx].get("message", "") if idx < len(target_rows) else ""
                j_msg = jp_rows[idx].get("message", "") if idx < len(jp_rows) else ""
                r_msg = ref_rows[idx].get("message", "") if idx < len(ref_rows) else ""

                j_body = extract_body(j_msg)
                t_body = extract_body(t_msg)
                r_body = extract_body(r_msg)
                jp_body = guess_jp_body(j_body, t_body, r_body, separator)
                if not jp_body:
                    continue

                id_current = parse_id_from_body(t_body, jp_body, separator).strip()
                ref_id = normalize_ref_id(r_body, jp_body, separator).strip()
                entry = ScenarioEntry(
                    file_name=name,
                    index=idx,
                    jp=jp_body,
                    id_text=id_current,
                    ref_id_text=ref_id,
                    target_body=t_body,
                    ref_body=r_body,
                )
                file_to_rows[name].append(len(entries))
                entries.append(entry)

        self.entries = entries
        self.file_to_rows = file_to_rows
        self.selected_index = None
        self.refresh_tree()

    def _entry_matches_filter(self, e: ScenarioEntry) -> bool:
        if self.missing_only_var.get() and e.status != "Missing":
            return False
        q = self.filter_var.get().strip().lower()
        if not q:
            return True
        hay = " ".join([e.file_name, e.jp, e.id_text, e.ref_id_text]).lower()
        return q in hay

    def refresh_tree(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.filtered_indices = []

        for idx, entry in enumerate(self.entries):
            if not self._entry_matches_filter(entry):
                continue
            tag = "translated"
            if entry.status == "Missing":
                tag = "missing"
            elif entry.status == "Needs Review":
                tag = "review"
            self.tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    entry.file_name,
                    entry.index + 1,
                    entry.status,
                    entry.jp,
                    entry.id_text,
                    entry.ref_id_text,
                ),
                tags=(tag,),
            )
            self.filtered_indices.append(idx)

        total = len(self.entries)
        shown = len(self.filtered_indices)
        missing = sum(1 for e in self.entries if e.status == "Missing")
        translated = sum(1 for e in self.entries if e.status == "Translated")
        review = sum(1 for e in self.entries if e.status == "Needs Review")
        self.stats_var.set(
            f"Total: {total} | Shown: {shown} | Translated: {translated} | Missing: {missing} | Needs Review: {review}"
        )

        if self.filtered_indices:
            first = str(self.filtered_indices[0])
            self.tree.selection_set(first)
            self.tree.focus(first)
            self.tree.see(first)
            self.on_select()
        else:
            self._clear_detail()

    def _set_text(self, widget: tk.Text, value: str, readonly: bool = False) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value or "")
        if readonly:
            widget.configure(state="disabled")

    def _clear_detail(self) -> None:
        self.sel_info_var.set("-")
        self._set_text(self.jp_text, "", readonly=True)
        self._set_text(self.ref_text, "", readonly=True)
        self._set_text(self.id_text, "")
        self.preview_var.set("Preview: -")
        self.selected_index = None

    def on_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if idx < 0 or idx >= len(self.entries):
            return
        self.selected_index = idx
        e = self.entries[idx]
        self.sel_info_var.set(f"{e.file_name}  |  Entry #{e.index + 1}  |  {e.status}")
        self._set_text(self.jp_text, e.jp, readonly=True)
        self._set_text(self.ref_text, e.ref_id_text or "(no reference)", readonly=True)
        self._set_text(self.id_text, e.id_text)
        self._update_preview(e.jp, e.id_text)

    def _update_preview(self, jp: str, id_text: str) -> None:
        body = self._build_body(jp, id_text)
        self.preview_var.set(f"Preview: @s◆{body}◆")

    def _normalized_mode(self) -> str:
        raw = (self.mode_var.get() or "").strip().lower()
        key = raw.replace("-", "_").replace(" ", "")
        if key in {"jp_only", "jponly", "jp"}:
            return "jp_only"
        if key in {"id_only", "idonly", "id", "indonesia", "indo", "id_pnly"}:
            return "id_only"
        if key in {"jp_id", "jpid", "id_jp", "both", "bilingual"}:
            return "jp_id"
        if key.startswith("id"):
            return "id_only"
        if key.startswith("jp") and "only" in key:
            return "jp_only"
        return "jp_id"

    def _normalized_id_for_save(self, jp: str, id_text: str) -> str:
        return extract_clean_id(id_text or "", jp or "", self.separator_var.get()).strip()

    def _build_body(self, jp: str, id_text: str) -> str:
        mode = self._normalized_mode()
        sep = self.separator_var.get()
        clean_id = self._normalized_id_for_save(jp, id_text)
        if mode == "jp_only":
            return jp
        if mode == "id_only":
            # id_only must contain Indonesian only (no JP + no extra slash chains).
            return clean_id or jp
        return f"{jp}{sep}{clean_id}" if clean_id else jp

    def apply_current_edit(self) -> None:
        if self.selected_index is None:
            return
        new_id = self.id_text.get("1.0", "end").strip()
        e = self.entries[self.selected_index]
        e.id_text = new_id
        self._update_preview(e.jp, e.id_text)
        self.refresh_tree_keep_selection(self.selected_index)

    def refresh_tree_keep_selection(self, selected: int | None) -> None:
        cur = selected
        self.refresh_tree()
        if cur is not None and str(cur) in self.tree.get_children():
            self.tree.selection_set(str(cur))
            self.tree.focus(str(cur))
            self.tree.see(str(cur))
            self.on_select()

    def use_reference_for_selected(self) -> None:
        if self.selected_index is None:
            return
        e = self.entries[self.selected_index]
        if not e.ref_id_text:
            messagebox.showinfo("Reference", "No Indonesian reference for this entry.")
            return
        e.id_text = e.ref_id_text
        self._set_text(self.id_text, e.id_text)
        self._update_preview(e.jp, e.id_text)
        self.refresh_tree_keep_selection(self.selected_index)

    def clear_selected_translation(self) -> None:
        if self.selected_index is None:
            return
        e = self.entries[self.selected_index]
        e.id_text = ""
        self._set_text(self.id_text, "")
        self._update_preview(e.jp, "")
        self.refresh_tree_keep_selection(self.selected_index)

    def clean_selected_translation(self) -> None:
        if self.selected_index is None:
            return
        e = self.entries[self.selected_index]
        cleaned = self._normalized_id_for_save(e.jp, self.id_text.get("1.0", "end").strip())
        e.id_text = cleaned
        self._set_text(self.id_text, cleaned)
        self._update_preview(e.jp, cleaned)
        self.refresh_tree_keep_selection(self.selected_index)

    def clean_all_translations(self) -> None:
        changed = 0
        for e in self.entries:
            cleaned = self._normalized_id_for_save(e.jp, e.id_text)
            if cleaned != e.id_text:
                e.id_text = cleaned
                changed += 1
        self.refresh_tree_keep_selection(self.selected_index)
        messagebox.showinfo("Cleaned", f"Cleaned {changed} entries (removed JP/slash chains from Indonesian field).")

    def jump_missing(self, step: int) -> None:
        if not self.filtered_indices:
            return
        missing_indices = [i for i in self.filtered_indices if self.entries[i].status == "Missing"]
        if not missing_indices:
            messagebox.showinfo("Missing", "No missing entries in current filter.")
            return
        current = self.selected_index if self.selected_index is not None else missing_indices[0]
        if current not in missing_indices:
            target = missing_indices[0]
        else:
            pos = missing_indices.index(current)
            target = missing_indices[(pos + step) % len(missing_indices)]

        iid = str(target)
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)
        self.on_select()

    def autofill_missing(self) -> None:
        filled = 0
        for e in self.entries:
            if e.id_text.strip():
                continue
            ref = e.ref_id_text.strip()
            if ref and ref != e.jp.strip():
                e.id_text = ref
                filled += 1
        self.refresh_tree_keep_selection(self.selected_index)
        messagebox.showinfo("Auto-fill Complete", f"Filled {filled} missing entries from reference.")

    def _build_message(self, jp: str, id_text: str) -> str:
        body = self._build_body(jp, id_text)
        return f"@s◆{body}◆"

    def _write_save_log(
        self,
        ts: str,
        mode: str,
        target_dir: Path,
        backup_dir: Path | None,
        change_log: list[dict],
        changed_files: int,
        changed_rows: int,
    ) -> None:
        """Append a detailed save record to save_log.txt."""
        sep = "=" * 80
        lines: list[str] = []
        lines.append(sep)
        lines.append(f"SAVE LOG  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(sep)
        lines.append(f"Mode          : {mode}")
        lines.append(f"Target folder : {target_dir}")
        lines.append(f"Backup folder : {backup_dir if backup_dir else '(none – no changes)'}")
        lines.append(f"Files changed : {changed_files}")
        lines.append(f"Entries changed: {changed_rows}")
        lines.append("")

        if change_log:
            cur_file = None
            for rec in change_log:
                if rec["file"] != cur_file:
                    cur_file = rec["file"]
                    lines.append(f"  [{cur_file}]")
                lines.append(f"    Entry #{rec['index'] + 1}")
                lines.append(f"      JP  : {rec['jp']}")
                lines.append(f"      OLD : {rec['old']}")
                lines.append(f"      NEW : {rec['new']}")
        else:
            lines.append("  (no entries changed)")

        lines.append("")

        with LOG_FILE.open("a", encoding="utf-8") as lf:
            lf.write("\n".join(lines) + "\n")

    def view_log(self) -> None:
        """Open the save log file in the default text editor."""
        if not LOG_FILE.exists():
            messagebox.showinfo("Log", "No save log found yet. Save some data first.")
            return
        try:
            os.startfile(str(LOG_FILE))
        except AttributeError:
            subprocess.Popen(["xdg-open", str(LOG_FILE)])

    def save_all(self) -> None:
        target_dir = Path(self.target_var.get())
        if not target_dir.exists():
            messagebox.showerror("Error", f"Target folder not found:\n{target_dir}")
            return

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir: Path | None = None

        file_map: dict[str, list[ScenarioEntry]] = {}
        for e in self.entries:
            file_map.setdefault(e.file_name, []).append(e)

        changed_files = 0
        changed_rows = 0
        change_log: list[dict] = []  # detailed per-entry change records

        for file_name, rows in sorted(file_map.items()):
            target_path = target_dir / file_name
            if not target_path.exists():
                continue
            with target_path.open("r", encoding="utf-8-sig") as f:
                data = json.load(f)
            if not isinstance(data, list):
                continue

            original_data = json.loads(json.dumps(data, ensure_ascii=False))
            file_changed = False

            for e in rows:
                if e.index < 0 or e.index >= len(data):
                    continue
                msg = data[e.index].get("message", "")
                if not TITLE_RE.match(msg):
                    continue
                new_msg = self._build_message(e.jp, e.id_text)
                if msg != new_msg:
                    change_log.append(
                        {
                            "file": file_name,
                            "index": e.index,
                            "jp": e.jp,
                            "old": msg,
                            "new": new_msg,
                        }
                    )
                    data[e.index]["message"] = new_msg
                    file_changed = True
                    changed_rows += 1

            if file_changed:
                if backup_dir is None:
                    backup_dir = Path(__file__).resolve().parent / "backups" / ts
                    backup_dir.mkdir(parents=True, exist_ok=True)
                with (backup_dir / file_name).open("w", encoding="utf-8-sig") as bf:
                    json.dump(original_data, bf, ensure_ascii=False, indent=2)
                    bf.write("\n")
                with target_path.open("w", encoding="utf-8-sig") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                    f.write("\n")
                changed_files += 1

        # Always write a log entry (even when nothing changed)
        self._write_save_log(
            ts=ts,
            mode=self._normalized_mode(),
            target_dir=target_dir,
            backup_dir=backup_dir,
            change_log=change_log,
            changed_files=changed_files,
            changed_rows=changed_rows,
        )

        if changed_files == 0:
            messagebox.showinfo(
                "Saved",
                f"Mode used: {self._normalized_mode()}\nNo changes were needed.\nTarget folder: {target_dir}\n\nLog saved to: {LOG_FILE.name}",
            )
        else:
            messagebox.showinfo(
                "Saved",
                f"Mode used: {self._normalized_mode()}\nUpdated files: {changed_files}\nUpdated entries: {changed_rows}\nWritten to: {target_dir}\nBackup: {backup_dir}\n\nLog saved to: {LOG_FILE.name}",
            )
        self.load_data()

    def export_missing_report(self) -> None:
        missing = [e for e in self.entries if e.status == "Missing"]
        if not missing:
            messagebox.showinfo("Report", "No missing entries.")
            return

        report_path = Path(__file__).resolve().parent / "missing_scenario_titles.txt"
        lines = []
        lines.append("Missing Scenario Title Translations")
        lines.append(f"Generated: {datetime.now().isoformat(sep=' ', timespec='seconds')}")
        lines.append("")
        lines.append(f"Total missing: {len(missing)}")
        lines.append("")
        for e in missing:
            lines.append(f"[{e.file_name} #{e.index + 1}] {e.jp}")
        report_path.write_text("\n".join(lines), encoding="utf-8")
        messagebox.showinfo("Report Exported", f"Saved:\n{report_path}")


if __name__ == "__main__":
    app = ScenarioCompareManager()
    app.mainloop()

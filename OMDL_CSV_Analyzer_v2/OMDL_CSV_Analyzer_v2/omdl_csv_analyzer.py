import tkinter as tk
from tkinter import ttk
from omdl_csv_analyzer_core import OMDLDataAnalyzer as _CoreAnalyzer


class OMDLDataAnalyzer(_CoreAnalyzer):
    """OMDL standalone CSV analyzer with the same analysis engine and a redesigned UI."""

    GREEN_DARK = "#00695C"
    GREEN = "#00796B"
    GREEN_LIGHT = "#E7F4F1"
    BG = "#EEF3F1"
    PANEL = "#FAFBFA"
    WHITE = "#FFFFFF"
    TEXT = "#263238"
    MUTED = "#60706D"
    BORDER = "#B9C8C4"
    RED = "#C62828"
    RED_LIGHT = "#FCECEC"

    def build_gui(self):
        self.root.configure(bg=self.BG)
        self._configure_styles()
        self._build_modern_header()

        main = tk.Frame(self.root, bg=self.BG)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=(6, 5))
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # Left control station: filters + file list + metadata.
        left = tk.Frame(main, bg=self.PANEL, bd=1, relief=tk.GROOVE, width=360)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        left.grid_propagate(False)
        left.rowconfigure(1, weight=1)

        self._build_filter_panel(left)
        self._build_file_panel(left)
        self._build_info_panel(left)

        # Right analysis area.
        right = tk.Frame(main, bg=self.PANEL, bd=1, relief=tk.GROOVE)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        title_row = tk.Frame(right, bg=self.WHITE, height=38)
        title_row.grid(row=0, column=0, sticky="ew")
        title_row.grid_propagate(False)
        tk.Label(title_row, text="ANALYSIS WORKSPACE", bg=self.WHITE, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 11, "bold"), anchor="w").pack(side=tk.LEFT, padx=12)
        self.workspace_hint = tk.Label(title_row, text="Load CSV files → choose a tab → analyze / compare",
                                       bg=self.WHITE, fg=self.MUTED, font=("맑은 고딕", 9), anchor="e")
        self.workspace_hint.pack(side=tk.RIGHT, padx=12)

        self.notebook = ttk.Notebook(right)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)

        self.beam_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.pl_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.abs_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.other_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.notebook.add(self.beam_tab, text="  Beam Profile  ")
        self.notebook.add(self.pl_tab, text="  PL / ASE  ")
        self.notebook.add(self.abs_tab, text="  Absorption  ")
        self.notebook.add(self.other_tab, text="  VSL / SES / Stability  ")

        self.build_beam_tab()
        self.build_pl_tab()
        self.build_absorption_tab()
        self.build_other_tab()
        self.filtered_csv_files = []
        self._update_filter_choices()

        self._build_status_bar()

    def _configure_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TNotebook", background=self.BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(15, 7), font=("맑은 고딕", 9, "bold"),
                        background="#DCE6E3", foreground=self.TEXT)
        style.map("TNotebook.Tab", background=[("selected", self.GREEN_DARK)],
                  foreground=[("selected", self.WHITE)])
        style.configure("TCombobox", padding=3, fieldbackground=self.WHITE, background=self.WHITE)
        style.configure("Vertical.TScrollbar", arrowsize=12)
        style.configure("Horizontal.TScrollbar", arrowsize=12)

    def _build_modern_header(self):
        header = tk.Frame(self.root, bg=self.WHITE, height=56, bd=0)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        accent = tk.Frame(header, bg=self.GREEN_DARK, width=7)
        accent.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(header, text="OMDL", bg=self.WHITE, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 18, "bold")).pack(side=tk.LEFT, padx=(12, 8))
        tk.Label(header, text="CSV DATA ANALYZER", bg=self.WHITE, fg=self.TEXT,
                 font=("맑은 고딕", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(header, text="POST-MEASUREMENT ANALYSIS", bg=self.WHITE, fg=self.MUTED,
                 font=("맑은 고딕", 9)).pack(side=tk.LEFT, padx=12)

        status = tk.Frame(header, bg=self.WHITE)
        status.pack(side=tk.RIGHT, padx=8)
        tk.Label(status, text="● NO HARDWARE", bg=self.RED_LIGHT, fg=self.RED,
                 font=("맑은 고딕", 8, "bold"), padx=9, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(status, text="＋ ADD CSV", command=self.add_csv_files, bg=self.GREEN,
                  fg=self.WHITE, relief=tk.FLAT, bd=0, padx=12, pady=6,
                  font=("맑은 고딕", 9, "bold"), cursor="hand2").pack(side=tk.LEFT, padx=3)
        tk.Button(status, text="CLEAR ALL", command=self.clear_files, bg="#CFD8D6",
                  fg=self.TEXT, relief=tk.FLAT, bd=0, padx=12, pady=6,
                  font=("맑은 고딕", 9, "bold"), cursor="hand2").pack(side=tk.LEFT, padx=3)

    def _box(self, parent, title):
        box = tk.LabelFrame(parent, text=f" {title} ", bg=self.PANEL, fg=self.GREEN_DARK,
                            bd=1, relief=tk.GROOVE, font=("맑은 고딕", 9, "bold"),
                            padx=6, pady=5)
        return box

    def _build_filter_panel(self, parent):
        filter_box = self._box(parent, "DATASET FILTER / OVERLAY")
        filter_box.pack(fill=tk.X, padx=8, pady=(8, 6))
        grid = tk.Frame(filter_box, bg=self.PANEL)
        grid.pack(fill=tk.X)
        fields = self.filter_fields
        self.filter_vars = {}
        self.filter_combos = {}
        for idx, field in enumerate(fields):
            row, col = divmod(idx, 2)
            col *= 2
            tk.Label(grid, text=field.replace("MeasurementType", "Measurement"), bg=self.PANEL,
                     fg=self.TEXT, font=("맑은 고딕", 8, "bold"), anchor="w").grid(row=row, column=col, sticky="w", padx=(0, 4), pady=2)
            var = tk.StringVar(value="All")
            self.filter_vars[field] = var
            cb = ttk.Combobox(grid, textvariable=var, state="readonly", width=13)
            cb.grid(row=row, column=col+1, sticky="ew", padx=(0, 5), pady=2)
            self.filter_combos[field] = cb
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)
        buttons = tk.Frame(filter_box, bg=self.PANEL)
        buttons.pack(fill=tk.X, pady=(5, 0))
        for text, cmd, bg in [
            ("APPLY", self.apply_filters, self.GREEN),
            ("RESET", self.clear_filters, "#CFD8D6"),
            ("USE SELECTED", self.filter_from_selected_file, "#AEBDB9"),
        ]:
            tk.Button(buttons, text=text, command=cmd, bg=bg, fg=self.WHITE if bg != "#CFD8D6" and bg != "#AEBDB9" else self.TEXT,
                      relief=tk.FLAT, bd=0, padx=7, pady=4, font=("맑은 고딕", 8, "bold"), cursor="hand2").pack(side=tk.LEFT, padx=(0, 4))
        self.filter_count_label = tk.Label(buttons, text="0 / 0 files", bg=self.PANEL, fg=self.MUTED,
                                           font=("맑은 고딕", 8, "bold"))
        self.filter_count_label.pack(side=tk.RIGHT)

    def _build_file_panel(self, parent):
        file_box = self._box(parent, "FILES")
        file_box.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)
        helper = tk.Label(file_box, text="Select a file to inspect metadata. Checked files are used for overlays.",
                          bg=self.PANEL, fg=self.MUTED, justify="left", anchor="w", font=("맑은 고딕", 8))
        helper.pack(fill=tk.X, pady=(0, 4))
        list_wrap = tk.Frame(file_box, bg=self.WHITE, bd=1, relief=tk.SUNKEN)
        list_wrap.pack(fill=tk.BOTH, expand=True)
        self.file_listbox = tk.Listbox(list_wrap, font=("Consolas", 9), activestyle="none",
                                       bg=self.WHITE, fg=self.TEXT, selectbackground=self.GREEN_LIGHT,
                                       selectforeground=self.TEXT, relief=tk.FLAT, bd=0)
        scroll = ttk.Scrollbar(list_wrap, orient=tk.VERTICAL, command=self.file_listbox.yview)
        self.file_listbox.configure(yscrollcommand=scroll.set)
        self.file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.file_listbox.bind("<<ListboxSelect>>", self.on_file_select)

    def _build_info_panel(self, parent):
        info_box = self._box(parent, "SELECTED FILE")
        info_box.pack(fill=tk.X, padx=8, pady=(0, 8))
        self.file_info = tk.Label(info_box, text="Select a CSV file to see type, rows, columns and metadata.",
                                  bg=self.GREEN_LIGHT, fg=self.TEXT, justify="left", anchor="nw",
                                  font=("Consolas", 8), padx=7, pady=7)
        self.file_info.pack(fill=tk.X)

    def _build_status_bar(self):
        bar = tk.Frame(self.root, bg=self.GREEN_DARK, height=24)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        bar.pack_propagate(False)
        self.status_var = tk.StringVar(value="Ready | Add CSV files to begin")
        tk.Label(bar, textvariable=self.status_var, bg=self.GREEN_DARK, fg=self.WHITE,
                 anchor="w", padx=10, font=("맑은 고딕", 8)).pack(fill=tk.BOTH, expand=True)

    def add_csv_files(self):
        before = len(self.csv_files)
        super().add_csv_files()
        added = len(self.csv_files) - before
        if hasattr(self, "status_var"):
            self.status_var.set(f"Loaded {added} new file(s) | Total: {len(self.csv_files)}")

    def clear_files(self):
        super().clear_files()
        if hasattr(self, "status_var"):
            self.status_var.set("All CSV files cleared | Ready")

    def on_file_select(self, event=None):
        super().on_file_select(event)
        if hasattr(self, "status_var") and self.file_listbox.curselection():
            self.status_var.set("File selected | Analysis tabs update from the filtered dataset")


if __name__ == "__main__":
    root = tk.Tk()
    app = OMDLDataAnalyzer(root)
    root.mainloop()

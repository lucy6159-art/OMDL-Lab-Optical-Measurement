import tkinter as tk
from tkinter import ttk
from omdl_csv_analyzer_core import OMDLDataAnalyzer as _CoreAnalyzer


class OMDLDataAnalyzer(_CoreAnalyzer):
    """OMDL standalone CSV analyzer with a polished, instrument-style UI."""

    # OMDL / lab-instrument palette
    GREEN_DARK = "#00574B"
    GREEN = "#00796B"
    GREEN_HOVER = "#008F7D"
    GREEN_LIGHT = "#E8F5F2"
    BG = "#E9EFED"
    PANEL = "#F7F9F8"
    WHITE = "#FFFFFF"
    TEXT = "#26332F"
    MUTED = "#687773"
    BORDER = "#C6D1CE"
    BORDER_DARK = "#AABBB6"
    RED = "#B3261E"
    RED_LIGHT = "#FDECEA"
    AMBER = "#8A5A00"
    AMBER_LIGHT = "#FFF5DC"

    def build_gui(self):
        self.root.configure(bg=self.BG)
        self.root.title("OMDL CSV Data Analyzer")
        self.root.geometry("1580x980")
        self.root.minsize(1280, 780)

        self._configure_styles()
        self._build_modern_header()

        main = tk.Frame(self.root, bg=self.BG)
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=(8, 6))
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # ================================================================
        # LEFT: DATA STATION
        # ================================================================
        left = tk.Frame(main, bg=self.PANEL, bd=1, relief=tk.SOLID,
                        highlightthickness=0, width=385)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_propagate(False)
        left.rowconfigure(2, weight=1)

        self._build_filter_panel(left)
        self._build_file_panel(left)
        self._build_info_panel(left)

        # ================================================================
        # RIGHT: ANALYSIS WORKSPACE
        # ================================================================
        right = tk.Frame(main, bg=self.PANEL, bd=1, relief=tk.SOLID,
                         highlightthickness=0)
        right.grid(row=0, column=1, sticky="nsew")
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)

        title_row = tk.Frame(right, bg=self.WHITE, height=46,
                             highlightbackground=self.BORDER, highlightthickness=1)
        title_row.grid(row=0, column=0, sticky="ew")
        title_row.grid_propagate(False)

        title_left = tk.Frame(title_row, bg=self.WHITE)
        title_left.pack(side=tk.LEFT, fill=tk.Y, padx=14)
        tk.Label(title_left, text="ANALYSIS WORKSPACE", bg=self.WHITE,
                 fg=self.GREEN_DARK, font=("맑은 고딕", 11, "bold"),
                 anchor="w").pack(side=tk.LEFT, pady=10)
        tk.Label(title_left, text="  /  POST-MEASUREMENT", bg=self.WHITE,
                 fg=self.MUTED, font=("맑은 고딕", 8, "bold"),
                 anchor="w").pack(side=tk.LEFT, pady=10)

        self.workspace_hint = tk.Label(
            title_row,
            text="Load CSV → select dataset → analyze / compare",
            bg=self.WHITE, fg=self.MUTED, font=("맑은 고딕", 8), anchor="e"
        )
        self.workspace_hint.pack(side=tk.RIGHT, padx=14)

        self.notebook = ttk.Notebook(right)
        self.notebook.grid(row=1, column=0, sticky="nsew", padx=7, pady=7)

        self.beam_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.pl_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.abs_tab = tk.Frame(self.notebook, bg=self.PANEL)
        self.other_tab = tk.Frame(self.notebook, bg=self.PANEL)

        self.notebook.add(self.beam_tab, text="  BEAM PROFILE  ")
        self.notebook.add(self.pl_tab, text="  PL / ASE  ")
        self.notebook.add(self.abs_tab, text="  ABSORPTION  ")
        self.notebook.add(self.other_tab, text="  VSL / SES / STABILITY  ")

        # Keep the existing analysis engine / tab implementations intact.
        self.build_beam_tab()
        self.build_pl_tab()
        self.build_absorption_tab()
        self.build_other_tab()

        self.filtered_csv_files = []
        self._update_filter_choices()
        self._build_status_bar()

    # --------------------------------------------------------------------
    # ttk styling
    # --------------------------------------------------------------------
    def _configure_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TNotebook", background=self.BG, borderwidth=0,
                        tabmargins=(0, 0, 0, 0))
        style.configure(
            "TNotebook.Tab",
            padding=(18, 9),
            font=("맑은 고딕", 9, "bold"),
            background="#DCE6E3",
            foreground=self.MUTED,
            borderwidth=0
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", self.GREEN_DARK), ("active", "#D1E4E0")],
            foreground=[("selected", self.WHITE), ("active", self.TEXT)]
        )

        style.configure(
            "TCombobox",
            padding=(6, 5),
            fieldbackground=self.WHITE,
            background=self.WHITE,
            foreground=self.TEXT,
            bordercolor=self.BORDER,
            lightcolor=self.BORDER,
            darkcolor=self.BORDER
        )
        style.map("TCombobox", fieldbackground=[("readonly", self.WHITE)])

        style.configure("Vertical.TScrollbar", arrowsize=11,
                        troughcolor="#E8EEEC", background="#B8C7C3",
                        bordercolor="#E8EEEC")
        style.configure("Horizontal.TScrollbar", arrowsize=11,
                        troughcolor="#E8EEEC", background="#B8C7C3",
                        bordercolor="#E8EEEC")

    # --------------------------------------------------------------------
    # Reusable UI helpers
    # --------------------------------------------------------------------
    def _button(self, parent, text, command, kind="primary", width=None):
        if kind == "primary":
            bg, fg, active = self.GREEN, self.WHITE, self.GREEN_HOVER
        elif kind == "secondary":
            bg, fg, active = "#DCE5E2", self.TEXT, "#CFDCD8"
        elif kind == "ghost":
            bg, fg, active = self.WHITE, self.GREEN_DARK, "#EDF5F3"
        elif kind == "danger":
            bg, fg, active = self.RED_LIGHT, self.RED, "#F8DAD7"
        else:
            bg, fg, active = "#E9EFED", self.TEXT, "#DDE7E4"

        kwargs = dict(
            text=text, command=command, bg=bg, fg=fg,
            activebackground=active, activeforeground=fg,
            relief=tk.FLAT, bd=0, highlightthickness=0,
            padx=9, pady=5, font=("맑은 고딕", 8, "bold"),
            cursor="hand2"
        )
        if width is not None:
            kwargs["width"] = width
        return tk.Button(parent, **kwargs)

    def _box(self, parent, title, subtitle=None):
        outer = tk.Frame(parent, bg=self.PANEL)
        tk.Frame(outer, bg=self.GREEN, width=3).pack(side=tk.LEFT, fill=tk.Y)
        body = tk.Frame(outer, bg=self.PANEL, bd=1, relief=tk.SOLID,
                        highlightbackground=self.BORDER, highlightthickness=1)
        body.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        head = tk.Frame(body, bg=self.PANEL)
        head.pack(fill=tk.X, padx=10, pady=(8, 5))
        tk.Label(head, text=title, bg=self.PANEL, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 9, "bold"), anchor="w").pack(side=tk.LEFT)
        if subtitle:
            tk.Label(head, text=subtitle, bg=self.PANEL, fg=self.MUTED,
                     font=("맑은 고딕", 7), anchor="e").pack(side=tk.RIGHT)
        return outer, body

    # --------------------------------------------------------------------
    # Header
    # --------------------------------------------------------------------
    def _build_modern_header(self):
        header = tk.Frame(self.root, bg=self.WHITE, height=68,
                          highlightbackground=self.BORDER, highlightthickness=1)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Frame(header, bg=self.GREEN_DARK, width=7).pack(side=tk.LEFT, fill=tk.Y)

        brand = tk.Frame(header, bg=self.WHITE)
        brand.pack(side=tk.LEFT, fill=tk.Y, padx=(14, 0))
        tk.Label(brand, text="OMDL", bg=self.WHITE, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 21, "bold")).pack(side=tk.LEFT, pady=13)
        tk.Label(brand, text="CSV DATA ANALYZER", bg=self.WHITE, fg=self.TEXT,
                 font=("맑은 고딕", 11, "bold")).pack(side=tk.LEFT, padx=(10, 0), pady=15)
        tk.Label(brand, text="POST-MEASUREMENT ANALYSIS", bg=self.WHITE,
                 fg=self.MUTED, font=("맑은 고딕", 8)).pack(side=tk.LEFT, padx=10, pady=16)

        status = tk.Frame(header, bg=self.WHITE)
        status.pack(side=tk.RIGHT, padx=12)

        tk.Label(status, text="●  NO HARDWARE", bg=self.RED_LIGHT, fg=self.RED,
                 font=("맑은 고딕", 8, "bold"), padx=10, pady=5).pack(side=tk.LEFT, padx=4)

        self._button(status, "＋  ADD CSV", self.add_csv_files, "primary").pack(
            side=tk.LEFT, padx=4, pady=12
        )
        self._button(status, "CLEAR ALL", self.clear_files, "secondary").pack(
            side=tk.LEFT, padx=4, pady=12
        )

    # --------------------------------------------------------------------
    # Left data station
    # --------------------------------------------------------------------
    def _build_filter_panel(self, parent):
        outer, box = self._box(parent, "DATASET FILTER", "GROUP / OVERLAY")
        outer.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 5))

        grid = tk.Frame(box, bg=self.PANEL)
        grid.pack(fill=tk.X, padx=10, pady=(0, 5))
        self.filter_vars = {}
        self.filter_combos = {}

        for idx, field in enumerate(self.filter_fields):
            row, col = divmod(idx, 2)
            col *= 2
            label = field.replace("MeasurementType", "Measurement")
            tk.Label(grid, text=label, bg=self.PANEL, fg=self.MUTED,
                     font=("맑은 고딕", 7, "bold"), anchor="w").grid(
                         row=row, column=col, sticky="w", padx=(0, 4), pady=2
                     )
            var = tk.StringVar(value="All")
            self.filter_vars[field] = var
            cb = ttk.Combobox(grid, textvariable=var, state="readonly", width=13)
            cb.grid(row=row, column=col + 1, sticky="ew", padx=(0, 6), pady=2)
            self.filter_combos[field] = cb

        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        buttons = tk.Frame(box, bg=self.PANEL)
        buttons.pack(fill=tk.X, padx=10, pady=(2, 9))
        self._button(buttons, "APPLY", self.apply_filters, "primary").pack(side=tk.LEFT, padx=(0, 4))
        self._button(buttons, "RESET", self.clear_filters, "secondary").pack(side=tk.LEFT, padx=(0, 4))
        self._button(buttons, "USE SELECTED", self.filter_from_selected_file, "ghost").pack(side=tk.LEFT)
        self.filter_count_label = tk.Label(buttons, text="0 / 0", bg=self.PANEL, fg=self.MUTED,
                                           font=("맑은 고딕", 8, "bold"))
        self.filter_count_label.pack(side=tk.RIGHT)

    def _build_file_panel(self, parent):
        outer, box = self._box(parent, "DATA FILES", "SELECT / INSPECT")
        outer.grid(row=2, column=0, sticky="nsew", padx=8, pady=5)
        parent.rowconfigure(2, weight=1)

        helper_row = tk.Frame(box, bg=self.PANEL)
        helper_row.pack(fill=tk.X, padx=10, pady=(0, 5))
        tk.Label(helper_row,
                 text="Select a file to inspect. Overlay checkboxes are managed inside each analysis tab.",
                 bg=self.PANEL, fg=self.MUTED, justify="left", anchor="w",
                 font=("맑은 고딕", 7)).pack(side=tk.LEFT, fill=tk.X, expand=True)

        list_wrap = tk.Frame(box, bg=self.WHITE, bd=1, relief=tk.SOLID,
                             highlightbackground=self.BORDER, highlightthickness=1)
        list_wrap.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 9))

        self.file_listbox = tk.Listbox(
            list_wrap, font=("Consolas", 9), activestyle="none",
            bg=self.WHITE, fg=self.TEXT,
            selectbackground=self.GREEN_LIGHT, selectforeground=self.GREEN_DARK,
            relief=tk.FLAT, bd=0, highlightthickness=0,
            exportselection=False
        )
        scroll = ttk.Scrollbar(list_wrap, orient=tk.VERTICAL, command=self.file_listbox.yview)
        self.file_listbox.configure(yscrollcommand=scroll.set)
        self.file_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.file_listbox.bind("<<ListboxSelect>>", self.on_file_select)

    def _build_info_panel(self, parent):
        outer, box = self._box(parent, "SELECTED DATASET", "METADATA")
        outer.grid(row=3, column=0, sticky="ew", padx=8, pady=(5, 8))

        self.file_info = tk.Label(
            box,
            text="Select a CSV file to see type, rows, columns and metadata.",
            bg=self.GREEN_LIGHT, fg=self.TEXT, justify="left", anchor="nw",
            font=("Consolas", 8), padx=9, pady=8,
            bd=0
        )
        self.file_info.pack(fill=tk.X, padx=10, pady=(0, 10))

    # --------------------------------------------------------------------
    # Footer / status
    # --------------------------------------------------------------------
    def _build_status_bar(self):
        bar = tk.Frame(self.root, bg=self.GREEN_DARK, height=27)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        bar.pack_propagate(False)

        left = tk.Frame(bar, bg=self.GREEN_DARK)
        left.pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(left, text="OMDL ANALYZER", bg=self.GREEN_DARK, fg=self.WHITE,
                 font=("맑은 고딕", 8, "bold"), padx=10).pack(side=tk.LEFT)
        tk.Frame(left, bg="#4DB6A7", width=1).pack(side=tk.LEFT, fill=tk.Y, pady=6)

        self.status_var = tk.StringVar(value="Ready  |  Add CSV files to begin")
        tk.Label(bar, textvariable=self.status_var, bg=self.GREEN_DARK,
                 fg="#DDEDEA", anchor="w", padx=9,
                 font=("맑은 고딕", 8)).pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(bar, text="CSV  •  ANALYSIS ONLY", bg=self.GREEN_DARK,
                 fg="#AFCBC5", font=("맑은 고딕", 7, "bold"), padx=10).pack(side=tk.RIGHT)

    # --------------------------------------------------------------------
    # Small status hooks; analysis behavior remains in the core class.
    # --------------------------------------------------------------------
    def add_csv_files(self):
        before = len(self.csv_files)
        super().add_csv_files()
        added = len(self.csv_files) - before
        if hasattr(self, "status_var"):
            if added:
                self.status_var.set(f"Loaded {added} new file(s)  |  Total datasets: {len(self.csv_files)}")
            else:
                self.status_var.set(f"No new files loaded  |  Total datasets: {len(self.csv_files)}")

    def clear_files(self):
        super().clear_files()
        if hasattr(self, "status_var"):
            self.status_var.set("All CSV files cleared  |  Ready")

    def on_file_select(self, event=None):
        super().on_file_select(event)
        if hasattr(self, "status_var") and self.file_listbox.curselection():
            self.status_var.set("Dataset selected  |  Analysis workspace is ready")


if __name__ == "__main__":
    root = tk.Tk()
    app = OMDLDataAnalyzer(root)
    root.mainloop()

import csv
import math
import os
import sys
import threading
import time
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import numpy as np
except ImportError:
    np = None

try:
    from scipy.optimize import curve_fit
except ImportError:
    curve_fit = None

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

try:
    import PySpin
except ImportError:
    PySpin = None


class OMDLFrontPanel:
    """Bright LabVIEW-style front panel for the OMDL optical measurement suite."""

    GREEN = "#006A5B"
    GREEN_DARK = "#004F45"
    GREEN_MID = "#17806E"
    GREEN_LIGHT = "#E2F0ED"
    BG = "#E6E8E9"
    PANEL = "#F4F5F4"
    WHITE = "#FFFFFF"
    CONTROL = "#D9DDDE"
    BORDER = "#7D8588"
    TEXT = "#141414"
    MUTED = "#4D5558"
    RED = "#C62828"
    RED_LIGHT = "#F9E2E2"
    YELLOW = "#D89A00"
    YELLOW_LIGHT = "#FFF3CC"
    STATUS_GREEN = "#2E7D32"
    STATUS_GREEN_LIGHT = "#E1F0E2"
    BLACK = "#111111"

    INSTRUMENT_MIN_NM = 200.0
    INSTRUMENT_MAX_NM = 1100.0

    def __init__(self, window):
        self.window = window
        self.window.title("OMDL | Optical Measurement & Characterization System")
        self.window.geometry("1650x1050")
        self.window.minsize(1250, 820)
        self.window.configure(bg=self.BG)

        self.current_python = sys.executable
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)

        self.measure_running = False
        self.current_tab = "PL / ASE"
        self.hardware_states = {}
        self.active_dataset = []
        self.active_columns = []
        self.nd_measured = {}
        self.beam_metrics = {}

        # Beam profiler live-camera state.  The camera backend is optional and
        # never fabricates a frame when the SDK/camera is unavailable.
        self.beam_camera = None
        self.beam_system = None
        self.beam_cam_list = None
        self.beam_camera_thread = None
        self.beam_camera_stop = threading.Event()
        self.beam_frame_lock = threading.Lock()
        self.beam_frame = None
        self.beam_tk_image = None
        self.beam_display_transform = None
        self.beam_roi = None
        self.beam_roi_drag_start = None
        self.beam_roi_drag_rect = None
        self.beam_camera_connected = False
        self.beam_camera_status = None

        # Fourier view: CMOS reference image + full CCD pixel-frame image.
        self.fourier_cmos_image = None
        self.fourier_ccd_image = None
        self.fourier_ccd_status = "CCD frame not loaded"

        # Shared power meter state.
        self.power_mw = None
        self.power_avg_mw = None
        self.power_min_mw = None
        self.power_max_mw = None
        self.repetition_rate_hz = 1000.0

        # Shared PL/ASE data.
        self.wavelengths = []
        self.intensities = []
        self.current_peak_nm = None

        # Shared global controls.
        self.current_nd = tk.DoubleVar(value=0.0)
        self.reference_filter_power = tk.DoubleVar(value=100.0)
        self.wavelength_var = tk.StringVar(value="532 nm")
        self.pulse_width_var = tk.StringVar(value="--- ps")

        self.power_var = tk.StringVar(value="--- mW")
        self.power_avg_var = tk.StringVar(value="--- mW")
        self.power_min_var = tk.StringVar(value="--- mW")
        self.power_max_var = tk.StringVar(value="--- mW")
        self.pulse_energy_var = tk.StringVar(value="--- µJ")

        self.beam_h_var = tk.StringVar(value="--- µm")
        self.beam_v_var = tk.StringVar(value="--- µm")
        self.selected_area_var = tk.StringVar(value="--- cm²")
        self.power_density_var = tk.StringVar(value="--- W/cm²")
        self.energy_density_var = tk.StringVar(value="--- J/cm²")

        # Shared CSV metadata.
        self.date_var = tk.StringVar(value=datetime.now().strftime("%Y%m%d"))
        self.sample_id_var = tk.StringVar(value="S01")
        self.material_var = tk.StringVar(value="")
        self.amount_var = tk.StringVar(value="")
        self.geometry_var = tk.StringVar(value="")
        self.measurement_var = tk.StringVar(value="PL_ASE")
        self.condition_var = tk.StringVar(value="")
        self.replicate_var = tk.StringVar(value="01")
        self.save_dir_var = tk.StringVar(value=os.path.join(self.base_dir, "data"))
        self.filename_preview_var = tk.StringVar(value="")

        self._configure_styles()
        self._build_header()
        self._build_global_panel()
        self._build_notebook()
        self._build_status_bar()
        self._refresh_filename_preview()
        self._refresh_global_power_density()
        self._set_hardware_disconnected()

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    # ==================================================================
    # Basic helpers
    # ==================================================================
    def _configure_styles(self):
        style = ttk.Style(self.window)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", font=("맑은 고딕", 9), background=self.BG, foreground=self.TEXT)
        style.configure("TNotebook", background=self.BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            padding=(13, 8),
            font=("맑은 고딕", 9, "bold"),
            background=self.CONTROL,
            foreground=self.TEXT,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", self.WHITE)],
            foreground=[("selected", self.GREEN_DARK)],
        )
        style.configure(
            "Treeview",
            background=self.WHITE,
            fieldbackground=self.WHITE,
            foreground=self.TEXT,
            rowheight=21,
            bordercolor=self.BORDER,
            font=("맑은 고딕", 8),
        )
        style.configure("Treeview.Heading", background=self.CONTROL, foreground=self.TEXT, font=("맑은 고딕", 8, "bold"))
        style.map("Treeview", background=[("selected", self.GREEN_LIGHT)])

    def _label_frame(self, parent, title):
        frame = tk.LabelFrame(
            parent,
            text=f"  {title}  ",
            font=("맑은 고딕", 9, "bold"),
            bg=self.PANEL,
            fg=self.GREEN_DARK,
            bd=1,
            relief=tk.GROOVE,
            padx=7,
            pady=6,
        )
        frame.pack(fill=tk.X, padx=7, pady=(0, 7))
        return frame

    def _entry_row(self, parent, label, var, width=10, unit=None, label_width=13, anchor="right"):
        row = tk.Frame(parent, bg=self.PANEL)
        row.pack(fill=tk.X, pady=2)
        tk.Label(row, text=label, width=label_width, anchor="w", bg=self.PANEL, fg=self.TEXT).pack(side=tk.LEFT)
        entry = tk.Entry(row, textvariable=var, width=width, justify=anchor)
        entry.pack(side=tk.LEFT, fill=tk.X if width >= 18 else None, expand=(width >= 18))
        if unit:
            tk.Label(row, text=unit, bg=self.PANEL, fg=self.MUTED).pack(side=tk.LEFT, padx=(4, 0))
        return entry

    def _section_note(self, parent, text, bg=None):
        tk.Label(parent, text=text, bg=bg or self.PANEL, fg=self.MUTED, font=("맑은 고딕", 8), justify=tk.LEFT, anchor="w", wraplength=300).pack(fill=tk.X, pady=(4, 0))

    def _button(self, parent, text, command, kind="normal", width=None):
        if kind == "green":
            bg, fg, abg = self.GREEN, self.WHITE, self.GREEN_DARK
        elif kind == "red":
            bg, fg, abg = self.RED, self.WHITE, "#9E1B1B"
        elif kind == "yellow":
            bg, fg, abg = self.YELLOW, self.WHITE, "#B57A00"
        else:
            bg, fg, abg = self.CONTROL, self.TEXT, self.GREEN_LIGHT
        btn = tk.Button(parent, text=text, command=command, bg=bg, fg=fg, activebackground=abg, activeforeground=fg, bd=1, relief=tk.RAISED, font=("맑은 고딕", 8, "bold"), cursor="hand2", padx=7)
        if width:
            btn.configure(width=width)
        return btn

    def _status_lamp(self, parent, text="●"):
        return tk.Label(parent, text=text, bg=self.PANEL, fg=self.RED, font=("맑은 고딕", 10, "bold"))

    def _format_float(self, value, digits=4):
        try:
            return f"{float(value):.{digits}g}"
        except (TypeError, ValueError):
            return "---"

    # ==================================================================
    # Header / persistent global panel
    # ==================================================================
    def _build_header(self):
        header = tk.Frame(self.window, bg=self.WHITE, height=64)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Frame(header, bg=self.GREEN, height=6).pack(fill=tk.X, side=tk.TOP)
        row = tk.Frame(header, bg=self.WHITE)
        row.pack(fill=tk.BOTH, expand=True, padx=16)
        tk.Label(row, text="OMDL", font=("맑은 고딕", 18, "bold"), bg=self.WHITE, fg=self.GREEN_DARK).pack(side=tk.LEFT, padx=(3, 11), pady=8)
        tk.Label(row, text="OPTICAL MEASUREMENT & CHARACTERIZATION SYSTEM", font=("맑은 고딕", 10, "bold"), bg=self.WHITE, fg=self.TEXT).pack(side=tk.LEFT, pady=8)
        self.global_status = tk.Label(row, text="● SYSTEM READY", font=("맑은 고딕", 9, "bold"), bg=self.WHITE, fg=self.STATUS_GREEN)
        self.global_status.pack(side=tk.RIGHT, padx=6)

    def _build_global_panel(self):
        outer = tk.Frame(self.window, bg=self.BG, bd=1, relief=tk.GROOVE)
        outer.pack(fill=tk.X, padx=8, pady=(7, 6))

        # ---------- ROW 1 ----------
        row1 = tk.Frame(outer, bg=self.BG)
        row1.pack(fill=tk.X, padx=6, pady=6)
        widths = [3, 2, 2, 2]
        for c, w in enumerate(widths):
            row1.columnconfigure(c, weight=w)

        self._build_global_hardware(row1)
        self._build_global_measurement(row1)
        self._build_global_power(row1)
        self._build_global_laser(row1)

        # ---------- ROW 2 ----------
        row2 = tk.Frame(outer, bg=self.BG)
        row2.pack(fill=tk.X, padx=6, pady=(0, 6))
        widths2 = [2, 2, 4, 2]
        for c, w in enumerate(widths2):
            row2.columnconfigure(c, weight=w)

        self._build_global_beam(row2)
        self._build_global_filter(row2)
        self._build_global_csv(row2)
        self._build_global_note(row2)

    def _build_global_hardware(self, row):
        frame = tk.LabelFrame(row, text="  HARDWARE STATUS  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        devices = [
            ("Spectrometer", "Shamrock / Andor CCD"),
            ("Motor", "BSC201 / DRV250"),
            ("Shutter 1", "Thorlabs SC10"),
            ("Power Meter", "Power Meter"),
            ("Beam Profiler", "SolLab / CMOS"),
        ]
        for col, (name, detail) in enumerate(devices):
            cell = tk.Frame(frame, bg=self.PANEL)
            cell.grid(row=0, column=col, sticky="ew", padx=2)
            frame.columnconfigure(col, weight=1)
            lamp = self._status_lamp(cell)
            lamp.pack(side=tk.LEFT, anchor="n")
            tk.Label(cell, text=name, bg=self.PANEL, fg=self.TEXT, font=("맑은 고딕", 8, "bold")).pack(anchor="w", padx=(2, 0))
            tk.Label(cell, text=detail, bg=self.PANEL, fg=self.MUTED, font=("맑은 고딕", 7)).pack(anchor="w", padx=(15, 0))
            self.hardware_states[name] = lamp
        self._button(frame, "CONNECT ALL HARDWARE", self.connect_all_hardware, "green", 20).grid(row=1, column=0, columnspan=5, sticky="w", padx=2, pady=(4, 0))

    def _build_global_measurement(self, row):
        frame = tk.LabelFrame(row, text="  MEASUREMENT CONTROL  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=1, sticky="nsew", padx=5)
        line = tk.Frame(frame, bg=self.PANEL)
        line.pack(fill=tk.X)
        self._button(line, "● ON", self.start_measurement, "green", 8).pack(side=tk.LEFT, padx=2)
        self._button(line, "■ OFF", self.stop_measurement, "red", 8).pack(side=tk.LEFT, padx=2)
        self._button(line, "CAPTURE", self.capture_current, width=9).pack(side=tk.LEFT, padx=2)
        self._button(line, "SAVE CSV", self.save_csv, width=9).pack(side=tk.LEFT, padx=2)
        self.measure_state_label = tk.Label(frame, text="MEASUREMENT OFF", bg=self.RED_LIGHT, fg=self.RED, relief=tk.SUNKEN, bd=1, font=("맑은 고딕", 8, "bold"))
        self.measure_state_label.pack(fill=tk.X, pady=(4, 0))
        self.active_module_label = tk.Label(frame, text="Active: PL / ASE", bg=self.PANEL, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold"), anchor="w")
        self.active_module_label.pack(fill=tk.X, pady=(4, 0))

    def _build_global_power(self, row):
        frame = tk.LabelFrame(row, text="  POWER METER  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=5, pady=4)
        frame.grid(row=0, column=2, sticky="nsew", padx=5)
        values = [("Power", self.power_var), ("Average", self.power_avg_var), ("Min", self.power_min_var), ("Max", self.power_max_var), ("Pulse energy", self.pulse_energy_var)]
        for label, var in values:
            rr = tk.Frame(frame, bg=self.PANEL)
            rr.pack(fill=tk.X, pady=1)
            tk.Label(rr, text=label, width=13, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
            tk.Label(rr, textvariable=var, width=16, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1).pack(side=tk.RIGHT)

    def _build_global_laser(self, row):
        frame = tk.LabelFrame(row, text="  LASER SPEC  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=5, pady=4)
        frame.grid(row=0, column=3, sticky="nsew", padx=(5, 0))
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X)
        tk.Label(rr, text="Pulse", width=11, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        tk.Label(rr, textvariable=self.pulse_width_var, width=12, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1).pack(side=tk.RIGHT)
        for label, value in [("Fundamental", "1024 nm"), ("Rep. rate", "1 kHz")]:
            rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=1)
            tk.Label(rr, text=label, width=11, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
            tk.Label(rr, text=value, bg=self.PANEL, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold")).pack(side=tk.RIGHT)
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=1)
        tk.Label(rr, text="Converted", width=11, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.wavelength_var, values=["532 nm", "355 nm"], state="readonly", width=9).pack(side=tk.RIGHT)
        tk.Label(frame, text="ps-pulsed / harmonic conversion", bg=self.PANEL, fg=self.MUTED, font=("맑은 고딕", 7)).pack(anchor="w", pady=(2, 0))

    def _build_global_beam(self, row):
        frame = tk.LabelFrame(row, text="  BEAM PROFILE → DENSITY  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X)
        tk.Label(rr, text="Beam", width=8, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        tk.Label(rr, textvariable=self.beam_h_var, width=10, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1).pack(side=tk.LEFT)
        tk.Label(rr, text="×", bg=self.PANEL).pack(side=tk.LEFT, padx=2)
        tk.Label(rr, textvariable=self.beam_v_var, width=10, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1).pack(side=tk.LEFT)
        for label, var in [("Area used", self.selected_area_var), ("Power density", self.power_density_var), ("Energy density", self.energy_density_var)]:
            rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=1)
            tk.Label(rr, text=label, width=11, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
            tk.Label(rr, textvariable=var, width=18, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1).pack(side=tk.RIGHT)

    def _build_global_filter(self, row):
        frame = tk.LabelFrame(row, text="  GRADATION FILTER + ND WHEEL  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=1, sticky="nsew", padx=5)
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X)
        tk.Label(rr, text="Current ND", width=12, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.current_nd, values=[round(i / 10, 1) for i in range(41)], state="readonly", width=7).pack(side=tk.LEFT)
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=1)
        tk.Label(rr, text="Ideal T", width=12, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        self.nd_ideal_label = tk.Label(rr, text="100 %", width=12, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1); self.nd_ideal_label.pack(side=tk.RIGHT)
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=1)
        tk.Label(rr, text="Measured", width=12, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        self.nd_measured_label = tk.Label(rr, text="---", width=12, anchor="e", bg=self.WHITE, relief=tk.SUNKEN, bd=1); self.nd_measured_label.pack(side=tk.RIGHT)
        self.current_nd.trace_add("write", lambda *_: self._update_nd_summary())
        self._button(frame, "VIEW / EDIT ND 0.1–4.0", self.open_nd_table, width=25).pack(fill=tk.X, pady=(3, 0))

    def _build_global_csv(self, row):
        frame = tk.LabelFrame(row, text="  CSV METADATA / FILE FORMAT  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=2, sticky="nsew", padx=5)
        fields = [
            ("Date", self.date_var), ("Sample ID", self.sample_id_var), ("Material", self.material_var), ("Amount", self.amount_var),
            ("Geometry", self.geometry_var), ("Measurement", self.measurement_var), ("Condition", self.condition_var), ("Rep", self.replicate_var),
        ]
        grid = tk.Frame(frame, bg=self.PANEL); grid.pack(fill=tk.X)
        for i, (lab, var) in enumerate(fields):
            r, c = divmod(i, 4)
            cell = tk.Frame(grid, bg=self.PANEL); cell.grid(row=r, column=c, sticky="ew", padx=2, pady=1)
            grid.columnconfigure(c, weight=1)
            tk.Label(cell, text=lab, width=10, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
            ent = tk.Entry(cell, textvariable=var, width=12, justify="right")
            ent.pack(side=tk.LEFT, fill=tk.X, expand=True)
            ent.bind("<KeyRelease>", lambda _: self._refresh_filename_preview())
        rr = tk.Frame(frame, bg=self.PANEL); rr.pack(fill=tk.X, pady=(3, 0))
        tk.Label(rr, text="Preview", width=10, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        tk.Entry(rr, textvariable=self.filename_preview_var, state="readonly").pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._button(rr, "DIR", self.choose_save_dir, width=5).pack(side=tk.LEFT, padx=3)
        tk.Label(frame, text="YYYYMMDD_SampleID_Material_Amount_Geometry_Measurement_Condition_Rxx.csv", bg=self.PANEL, fg=self.MUTED, font=("맑은 고딕", 7), anchor="w").pack(fill=tk.X, pady=(2, 0))

    def _build_global_note(self, row):
        frame = tk.LabelFrame(row, text="  GLOBAL NOTE  ", font=("맑은 고딕", 9, "bold"), bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=6, pady=4)
        frame.grid(row=0, column=3, sticky="nsew", padx=(5, 0))
        tk.Label(frame, text="Top controls remain visible\nwhile measurement tabs change.\nHardware status is an adapter hook.\nNo fake CONNECTED state.", bg=self.PANEL, fg=self.MUTED, justify=tk.LEFT, font=("맑은 고딕", 8)).pack(anchor="w")

    def _build_status_bar(self):
        status = tk.Frame(self.window, bg=self.GREEN_DARK, height=25)
        status.pack(fill=tk.X, side=tk.BOTTOM)
        status.pack_propagate(False)
        self.status_var = tk.StringVar(value="Ready | Hardware adapters not attached")
        tk.Label(status, textvariable=self.status_var, bg=self.GREEN_DARK, fg=self.WHITE, anchor="w", padx=10, font=("맑은 고딕", 8)).pack(fill=tk.BOTH, expand=True)

    # ==================================================================
    # Notebook shell
    # ==================================================================
    def _build_notebook(self):
        self.notebook = ttk.Notebook(self.window)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

        titles = [
            "PL / ASE", "Threshold / Motor Scan", "Absorption", "VSL / SES",
            "Beam Profiler", "Fourier Analysis", "Photostability", "CSV Analysis",
        ]
        self.tabs = {}
        for title in titles:
            frame = tk.Frame(self.notebook, bg=self.WHITE)
            self.notebook.add(frame, text=title)
            self.tabs[title] = frame

        self._build_pl_ase_tab(self.tabs["PL / ASE"])
        self._build_threshold_motor_tab(self.tabs["Threshold / Motor Scan"])
        self._build_absorption_tab(self.tabs["Absorption"])
        self._build_vsl_ses_tab(self.tabs["VSL / SES"])
        self._build_beam_tab(self.tabs["Beam Profiler"])
        self._build_fourier_tab(self.tabs["Fourier Analysis"])
        self._build_stability_tab(self.tabs["Photostability"])
        self._build_csv_analysis_tab(self.tabs["CSV Analysis"])

    def _tab_shell(self, parent, width=335):
        root = tk.Frame(parent, bg=self.WHITE)
        root.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        left_outer = tk.Frame(root, bg=self.BG, width=width, bd=1, relief=tk.GROOVE)
        left_outer.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 7))
        left_outer.pack_propagate(False)

        canvas = tk.Canvas(left_outer, bg=self.BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(left_outer, orient=tk.VERTICAL, command=canvas.yview)
        inner = tk.Frame(canvas, bg=self.BG)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw", width=width - 5)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-e.delta / 120), "units")))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))

        right = tk.Frame(root, bg=self.WHITE, bd=1, relief=tk.GROOVE)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        return inner, right

    def _plot_frame(self, right, title):
        frame = tk.LabelFrame(right, text=f"  {title}  ", font=("맑은 고딕", 9, "bold"), bg=self.WHITE, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=5, pady=5)
        frame.pack(fill=tk.BOTH, expand=True, padx=7, pady=7)
        return frame

    def _make_figure(self, frame, figsize=(9, 6)):
        fig = Figure(figsize=figsize, dpi=100, facecolor=self.WHITE)
        canvas = FigureCanvasTkAgg(fig, master=frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        return fig, canvas

    def _style_axes(self, ax, title=None, xlabel=None, ylabel=None):
        ax.set_facecolor(self.WHITE)
        if title:
            ax.set_title(title, fontsize=10, fontweight="bold")
        if xlabel:
            ax.set_xlabel(xlabel)
        if ylabel:
            ax.set_ylabel(ylabel)
        ax.grid(True, which="major", linestyle="--", linewidth=0.7, alpha=0.55)
        ax.minorticks_on()
        ax.grid(True, which="minor", linestyle=":", linewidth=0.4, alpha=0.3)
        ax.tick_params(labelsize=8)

    def _metric_strip(self, parent, items):
        row = tk.Frame(parent, bg="#EFF1F1", bd=1, relief=tk.SUNKEN)
        row.pack(fill=tk.X, padx=7, pady=(0, 7))
        for c in range(len(items)):
            row.columnconfigure(c, weight=1)
        labels = {}
        for i, (name, value) in enumerate(items):
            card = tk.Frame(row, bg=self.WHITE, bd=1, relief=tk.GROOVE)
            card.grid(row=0, column=i, sticky="nsew", padx=2, pady=2)
            tk.Label(card, text=name, bg=self.WHITE, fg=self.MUTED, font=("맑은 고딕", 8, "bold")).pack(pady=(3, 0))
            lab = tk.Label(card, text=value, bg=self.WHITE, fg=self.GREEN_DARK, font=("맑은 고딕", 10, "bold"))
            lab.pack(pady=(0, 4))
            labels[name] = lab
        return labels

    # ==================================================================
    # PL / ASE tab
    # ==================================================================
    def _build_pl_ase_tab(self, parent):
        left, right = self._tab_shell(parent, 340)
        box = self._label_frame(left, "PL / ASE • SPECTRUM SETTINGS")

        self.pl_x_mode = tk.StringVar(value="AUTO")
        self.pl_auto_halfspan = tk.DoubleVar(value=100.0)
        self.pl_manual_min = tk.DoubleVar(value=400.0)
        self.pl_manual_max = tk.DoubleVar(value=800.0)
        self.pl_grating_min = tk.DoubleVar(value=200.0)
        self.pl_grating_max = tk.DoubleVar(value=1100.0)
        self.pl_y_auto = tk.BooleanVar(value=True)
        self.pl_ymin = tk.DoubleVar(value=0.0)
        self.pl_ymax = tk.DoubleVar(value=5000.0)
        self.pl_center_wavelength = tk.DoubleVar(value=520.0)
        self.pl_exposure = tk.DoubleVar(value=0.02)
        self.pl_rep_rate = tk.DoubleVar(value=1000.0)

        rr = tk.Frame(box, bg=self.PANEL); rr.pack(fill=tk.X)
        tk.Label(rr, text="X axis", width=12, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        tk.Radiobutton(rr, text="AUTO", variable=self.pl_x_mode, value="AUTO", bg=self.PANEL, activebackground=self.PANEL, command=self._refresh_pl_plot).pack(side=tk.LEFT)
        tk.Radiobutton(rr, text="MANUAL", variable=self.pl_x_mode, value="MANUAL", bg=self.PANEL, activebackground=self.PANEL, command=self._refresh_pl_controls).pack(side=tk.LEFT)
        self.pl_auto_entry = self._entry_row(box, "Peak ±", self.pl_auto_halfspan, 8, "nm")
        self.pl_xmin_entry = self._entry_row(box, "X min", self.pl_manual_min, 8, "nm")
        self.pl_xmax_entry = self._entry_row(box, "X max", self.pl_manual_max, 8, "nm")
        self._button(box, "APPLY X RANGE", self._apply_pl_x_range).pack(fill=tk.X, pady=(2, 4))
        self._entry_row(box, "Grating min", self.pl_grating_min, 8, "nm")
        self._entry_row(box, "Grating max", self.pl_grating_max, 8, "nm")

        tk.Label(box, text="Manual range sliders", bg=self.PANEL, fg=self.MUTED).pack(anchor="w", pady=(4, 0))
        self.pl_xlo_scale = tk.Scale(box, from_=200, to=1100, resolution=1, orient=tk.HORIZONTAL, variable=self.pl_manual_min, bg=self.PANEL, troughcolor=self.CONTROL, highlightthickness=0, command=lambda _v: self._refresh_pl_plot())
        self.pl_xlo_scale.pack(fill=tk.X)
        self.pl_xhi_scale = tk.Scale(box, from_=200, to=1100, resolution=1, orient=tk.HORIZONTAL, variable=self.pl_manual_max, bg=self.PANEL, troughcolor=self.CONTROL, highlightthickness=0, command=lambda _v: self._refresh_pl_plot())
        self.pl_xhi_scale.pack(fill=tk.X)

        rr = tk.Frame(box, bg=self.PANEL); rr.pack(fill=tk.X, pady=(5, 2))
        tk.Label(rr, text="Y axis", width=12, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        tk.Checkbutton(rr, text="AUTO SCALE", variable=self.pl_y_auto, bg=self.PANEL, activebackground=self.PANEL, command=self._refresh_pl_plot).pack(side=tk.LEFT)
        self._entry_row(box, "Y min", self.pl_ymin, 9, "a.u.")
        self._entry_row(box, "Y max", self.pl_ymax, 9, "a.u.")
        self._entry_row(box, "Center λ", self.pl_center_wavelength, 9, "nm")
        self._entry_row(box, "Exposure", self.pl_exposure, 9, "s")
        self._entry_row(box, "Rep. rate", self.pl_rep_rate, 9, "Hz")

        self._section_note(box, "AUTO X: peak ± user span (default ±100 nm), clipped to the user-defined grating range. MANUAL X: numeric entries + sliders. AUTO Y is recommended because detector intensity is arbitrary and the range changes with sample/conditions.")

        actions = self._label_frame(left, "ACQUISITION")
        row = tk.Frame(actions, bg=self.PANEL); row.pack(fill=tk.X)
        self._button(row, "DEMO SIGNAL", self.load_demo_pl).pack(side=tk.LEFT, padx=2)
        self._button(row, "CLEAR", self.clear_pl).pack(side=tk.LEFT, padx=2)
        self._button(row, "AUTO PEAK WINDOW", self._auto_peak_window).pack(side=tk.LEFT, padx=2)

        graph = self._plot_frame(right, "LIVE PL / ASE SPECTRUM")
        self.pl_fig, self.pl_canvas = self._make_figure(graph, (9, 6))
        self.pl_ax = self.pl_fig.add_subplot(111)
        self.pl_metric_labels = self._metric_strip(right, [
            ("PEAK", "--- nm"), ("INTEGRATED", "---"), ("POWER", "--- mW"),
            ("X RANGE", "400–800 nm"), ("Y RANGE", "AUTO"),
        ])
        self._refresh_pl_plot()

    def _refresh_pl_controls(self):
        manual = self.pl_x_mode.get() == "MANUAL"
        state = tk.NORMAL if manual else tk.DISABLED
        self.pl_xmin_entry.configure(state=state)
        self.pl_xmax_entry.configure(state=state)
        self.pl_xlo_scale.configure(state=state)
        self.pl_xhi_scale.configure(state=state)
        self._refresh_pl_plot()

    def _apply_pl_x_range(self):
        try:
            lo = float(self.pl_manual_min.get())
            hi = float(self.pl_manual_max.get())
            gmin = float(self.pl_grating_min.get())
            gmax = float(self.pl_grating_max.get())
        except ValueError:
            messagebox.showerror("PL / ASE", "X range and grating limits must be numeric.")
            return
        if gmax <= gmin or lo >= hi:
            messagebox.showwarning("PL / ASE", "Check grating range and X min < X max.")
            return
        lo = max(gmin, min(gmax, lo)); hi = max(gmin, min(gmax, hi))
        if lo >= hi:
            messagebox.showwarning("PL / ASE", "Manual X range is invalid after grating clipping.")
            return
        self.pl_manual_min.set(lo); self.pl_manual_max.set(hi)
        self._refresh_pl_plot()

    def _get_pl_x_range(self):
        gmin = float(self.pl_grating_min.get()); gmax = float(self.pl_grating_max.get())
        if gmax <= gmin:
            gmin, gmax = 200, 1100
        if self.pl_x_mode.get() == "AUTO":
            if self.current_peak_nm is None:
                return 400, 800
            half = max(1, float(self.pl_auto_halfspan.get()))
            center = float(self.current_peak_nm)
            lo, hi = center - half, center + half
        else:
            lo, hi = float(self.pl_manual_min.get()), float(self.pl_manual_max.get())
        lo = max(gmin, lo); hi = min(gmax, hi)
        if hi - lo < 1:
            hi = min(gmax, lo + 10)
        return lo, hi

    def _get_pl_y_range(self):
        if not self.pl_y_auto.get() or not self.intensities:
            lo, hi = float(self.pl_ymin.get()), float(self.pl_ymax.get())
            return lo, max(hi, lo + 1)
        ymin = min(self.intensities); ymax = max(self.intensities)
        span = max(1.0, ymax - ymin); pad = 0.08 * span
        return (max(0, ymin - pad) if ymin >= 0 else ymin - pad), ymax + pad

    def _refresh_pl_plot(self):
        if not hasattr(self, "pl_ax"):
            return
        self.pl_ax.clear()
        self._style_axes(self.pl_ax, "PL / ASE Spectrum", "Wavelength (nm)", "Intensity (a.u.)")
        if self.wavelengths and self.intensities:
            self.pl_ax.plot(self.wavelengths, self.intensities, linewidth=1.4)
            if self.current_peak_nm is not None:
                idx = max(range(len(self.intensities)), key=lambda i: self.intensities[i])
                self.pl_ax.plot([self.current_peak_nm], [self.intensities[idx]], marker="o", markersize=6)
                self.pl_ax.annotate(f"Peak {self.current_peak_nm:.1f} nm", (self.current_peak_nm, self.intensities[idx]), xytext=(8, 8), textcoords="offset points", fontsize=8)
        lo, hi = self._get_pl_x_range(); ylo, yhi = self._get_pl_y_range()
        self.pl_ax.set_xlim(lo, hi); self.pl_ax.set_ylim(ylo, yhi)
        self.pl_metric_labels["X RANGE"].config(text=f"{lo:.0f}–{hi:.0f} nm")
        self.pl_metric_labels["Y RANGE"].config(text="AUTO" if self.pl_y_auto.get() else f"{ylo:.3g}–{yhi:.3g}")
        self.pl_canvas.draw_idle()

    def _auto_peak_window(self):
        if self.current_peak_nm is not None:
            self.pl_x_mode.set("AUTO")
            self._refresh_pl_controls()

    def update_spectrum(self, wavelength_nm, intensity):
        wl = [float(x) for x in wavelength_nm]
        it = [float(x) for x in intensity]
        if not wl or len(wl) != len(it):
            raise ValueError("wavelength_nm and intensity must be equal non-empty sequences")
        self.wavelengths = wl; self.intensities = it
        idx = max(range(len(it)), key=lambda i: it[i])
        self.current_peak_nm = wl[idx]
        integral = self._trapz(wl, it)
        self.pl_metric_labels["PEAK"].config(text=f"{self.current_peak_nm:.1f} nm")
        self.pl_metric_labels["INTEGRATED"].config(text=self._format_float(integral))
        self.pl_metric_labels["POWER"].config(text=self.power_var.get())
        self.active_dataset = list(zip(wl, it)); self.active_columns = ["Wavelength_nm", "Intensity_au"]
        self._refresh_pl_plot()

    # ==================================================================
    # Threshold + Motor Scan tab
    # ==================================================================
    def _build_threshold_motor_tab(self, parent):
        left, right = self._tab_shell(parent, 365)

        # -------------------------------
        # THRESHOLD SETTINGS
        # -------------------------------
        box = self._label_frame(left, "THRESHOLD / DATA ACQUISITION")
        self.th_start = tk.DoubleVar(value=1.0)
        self.th_end = tk.DoubleVar(value=20.0)
        self.th_step = tk.DoubleVar(value=1.0)
        self.th_integration_min = tk.DoubleVar(value=500.0)
        self.th_integration_max = tk.DoubleVar(value=700.0)
        self.th_pump_point = tk.DoubleVar(value=1.0)
        self.th_fit = tk.StringVar(value="Piecewise / slope change")
        self.th_dataset = tk.StringVar(value="LIVE spectrum")

        self._entry_row(box, "Pump start", self.th_start, 8, "µJ/cm²")
        self._entry_row(box, "Pump end", self.th_end, 8, "µJ/cm²")
        self._entry_row(box, "Pump step", self.th_step, 8, "µJ/cm²")
        self._entry_row(box, "Current pump", self.th_pump_point, 8, "µJ/cm²")
        self._entry_row(box, "Integration λ min", self.th_integration_min, 8, "nm")
        self._entry_row(box, "Integration λ max", self.th_integration_max, 8, "nm")

        rr = tk.Frame(box, bg=self.PANEL); rr.pack(fill=tk.X, pady=2)
        tk.Label(rr, text="Dataset", width=15, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.th_dataset,
                     values=["LIVE spectrum", "CAPTURED snapshot", "DEMO"],
                     state="readonly", width=19).pack(side=tk.LEFT, fill=tk.X, expand=True)

        fitrow = tk.Frame(box, bg=self.PANEL); fitrow.pack(fill=tk.X, pady=2)
        tk.Label(fitrow, text="Threshold fit", width=15, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(fitrow, textvariable=self.th_fit,
                     values=["Piecewise / slope change", "Linear intersection", "Manual threshold"],
                     state="readonly", width=19).pack(side=tk.LEFT, fill=tk.X, expand=True)

        select_box = tk.LabelFrame(box, text="  GRAPH SELECTION  ", font=("맑은 고딕", 8, "bold"),
                                   bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=5, pady=4)
        select_box.pack(fill=tk.X, pady=(6, 3))
        self.th_plot_vars = {
            "Peak intensity": tk.BooleanVar(value=True),
            "Integrated PL/ASE": tk.BooleanVar(value=True),
            "FWHM": tk.BooleanVar(value=True),
            "Peak wavelength": tk.BooleanVar(value=True),
        }
        for label, var in self.th_plot_vars.items():
            ttk.Checkbutton(select_box, text=label, variable=var,
                            command=self._refresh_threshold_plots).pack(anchor="w")

        self._section_note(box,
            "한 pump point에서 현재 spectrum으로 Peak / Integrated / FWHM / Peak λ를 동시에 계산합니다."
        )
        btnrow = tk.Frame(box, bg=self.PANEL); btnrow.pack(fill=tk.X, pady=(6, 2))
        self._button(btnrow, "SNAPSHOT", self.snapshot_threshold_spectrum, "green").pack(side=tk.LEFT, padx=2)
        self._button(btnrow, "ADD CURRENT", self.add_threshold_point, "green").pack(side=tk.LEFT, padx=2)
        self._button(btnrow, "DEMO", self.load_demo_threshold).pack(side=tk.LEFT, padx=2)
        self._button(btnrow, "CLEAR", self.clear_threshold, "red").pack(side=tk.LEFT, padx=2)

        # -------------------------------
        # MOTOR SETTINGS (the motor scan is the threshold acquisition engine)
        # -------------------------------
        mbox = self._label_frame(left, "MOTOR SCAN / THRESHOLD SWEEP")
        self.motor_model = tk.StringVar(value="57HS56 / BSC201 + DRV250")
        self.motor_steps_rev = tk.DoubleVar(value=200.0)
        self.motor_microstep = tk.DoubleVar(value=16.0)
        self.motor_pitch = tk.DoubleVar(value=2.0)
        self.motor_gear = tk.DoubleVar(value=1.0)
        self.motor_start = tk.DoubleVar(value=0.0)
        self.motor_end = tk.DoubleVar(value=1.0)
        self.motor_step_size = tk.DoubleVar(value=0.05)
        self.motor_settle = tk.DoubleVar(value=0.2)
        self.motor_direction = tk.StringVar(value="Forward")
        self.motor_mm_step = tk.StringVar(value="--- mm/step")
        self.motor_steps_move = tk.StringVar(value="--- steps")
        self.motor_total_steps = tk.StringVar(value="---")

        self._entry_row(mbox, "Motor model", self.motor_model, 24, label_width=15, anchor="left")
        self._entry_row(mbox, "Full steps/rev", self.motor_steps_rev, 8, "step")
        self._entry_row(mbox, "Microstep", self.motor_microstep, 8, "×")
        self._entry_row(mbox, "Lead screw pitch", self.motor_pitch, 8, "mm/rev")
        self._entry_row(mbox, "Gear ratio", self.motor_gear, 8, "output/input")
        self._entry_row(mbox, "Start", self.motor_start, 8, "mm")
        self._entry_row(mbox, "End", self.motor_end, 8, "mm")
        self._entry_row(mbox, "Position step", self.motor_step_size, 8, "mm")
        self._entry_row(mbox, "Settle", self.motor_settle, 8, "s")
        rr = tk.Frame(mbox, bg=self.PANEL); rr.pack(fill=tk.X, pady=2)
        tk.Label(rr, text="Direction", width=15, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.motor_direction,
                     values=["Forward", "Reverse"], state="readonly", width=11).pack(side=tk.LEFT)
        for var in [self.motor_steps_rev, self.motor_microstep, self.motor_pitch, self.motor_gear,
                    self.motor_start, self.motor_end, self.motor_step_size]:
            var.trace_add("write", lambda *_: self._recalculate_motor())

        calc = tk.LabelFrame(mbox, text="  CALCULATED  ", font=("맑은 고딕", 8, "bold"),
                             bg=self.PANEL, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=5, pady=4)
        calc.pack(fill=tk.X, pady=(5, 0))
        self._entry_row(calc, "Distance / step", self.motor_mm_step, 12, "mm")
        self._entry_row(calc, "Command step", self.motor_steps_move, 12, "steps")
        self._entry_row(calc, "Total scan", self.motor_total_steps, 12, "steps")

        row = tk.Frame(mbox, bg=self.PANEL); row.pack(fill=tk.X, pady=(6, 0))
        self._button(row, "HOME", self.motor_home).pack(side=tk.LEFT, padx=2)
        self._button(row, "START SCAN", self.start_threshold_motor_scan, "green").pack(side=tk.LEFT, padx=2)
        self._button(row, "DEMO", self.load_demo_motor).pack(side=tk.LEFT, padx=2)
        self._button(row, "STOP", self.motor_stop, "red").pack(side=tk.LEFT, padx=2)

        # Data table
        data_box = self._label_frame(left, "THRESHOLD POINT TABLE")
        cols = ("pump", "peak", "integrated", "fwhm", "peakwl")
        self.threshold_tree = ttk.Treeview(data_box, columns=cols, show="headings", height=7)
        headings = {"pump": "Pump", "peak": "Peak", "integrated": "Integrated", "fwhm": "FWHM", "peakwl": "Peak λ"}
        for c in cols:
            self.threshold_tree.heading(c, text=headings[c])
            self.threshold_tree.column(c, width=66, anchor="e")
        self.threshold_tree.pack(fill=tk.X, pady=2)
        self.threshold_status = tk.Label(data_box, text="Points: 0", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK,
                                         relief=tk.SUNKEN, bd=1, anchor="w", padx=6, pady=4)
        self.threshold_status.pack(fill=tk.X, pady=(3, 0))

        # Plan / explanation strip
        self._section_note(data_box,
            "Motor position → spectrum acquisition → four threshold metrics. The two motor graphs below show both signal and measured optical power."
        )

        # -------------------------------
        # RIGHT: motor graphs on top, threshold graphs below
        # -------------------------------
        motor_title = tk.Frame(right, bg=self.PANEL); motor_title.pack(fill=tk.X, padx=5, pady=(0, 3))
        tk.Label(motor_title, text="MOTOR SCAN / ACQUISITION", bg=self.PANEL, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 10, "bold")).pack(side=tk.LEFT)
        self.motor_scan_status = tk.StringVar(value="Ready")
        tk.Label(motor_title, textvariable=self.motor_scan_status, bg=self.PANEL, fg=self.MUTED,
                 font=("Consolas", 8)).pack(side=tk.RIGHT)

        motor_grid = tk.Frame(right, bg=self.BG)
        motor_grid.pack(fill=tk.BOTH, expand=False, padx=3)
        motor_grid.grid_rowconfigure(0, weight=1)
        motor_grid.grid_columnconfigure(0, weight=1); motor_grid.grid_columnconfigure(1, weight=1)
        holder1 = tk.LabelFrame(motor_grid, text=" POSITION → SIGNAL ", bg=self.WHITE, fg=self.GREEN_DARK,
                                font=("맑은 고딕", 8, "bold"), bd=1, relief=tk.GROOVE, padx=3, pady=3)
        holder1.grid(row=0, column=0, sticky="nsew", padx=3, pady=3)
        holder2 = tk.LabelFrame(motor_grid, text=" POSITION → POWER ", bg=self.WHITE, fg=self.GREEN_DARK,
                                font=("맑은 고딕", 8, "bold"), bd=1, relief=tk.GROOVE, padx=3, pady=3)
        holder2.grid(row=0, column=1, sticky="nsew", padx=3, pady=3)
        self.motor_fig, self.motor_canvas = self._make_figure(holder1, (5.0, 2.6))
        self.motor_ax = self.motor_fig.add_subplot(111)
        self.motor_power_fig, self.motor_power_canvas = self._make_figure(holder2, (5.0, 2.6))
        self.motor_power_ax = self.motor_power_fig.add_subplot(111)
        self.motor_x = []; self.motor_y = []; self.motor_power = []

        th_title = tk.Frame(right, bg=self.PANEL); th_title.pack(fill=tk.X, padx=5, pady=(4, 3))
        tk.Label(th_title, text="THRESHOLD / PUMP DEPENDENCE — 4 independent plots", bg=self.PANEL, fg=self.GREEN_DARK,
                 font=("맑은 고딕", 10, "bold")).pack(side=tk.LEFT)
        self.threshold_summary = tk.Label(th_title, text="Threshold (peak): ---", bg=self.PANEL, fg=self.TEXT,
                                          font=("Consolas", 9, "bold")); self.threshold_summary.pack(side=tk.RIGHT)

        graph_grid = tk.Frame(right, bg=self.BG)
        graph_grid.pack(fill=tk.BOTH, expand=True, padx=3)
        graph_grid.grid_rowconfigure(0, weight=1); graph_grid.grid_rowconfigure(1, weight=1)
        graph_grid.grid_columnconfigure(0, weight=1); graph_grid.grid_columnconfigure(1, weight=1)
        self.threshold_figures = {}; self.threshold_canvases = {}; self.threshold_axes = {}
        graph_defs = [("Peak intensity", "Peak intensity (a.u.)"),
                      ("Integrated PL/ASE", "Integrated intensity (a.u.·nm)"),
                      ("FWHM", "FWHM (nm)"),
                      ("Peak wavelength", "Peak wavelength (nm)")]
        for i, (key, ylabel) in enumerate(graph_defs):
            rr, cc = divmod(i, 2)
            holder = tk.LabelFrame(graph_grid, text=f" {key.upper()} ", bg=self.WHITE, fg=self.GREEN_DARK,
                                   font=("맑은 고딕", 8, "bold"), bd=1, relief=tk.GROOVE, padx=3, pady=3)
            holder.grid(row=rr, column=cc, sticky="nsew", padx=3, pady=3)
            fig = Figure(figsize=(5.2, 2.8), dpi=100, facecolor=self.WHITE)
            ax = fig.add_subplot(111)
            canvas = FigureCanvasTkAgg(fig, master=holder)
            canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
            self.threshold_figures[key] = fig; self.threshold_canvases[key] = canvas; self.threshold_axes[key] = ax
            self._style_threshold_axis(ax, key, ylabel)

        self.threshold_records = []
        self.threshold_snapshot = None
        self._recalculate_motor(); self._refresh_threshold_plots(); self._refresh_motor_plot()

    def _recalculate_motor(self):
        try:
            pitch = float(self.motor_pitch.get()); sr = float(self.motor_steps_rev.get()); micro = float(self.motor_microstep.get()); gear = float(self.motor_gear.get())
            start = float(self.motor_start.get()); end = float(self.motor_end.get()); step = abs(float(self.motor_step_size.get()))
            mm_per_step = pitch / (sr * micro * gear)
            command_steps = step / mm_per_step if mm_per_step else 0
            total_steps = abs(end - start) / mm_per_step if mm_per_step else 0
            self.motor_mm_step.set(f"{mm_per_step:.6g}"); self.motor_steps_move.set(f"{command_steps:.3g}"); self.motor_total_steps.set(f"{total_steps:.3g}")
        except (ValueError, ZeroDivisionError):
            self.motor_mm_step.set("---"); self.motor_steps_move.set("---"); self.motor_total_steps.set("---")

    def _refresh_motor_plot(self):
        if not hasattr(self, "motor_ax"):
            return
        self.motor_ax.clear(); self._style_axes(self.motor_ax, "Motor position vs signal", "Position (mm)", "Signal (a.u.)")
        if self.motor_x and self.motor_y:
            self.motor_ax.plot(self.motor_x, self.motor_y, marker="o", linewidth=1.2)
        self.motor_power_ax.clear(); self._style_axes(self.motor_power_ax, "Motor position vs optical power", "Position (mm)", "Power (mW)")
        if self.motor_x and self.motor_power:
            self.motor_power_ax.plot(self.motor_x, self.motor_power, marker="o", linewidth=1.2)
        self.motor_canvas.draw_idle(); self.motor_power_canvas.draw_idle()

    def update_motor_scan_point(self, position_mm, signal, power_mw=None, pump_fluence=None):
        self.motor_x.append(float(position_mm)); self.motor_y.append(float(signal))
        self.motor_power.append(float(power_mw) if power_mw is not None else float("nan"))
        self.motor_scan_status.set(f"points={len(self.motor_x)}")
        if pump_fluence is not None:
            self.th_pump_point.set(float(pump_fluence))
            try:
                self.threshold_records.append({"pump": float(pump_fluence), "Peak intensity": float(signal),
                                              "Integrated PL/ASE": float("nan"), "FWHM": float("nan"),
                                              "Peak wavelength": float(self.current_peak_nm) if self.current_peak_nm is not None else float("nan")})
                self._refresh_threshold_tree(); self._refresh_threshold_plots()
            except Exception:
                pass
        self._refresh_motor_plot()

    def start_threshold_motor_scan(self):
        self.motor_scan_status.set("START requested")
        self.status_var.set("Threshold / Motor Scan START requested | connect BSC201/DRV250 backend to execute motion")

    def load_demo_motor(self):
        xs = [i / 20 for i in range(21)]
        ys = [100 + 400 * math.exp(-((x - 0.55) / 0.2) ** 2) for x in xs]
        pws = [0.50 + 0.08 * math.exp(-((x - 0.55) / 0.18) ** 2) for x in xs]
        self.motor_x, self.motor_y, self.motor_power = xs, ys, pws
        self.motor_scan_status.set(f"DEMO | {len(xs)} points")
        self._refresh_motor_plot()
        self.motor_metric_labels = getattr(self, "motor_metric_labels", {})
        self.active_dataset = list(zip(xs, ys, pws)); self.active_columns = ["Position_mm", "Signal_au", "Power_mW"]

    def motor_home(self):
        self.status_var.set("Motor HOME requested | connect the real BSC201/DRV250 adapter to execute")

    def motor_stop(self):
        self.motor_scan_status.set("STOP")
        self.status_var.set("Motor STOP requested")

    # -------------------------------
    # Threshold calculations
    # -------------------------------
    def _style_threshold_axis(self, ax, key, ylabel):
        ax.clear(); ax.set_title(key, fontsize=9); ax.set_xlabel("Pump fluence (µJ/cm²)", fontsize=8); ax.set_ylabel(ylabel, fontsize=8)
        ax.grid(True, which="major", alpha=0.35); ax.grid(True, which="minor", alpha=0.15); ax.minorticks_on(); ax.tick_params(labelsize=7)

    def _threshold_metrics_from_spectrum(self, wavelength, intensity):
        if np is None: raise RuntimeError("NumPy is required for threshold analysis.")
        wl = np.asarray(wavelength, dtype=float); y = np.asarray(intensity, dtype=float)
        mask = np.isfinite(wl) & np.isfinite(y); wl, y = wl[mask], y[mask]
        if wl.size < 3: raise ValueError("스펙트럼 데이터가 충분하지 않습니다.")
        order = np.argsort(wl); wl, y = wl[order], y[order]
        peak_idx = int(np.argmax(y)); peak = float(y[peak_idx]); peak_wl = float(wl[peak_idx])
        lo = float(self.th_integration_min.get()); hi = float(self.th_integration_max.get())
        if hi <= lo: raise ValueError("Integration λ max는 λ min보다 커야 합니다.")
        mask_i = (wl >= lo) & (wl <= hi)
        if np.count_nonzero(mask_i) < 2: raise ValueError("지정한 적분 범위에 스펙트럼 데이터가 없습니다.")
        integrated = float(np.trapezoid(y[mask_i], wl[mask_i])) if hasattr(np, "trapezoid") else float(np.trapz(y[mask_i], wl[mask_i]))
        half = peak * 0.5; above = np.where(y >= half)[0]
        fwhm = float(wl[above[-1]] - wl[above[0]]) if above.size >= 2 else float("nan")
        return {"Peak intensity": peak, "Integrated PL/ASE": integrated, "FWHM": fwhm, "Peak wavelength": peak_wl}

    def _get_threshold_dataset(self):
        mode = self.th_dataset.get()
        if mode == "CAPTURED snapshot":
            if self.threshold_snapshot is None: raise ValueError("먼저 SNAPSHOT 버튼으로 스펙트럼을 고정하세요.")
            return self.threshold_snapshot
        if mode == "DEMO": return None
        if not self.wavelengths or not self.intensities: raise ValueError("현재 LIVE spectrum이 없습니다. PL/ASE에서 측정을 먼저 시작하세요.")
        return self.wavelengths, self.intensities

    def snapshot_threshold_spectrum(self):
        if not self.wavelengths or not self.intensities:
            messagebox.showwarning("Threshold", "현재 LIVE spectrum이 없습니다."); return
        self.threshold_snapshot = (list(self.wavelengths), list(self.intensities)); self.th_dataset.set("CAPTURED snapshot"); self.threshold_status.config(text="Snapshot captured")

    def _refresh_threshold_tree(self):
        if not hasattr(self, "threshold_tree"): return
        for item in self.threshold_tree.get_children(): self.threshold_tree.delete(item)
        for rec in self.threshold_records:
            def f(k):
                v = rec[k]; return "---" if not np.isfinite(v) else f"{v:.4g}"
            self.threshold_tree.insert("", "end", values=(f"{rec['pump']:.4g}", f("Peak intensity"), f("Integrated PL/ASE"), f("FWHM"), f("Peak wavelength")))
        self.threshold_status.config(text=f"Points: {len(self.threshold_records)}")

    def _estimate_threshold_from_records(self):
        peak_recs = [(r["pump"], r["Peak intensity"]) for r in self.threshold_records if np.isfinite(r["Peak intensity"])]
        if len(peak_recs) < 4: return None
        peak_recs.sort(); x = np.asarray([p[0] for p in peak_recs], dtype=float); y = np.asarray([p[1] for p in peak_recs], dtype=float)
        dx = np.diff(x); dy = np.diff(y); slopes = np.divide(dy, dx, out=np.zeros_like(dy), where=dx != 0)
        if slopes.size < 2: return None
        idx = int(np.argmax(np.abs(np.diff(slopes)))) + 1
        return float(x[idx])

    def _refresh_threshold_plots(self):
        if not hasattr(self, "threshold_axes"): return
        x = np.asarray([r["pump"] for r in self.threshold_records], dtype=float) if self.threshold_records else np.asarray([])
        for key, ax in self.threshold_axes.items():
            self._style_threshold_axis(ax, key, {"Peak intensity":"Peak intensity (a.u.)", "Integrated PL/ASE":"Integrated intensity (a.u.·nm)", "FWHM":"FWHM (nm)", "Peak wavelength":"Peak wavelength (nm)"}[key])
            if self.th_plot_vars[key].get() and len(x):
                y = np.asarray([r[key] for r in self.threshold_records], dtype=float); m = np.isfinite(x) & np.isfinite(y)
                if np.any(m): ax.plot(x[m], y[m], marker="o", linewidth=1.2)
            self.threshold_canvases[key].draw_idle()
        est = self._estimate_threshold_from_records(); self.threshold_summary.config(text=f"Threshold (peak): {est:.3g} µJ/cm²" if est is not None else "Threshold (peak): ---")

    def add_threshold_point(self):
        try:
            pump = float(self.th_pump_point.get()); mode = self.th_dataset.get()
            if mode == "DEMO": raise ValueError("DEMO는 DEMO 버튼으로 생성하세요.")
            wl, it = self._get_threshold_dataset(); metrics = self._threshold_metrics_from_spectrum(wl, it)
            self.threshold_records.append({"pump": pump, **metrics}); self.active_dataset = [(pump, metrics["Peak intensity"])]
            self.active_columns = ["Pump", "Peak intensity"]; self._refresh_threshold_tree(); self._refresh_threshold_plots()
        except Exception as exc: messagebox.showerror("Threshold data", str(exc))

    def load_demo_threshold(self):
        self.threshold_records = []
        for i in range(20):
            pump = 1.0 + i; peak = 20.0 + 2.0 * pump + max(0.0, pump - 8.0) ** 2 * 5.0; integrated = peak * (18.0 + 0.2 * pump); fwhm = 32.0 + 0.8 * math.exp(-((pump - 7.0) / 4.0) ** 2); peakwl = 635.0 + 0.18 * pump
            self.threshold_records.append({"pump":pump,"Peak intensity":peak,"Integrated PL/ASE":integrated,"FWHM":fwhm,"Peak wavelength":peakwl})
        self._refresh_threshold_tree(); self._refresh_threshold_plots(); self.active_dataset = [(r["pump"], r["Peak intensity"]) for r in self.threshold_records]; self.active_columns = ["Pump", "Peak intensity"]

    def clear_threshold(self):
        self.threshold_records = []; self._refresh_threshold_tree(); self._refresh_threshold_plots()

    # ==================================================================
    # Absorption tab
    # ==================================================================
    def _build_absorption_tab(self, parent):
        left, right = self._tab_shell(parent, 335)
        box = self._label_frame(left, "ABSORPTION / REFERENCE")
        self.abs_ref_dark = tk.BooleanVar(value=True)
        self.abs_ref_glass = tk.BooleanVar(value=True)
        self.abs_ref_avg = tk.IntVar(value=5)
        self.abs_sample_name = tk.StringVar(value="Sample")
        self.abs_use_glass = tk.BooleanVar(value=True)
        self.abs_clip_negative = tk.BooleanVar(value=True)
        self._entry_row(box, "Ref. averages", self.abs_ref_avg, 8, "frames")
        tk.Checkbutton(box, text="Use DARK reference", variable=self.abs_ref_dark, bg=self.PANEL, activebackground=self.PANEL).pack(anchor="w", pady=1)
        tk.Checkbutton(box, text="Use GLASS reference", variable=self.abs_ref_glass, bg=self.PANEL, activebackground=self.PANEL).pack(anchor="w", pady=1)
        tk.Checkbutton(box, text="Use substrate reference", variable=self.abs_use_glass, bg=self.PANEL, activebackground=self.PANEL).pack(anchor="w", pady=1)
        tk.Checkbutton(box, text="Clip T < 0 to zero", variable=self.abs_clip_negative, bg=self.PANEL, activebackground=self.PANEL).pack(anchor="w", pady=1)
        row = tk.Frame(box, bg=self.PANEL); row.pack(fill=tk.X, pady=(6, 0))
        self._button(row, "DARK REF", self.acquire_abs_dark, "green").pack(side=tk.LEFT, padx=2)
        self._button(row, "GLASS REF", self.acquire_abs_glass, "green").pack(side=tk.LEFT, padx=2)
        self._button(row, "SAMPLE", self.load_demo_absorption).pack(side=tk.LEFT, padx=2)
        self.abs_status_var = tk.StringVar(value="DARK: not acquired | GLASS: not acquired")
        tk.Label(box, textvariable=self.abs_status_var, bg=self.YELLOW_LIGHT, fg=self.TEXT, relief=tk.SUNKEN, bd=1, justify=tk.LEFT, anchor="w", padx=4, pady=4).pack(fill=tk.X, pady=(6, 0))

        # Pretty formula panel: rendered by Matplotlib mathtext to avoid broken unicode / superscripts.
        fbox = tk.LabelFrame(box, text="  CALCULATION  ", font=("맑은 고딕", 8, "bold"), bg=self.WHITE, fg=self.GREEN_DARK, bd=1, relief=tk.GROOVE, padx=3, pady=3)
        fbox.pack(fill=tk.X, pady=(7, 0))
        self.abs_formula_fig = Figure(figsize=(3.05, 1.55), dpi=100, facecolor=self.WHITE)
        fax = self.abs_formula_fig.add_axes([0, 0, 1, 1]); fax.axis("off")
        fax.text(0.03, 0.78, r"$T(\lambda)=\frac{I_{sample}(\lambda)-I_{dark}(\lambda)}{I_{glass}(\lambda)-I_{dark}(\lambda)}$", fontsize=11, color=self.GREEN_DARK)
        fax.text(0.03, 0.48, r"$Absorption(\%)=(1-T)\times100$", fontsize=11, color=self.TEXT)
        fax.text(0.03, 0.18, r"$Absorbance=-\log_{10}(T)$", fontsize=11, color=self.TEXT)
        self.abs_formula_canvas = FigureCanvasTkAgg(self.abs_formula_fig, master=fbox)
        self.abs_formula_canvas.get_tk_widget().pack(fill=tk.X, expand=True)

        seq = tk.Frame(box, bg=self.GREEN_LIGHT, bd=1, relief=tk.SUNKEN)
        seq.pack(fill=tk.X, pady=(6, 0))
        tk.Label(seq, text="DARK", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT, padx=8, pady=5)
        tk.Label(seq, text="→", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK).pack(side=tk.LEFT)
        tk.Label(seq, text="GLASS", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT, padx=8)
        tk.Label(seq, text="→", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK).pack(side=tk.LEFT)
        tk.Label(seq, text="SAMPLE", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT, padx=8)

        graph = self._plot_frame(right, "ABSORPTION / TRANSMISSION")
        self.abs_fig, self.abs_canvas = self._make_figure(graph, (9, 6))
        self.abs_ax = self.abs_fig.add_subplot(111)
        self.abs_wl = []; self.abs_sample = []; self.abs_dark = []; self.abs_glass = []
        self.abs_metric_labels = self._metric_strip(right, [("T @ PEAK", "---"), ("ABSORPTION", "--- %"), ("ABSORBANCE", "---"), ("REF", "DARK + GLASS")])
        self._refresh_absorption_plot()

    def acquire_abs_dark(self):
        self.abs_dark_acquired = True
        self.abs_status_var.set("DARK: acquired | GLASS: not acquired")
        self.status_var.set("Absorption DARK reference requested")

    def acquire_abs_glass(self):
        self.abs_glass_acquired = True
        self.abs_status_var.set("DARK: acquired | GLASS: acquired")
        self.status_var.set("Absorption GLASS reference requested")

    def load_demo_absorption(self):
        self.abs_wl = [400 + i * 2 for i in range(351)]
        self.abs_dark = [5 + 0.2 * math.sin(x / 40) for x in self.abs_wl]
        self.abs_glass = [1000 + 20 * math.sin(x / 130) for x in self.abs_wl]
        self.abs_sample = []
        for x, d, g in zip(self.abs_wl, self.abs_dark, self.abs_glass):
            true_t = 0.88 - 0.25 * math.exp(-((x - 620) / 45) ** 2) - 0.10 * math.exp(-((x - 520) / 25) ** 2)
            self.abs_sample.append(d + (g - d) * true_t)
        self._calculate_absorption()

    def _calculate_absorption(self):
        if not self.abs_wl: return
        T, AP, A = [], [], []
        for s, d, g in zip(self.abs_sample, self.abs_dark, self.abs_glass):
            denom = g - d; t = (s - d) / denom if abs(denom) > 1e-12 else float("nan")
            if self.abs_clip_negative.get() and t == t and t < 0: t = 0.0
            T.append(t); AP.append((1 - t) * 100 if t == t else float("nan")); A.append(-math.log10(t) if t and t > 0 else float("nan"))
        peak_i = max(range(len(self.abs_sample)), key=lambda i: self.abs_sample[i])
        self.abs_metric_labels["T @ PEAK"].config(text=f"{T[peak_i]:.3g}")
        self.abs_metric_labels["ABSORPTION"].config(text=f"{AP[peak_i]:.3g} %")
        self.abs_metric_labels["ABSORBANCE"].config(text=f"{A[peak_i]:.3g}")
        self.active_dataset = list(zip(self.abs_wl, T, AP, A)); self.active_columns = ["Wavelength_nm", "Transmission", "Absorption_pct", "Absorbance"]
        self._refresh_absorption_plot(T, AP)

    def _refresh_absorption_plot(self, T=None, AP=None):
        self.abs_ax.clear(); self._style_axes(self.abs_ax, "Absorption / Transmission", "Wavelength (nm)", "Transmission / Absorption (%)")
        if self.abs_wl and T is not None and AP is not None:
            self.abs_ax.plot(self.abs_wl, T, linewidth=1.2, label="Transmission T")
            self.abs_ax.plot(self.abs_wl, AP, linewidth=1.2, label="Absorption %")
            self.abs_ax.legend(fontsize=8)
        elif self.abs_wl:
            self.abs_ax.plot(self.abs_wl, self.abs_sample, linewidth=1.0, label="Sample")
            self.abs_ax.legend(fontsize=8)
        self.abs_canvas.draw_idle()

    # ==================================================================
    # VSL / SES
    # ==================================================================
    def _build_vsl_ses_tab(self, parent):
        left, right = self._tab_shell(parent, 345)
        vsl = self._label_frame(left, "VSL SETTINGS")
        self.vsl_slit = tk.DoubleVar(value=50.0); self.vsl_start = tk.DoubleVar(value=0.0); self.vsl_end = tk.DoubleVar(value=1000.0); self.vsl_step = tk.DoubleVar(value=50.0); self.vsl_wl = tk.DoubleVar(value=650.0); self.vsl_window = tk.DoubleVar(value=5.0)
        self.vsl_fit_mode = tk.StringVar(value="I(L)=A/g·(exp(gL)-1)")
        self._entry_row(vsl, "Slit width", self.vsl_slit, 8, "µm"); self._entry_row(vsl, "Stripe start", self.vsl_start, 8, "µm"); self._entry_row(vsl, "Stripe end", self.vsl_end, 8, "µm"); self._entry_row(vsl, "Stripe step", self.vsl_step, 8, "µm"); self._entry_row(vsl, "Target λ", self.vsl_wl, 8, "nm"); self._entry_row(vsl, "λ integration", self.vsl_window, 8, "nm")
        rr = tk.Frame(vsl, bg=self.PANEL); rr.pack(fill=tk.X, pady=2); tk.Label(rr, text="Fit model", width=13, anchor="w", bg=self.PANEL).pack(side=tk.LEFT); ttk.Combobox(rr, textvariable=self.vsl_fit_mode, values=["I(L)=A/g·(exp(gL)-1)", "log-slope approximation"], state="readonly", width=23).pack(side=tk.LEFT)

        ses = self._label_frame(left, "SES SETTINGS")
        self.ses_slit = tk.DoubleVar(value=50.0); self.ses_start = tk.DoubleVar(value=0.0); self.ses_end = tk.DoubleVar(value=1000.0); self.ses_step = tk.DoubleVar(value=50.0); self.ses_wl = tk.DoubleVar(value=650.0)
        self._entry_row(ses, "SES slit", self.ses_slit, 8, "µm"); self._entry_row(ses, "Distance start", self.ses_start, 8, "µm"); self._entry_row(ses, "Distance end", self.ses_end, 8, "µm"); self._entry_row(ses, "Distance step", self.ses_step, 8, "µm"); self._entry_row(ses, "Target λ", self.ses_wl, 8, "nm")
        self._section_note(ses, "VSL: stripe length is stepped and edge-emission intensity is acquired. SES: excitation position is stepped away from the edge and ln(I) is fit for optical loss.")
        row = tk.Frame(left, bg=self.BG); row.pack(fill=tk.X, padx=7, pady=(0, 7)); self._button(row, "VSL DEMO", self.load_demo_vsl).pack(side=tk.LEFT, padx=2); self._button(row, "SES DEMO", self.load_demo_ses).pack(side=tk.LEFT, padx=2); self._button(row, "CLEAR", self.clear_vsl_ses, "red").pack(side=tk.LEFT, padx=2)

        topbar = tk.Frame(right, bg=self.WHITE, bd=1, relief=tk.SUNKEN); topbar.pack(fill=tk.X, padx=7, pady=(7, 4))
        self.vsl_g_label = tk.Label(topbar, text="Net gain G: --- cm⁻¹", bg=self.WHITE, fg=self.GREEN_DARK, font=("맑은 고딕", 10, "bold")); self.vsl_g_label.pack(side=tk.LEFT, padx=8, pady=5)
        self.ses_a_label = tk.Label(topbar, text="Loss α: --- cm⁻¹", bg=self.WHITE, fg=self.RED, font=("맑은 고딕", 10, "bold")); self.ses_a_label.pack(side=tk.LEFT, padx=20, pady=5)
        self.modal_g_label = tk.Label(topbar, text="Modal g ≈ G + α: --- cm⁻¹", bg=self.WHITE, fg=self.TEXT, font=("맑은 고딕", 9, "bold")); self.modal_g_label.pack(side=tk.RIGHT, padx=8, pady=5)

        graph_row = tk.Frame(right, bg=self.BG); graph_row.pack(fill=tk.BOTH, expand=True, padx=4, pady=3); graph_row.grid_columnconfigure(0, weight=1); graph_row.grid_columnconfigure(1, weight=1); graph_row.grid_rowconfigure(0, weight=1)
        vf = tk.LabelFrame(graph_row, text=" VSL — NET GAIN ", bg=self.WHITE, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold"), bd=1, relief=tk.GROOVE, padx=3, pady=3); vf.grid(row=0, column=0, sticky="nsew", padx=3)
        sf = tk.LabelFrame(graph_row, text=" SES — OPTICAL LOSS ", bg=self.WHITE, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold"), bd=1, relief=tk.GROOVE, padx=3, pady=3); sf.grid(row=0, column=1, sticky="nsew", padx=3)
        self.vsl_fig, self.vsl_canvas = self._make_figure(vf, (5.0, 5.0)); self.vsl_ax = self.vsl_fig.add_subplot(111)
        self.ses_fig, self.ses_canvas = self._make_figure(sf, (5.0, 5.0)); self.ses_ax = self.ses_fig.add_subplot(111)
        self.vsl_L = []; self.vsl_I = []; self.ses_x = []; self.ses_I = []
        self.vsl_metric_labels = self._metric_strip(right, [("VSL POINTS", "0"), ("SES POINTS", "0"), ("λ", "--- nm"), ("FIT", "---")])
        self._refresh_vsl_ses_plot()

    @staticmethod
    def _vsl_model(L_cm, A, g_cm):
        if abs(g_cm) < 1e-10: return A * L_cm
        return (A / g_cm) * (np.exp(g_cm * L_cm) - 1.0)

    def _fit_vsl(self):
        if len(self.vsl_L) < 3: return None
        Lcm = [x / 10000.0 for x in self.vsl_L]; I = self.vsl_I
        if curve_fit is not None and np is not None:
            try:
                p0 = [max(I) / max(Lcm), 10.0]; popt, _ = curve_fit(self._vsl_model, np.array(Lcm), np.array(I), p0=p0, maxfev=20000); return float(popt[1])
            except Exception: pass
        positive = [(l, i) for l, i in zip(Lcm, I) if i > 0]
        if len(positive) < 2: return None
        x1, y1 = positive[0]; x2, y2 = positive[-1]
        return math.log(y2 / y1) / (x2 - x1) if y2 > 0 and y1 > 0 and x2 != x1 else None

    def _fit_ses(self):
        if len(self.ses_x) < 2: return None
        pairs = [(x / 10000.0, i) for x, i in zip(self.ses_x, self.ses_I) if i > 0]
        if len(pairs) < 2: return None
        xs = [p[0] for p in pairs]; ys = [math.log(p[1]) for p in pairs]; xm = sum(xs)/len(xs); ym = sum(ys)/len(ys); den = sum((x-xm)**2 for x in xs)
        if den == 0: return None
        return -sum((x-xm)*(y-ym) for x, y in zip(xs, ys))/den

    def _refresh_vsl_ses_plot(self):
        self.vsl_ax.clear(); self.ses_ax.clear(); self._style_axes(self.vsl_ax, "VSL: ASE intensity vs stripe length", "Stripe length (µm)", "Intensity (a.u.)"); self._style_axes(self.ses_ax, "SES: ln(I) vs distance", "Distance from edge (µm)", "ln(Intensity)")
        if self.vsl_L:
            self.vsl_ax.plot(self.vsl_L, self.vsl_I, marker="o", linewidth=1.1, label="VSL"); g = self._fit_vsl()
            if g is not None:
                Lcm = [x/10000.0 for x in self.vsl_L]; A0 = max(self.vsl_I)*g/max(math.exp(g*max(Lcm))-1, 1e-9) if abs(g)>1e-9 else max(self.vsl_I)/max(Lcm); fit = self._vsl_model(np.array(Lcm), A0, g).tolist(); self.vsl_ax.plot(self.vsl_L, fit, linewidth=1.0, label=f"fit G={g:.3g} cm⁻¹"); self.vsl_g_label.config(text=f"Net gain G: {g:.3g} cm⁻¹")
            self.vsl_ax.legend(fontsize=7)
        if self.ses_x:
            positive = [(x, i) for x, i in zip(self.ses_x, self.ses_I) if i > 0]
            if positive:
                self.ses_ax.plot([p[0] for p in positive], [math.log(p[1]) for p in positive], marker="o", linewidth=1.1, label="ln I"); alpha = self._fit_ses()
                if alpha is not None:
                    xs=[x for x,_ in positive]; pairs=[(x/10000.0, math.log(i)) for x,i in positive]; xm=sum(x for x,_ in pairs)/len(pairs); ym=sum(y for _,y in pairs)/len(pairs); slope=-alpha; intercept=ym-slope*xm; fit=[intercept+slope*(x/10000.0) for x in xs]; self.ses_ax.plot(xs, fit, linewidth=1.0, label=f"fit α={alpha:.3g} cm⁻¹"); self.ses_a_label.config(text=f"Loss α: {alpha:.3g} cm⁻¹")
                self.ses_ax.legend(fontsize=7)
        g = self._fit_vsl(); a = self._fit_ses()
        if g is not None and a is not None: self.modal_g_label.config(text=f"Modal g ≈ G + α: {g+a:.3g} cm⁻¹")
        self.vsl_metric_labels["VSL POINTS"].config(text=str(len(self.vsl_L))); self.vsl_metric_labels["SES POINTS"].config(text=str(len(self.ses_x))); self.vsl_metric_labels["λ"].config(text=f"{self.vsl_wl.get():.1f} nm"); self.vsl_metric_labels["FIT"].config(text="Ready" if (g is not None or a is not None) else "---")
        self.vsl_canvas.draw_idle(); self.ses_canvas.draw_idle()

    def load_demo_vsl(self):
        self.vsl_L = [20 + i*50 for i in range(14)]; self.vsl_I = [40 * (math.exp(0.0018*(x/10)) - 1) + 2 for x in self.vsl_L]; self._refresh_vsl_ses_plot(); self.status_var.set("Demo VSL loaded")

    def load_demo_ses(self):
        self.ses_x = [0 + i*80 for i in range(15)]; self.ses_I = [1200 * math.exp(-0.0009*(x/10)) for x in self.ses_x]; self._refresh_vsl_ses_plot(); self.status_var.set("Demo SES loaded")

    def clear_vsl_ses(self):
        self.vsl_L=[]; self.vsl_I=[]; self.ses_x=[]; self.ses_I=[]; self.vsl_g_label.config(text="Net gain G: --- cm⁻¹"); self.ses_a_label.config(text="Loss α: --- cm⁻¹"); self.modal_g_label.config(text="Modal g ≈ G + α: --- cm⁻¹"); self._refresh_vsl_ses_plot()

    # ==================================================================
    # Beam profiler tab
    # ==================================================================
    def _build_beam_tab(self, parent):
        left, right = self._tab_shell(parent, 335)
        box = self._label_frame(left, "BEAM PROFILER / ROI")
        self.beam_method = tk.StringVar(value="FWHM ellipse")
        self.b_fwhm_x = tk.DoubleVar(value=360.0); self.b_fwhm_y = tk.DoubleVar(value=40.0)
        self.b_e2_x = tk.DoubleVar(value=360.0); self.b_e2_y = tk.DoubleVar(value=40.0)
        self.b_d4_x = tk.DoubleVar(value=420.0); self.b_d4_y = tk.DoubleVar(value=55.0)
        self.b_pixel_area_um2 = tk.DoubleVar(value=0.0); self.b_repetition = tk.DoubleVar(value=1000.0); self.b_pixel_um = tk.DoubleVar(value=3.45)
        self._entry_row(box, "Pixel pitch", self.b_pixel_um, 8, "µm")
        self._entry_row(box, "Rep. rate", self.b_repetition, 8, "Hz")
        tk.Label(box, text="Area used for density calculation", bg=self.PANEL, fg=self.GREEN_DARK, font=("맑은 고딕", 8, "bold")).pack(anchor="w", pady=(5,2))
        methods=[("FWHM ellipse","π/4 × FWHMx × FWHMy"),("1/e² ellipse","π/4 × d_x × d_y"),("D4σ ellipse","π/4 × D4σx × D4σy")]
        for value, text in methods:
            tk.Radiobutton(box, text=f"{value}  ({text})", variable=self.beam_method, value=value, bg=self.PANEL, activebackground=self.PANEL, command=self._recalculate_beam).pack(anchor="w", pady=1)
        row=tk.Frame(box,bg=self.PANEL); row.pack(fill=tk.X,pady=(6,0)); self._button(row,"CONNECT CAMERA",self.connect_beam_camera,"green").pack(side=tk.LEFT,padx=2); self._button(row,"DEMO",self.load_demo_beam).pack(side=tk.LEFT,padx=2); self._button(row,"CLEAR ROI",self.clear_beam_roi).pack(side=tk.LEFT,padx=2)
        self.beam_camera_status=tk.StringVar(value="Camera: disconnected")
        tk.Label(box,textvariable=self.beam_camera_status,bg=self.YELLOW_LIGHT,fg=self.TEXT,relief=tk.SUNKEN,bd=1,anchor="w",padx=5,pady=4).pack(fill=tk.X,pady=(5,0))
        self.beam_peak_info=tk.StringVar(value="ROI: drag a rectangle on the live image")
        tk.Label(box,textvariable=self.beam_peak_info,bg=self.GREEN_LIGHT,fg=self.GREEN_DARK,relief=tk.SUNKEN,bd=1,anchor="w",justify=tk.LEFT,padx=5,pady=5,wraplength=300).pack(fill=tk.X,pady=(5,0))

        image_box=tk.LabelFrame(right,text=" LIVE CAMERA / ROI SELECT ",bg=self.WHITE,fg=self.GREEN_DARK,font=("맑은 고딕",9,"bold"),bd=1,relief=tk.GROOVE,padx=4,pady=4); image_box.pack(fill=tk.BOTH,expand=True,padx=7,pady=(7,3)); image_box.pack_propagate(False)
        self.beam_image_canvas=tk.Canvas(image_box,bg="#1F2426",highlightthickness=1,highlightbackground=self.BORDER); self.beam_image_canvas.pack(fill=tk.BOTH,expand=True)
        self.beam_image_canvas.bind("<ButtonPress-1>", self._beam_roi_start); self.beam_image_canvas.bind("<B1-Motion>", self._beam_roi_drag); self.beam_image_canvas.bind("<ButtonRelease-1>", self._beam_roi_end)

        profile_row=tk.Frame(right,bg=self.BG); profile_row.pack(fill=tk.BOTH,expand=True,padx=4,pady=3); profile_row.grid_columnconfigure(0,weight=1); profile_row.grid_columnconfigure(1,weight=1)
        hf=tk.LabelFrame(profile_row,text=" NORMALIZED HORIZONTAL PROFILE ",bg=self.WHITE,fg=self.GREEN_DARK,font=("맑은 고딕",8,"bold"),bd=1,relief=tk.GROOVE,padx=3,pady=3); hf.grid(row=0,column=0,sticky="nsew",padx=3)
        vf=tk.LabelFrame(profile_row,text=" NORMALIZED VERTICAL PROFILE ",bg=self.WHITE,fg=self.GREEN_DARK,font=("맑은 고딕",8,"bold"),bd=1,relief=tk.GROOVE,padx=3,pady=3); vf.grid(row=0,column=1,sticky="nsew",padx=3)
        self.beam_hfig,self.beam_hcanvas=self._make_figure(hf,(5.0,3.1)); self.beam_hax=self.beam_hfig.add_subplot(111)
        self.beam_vfig,self.beam_vcanvas=self._make_figure(vf,(5.0,3.1)); self.beam_vax=self.beam_vfig.add_subplot(111)
        self.beam_x=[]; self.beam_y_h=[]; self.beam_y_v=[]
        self.beam_metric_labels=self._metric_strip(right,[("FWHM","--- × --- µm"),("1/e²","--- × --- µm"),("D4σ","--- × --- µm"),("PEAK X","--- px"),("PEAK Y","--- px"),("ENERGY DENSITY","---")])
        self._recalculate_beam(); self._refresh_beam_plot()
        for var in [self.b_fwhm_x,self.b_fwhm_y,self.b_e2_x,self.b_e2_y,self.b_d4_x,self.b_d4_y,self.b_pixel_area_um2]: var.trace_add("write",lambda *_: self._recalculate_beam())

    def _ellipse_area_cm2(self,x_um,y_um): return math.pi/4.0*float(x_um)*1e-4*float(y_um)*1e-4

    def _recalculate_beam(self):
        try:
            areas={"FWHM ellipse":self._ellipse_area_cm2(self.b_fwhm_x.get(),self.b_fwhm_y.get()),"1/e² ellipse":self._ellipse_area_cm2(self.b_e2_x.get(),self.b_e2_y.get()),"D4σ ellipse":self._ellipse_area_cm2(self.b_d4_x.get(),self.b_d4_y.get())}; selected=areas[self.beam_method.get()]; self.beam_metrics=areas; self.selected_area_var.set(f"{selected:.5g} cm²"); self.beam_h_var.set(f"{float(self.b_fwhm_x.get()):.1f} µm"); self.beam_v_var.set(f"{float(self.b_fwhm_y.get()):.1f} µm")
            self.beam_metric_labels["FWHM"].config(text=f"{float(self.b_fwhm_x.get()):.1f} × {float(self.b_fwhm_y.get()):.1f} µm"); self.beam_metric_labels["1/e²"].config(text=f"{float(self.b_e2_x.get()):.1f} × {float(self.b_e2_y.get()):.1f} µm"); self.beam_metric_labels["D4σ"].config(text=f"{float(self.b_d4_x.get()):.1f} × {float(self.b_d4_y.get()):.1f} µm"); self.beam_metric_labels["ENERGY DENSITY"].config(text=self.energy_density_var.get()); self._refresh_global_power_density()
        except Exception: pass

    def update_beam_profile(self,horizontal_um,vertical_um,e2_horizontal_um=None,e2_vertical_um=None,d4_horizontal_um=None,d4_vertical_um=None):
        self.b_fwhm_x.set(float(horizontal_um)); self.b_fwhm_y.set(float(vertical_um));
        if e2_horizontal_um is not None:self.b_e2_x.set(float(e2_horizontal_um))
        if e2_vertical_um is not None:self.b_e2_y.set(float(e2_vertical_um))
        if d4_horizontal_um is not None:self.b_d4_x.set(float(d4_horizontal_um))
        if d4_vertical_um is not None:self.b_d4_y.set(float(d4_vertical_um))
        self._refresh_beam_plot()

    def load_demo_beam(self):
        if np is None or Image is None: return
        ny,nx=420,700; y,x=np.mgrid[0:ny,0:nx]; cx,cy=nx*0.56,ny*0.50
        img=np.exp(-(((x-cx)/95)**2+((y-cy)/22)**2)*2.0)+0.15*np.exp(-(((x-(cx+90))/28)**2+((y-(cy-10))/40)**2)*2.0)
        self._set_beam_frame(img.astype(float)); self.beam_camera_status.set("Camera: DEMO frame"); self.status_var.set("Demo beam frame loaded — drag ROI")

    def _set_beam_frame(self,frame):
        if np is None:return
        arr=np.asarray(frame)
        if arr.ndim==3: arr=np.mean(arr[...,:3],axis=2)
        arr=np.asarray(arr,dtype=float); self.beam_frame=arr.copy(); self.beam_camera_status.set(self.beam_camera_status.get() if self.beam_camera_status else "Camera: frame received"); self._render_beam_frame(); self._update_beam_profiles_from_roi()

    def connect_beam_camera(self):
        if self.beam_camera_connected: return
        if PySpin is None:
            self.beam_camera_status.set("Camera: PySpin not installed"); self.status_var.set("Beam Profiler: install/use FLIR PySpin SDK for live camera")
            return
        try:
            self.beam_camera_stop.clear(); system=PySpin.System.GetInstance(); cam_list=system.GetCameras()
            if cam_list.GetSize()==0:
                cam_list.Clear(); system.ReleaseInstance(); self.beam_camera_status.set("Camera: no FLIR camera found"); return
            cam=cam_list.GetByIndex(0); cam.Init(); cam.BeginAcquisition(); self.beam_system=system; self.beam_cam_list=cam_list; self.beam_camera=cam; self.beam_camera_connected=True; self.beam_camera_status.set("Camera: CONNECTED / LIVE")
            self.beam_camera_thread=threading.Thread(target=self._beam_camera_worker,daemon=True); self.beam_camera_thread.start(); self.window.after(50,self._refresh_beam_live_view)
        except Exception as exc:
            self.beam_camera_status.set(f"Camera: ERROR — {exc}");
            try:
                if 'cam' in locals(): cam.DeInit()
            except Exception: pass
            try:
                if 'cam_list' in locals(): cam_list.Clear()
            except Exception: pass
            try:
                if 'system' in locals(): system.ReleaseInstance()
            except Exception: pass

    def _beam_camera_worker(self):
        while not self.beam_camera_stop.is_set():
            try:
                img=self.beam_camera.GetNextImage(1000)
                if img.IsIncomplete(): img.Release(); continue
                arr=img.GetNDArray()
                with self.beam_frame_lock: self.beam_frame=np.asarray(arr).copy()
                img.Release()
            except Exception:
                break

    def _refresh_beam_live_view(self):
        if not self.beam_camera_connected:return
        self._render_beam_frame(); self._update_beam_profiles_from_roi(); self.window.after(80,self._refresh_beam_live_view)

    def _render_beam_frame(self):
        if self.beam_frame is None or Image is None:return
        with self.beam_frame_lock: arr=self.beam_frame.copy()
        if arr.ndim==3: arr=np.mean(arr[...,:3],axis=2)
        lo=float(np.nanpercentile(arr,1)); hi=float(np.nanpercentile(arr,99.5)); disp=np.clip((arr-lo)/max(hi-lo,1e-12)*255,0,255).astype('uint8')
        pil=Image.fromarray(disp,mode='L'); cw=max(20,self.beam_image_canvas.winfo_width()); ch=max(20,self.beam_image_canvas.winfo_height()); pil.thumbnail((cw-10,ch-10),Image.Resampling.BILINEAR)
        self.beam_tk_image=ImageTk.PhotoImage(pil); self.beam_image_canvas.delete('all'); ox=(cw-pil.width)/2; oy=(ch-pil.height)/2; self.beam_image_canvas.create_image(ox,oy,anchor='nw',image=self.beam_tk_image); self.beam_display_transform=(ox,oy,pil.width,pil.height,arr.shape[1],arr.shape[0])
        if self.beam_roi is not None:self._draw_beam_roi()

    def _canvas_to_image(self,cx,cy):
        if not self.beam_display_transform:return None
        ox,oy,dw,dh,iw,ih=self.beam_display_transform; u=(cx-ox)/dw; v=(cy-oy)/dh
        if u<0 or u>1 or v<0 or v>1:return None
        return (u*(iw-1),v*(ih-1))

    def _beam_roi_start(self,event):
        pt=self._canvas_to_image(event.x,event.y)
        if pt is None:return
        self.beam_roi_drag_start=pt
        if self.beam_roi_drag_rect:self.beam_image_canvas.delete(self.beam_roi_drag_rect)
        self.beam_roi_drag_rect=None

    def _beam_roi_drag(self,event):
        if self.beam_roi_drag_start is None:return
        start=self.beam_roi_drag_start; pt=self._canvas_to_image(event.x,event.y)
        if pt is None:return
        sx,sy=start; ex,ey=pt; self.beam_roi=(int(min(sx,ex)),int(min(sy,ey)),int(max(sx,ex)),int(max(sy,ey))); self._draw_beam_roi(temp=True)

    def _beam_roi_end(self,event):
        if self.beam_roi_drag_start is None:return
        pt=self._canvas_to_image(event.x,event.y); self.beam_roi_drag_start=None
        if pt is not None:
            sx,sy=self.beam_roi_drag_start if self.beam_roi_drag_start else pt
        self._update_beam_profiles_from_roi(); self._render_beam_frame()

    def _draw_beam_roi(self,temp=False):
        if self.beam_roi is None or not self.beam_display_transform:return
        if self.beam_roi_drag_rect:self.beam_image_canvas.delete(self.beam_roi_drag_rect)
        ox,oy,dw,dh,iw,ih=self.beam_display_transform; x0,y0,x1,y1=self.beam_roi
        px0=ox+x0/(iw-1)*dw; px1=ox+x1/(iw-1)*dw; py0=oy+y0/(ih-1)*dh; py1=oy+y1/(ih-1)*dh
        self.beam_roi_drag_rect=self.beam_image_canvas.create_rectangle(px0,py0,px1,py1,outline='#FFCC00',width=2)

    def clear_beam_roi(self):
        self.beam_roi=None; self._update_beam_profiles_from_roi(); self._render_beam_frame(); self.beam_peak_info.set("ROI: drag a rectangle on the live image")

    def _profile_width_px(self,profile,level):
        if profile is None or len(profile)<3:return float('nan')
        p=np.asarray(profile,dtype=float); p=p/np.nanmax(p); idx=np.where(p>=level)[0]
        return float(idx[-1]-idx[0]) if len(idx)>=2 else float('nan')

    def _d4sigma_px(self,profile):
        p=np.asarray(profile,dtype=float); coords=np.arange(len(p),dtype=float); denom=np.nansum(p)
        if denom<=0:return float('nan')
        mu=np.nansum(coords*p)/denom; sigma=math.sqrt(max(np.nansum((coords-mu)**2*p)/denom,0)); return 4*sigma

    def _update_beam_profiles_from_roi(self):
        if self.beam_frame is None or self.beam_roi is None or np is None:return
        with self.beam_frame_lock: arr=self.beam_frame.copy()
        if arr.ndim==3:arr=np.mean(arr[...,:3],axis=2)
        x0,y0,x1,y1=self.beam_roi
        if x1-x0<2 or y1-y0<2:return
        roi=arr[y0:y1+1,x0:x1+1]
        h=np.nanmean(roi,axis=0); v=np.nanmean(roi,axis=1)
        if np.nanmax(h)<=0 or np.nanmax(v)<=0:return
        hn=h/np.nanmax(h); vn=v/np.nanmax(v); self.beam_x=np.linspace(-1,1,len(hn)).tolist(); self.beam_y_h=hn.tolist(); self.beam_y_v=vn.tolist()
        hp=int(np.nanargmax(h)); vp=int(np.nanargmax(v)); peak_x=x0+hp; peak_y=y0+vp
        fwhmx=self._profile_width_px(h,0.5)*self.b_pixel_um.get(); fwhmy=self._profile_width_px(v,0.5)*self.b_pixel_um.get(); e2x=self._profile_width_px(h,math.exp(-2))*self.b_pixel_um.get(); e2y=self._profile_width_px(v,math.exp(-2))*self.b_pixel_um.get(); d4x=self._d4sigma_px(h)*self.b_pixel_um.get(); d4y=self._d4sigma_px(v)*self.b_pixel_um.get()
        if np.isfinite(fwhmx) and np.isfinite(fwhmy): self.b_fwhm_x.set(fwhmx); self.b_fwhm_y.set(fwhmy)
        if np.isfinite(e2x) and np.isfinite(e2y): self.b_e2_x.set(e2x); self.b_e2_y.set(e2y)
        if np.isfinite(d4x) and np.isfinite(d4y): self.b_d4_x.set(d4x); self.b_d4_y.set(d4y)
        self.beam_peak_info.set(f"ROI = ({x0},{y0})–({x1},{y1}) px\nPeak = ({peak_x},{peak_y}) px | normalized peak position = ({(hp/(len(hn)-1))*2-1:.3f}, {(vp/(len(vn)-1))*2-1:.3f})")
        self.beam_metric_labels["PEAK X"].config(text=f"{peak_x} px"); self.beam_metric_labels["PEAK Y"].config(text=f"{peak_y} px"); self._recalculate_beam(); self._refresh_beam_plot()

    def _refresh_beam_plot(self):
        self.beam_hax.clear(); self.beam_vax.clear(); self._style_axes(self.beam_hax,"Horizontal profile","Normalized position","Normalized intensity"); self._style_axes(self.beam_vax,"Vertical profile","Normalized position","Normalized intensity")
        if self.beam_x:self.beam_hax.plot(self.beam_x,self.beam_y_h,linewidth=1.2); self.beam_vax.plot(self.beam_x[:len(self.beam_y_v)],self.beam_y_v,linewidth=1.2)
        if self.beam_y_h:
            i=int(np.argmax(self.beam_y_h)); self.beam_hax.plot([self.beam_x[i]],[self.beam_y_h[i]],marker='o',markersize=5,label='Peak'); self.beam_hax.legend(fontsize=7)
        if self.beam_y_v:
            i=int(np.argmax(self.beam_y_v)); self.beam_vax.plot([self.beam_x[i]],[self.beam_y_v[i]],marker='o',markersize=5,label='Peak'); self.beam_vax.legend(fontsize=7)
        self.beam_hcanvas.draw_idle(); self.beam_vcanvas.draw_idle()

    def close_beam_camera(self):
        if not self.beam_camera_connected:return
        self.beam_camera_stop.set()
        try:
            if self.beam_camera:self.beam_camera.EndAcquisition(); self.beam_camera.DeInit()
        except Exception:pass
        try:
            if self.beam_cam_list:self.beam_cam_list.Clear()
        except Exception:pass
        try:
            if self.beam_system:self.beam_system.ReleaseInstance()
        except Exception:pass
        self.beam_camera=None; self.beam_cam_list=None; self.beam_system=None; self.beam_camera_connected=False; self.beam_camera_status.set("Camera: disconnected")

    # ==================================================================
    # Fourier Analysis tab
    # ==================================================================
    def _build_fourier_tab(self, parent):
        left,right=self._tab_shell(parent,355)
        setup=self._label_frame(left,"FOURIER IMAGING SETUP")
        self.fourier_camera=tk.StringVar(value="Thorlabs CMOS / SolLab check camera"); self.f_obj_mag=tk.DoubleVar(value=40.0); self.f_tube_lens=tk.DoubleVar(value=200.0); self.f_fourier_lens=tk.DoubleVar(value=200.0); self.f_relay_lens=tk.DoubleVar(value=100.0); self.f_pixel_um=tk.DoubleVar(value=3.45); self.f_nx=tk.IntVar(value=1024); self.f_ny=tk.IntVar(value=255); self.f_center_x=tk.DoubleVar(value=512.0); self.f_center_y=tk.DoubleVar(value=127.5); self.f_lambda=tk.DoubleVar(value=532.0); self.f_na=tk.DoubleVar(value=0.65); self.f_x_sign=tk.IntVar(value=1); self.f_y_sign=tk.IntVar(value=1); self.f_x_ref_px=tk.DoubleVar(value=512.0); self.f_x_ref_um=tk.DoubleVar(value=0.0); self.f_y_ref_px=tk.DoubleVar(value=127.5); self.f_y_ref_um=tk.DoubleVar(value=0.0); self.f_roi_size=tk.IntVar(value=512)
        self._entry_row(setup,"Check camera",self.fourier_camera,20,label_width=14,anchor="left"); self._entry_row(setup,"Objective",self.f_obj_mag,8,"×"); self._entry_row(setup,"Tube lens",self.f_tube_lens,8,"mm"); self._entry_row(setup,"Fourier lens",self.f_fourier_lens,8,"mm"); self._entry_row(setup,"Relay lens",self.f_relay_lens,8,"mm"); self._entry_row(setup,"Pixel pitch",self.f_pixel_um,8,"µm"); self._entry_row(setup,"CCD X pixels",self.f_nx,8,"px"); self._entry_row(setup,"CCD Y pixels",self.f_ny,8,"px"); self._entry_row(setup,"Center X",self.f_center_x,8,"px"); self._entry_row(setup,"Center Y",self.f_center_y,8,"px"); self._entry_row(setup,"Wavelength",self.f_lambda,8,"nm"); self._entry_row(setup,"Objective NA",self.f_na,8,""); self._entry_row(setup,"ROI size",self.f_roi_size,8,"px")
        cal=self._label_frame(left,"CCD AXIS / K-SPACE CALIBRATION"); self._entry_row(cal,"X ref. pixel",self.f_x_ref_px,8,"px"); self._entry_row(cal,"X ref. coordinate",self.f_x_ref_um,8,"µm"); self._entry_row(cal,"Y ref. pixel",self.f_y_ref_px,8,"px"); self._entry_row(cal,"Y ref. coordinate",self.f_y_ref_um,8,"µm")
        rr=tk.Frame(cal,bg=self.PANEL); rr.pack(fill=tk.X,pady=2); tk.Label(rr,text="X sign",width=14,anchor="w",bg=self.PANEL).pack(side=tk.LEFT); ttk.Combobox(rr,textvariable=self.f_x_sign,values=[1,-1],state="readonly",width=7).pack(side=tk.LEFT); tk.Label(rr,text="Y sign",width=7,anchor="w",bg=self.PANEL).pack(side=tk.LEFT,padx=(10,0)); ttk.Combobox(rr,textvariable=self.f_y_sign,values=[1,-1],state="readonly",width=7).pack(side=tk.LEFT)
        self._button(cal,"APPLY CALIBRATION",self.refresh_fourier,"green").pack(fill=tk.X,pady=(4,0)); self._button(cal,"USE BEAM PROFILE CMOS FRAME",self.use_beam_frame_for_fourier).pack(fill=tk.X,pady=2); self._button(cal,"LOAD CCD FULL FRAME",self.load_fourier_ccd_frame).pack(fill=tk.X,pady=2); self._button(cal,"CLEAR",self.clear_fourier).pack(fill=tk.X,pady=2)
        self.fourier_status=tk.StringVar(value="CMOS: none | CCD: none")
        tk.Label(cal,textvariable=self.fourier_status,bg=self.YELLOW_LIGHT,fg=self.TEXT,relief=tk.SUNKEN,bd=1,anchor="w",justify=tk.LEFT,padx=4,pady=4,wraplength=300).pack(fill=tk.X,pady=(5,0))

        graph=self._plot_frame(right,"FOURIER SETUP CHECK + K-SPACE")
        self.fourier_fig=Figure(figsize=(10,6.8),dpi=100,facecolor=self.WHITE)
        gs=self.fourier_fig.add_gridspec(2,3,width_ratios=[1,1.2,1],height_ratios=[1,1.15],wspace=0.35,hspace=0.4)
        self.fourier_ax_cmos=self.fourier_fig.add_subplot(gs[0,0]); self.fourier_ax_ccd=self.fourier_fig.add_subplot(gs[0,1]); self.fourier_ax_map=self.fourier_fig.add_subplot(gs[0,2]); self.fourier_ax_kx=self.fourier_fig.add_subplot(gs[1,0:2]); self.fourier_ax_ky=self.fourier_fig.add_subplot(gs[1,2])
        self.fourier_canvas=FigureCanvasTkAgg(self.fourier_fig,master=graph); self.fourier_canvas.get_tk_widget().pack(fill=tk.BOTH,expand=True)
        self.fourier_metric_labels=self._metric_strip(right,[("CENTER","--- px, --- px"),("CCD","1024 × 255 px"),("kx RANGE","---"),("ky RANGE","---"),("AXIS","x/y")]); self.fourier_image=None; self.refresh_fourier()

    def _fourier_axes_from_pixels(self,nx=None,ny=None):
        nx=nx or int(self.f_nx.get()); ny=ny or int(self.f_ny.get()); px=float(self.f_pixel_um.get())*1e-6; f=float(self.f_fourier_lens.get())*1e-3; lam=float(self.f_lambda.get())*1e-9
        if f<=0 or lam<=0:return [],[]
        x=[(i-float(self.f_center_x.get()))*px for i in range(nx)]; y=[(j-float(self.f_center_y.get()))*px for j in range(ny)]; sx=float(self.f_x_sign.get()); sy=float(self.f_y_sign.get()); k0=2*math.pi/lam
        return [sx*k0*math.sin(math.atan(xx/f)) for xx in x],[sy*k0*math.sin(math.atan(yy/f)) for yy in y]

    def refresh_fourier(self):
        for ax in [self.fourier_ax_cmos,self.fourier_ax_ccd,self.fourier_ax_map,self.fourier_ax_kx,self.fourier_ax_ky]: ax.clear()
        self._style_axes(self.fourier_ax_cmos,"CMOS Fourier-plane check","x pixel","y pixel"); self._style_axes(self.fourier_ax_ccd,"CCD full-frame occupancy","x pixel","y pixel"); self._style_axes(self.fourier_ax_map,"k-space map","kx (rad/m)","ky (rad/m)"); self._style_axes(self.fourier_ax_kx,"kx cut","kx (rad/m)","I"); self._style_axes(self.fourier_ax_ky,"ky cut","ky (rad/m)","I")
        if self.fourier_cmos_image is not None and np is not None:
            im=self.fourier_cmos_image; self.fourier_ax_cmos.imshow(im,origin="upper",aspect="auto",cmap="gray"); self.fourier_ax_cmos.axvline(im.shape[1]/2,linewidth=0.8); self.fourier_ax_cmos.axhline(im.shape[0]/2,linewidth=0.8)
        else:self.fourier_ax_cmos.text(0.5,0.5,"NO CMOS IMAGE",ha="center",va="center",transform=self.fourier_ax_cmos.transAxes,color=self.MUTED)
        ccd=self.fourier_ccd_image
        if ccd is not None and np is not None:
            self.fourier_ax_ccd.imshow(ccd,origin="upper",aspect="auto",cmap="gray"); self.fourier_ax_ccd.axvline(float(self.f_center_x.get()),linewidth=0.8); self.fourier_ax_ccd.axhline(float(self.f_center_y.get()),linewidth=0.8); self.fourier_image=ccd
        else:self.fourier_ax_ccd.text(0.5,0.5,"NO CCD FRAME\n1024 × 255 expected",ha="center",va="center",transform=self.fourier_ax_ccd.transAxes,color=self.MUTED)
        kx,ky=self._fourier_axes_from_pixels()
        if kx and ky and self.fourier_image is not None and np is not None:
            img=np.asarray(self.fourier_image,dtype=float); ny=min(img.shape[0],len(ky)); nx=min(img.shape[1],len(kx)); img=img[:ny,:nx]; kx2=np.asarray(kx[:nx]); ky2=np.asarray(ky[:ny]); self.fourier_ax_map.imshow(img,extent=[float(kx2.min()),float(kx2.max()),float(ky2.min()),float(ky2.max())],origin="lower",aspect="auto",cmap="gray"); self.fourier_ax_map.axvline(0,linewidth=0.8); self.fourier_ax_map.axhline(0,linewidth=0.8); cx=min(max(int(round(self.f_center_x.get())),0),nx-1); cy=min(max(int(round(self.f_center_y.get())),0),ny-1); self.fourier_ax_kx.plot(kx2,img[cy,:],linewidth=1.0); self.fourier_ax_ky.plot(ky2,img[:,cx],linewidth=1.0); self.fourier_metric_labels["CENTER"].config(text=f"{self.f_center_x.get():.1f}, {self.f_center_y.get():.1f} px"); self.fourier_metric_labels["kx RANGE"].config(text=f"±{max(abs(kx2[0]),abs(kx2[-1])):.3g}"); self.fourier_metric_labels["ky RANGE"].config(text=f"±{max(abs(ky2[0]),abs(ky2[-1])):.3g}")
        else:
            self.fourier_metric_labels["CENTER"].config(text=f"{self.f_center_x.get():.1f}, {self.f_center_y.get():.1f} px"); self.fourier_metric_labels["kx RANGE"].config(text="---"); self.fourier_metric_labels["ky RANGE"].config(text="---")
        self.fourier_metric_labels["CCD"].config(text=f"{int(self.f_nx.get())} × {int(self.f_ny.get())} px"); self.fourier_canvas.draw_idle()

    def use_beam_frame_for_fourier(self):
        if self.beam_frame is None: self.status_var.set("No live beam/CMOS frame available"); return
        self.fourier_cmos_image=np.asarray(self.beam_frame,dtype=float).copy(); self.fourier_status.set("CMOS: beam profiler frame linked | CCD: " + self.fourier_ccd_status); self.refresh_fourier(); self.status_var.set("Fourier CMOS view linked to Beam Profiler")

    def load_fourier_ccd_frame(self):
        path=filedialog.askopenfilename(filetypes=[("NumPy / image","*.npy *.png *.jpg *.jpeg *.tif *.tiff"),("All files","*.*")])
        if not path:return
        try:
            if path.lower().endswith('.npy'): arr=np.load(path)
            else: arr=np.asarray(Image.open(path).convert('L'),dtype=float)
            if arr.ndim>2: arr=np.mean(arr[...,:3],axis=2)
            self.fourier_ccd_image=np.asarray(arr,dtype=float); self._refresh_fourier_sensor_summary(arr.shape[1],arr.shape[0]); self.fourier_ccd_status=f"CCD frame loaded: {arr.shape[1]} × {arr.shape[0]} px"; self.fourier_status.set("CMOS: " + ("loaded" if self.fourier_cmos_image is not None else "none") + " | " + self.fourier_ccd_status); self.refresh_fourier(); self.status_var.set(f"CCD frame loaded: {arr.shape[1]} × {arr.shape[0]} px")
        except Exception as exc: messagebox.showerror("Fourier CCD frame",str(exc))

    def _refresh_fourier_sensor_summary(self,nx,ny): self.f_nx.set(nx); self.f_ny.set(ny); self.f_center_x.set(nx/2); self.f_center_y.set(ny/2)

    def update_fourier_ccd_frame(self,frame):
        arr=np.asarray(frame); self.fourier_ccd_image=np.mean(arr[...,:3],axis=2) if arr.ndim==3 else arr.astype(float); self._refresh_fourier_sensor_summary(self.fourier_ccd_image.shape[1],self.fourier_ccd_image.shape[0]); self.refresh_fourier()

    def load_demo_fourier(self):
        if np is None:return
        nx,ny=1024,255; y,x=np.mgrid[0:ny,0:nx]; cx,cy=nx/2,ny/2; img=np.exp(-(((x-cx)/95)**2+((y-cy)/25)**2))+0.25*np.exp(-(((x-(cx+120))/25)**2+((y-(cy-5))/18)**2)); self.fourier_ccd_image=img; self.fourier_cmos_image=np.array(img); self._refresh_fourier_sensor_summary(nx,ny); self.fourier_ccd_status="DEMO CCD frame"; self.fourier_status.set("CMOS: DEMO | CCD: DEMO 1024 × 255"); self.refresh_fourier(); self.status_var.set("Demo Fourier images loaded")

    def clear_fourier(self):
        self.fourier_cmos_image=None; self.fourier_ccd_image=None; self.fourier_image=None; self.fourier_status.set("CMOS: none | CCD: none"); self.refresh_fourier()

    # ==================================================================
    # Photostability tab
    # ==================================================================
    def _build_stability_tab(self, parent):
        left, right = self._tab_shell(parent, 320)
        box = self._label_frame(left, "PHOTOSTABILITY / TIME SCAN")
        self.stab_duration = tk.DoubleVar(value=600.0)
        self.stab_interval = tk.DoubleVar(value=5.0)
        self.stab_exposure = tk.DoubleVar(value=0.02)
        self.stab_avg_frames = tk.IntVar(value=3)
        self.stab_norm = tk.StringVar(value="Initial = 100%")
        self.stab_wavelength = tk.DoubleVar(value=650.0)
        self.stab_window = tk.DoubleVar(value=5.0)
        self._entry_row(box, "Total duration", self.stab_duration, 8, "s")
        self._entry_row(box, "Sampling interval", self.stab_interval, 8, "s")
        self._entry_row(box, "Exposure", self.stab_exposure, 8, "s")
        self._entry_row(box, "Frames / point", self.stab_avg_frames, 8, "frames")
        self._entry_row(box, "Target λ", self.stab_wavelength, 8, "nm")
        self._entry_row(box, "λ integration", self.stab_window, 8, "nm")
        rr = tk.Frame(box, bg=self.PANEL); rr.pack(fill=tk.X, pady=2)
        tk.Label(rr, text="Normalization", width=13, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.stab_norm, values=["Initial = 100%", "Absolute intensity", "Power-normalized"], state="readonly", width=18).pack(side=tk.LEFT)
        tk.Label(box, text="Suggested planning", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK, relief=tk.SUNKEN, bd=1, justify=tk.LEFT, anchor="w", padx=5, pady=4).pack(fill=tk.X, pady=(5, 0))
        self.stab_plan_label = tk.Label(box, text="0 points", bg=self.GREEN_LIGHT, fg=self.GREEN_DARK, anchor="w", padx=5)
        self.stab_plan_label.pack(fill=tk.X)
        for var in [self.stab_duration, self.stab_interval]:
            var.trace_add("write", lambda *_: self._refresh_stab_plan())
        row = tk.Frame(box, bg=self.PANEL); row.pack(fill=tk.X, pady=(6, 0))
        self._button(row, "DEMO", self.load_demo_stability).pack(side=tk.LEFT, padx=2)
        self._button(row, "CLEAR", self.clear_stability).pack(side=tk.LEFT, padx=2)

        graph = self._plot_frame(right, "PHOTOSTABILITY / DEGRADATION")
        self.stab_fig, self.stab_canvas = self._make_figure(graph, (9, 6))
        self.stab_ax = self.stab_fig.add_subplot(111)
        self.stab_t = []; self.stab_i = []
        self.stab_metric_labels = self._metric_strip(right, [("T", "--- s"), ("I/I₀", "---"), ("DEGRADATION", "--- %"), ("POINTS", "0")])
        self._refresh_stab_plan(); self._refresh_stability_plot()

    def _refresh_stab_plan(self):
        try:
            d = float(self.stab_duration.get()); dt = float(self.stab_interval.get())
            points = int(math.floor(d / dt) + 1) if dt > 0 else 0
            self.stab_plan_label.config(text=f"Estimated acquisition points: {points} | final time: {d:.0f} s | interval: {dt:.2g} s")
        except Exception:
            self.stab_plan_label.config(text="Point estimate unavailable")

    def _refresh_stability_plot(self):
        self.stab_ax.clear(); self._style_axes(self.stab_ax, "Photostability", "Time (s)", "Normalized intensity")
        if self.stab_t:
            self.stab_ax.plot(self.stab_t, self.stab_i, linewidth=1.2)
        self.stab_canvas.draw_idle()

    def load_demo_stability(self):
        d = float(self.stab_duration.get()); dt = float(self.stab_interval.get())
        n = max(2, int(d / dt) + 1)
        self.stab_t = [i*dt for i in range(n)]
        self.stab_i = [1.0 - 0.35*(1 - math.exp(-t/max(1, d/3))) for t in self.stab_t]
        degr = (1 - self.stab_i[-1] / self.stab_i[0]) * 100
        self.stab_metric_labels["T"].config(text=f"{self.stab_t[-1]:.0f} s")
        self.stab_metric_labels["I/I₀"].config(text=f"{self.stab_i[-1]/self.stab_i[0]:.4f}")
        self.stab_metric_labels["DEGRADATION"].config(text=f"{degr:.2f} %")
        self.stab_metric_labels["POINTS"].config(text=str(len(self.stab_t)))
        self.active_dataset = list(zip(self.stab_t, self.stab_i)); self.active_columns = ["Time_s", "NormalizedIntensity"]
        self._refresh_stability_plot()

    def clear_stability(self):
        self.stab_t = []; self.stab_i = []
        self.stab_metric_labels["T"].config(text="--- s"); self.stab_metric_labels["I/I₀"].config(text="---"); self.stab_metric_labels["DEGRADATION"].config(text="--- %"); self.stab_metric_labels["POINTS"].config(text="0")
        self._refresh_stability_plot()

    # ==================================================================
    # CSV analysis tab
    # ==================================================================
    def _build_csv_analysis_tab(self, parent):
        left, right = self._tab_shell(parent, 320)
        box = self._label_frame(left, "CSV DATA ANALYSIS")
        self.csv_selected_file = tk.StringVar(value="")
        self.csv_x_col = tk.StringVar(value="Wavelength_nm")
        self.csv_y_col = tk.StringVar(value="Intensity_au")
        self.csv_mode = tk.StringVar(value="Individual")
        tk.Entry(box, textvariable=self.csv_selected_file).pack(fill=tk.X, pady=2)
        row = tk.Frame(box, bg=self.PANEL); row.pack(fill=tk.X)
        self._button(row, "OPEN CSV", self.open_csv_file).pack(side=tk.LEFT, padx=2)
        self._button(row, "CLEAR", self.clear_csv_analysis).pack(side=tk.LEFT, padx=2)
        self._entry_row(box, "X column", self.csv_x_col, 20, label_width=13, anchor="left")
        self._entry_row(box, "Y column", self.csv_y_col, 20, label_width=13, anchor="left")
        rr = tk.Frame(box, bg=self.PANEL); rr.pack(fill=tk.X, pady=2)
        tk.Label(rr, text="Plot mode", width=13, anchor="w", bg=self.PANEL).pack(side=tk.LEFT)
        ttk.Combobox(rr, textvariable=self.csv_mode, values=["Individual", "Overlay"], state="readonly", width=12).pack(side=tk.LEFT)
        self.csv_info = tk.StringVar(value="No CSV loaded")
        tk.Label(box, textvariable=self.csv_info, bg=self.YELLOW_LIGHT, fg=self.TEXT, relief=tk.SUNKEN, bd=1, justify=tk.LEFT, anchor="w", padx=5, pady=5).pack(fill=tk.X, pady=(6, 0))

        graph = self._plot_frame(right, "CSV GRAPH")
        self.csv_fig, self.csv_canvas = self._make_figure(graph, (9, 6))
        self.csv_ax = self.csv_fig.add_subplot(111)
        self._style_axes(self.csv_ax, "CSV Data", self.csv_x_col.get(), self.csv_y_col.get())
        self.csv_metric_labels = self._metric_strip(right, [("ROWS", "0"), ("X", self.csv_x_col.get()), ("Y", self.csv_y_col.get()), ("FILE", "---")])

    def open_csv_file(self):
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            header_idx = next(i for i, r in enumerate(rows) if r and r[0] == self.csv_x_col.get())
            header = rows[header_idx]
            data = [r for r in rows[header_idx+1:] if len(r) >= len(header) and r]
            xi = header.index(self.csv_x_col.get()); yi = header.index(self.csv_y_col.get())
            x = [float(r[xi]) for r in data]; y = [float(r[yi]) for r in data]
        except (OSError, ValueError, StopIteration, IndexError) as exc:
            messagebox.showerror("CSV Analysis", f"Could not parse selected columns.\n\n{exc}")
            return
        self.csv_selected_file.set(path)
        self.csv_ax.clear(); self._style_axes(self.csv_ax, os.path.basename(path), self.csv_x_col.get(), self.csv_y_col.get()); self.csv_ax.plot(x, y, linewidth=1.2); self.csv_canvas.draw_idle()
        self.csv_metric_labels["ROWS"].config(text=str(len(x))); self.csv_metric_labels["X"].config(text=self.csv_x_col.get()); self.csv_metric_labels["Y"].config(text=self.csv_y_col.get()); self.csv_metric_labels["FILE"].config(text=os.path.basename(path)[:22])
        self.csv_info.set(f"Loaded {len(x)} rows\n{os.path.basename(path)}")
        self.active_dataset = list(zip(x, y)); self.active_columns = [self.csv_x_col.get(), self.csv_y_col.get()]

    def clear_csv_analysis(self):
        self.csv_ax.clear(); self._style_axes(self.csv_ax, "CSV Data", self.csv_x_col.get(), self.csv_y_col.get()); self.csv_canvas.draw_idle(); self.csv_info.set("No CSV loaded")

    # ==================================================================
    # Global power / filter / hardware / CSV
    # ==================================================================
    def set_power_meter_data(self, power_mw, minimum=None, maximum=None, average=None, repetition_rate_hz=1000.0, pulse_width_ps=None):
        self.power_mw = float(power_mw)
        self.power_min_mw = float(minimum) if minimum is not None else self.power_mw
        self.power_max_mw = float(maximum) if maximum is not None else self.power_mw
        self.power_avg_mw = float(average) if average is not None else self.power_mw
        self.repetition_rate_hz = float(repetition_rate_hz) if repetition_rate_hz else 0.0
        self.power_var.set(f"{self.power_mw:.4g} mW")
        self.power_min_var.set(f"{self.power_min_mw:.4g} mW")
        self.power_max_var.set(f"{self.power_max_mw:.4g} mW")
        self.power_avg_var.set(f"{self.power_avg_mw:.4g} mW")
        if self.repetition_rate_hz > 0:
            self.pulse_energy_var.set(f"{self.power_mw/1000/self.repetition_rate_hz*1e6:.4g} µJ")
        else:
            self.pulse_energy_var.set("--- µJ")
        if pulse_width_ps is not None:
            self.pulse_width_var.set(f"{float(pulse_width_ps):.4g} ps")
        self._refresh_global_power_density()
        if hasattr(self, "pl_metric_labels"):
            self.pl_metric_labels["POWER"].config(text=self.power_var.get())

    def _refresh_global_power_density(self):
        try:
            method = self.beam_method.get() if hasattr(self, "beam_method") else "FWHM ellipse"
            area = self.beam_metrics.get(method) if self.beam_metrics else None
            if not area or self.power_mw is None:
                self.power_density_var.set("--- W/cm²"); self.energy_density_var.set("--- J/cm²")
                return
            p_w = self.power_mw / 1000.0
            self.power_density_var.set(f"{p_w/area:.5g} W/cm²")
            rep = float(self.repetition_rate_hz) if self.repetition_rate_hz else float(self.b_repetition.get()) if hasattr(self, "b_repetition") else 0.0
            if rep > 0:
                e_j = p_w / rep
                self.energy_density_var.set(f"{e_j/area:.5g} J/cm²")
            else:
                self.energy_density_var.set("--- J/cm²")
        except Exception:
            self.power_density_var.set("--- W/cm²"); self.energy_density_var.set("--- J/cm²")

    def _update_nd_summary(self):
        try:
            nd = float(self.current_nd.get())
            trans = 100 * 10 ** (-nd)
            self.nd_ideal_label.config(text=f"{trans:.5g} %")
            meas = self.nd_measured.get(nd)
            self.nd_measured_label.config(text=f"{meas:.5g} %" if meas is not None else "---")
        except Exception:
            pass

    def open_nd_table(self):
        win = tk.Toplevel(self.window)
        win.title("ND Wheel Calibration 0.1–4.0")
        win.geometry("620x700")
        win.configure(bg=self.BG)
        top = tk.Frame(win, bg=self.BG); top.pack(fill=tk.X, padx=10, pady=8)
        tk.Label(top, text="Reference power", bg=self.BG).pack(side=tk.LEFT)
        ref = tk.DoubleVar(value=self.reference_filter_power.get())
        tk.Entry(top, textvariable=ref, width=10).pack(side=tk.LEFT, padx=4)
        tk.Label(top, text="mW", bg=self.BG).pack(side=tk.LEFT)
        columns = ("nd", "ideal_t", "expected", "measured")
        tree = ttk.Treeview(win, columns=columns, show="headings", height=27)
        tree.heading("nd", text="ND"); tree.heading("ideal_t", text="Ideal T (%)"); tree.heading("expected", text="Expected power (mW)"); tree.heading("measured", text="Measured (%)")
        tree.column("nd", width=70, anchor="center"); tree.column("ideal_t", width=110, anchor="e"); tree.column("expected", width=160, anchor="e"); tree.column("measured", width=110, anchor="e")
        tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        for i in range(1, 41):
            nd = i/10.0; t = 100*10**(-nd); expected = ref.get()*t/100; measured = self.nd_measured.get(nd, "—")
            tree.insert("", "end", iid=str(i), values=(f"{nd:.1f}", f"{t:.5g}", f"{expected:.5g}", measured if measured == "—" else f"{measured:.5g}"))
        win.grab_set()

    # ==================================================================
    # Measurement / CSV / UI state
    # ==================================================================
    def start_measurement(self):
        self.measure_running = True
        self.measure_state_label.config(text="MEASUREMENT ON", bg=self.STATUS_GREEN_LIGHT, fg=self.STATUS_GREEN)
        self.global_status.config(text="● MEASURING", fg=self.STATUS_GREEN)
        self.status_var.set(f"Measurement ON | Active module: {self.current_tab}")

    def stop_measurement(self):
        self.measure_running = False
        self.measure_state_label.config(text="MEASUREMENT OFF", bg=self.RED_LIGHT, fg=self.RED)
        self.global_status.config(text="● SYSTEM READY", fg=self.STATUS_GREEN)
        self.status_var.set("Measurement OFF")

    def capture_current(self):
        self.status_var.set(f"CAPTURE requested | Active module: {self.current_tab}")

    def connect_all_hardware(self):
        self.status_var.set("CONNECT ALL requested | attach real SDK / serial / VISA adapters to report actual status")
        for lamp in self.hardware_states.values():
            lamp.config(fg=self.YELLOW)
        messagebox.showinfo("Hardware connection", "Connection hooks are present, but this front-panel file does not fabricate hardware state.\n\nConnect each manufacturer's SDK / serial / VISA adapter and call the corresponding status update.")

    def _set_hardware_disconnected(self):
        for lamp in self.hardware_states.values():
            lamp.config(fg=self.RED)

    def _on_tab_changed(self, _event):
        self.current_tab = self.notebook.tab(self.notebook.select(), "text")
        self.active_module_label.config(text=f"Active: {self.current_tab}")
        self.measurement_var.set(self._measurement_code(self.current_tab))
        self._refresh_filename_preview()
        self.status_var.set(f"Tab: {self.current_tab}")

    def _measurement_code(self, title):
        return {
            "PL / ASE": "PL_ASE", "Threshold / Motor Scan": "Threshold_MotorScan",
            "Absorption": "Absorption", "VSL / SES": "VSL_SES", "Beam Profiler": "Beam",
            "Fourier Analysis": "Fourier", "Photostability": "Stability", "CSV Analysis": "CSV_Analysis",
        }.get(title, title.replace(" ", "_"))

    def choose_save_dir(self):
        path = filedialog.askdirectory(initialdir=self.save_dir_var.get() or self.base_dir)
        if path:
            self.save_dir_var.set(path)

    def _sanitize(self, text):
        allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")
        return "".join(c if c in allowed else "-" for c in text)

    def _build_filename(self):
        parts = [
            self.date_var.get().strip(), self.sample_id_var.get().strip() or "Sample", self.material_var.get().strip() or "Material",
            self.amount_var.get().strip() or "Amount", self.geometry_var.get().strip() or "Geometry", self.measurement_var.get().strip() or "Measurement",
            self.condition_var.get().strip() or "Condition", f"R{(self.replicate_var.get().strip() or '01').zfill(2)}",
        ]
        return "_".join(self._sanitize(p) for p in parts) + ".csv"

    def _refresh_filename_preview(self):
        self.filename_preview_var.set(self._build_filename())

    def save_csv(self):
        os.makedirs(self.save_dir_var.get(), exist_ok=True)
        path = os.path.join(self.save_dir_var.get(), self._build_filename())
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                metadata = [
                    ("Date", self.date_var.get()), ("SampleID", self.sample_id_var.get()), ("Material", self.material_var.get()), ("Amount", self.amount_var.get()),
                    ("Geometry", self.geometry_var.get()), ("Measurement", self.measurement_var.get()), ("Condition", self.condition_var.get()), ("Replicate", self.replicate_var.get()),
                ]
                for k, v in metadata:
                    w.writerow([f"# {k}", v])
                w.writerow([])
                if self.active_dataset and self.active_columns:
                    w.writerow(self.active_columns)
                    w.writerows(self.active_dataset)
                elif self.wavelengths and self.intensities:
                    w.writerow(["Wavelength_nm", "Intensity_au"])
                    w.writerows(zip(self.wavelengths, self.intensities))
                else:
                    w.writerow(["Message"]); w.writerow(["No active measurement dataset in this front panel view."])
        except OSError as exc:
            messagebox.showerror("CSV save error", str(exc)); return
        self.status_var.set(f"CSV saved: {path}")

    @staticmethod
    def _trapz(x, y):
        if len(x) < 2:
            return 0.0
        total = 0.0
        for a, b, ya, yb in zip(x[:-1], x[1:], y[:-1], y[1:]):
            total += 0.5 * (b - a) * (ya + yb)
        return total

    # ==================================================================
    # Demo PL / reset
    # ==================================================================
    def load_demo_pl(self):
        wl = [400 + i*2 for i in range(351)]
        it = [100*math.exp(-((x-535)/30)**2) + 500*math.exp(-((x-610)/17)**2) + 5 for x in wl]
        self.update_spectrum(wl, it)
        self.status_var.set("Demo PL/ASE spectrum loaded")

    def clear_pl(self):
        self.wavelengths = []; self.intensities = []; self.current_peak_nm = None
        for key, text in [("PEAK", "--- nm"), ("INTEGRATED", "---"), ("POWER", "--- mW")]:
            self.pl_metric_labels[key].config(text=text)
        self._refresh_pl_plot(); self.status_var.set("PL/ASE spectrum cleared")



# ======================================================================
# EMBEDDED MODULE HOSTING
# ======================================================================
import importlib.util


class LazyFigureCanvasTkAgg(FigureCanvasTkAgg):
    """Suppress initial draw_idle for Notebook pages that are not visible yet."""
    def draw_idle(self, *args, **kwargs):
        try:
            widget = self.get_tk_widget()
            if not widget.winfo_ismapped():
                return
        except Exception:
            pass
        return super().draw_idle(*args, **kwargs)


class EmbeddedFrame(tk.Frame):
    """A real Tk Frame that looks enough like a Tk root for legacy modules."""
    BLOCKED_AUTO_INIT = {
        "initialize_all_hardware",
        "init_all_hardwares",
        "connect_camera",
    }

    def __init__(self, master, dashboard):
        super().__init__(master, bg="#FFFFFF", bd=0, highlightthickness=0)
        self.dashboard = dashboard

    def title(self, *_args):
        # Embedded modules must not rename the main application window.
        return None

    def geometry(self, *_args):
        # Embedded modules must not resize the main application window.
        return None

    def minsize(self, *_args):
        return None

    def resizable(self, *_args):
        return None

    def protocol(self, *_args):
        # Main dashboard owns the WM_DELETE_WINDOW handler.
        return None

    def after(self, ms, func=None, *args):
        # A number of legacy modules auto-connect in __init__.  Do not let
        # hidden tabs seize laboratory hardware at startup.  The dashboard
        # starts the module initializer when its tab is first selected.
        name = getattr(func, "__name__", "") if func else ""
        if name in self.BLOCKED_AUTO_INIT:
            return None
        return super().after(ms, func, *args)


class IntegratedOMDLFrontPanel(OMDLFrontPanel):
    """OMDL front panel with the existing measurement GUIs embedded in tabs."""

    def _make_figure(self, frame, figsize=(9, 6)):
        fig = Figure(figsize=figsize, dpi=100, facecolor=self.WHITE)
        canvas = LazyFigureCanvasTkAgg(fig, master=frame)
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        return fig, canvas

    MODULE_SPECS = {
        "PL / ASE": {
            "files": [
                os.path.join("measurement", "pl_ase.py"),
                "pl_ase_labview_tabs.py",
                "pl_ase_labview_style.py",
                "pl_ase_labview_responsive.py",
                "pl_ase_labview_final_v3.py",
                "sub_ase_finder_PL_ASE_tabs_motor_scan_BSC201_DRV250.py",
                "sub_ase_finder_PL_ASE_tabs_motor_scan_BSC201_DRV250(1).py",
            ],
            "classes": ["PLAseAcquisitionVI"],
            "init_methods": ["initialize_all_hardware"],
        },
        "Absorption": {
            "files": [
                os.path.join("measurement", "absorption.py"),
                "sub_absorption_measurement_300lmm.py",
                "sub_absorption_measurement_300lmm(1).py",
                "sub_absorption_measurement_300lmm_standardized.py",
            ],
            "classes": ["AbsorptionMeasurementVI"],
            "init_methods": ["init_all_hardwares"],
        },
        "VSL / SES": {
            "files": [
                os.path.join("measurement", "edge_vsl_ses.py"),
                "sub_edge_emission_VSL_SES.py",
                "sub_edge_emission_VSL_SES(1).py",
            ],
            "classes": ["EdgeEmissionSuite"],
            "init_methods": [],
        },
        "Beam Profiler": {
            "files": [
                os.path.join("measurement", "beam_profiler.py"),
                "sub_beam_profiler_FLIR_advanced.py",
                "sub_beam_profiler_FLIR_advanced(1).py",
                "sub_beam_profiler_FLIR.py",
                "sub_beam_profiler_FLIR(1).py",
            ],
            "classes": ["BeamProfilerFLIR"],
            "init_methods": ["connect_camera"],
        },
        "Photostability": {
            "files": [
                os.path.join("measurement", "stability.py"),
                "sub_stability.py",
                "sub_stability.py.py",
                "sub_stability.py(1).py",
                "sub_stability_continuous_laser(1).py",
            ],
            "classes": ["StabilityMeasurementVI"],
            "init_methods": [],
        },
    }

    def __init__(self, window):
        self.embedded_modules = {}
        self.embedded_hosts = {}
        self.embedded_errors = {}
        self._activation_scheduled = False
        self._activation_key = None
        super().__init__(window)
        self.window.protocol("WM_DELETE_WINDOW", self._on_main_close)
        self.window.after(350, self._poll_embedded_states)

    # ------------------------------------------------------------------
    # Embedded module loading
    # ------------------------------------------------------------------
    def _resolve_module_file(self, candidates):
        for rel in candidates:
            path = os.path.join(self.base_dir, rel)
            if os.path.isfile(path):
                return path
        return None

    def _load_class_from_file(self, path, class_names, key):
        module_name = f"omdl_embedded_{key.replace('/', '_').replace(' ', '_')}"
        # Import under a unique name so multiple candidate versions do not
        # collide in sys.modules.
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot create import spec for {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for class_name in class_names:
            cls = getattr(module, class_name, None)
            if cls is not None:
                return cls, module
        raise ImportError(
            f"Expected class not found in {os.path.basename(path)}: {', '.join(class_names)}"
        )

    def _embed_module_tab(self, key, parent):
        """Create the host immediately; instantiate the real GUI lazily on tab selection."""
        host = EmbeddedFrame(parent, self)
        host.pack(fill=tk.BOTH, expand=True)
        self.embedded_hosts[key] = host
        host._omdl_placeholder = tk.Label(
            host,
            text=f"{key}\n\n실제 측정 GUI를 준비하는 중...",
            bg="#FFFFFF",
            fg=self.GREEN_DARK,
            font=("맑은 고딕", 12, "bold"),
            justify="center",
            padx=30,
            pady=30,
        )
        host._omdl_placeholder.place(relx=0.5, rely=0.5, anchor="center")

    def _instantiate_module(self, key):
        if key in self.embedded_modules:
            return self.embedded_modules[key]
        host = self.embedded_hosts.get(key)
        if host is None:
            return None
        spec_info = self.MODULE_SPECS[key]
        tried = []
        placeholder = getattr(host, "_omdl_placeholder", None)
        if placeholder is not None:
            placeholder.destroy()

        for rel in spec_info["files"]:
            path = os.path.join(self.base_dir, rel)
            if not os.path.isfile(path):
                continue
            tried.append(path)
            try:
                cls, _module = self._load_class_from_file(path, spec_info["classes"], key)
                app = cls(host)
                self.embedded_modules[key] = app
                self._set_embedded_info(host, key, path, "LOADED")
                if key == "PL / ASE":
                    self.pl_app = app
                    self._attach_pl_bridge()
                return app
            except Exception as exc:
                self.embedded_errors[key] = f"{path}: {exc}"
                # Continue to another known version if the first candidate is
                # an older GUI implementation with a different class/interface.
                continue

        details = tried if tried else spec_info["files"]
        if key in self.embedded_errors:
            details = details + ["\nLast error:", self.embedded_errors[key]]
        self._show_embedded_error(host, key, "Module load failed", details)
        return None

    def _set_embedded_info(self, host, key, path, state):
        # The actual measurement GUI fills the tab.  Keep only a slim strip at
        # the bottom so the operator can see which source is embedded.
        info = tk.Label(
            host,
            text=f"Embedded: {os.path.relpath(path, self.base_dir)}   |   {state}",
            bg="#F3F5F4",
            fg="#4D5558",
            anchor="w",
            font=("Consolas", 7),
            padx=6,
            pady=3,
        )
        # Place at the bottom without disturbing the module's existing layout.
        info.pack(side=tk.BOTTOM, fill=tk.X, before=host.winfo_children()[0] if host.winfo_children() else None)

    def _show_embedded_error(self, host, key, title, details):
        for child in host.winfo_children():
            child.destroy()
        box = tk.Frame(host, bg="#FFFFFF", padx=30, pady=30)
        box.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(box, text=title, bg="#FFFFFF", fg=self.RED, font=("맑은 고딕", 14, "bold")).pack(anchor="w")
        tk.Label(box, text=key, bg="#FFFFFF", fg=self.GREEN_DARK, font=("맑은 고딕", 11, "bold")).pack(anchor="w", pady=(4, 12))
        tk.Label(box, text="\n".join(str(x) for x in details), bg="#FFF3CC", fg=self.TEXT, justify="left", anchor="w", padx=10, pady=10).pack(fill=tk.X)
        tk.Label(box, text="기존 측정 모듈 파일은 그대로 유지됩니다. 위 오류가 해결되면 main_dashboard를 다시 실행하세요.", bg="#FFFFFF", fg=self.MUTED, justify="left", wraplength=650).pack(anchor="w", pady=(12, 0))

    def _activate_module(self, key):
        app = self._instantiate_module(key)
        if app is None:
            return
        spec = self.MODULE_SPECS[key]
        for method_name in spec["init_methods"]:
            fn = getattr(app, method_name, None)
            if not callable(fn):
                continue
            # Avoid reconnecting every time the tab changes.
            if key == "PL / ASE" and getattr(app, "camera_initialized", False) and getattr(app, "spec_initialized", False):
                continue
            if key == "Absorption" and getattr(app, "camera_initialized", False) and getattr(app, "spec_initialized", False):
                continue
            if key == "Beam Profiler" and getattr(app, "camera_ready", False):
                continue
            try:
                fn()
            except Exception as exc:
                self.status_var.set(f"{key} initializer: {exc}")
            break

    # ------------------------------------------------------------------
    # Override tab builders. Threshold / Motor Scan / Fourier / CSV stay
    # as the dashboard-native front-panel tools created earlier.
    # ------------------------------------------------------------------
    def _build_pl_ase_tab(self, parent):
        self._embed_module_tab("PL / ASE", parent)
        self.pl_app = None

    def _build_absorption_tab(self, parent):
        self._embed_module_tab("Absorption", parent)

    def _build_vsl_ses_tab(self, parent):
        self._embed_module_tab("VSL / SES", parent)

    def _build_beam_tab(self, parent):
        self._embed_module_tab("Beam Profiler", parent)

    def _build_stability_tab(self, parent):
        self._embed_module_tab("Photostability", parent)

    # ------------------------------------------------------------------
    # Bridge actual module data into the persistent top panel.
    # ------------------------------------------------------------------
    def _attach_pl_bridge(self):
        app = self.pl_app
        if app is None:
            return
        # Update the global data from values that the real PL/ASE program already
        # computes.  The bridge is polling-only; it does not fabricate readings.
        self._pl_bridge_tick()

    def _pl_bridge_tick(self):
        app = getattr(self, "pl_app", None)
        if app is not None:
            try:
                wl = getattr(app, "latest_wavelength", None)
                spec = getattr(app, "latest_spectrum", None)
                if wl is not None and spec is not None:
                    arrx = [float(v) for v in wl]
                    arry = [float(v) for v in spec]
                    if arrx and len(arrx) == len(arry):
                        self.wavelengths = arrx
                        self.intensities = arry
                        self.current_peak_nm = arrx[max(range(len(arry)), key=lambda i: arry[i])]
                        if hasattr(self, "pl_metric_labels"):
                            # These labels exist in the hidden dashboard-native
                            # PL widgets only; the embedded module owns its graph.
                            pass
                p = getattr(app, "latest_power_mw", None)
                if p is not None:
                    try:
                        p = float(p)
                        if math.isfinite(p):
                            self.set_power_meter_data(
                                p,
                                minimum=p,
                                maximum=p,
                                average=p,
                                repetition_rate_hz=self.repetition_rate_hz,
                            )
                    except Exception:
                        pass
                rep_entry = getattr(app, "rep_entry", None)
                if rep_entry is not None:
                    try:
                        rep = float(rep_entry.get())
                        if rep > 0:
                            self.repetition_rate_hz = rep
                    except Exception:
                        pass
            except Exception:
                pass
        self.window.after(400, self._pl_bridge_tick)

    # ------------------------------------------------------------------
    # Persistent global control buttons -> active real module where safe.
    # ------------------------------------------------------------------
    def start_measurement(self):
        self.measure_running = True
        self.measure_state_label.config(text="MEASUREMENT ON", bg=self.STATUS_GREEN_LIGHT, fg=self.STATUS_GREEN)
        self.global_status.config(text="● MEASURING", fg=self.STATUS_GREEN)
        app = self.embedded_modules.get(self.current_tab)
        if self.current_tab == "PL / ASE" and app is not None:
            fn = getattr(app, "shutter_on", None)
            if callable(fn):
                fn()
                self.status_var.set("PL / ASE LIVE requested")
                return
        if self.current_tab == "Photostability" and app is not None:
            fn = getattr(app, "start_measurement", None)
            if callable(fn):
                fn()
                self.status_var.set("Photostability START requested")
                return
        self.status_var.set(f"Measurement ON | use the {self.current_tab} module's START control")

    def stop_measurement(self):
        self.measure_running = False
        self.measure_state_label.config(text="MEASUREMENT OFF", bg=self.RED_LIGHT, fg=self.RED)
        self.global_status.config(text="● SYSTEM READY", fg=self.STATUS_GREEN)
        app = self.embedded_modules.get(self.current_tab)
        for name in (("shutter_off",) if self.current_tab == "PL / ASE" else ("stop_measurement",)):
            fn = getattr(app, name, None) if app is not None else None
            if callable(fn):
                try:
                    fn()
                except Exception as exc:
                    self.status_var.set(f"Stop error: {exc}")
                return
        self.status_var.set("Measurement OFF")

    def capture_current(self):
        app = self.embedded_modules.get(self.current_tab)
        for name in ("capture_current", "capture", "save_capture_csv"):
            fn = getattr(app, name, None) if app is not None else None
            if callable(fn) and name != "save_capture_csv":
                try:
                    fn()
                    self.status_var.set(f"CAPTURE requested | {self.current_tab}")
                    return
                except Exception as exc:
                    self.status_var.set(f"Capture error: {exc}")
                    return
        super().capture_current()

    def connect_all_hardware(self):
        # Do not indiscriminately connect the same Andor/SC10 devices from
        # several hidden module instances.  Activate only the current module.
        self.global_status.config(text="● CONNECTING ACTIVE MODULE", fg=self.YELLOW)
        self._activate_module(self.current_tab)
        self.status_var.set(f"CONNECT ACTIVE MODULE requested: {self.current_tab}")

    def _on_tab_changed(self, _event):
        super()._on_tab_changed(_event)
        key = self.current_tab
        # Defer loading until the Notebook's own <<NotebookTabChanged>>
        # callback has returned.  Legacy modules may themselves create ttk
        # notebooks/styles, which can emit nested tab events.
        if not self._activation_scheduled:
            self._activation_scheduled = True
            self._activation_key = key
            self.window.after(10, self._activate_scheduled_module)

    def _activate_scheduled_module(self):
        key = self._activation_key
        self._activation_scheduled = False
        self._activation_key = None
        if not key:
            return
        self._activate_module(key)
        if key == "Motor Scan":
            self._wire_real_motor_controls()

    # ------------------------------------------------------------------
    # Motor Scan bridge: the dashboard keeps its calculation panel, while
    # actual BSC201/DRV250 execution is delegated to the real PL/ASE module.
    # ------------------------------------------------------------------
    def _wire_real_motor_controls(self):
        if getattr(self, "_motor_controls_wired", False):
            return
        root = self.tabs.get("Motor Scan")
        if root is None:
            return
        def walk(widget):
            for child in widget.winfo_children():
                yield child
                yield from walk(child)
        for widget in walk(root):
            if isinstance(widget, tk.Button) and widget.cget("text") == "SCAN DEMO":
                widget.config(text="START REAL SCAN", command=self.start_real_motor_scan, bg=self.GREEN, fg=self.WHITE)
                self._motor_controls_wired = True
                break

    def start_real_motor_scan(self):
        app = getattr(self, "pl_app", None)
        if app is None:
            messagebox.showerror("Motor Scan", "PL / ASE motor backend is not loaded.")
            return
        mapping = [
            ("motor_start_entry", self.motor_start.get()),
            ("motor_end_entry", self.motor_end.get()),
            ("motor_step_entry", self.motor_step_size.get()),
            ("motor_settle_entry", self.motor_settle.get()),
        ]
        # The PL/ASE backend also exposes speed and acceleration entries. Keep
        # them at their existing defaults unless the user edits them there.
        for attr, value in mapping:
            entry = getattr(app, attr, None)
            if entry is not None:
                entry.delete(0, tk.END)
                entry.insert(0, str(value))
        fn = getattr(app, "start_motor_scan", None)
        if callable(fn):
            fn()
            self.status_var.set("Real BSC201/DRV250 motor scan started via PL / ASE backend")
        else:
            messagebox.showerror("Motor Scan", "The loaded PL / ASE module has no start_motor_scan() method.")

    def motor_stop(self):
        app = getattr(self, "pl_app", None)
        fn = getattr(app, "stop_motor_scan", None) if app is not None else None
        if callable(fn):
            try:
                fn()
            except Exception as exc:
                self.status_var.set(f"Motor STOP error: {exc}")
                return
        self.status_var.set("Motor STOP requested")

    # ------------------------------------------------------------------
    # Hardware status lamps from real module objects.
    # ------------------------------------------------------------------
    def _poll_embedded_states(self):
        # Spectrometer / CCD
        pl = self.embedded_modules.get("PL / ASE")
        abs_app = self.embedded_modules.get("Absorption")
        beam = self.embedded_modules.get("Beam Profiler")
        motor_ok = False
        shutter_ok = False
        pm_ok = False
        spec_ok = False
        beam_ok = False
        if pl is not None:
            spec_ok = bool(getattr(pl, "camera_initialized", False) and getattr(pl, "spec_initialized", False))
            motor_ok = bool(getattr(pl, "motor_initialized", False) or (getattr(getattr(pl, "motor", None), "connected", False)))
            shutter_ok = bool(getattr(pl, "shutter", None))
            pm_ok = bool(getattr(pl, "pm", None))
        if abs_app is not None:
            spec_ok = spec_ok or bool(getattr(abs_app, "camera_initialized", False) and getattr(abs_app, "spec_initialized", False))
        if beam is not None:
            beam_ok = bool(getattr(beam, "camera_ready", False))
        self._set_hw_lamp("Spectrometer", spec_ok)
        self._set_hw_lamp("Motor", motor_ok)
        self._set_hw_lamp("Shutter 1", shutter_ok)
        self._set_hw_lamp("Power Meter", pm_ok)
        self._set_hw_lamp("Beam Profiler", beam_ok)
        self.window.after(700, self._poll_embedded_states)

    def _set_hw_lamp(self, name, ok):
        lamp = self.hardware_states.get(name)
        if lamp is not None:
            lamp.config(fg=self.STATUS_GREEN if ok else self.RED)

    def _on_main_close(self):
        # Close measurement backends first so cameras/serial/VISA resources are released.
        for app in list(self.embedded_modules.values()):
            fn = getattr(app, "on_closing", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        try:
            self.window.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    root = tk.Tk()
    app = OMDLFrontPanel(root)
    root.mainloop()

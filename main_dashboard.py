import argparse
import csv
import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

try:
    import numpy as np
except ImportError:
    np = None

from common.omdl_gui import C, configure_style, button
from hardware.manager import HardwareManager
from measurement.pl_ase import PLAseFrame
from measurement.threshold_motor_scan import ThresholdMotorScanFrame
from measurement.absorption import AbsorptionFrame
from measurement.edge_vsl_ses import EdgeEmissionFrame
from measurement.beam_profiler import BeamProfilerFrame
from measurement.fourier_analysis import FourierAnalysisFrame
from measurement.stability import StabilityFrame


class ScrollableTab(tk.Frame):
    """Full-tab vertical scroll container for measurement pages.

    The measurement page keeps its own internal LabVIEW-style layout, while
    this outer host guarantees that every control is reachable on smaller
    displays. Mouse-wheel scrolling is attached to all descendants.
    """

    def __init__(self, parent):
        super().__init__(parent, bg=C["bg"])
        self.canvas = tk.Canvas(self, bg=C["bg"], highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.inner = tk.Frame(self.canvas, bg=C["bg"])
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._sync_region)
        self.canvas.bind("<Configure>", self._sync_width)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.canvas.bind("<Button-4>", self._on_mousewheel_linux, add="+")
        self.canvas.bind("<Button-5>", self._on_mousewheel_linux, add="+")

    def _sync_region(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _sync_width(self, event):
        width = max(1, event.width)
        self.canvas.itemconfigure(self._window, width=width)
        self.after_idle(self._sync_region)

    def add_page(self, page):
        page.pack(in_=self.inner, fill=tk.X, expand=False, padx=0, pady=0)
        self.after_idle(self._sync_region)
        self._bind_wheel_recursive(page)
        return page

    def _bind_wheel_recursive(self, widget):
        try:
            widget.bind("<MouseWheel>", self._on_mousewheel, add="+")
            widget.bind("<Button-4>", self._on_mousewheel_linux, add="+")
            widget.bind("<Button-5>", self._on_mousewheel_linux, add="+")
        except Exception:
            pass
        for child in widget.winfo_children():
            self._bind_wheel_recursive(child)

    def _on_mousewheel(self, event):
        delta = int(-event.delta / 120) if event.delta else 0
        if delta:
            self.canvas.yview_scroll(delta, "units")
        return "break"

    def _on_mousewheel_linux(self, event):
        self.canvas.yview_scroll(-1 if event.num == 4 else 1, "units")
        return "break"

    def scroll_top(self):
        self.canvas.yview_moveto(0.0)


class OMDLMainboard:
    """Unified OMDL main front panel with one shared HardwareManager."""

    def __init__(self, root, simulation: bool = False):
        self.root = root
        self.root.title("OMDL | Optical Measurement & Characterization System")
        self.root.geometry("1700x1000")
        self.root.minsize(1180, 760)
        self.root.configure(bg=C["bg"])
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)
        self.simulation = bool(simulation)

        self.hw = HardwareManager(project_dir=self.base_dir, simulation=self.simulation)
        self.hw.add_listener(self._on_hw_state)
        self.hw_lock = threading.Lock()

        self.wavelength = []
        self.intensity = []
        self.last_beam_frame = None
        self.power_mw = None
        self.avg_mw = None
        self.min_mw = None
        self.max_mw = None
        self.rep_hz = 1000.0
        self.beam_area_cm2 = None
        self.nd_measured = {}
        self.active_tab = tk.StringVar(value="PL / ASE")

        self.date_var = tk.StringVar(value=datetime.now().strftime("%Y%m%d"))
        self.sample_var = tk.StringVar(value="S01")
        self.material_var = tk.StringVar()
        self.amount_var = tk.StringVar()
        self.geometry_var = tk.StringVar()
        self.measurement_var = tk.StringVar(value="PL_ASE")
        self.condition_var = tk.StringVar()
        self.replicate_var = tk.StringVar(value="01")
        self.filename_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Starting…")

        configure_style(root)
        self._build_header()
        self._build_common_panel()
        self._build_notebook()
        self._build_status()
        self._refresh_filename()
        self._nd_choice_changed()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(0, self._maximize_window)

        # Core optical hardware is safe to initialize automatically; motor and FLIR
        # remain user-controlled so the mainboard never causes a physical movement
        # or starts a camera stream unexpectedly.
        self.root.after(250, lambda: self.connect_core(auto=True))
        self.root.after(300, self._refresh_shared_power)

    def _maximize_window(self):
        try:
            self.root.state("zoomed")
        except tk.TclError:
            try:
                self.root.attributes("-zoomed", True)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Top-level UI
    # ------------------------------------------------------------------
    def _build_header(self):
        h = tk.Frame(self.root, bg=C["white"], height=50)
        h.pack(fill=tk.X)
        h.pack_propagate(False)
        tk.Frame(h, bg=C["green"], height=4).pack(fill=tk.X)
        r = tk.Frame(h, bg=C["white"])
        r.pack(fill=tk.BOTH, expand=True, padx=14)
        tk.Label(r, text="OMDL", font=("맑은 고딕", 16, "bold"), bg=C["white"], fg=C["green_dark"]).pack(side=tk.LEFT, padx=(3, 10))
        tk.Label(r, text="OPTICAL MEASUREMENT & CHARACTERIZATION SYSTEM", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["text"]).pack(side=tk.LEFT)
        self.global_status = tk.Label(r, text="● SIMULATION" if self.simulation else "● STARTING", font=("맑은 고딕", 9, "bold"), bg=C["white"], fg=C["yellow"])
        self.global_status.pack(side=tk.RIGHT)
        if self.simulation:
            self.global_status.config(fg=C["yellow"])

    def _build_common_panel(self):
        outer = tk.Frame(self.root, bg=C["white"], bd=1, relief=tk.GROOVE)
        outer.pack(fill=tk.X, padx=7, pady=3)

        # ================================================================
        # TOP COMMON FRONT PANEL
        #   LEFT   : compact hardware buttons
        #   CENTER : Laser spec -> Power meter -> Beam area / density
        #   BOTTOM : experiment metadata + filename + save button
        # ================================================================
        top = tk.Frame(outer, bg=C["white"])
        top.pack(fill=tk.X, padx=4, pady=2)
        top.grid_columnconfigure(0, weight=1, minsize=265)
        top.grid_columnconfigure(1, weight=15, minsize=0)
        top.grid_rowconfigure(0, weight=0)

        # ----------------------------------------------------------------
        # LEFT: compact hardware status buttons — 6 rows × 1 column
        # ----------------------------------------------------------------
        hw_box = tk.LabelFrame(
            top,
            text=" HARDWARE — CLICK A BUTTON TO CONNECT / DISCONNECT ",
            font=("맑은 고딕", 7, "bold"),
            bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE,
            width=255, height=330,
        )
        hw_box.grid(row=0, column=0, sticky="nsw", padx=(2, 8))
        hw_box.grid_propagate(False)

        hw_grid = tk.Frame(hw_box, bg=C["white"])
        hw_grid.place(relx=0.5, rely=0.5, anchor="center", relwidth=0.94, relheight=0.93)
        hw_grid.grid_columnconfigure(0, weight=1)
        self.hw_buttons = {}
        self._hw_specs = [
            ("Andor CCD", "ANDOR CCD", "andor"),
            ("Shamrock", "SHAMROCK", "shamrock"),
            ("Motor", "BSC201 MOTOR", "motor"),
            ("SC10 Shutter", "SC10 SHUTTER", "sc10"),
            ("Power Meter", "POWER METER", "power"),
            ("Beam Profiler", "FLIR CAMERA", "flir"),
        ]
        for row_i, (key, label, _) in enumerate(self._hw_specs):
            hw_grid.grid_rowconfigure(row_i, weight=1, uniform="hw")
            b = tk.Button(
                hw_grid,
                text=f"{label}\n● OFF",
                command=lambda k=key: self.toggle_hardware(k),
                bg=C["red"], fg=C["white"],
                activebackground=C["green_dark"], activeforeground=C["white"],
                relief=tk.RAISED, bd=1,
                font=("맑은 고딕", 8, "bold"), cursor="hand2",
                height=2, padx=6, pady=3, justify="center", wraplength=200,
            )
            b.grid(row=row_i, column=0, sticky="ew", padx=4, pady=4)
            self.hw_buttons[key] = b

        # ----------------------------------------------------------------
        # CENTER: high-readability shared information
        # ----------------------------------------------------------------
        center = tk.Frame(top, bg=C["white"])
        center.grid(row=0, column=1, sticky="ew", padx=(0, 2))
        center.grid_columnconfigure(0, weight=1)

        # Laser spec: four clearly separated fields instead of one cramped string.
        laser = tk.LabelFrame(
            center, text=" LASER SPEC — CURRENT SETUP ",
            font=("맑은 고딕", 8, "bold"),
            bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE,
        )
        laser.grid(row=0, column=0, sticky="ew", pady=(0, 2))
        for i in range(4):
            laser.grid_columnconfigure(i, weight=1)
        laser_items = [
            ("PULSE", "ps"),
            ("FUNDAMENTAL", "1024 nm"),
            ("CONVERTED", "532 / 355 nm"),
            ("REP RATE", "1 kHz"),
        ]
        self.laser_value_labels = {}
        for i, (title, value) in enumerate(laser_items):
            box = tk.Frame(laser, bg=C["green_pale"], bd=1, relief=tk.FLAT)
            box.grid(row=0, column=i, sticky="nsew", padx=2, pady=2)
            tk.Label(box, text=title, bg=C["green_pale"], fg=C["green_dark"],
                     font=("맑은 고딕", 7, "bold")).pack(anchor="w", padx=5, pady=(2, 0))
            lab = tk.Label(box, text=value, bg=C["green_pale"], fg=C["text"],
                           font=("Consolas", 9, "bold"))
            lab.pack(anchor="w", padx=5, pady=(0, 3))
            self.laser_value_labels[title] = lab

        # Power meter: make the four quantities visually independent.
        p = tk.LabelFrame(
            center, text=" POWER METER — LIVE MEASUREMENT ",
            font=("맑은 고딕", 8, "bold"), bg=C["white"],
            fg=C["green_dark"], bd=1, relief=tk.GROOVE,
        )
        p.grid(row=1, column=0, sticky="ew", pady=(0, 2))
        for i in range(4):
            p.grid_columnconfigure(i, weight=1)
        self.power_metric_labels = {}
        for i, (key, title, value) in enumerate([
            ("power", "POWER", "--- mW"),
            ("avg", "AVERAGE", "--- mW"),
            ("min", "MIN", "--- mW"),
            ("max", "MAX", "--- mW"),
        ]):
            box = tk.Frame(p, bg=C["green_pale"], bd=1, relief=tk.FLAT)
            box.grid(row=0, column=i, sticky="nsew", padx=2, pady=2)
            tk.Label(box, text=title, bg=C["green_pale"], fg=C["green_dark"],
                     font=("맑은 고딕", 7, "bold")).pack(anchor="w", padx=5, pady=(2, 0))
            lab = tk.Label(box, text=value, bg=C["green_pale"], fg=C["text"],
                           font=("Consolas", 9, "bold"))
            lab.pack(anchor="w", padx=5, pady=(0, 3))
            self.power_metric_labels[key] = lab
        tk.Label(p, text="LIVE — values come directly from the connected power meter.",
                 bg=C["white"], fg=C["muted"], font=("맑은 고딕", 7), anchor="w").grid(
                     row=1, column=0, columnspan=4, sticky="w", padx=5, pady=(0, 2)
                 )

        # Beam area/density: explicit 1 -> 2 -> 3 workflow, with generous spacing.
        bd = tk.LabelFrame(
            center,
            text=" BEAM AREA & DENSITY — 1) GET AREA  2) CHECK ND  3) READ RESULT ",
            font=("맑은 고딕", 8, "bold"), bg=C["white"],
            fg=C["green_dark"], bd=1, relief=tk.GROOVE,
        )
        bd.grid(row=2, column=0, sticky="ew")
        bd.grid_columnconfigure(1, weight=1)
        bd.grid_columnconfigure(3, weight=1)

        # Step 1: beam area
        tk.Label(bd, text="1. AREA", bg=C["white"], fg=C["text"],
                 font=("맑은 고딕", 7, "bold")).grid(row=0, column=0, sticky="w", padx=(6, 2), pady=4)
        self.area_method = tk.StringVar(value="1/e² ellipse")
        self.area_method_box = ttk.Combobox(
            bd, textvariable=self.area_method,
            values=["FWHM ellipse", "1/e² ellipse", "D4σ ellipse"],
            state="readonly", width=15,
        )
        self.area_method_box.grid(row=0, column=1, sticky="ew", padx=3, pady=3)
        button(bd, "GET AREA FROM BEAM PROFILER", self.use_beam_profiler_area, kind="green", width=24).grid(
            row=0, column=2, columnspan=2, sticky="ew", padx=3, pady=3
        )

        # Step 2: ND filter
        tk.Label(bd, text="2. ND FILTER", bg=C["white"], fg=C["text"],
                 font=("맑은 고딕", 7, "bold")).grid(row=1, column=0, sticky="w", padx=(6, 2), pady=4)
        self.nd_choice = tk.StringVar(value="0.0 (100%)")
        self.nd_box = ttk.Combobox(
            bd, textvariable=self.nd_choice,
            values=[f"{i/10:.1f} ({100 * 10 ** (-(i/10)):.4g}%)" for i in range(0, 31)],
            state="readonly", width=15,
        )
        self.nd_box.grid(row=1, column=1, sticky="ew", padx=3, pady=3)
        self.nd_box.bind("<<ComboboxSelected>>", self._nd_choice_changed)
        button(bd, "CALIBRATION TABLE", self.open_nd_table).grid(row=1, column=2, sticky="ew", padx=3, pady=3)
        self.nd_label = tk.Label(
            bd, text="Ideal T: 100%  |  Measured: ---",
            bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 7, "bold"), anchor="w", padx=5,
        )
        self.nd_label.grid(row=1, column=3, sticky="ew", padx=3, pady=3)

        # Step 3: result — use separate large readouts so the density values stay readable.
        tk.Label(bd, text="3. RESULT", bg=C["white"], fg=C["text"],
                 font=("맑은 고딕", 7, "bold")).grid(row=2, column=0, sticky="nw", padx=(6, 2), pady=4)
        result_frame = tk.Frame(bd, bg=C["white"])
        result_frame.grid(row=2, column=1, columnspan=3, sticky="ew", padx=3, pady=2)
        result_weights = [1, 1, 1, 2, 2]
        for i, w in enumerate(result_weights):
            result_frame.grid_columnconfigure(i, weight=w, uniform="density")

        self.density_metric_labels = {}
        density_metrics = [
            ("area", "AREA", "--- cm²"),
            ("power", "POWER", "--- mW"),
            ("rep", "REP RATE", "1000 Hz"),
            ("power_density", "POWER DENSITY", "--- W/cm²"),
            ("energy_density", "ENERGY DENSITY", "--- J/cm²"),
        ]
        for i, (key, title, value) in enumerate(density_metrics):
            cell = tk.Frame(result_frame, bg=C["green_pale"], bd=1, relief=tk.FLAT)
            cell.grid(row=0, column=i, sticky="nsew", padx=2, pady=2)
            tk.Label(cell, text=title, bg=C["green_pale"], fg=C["green_dark"],
                     font=("맑은 고딕", 7, "bold")).pack(anchor="w", padx=7, pady=(3, 0))
            lab = tk.Label(cell, text=value, bg=C["green_pale"], fg=C["text"],
                           font=("Consolas", 10 if key not in ("power_density", "energy_density") else 11, "bold"))
            lab.pack(anchor="w", padx=7, pady=(0, 4))
            self.density_metric_labels[key] = lab

        tk.Label(
            bd,
            text="Area = Beam Profiler ROI. Power = live meter. Select ND before interpreting measured transmission. Density updates automatically.",
            bg=C["white"], fg=C["muted"], font=("맑은 고딕", 6), anchor="w",
        ).grid(row=3, column=0, columnspan=4, sticky="ew", padx=6, pady=(0, 2))

        # ----------------------------------------------------------------
        # BOTTOM: experiment metadata + generated filename + save button
        # ----------------------------------------------------------------
        r3 = tk.Frame(outer, bg=C["white"])
        r3.pack(fill=tk.X, padx=4, pady=(0, 4))
        cb = tk.LabelFrame(
            r3,
            text=" CSV / EXPERIMENT METADATA — FILENAME IS GENERATED AUTOMATICALLY ",
            font=("맑은 고딕", 8, "bold"), bg=C["white"],
            fg=C["green_dark"], bd=1, relief=tk.GROOVE,
        )
        cb.pack(fill=tk.X, padx=1)
        defs = [
            ("Date", self.date_var), ("Sample", self.sample_var), ("Material", self.material_var),
            ("Amount", self.amount_var), ("Geometry", self.geometry_var), ("Measurement", self.measurement_var),
            ("Condition", self.condition_var), ("Rxx", self.replicate_var),
        ]
        # Keep metadata compact, but reserve a dedicated row for the generated filename + save button.
        for i, (lab, var) in enumerate(defs):
            col = i * 2
            tk.Label(cb, text=lab, bg=C["white"], fg=C["text"], font=("맑은 고딕", 7, "bold")).grid(
                row=0, column=col, padx=(4, 1), pady=2
            )
            e = tk.Entry(cb, textvariable=var, width=10, font=("맑은 고딕", 7))
            e.grid(row=0, column=col + 1, padx=(0, 4), pady=3, sticky="ew")
            e.bind("<KeyRelease>", lambda _e: self._refresh_filename())

        tk.Label(cb, text="File name", bg=C["white"], fg=C["muted"],
                 font=("맑은 고딕", 7, "bold")).grid(row=1, column=0, padx=4, pady=4, sticky="w")
        self.filename_entry = tk.Entry(
            cb, textvariable=self.filename_var, state="readonly",
            readonlybackground=C["green_pale"], fg=C["green_dark"],
            font=("Consolas", 8), relief=tk.SUNKEN, bd=1,
        )
        self.filename_entry.grid(row=1, column=1, columnspan=12, sticky="ew", padx=4, pady=4)
        button(cb, "SAVE CURRENT CSV", self.save_csv, kind="green", width=18).grid(
            row=1, column=13, columnspan=3, sticky="ew", padx=(4, 6), pady=4
        )
        for c in range(16):
            cb.grid_columnconfigure(c, weight=1 if c in (1,3,5,7,9,11,12) else 0)


        # Small secondary controls kept out of the main measurement hierarchy.
        aux = tk.Frame(outer, bg=C["white"])
        aux.pack(fill=tk.X, padx=8, pady=(0, 5))
        if self.simulation:
            tk.Label(aux, text="SIMULATION MODE", bg=C["yellow_light"], fg=C["yellow"],
                     font=("맑은 고딕", 7, "bold"), padx=8, pady=2).pack(side=tk.LEFT)
        button(aux, "DISCONNECT ALL", self.disconnect_all, kind="red", width=16).pack(side=tk.RIGHT)
    def _build_notebook(self):
        box = tk.Frame(self.root, bg=C["white"], bd=1, relief=tk.GROOVE)
        box.pack(fill=tk.BOTH, expand=True, padx=7, pady=(0, 4))
        self.nb = ttk.Notebook(box)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.tabs = {}
        self.frames = {}
        builders = [
            ("PL / ASE", PLAseFrame),
            ("Threshold + Motor Scan", ThresholdMotorScanFrame),
            ("Absorption", AbsorptionFrame),
            ("VSL / SES", EdgeEmissionFrame),
            ("Beam Profiler", BeamProfilerFrame),
            ("Fourier Analysis", FourierAnalysisFrame),
            ("Photostability", StabilityFrame),
        ]
        self.scroll_hosts = {}
        for name, cls in builders:
            host = ScrollableTab(self.nb)
            self.nb.add(host, text=f"  {name}  ")
            self.tabs[name] = host
            page = cls(host.inner, self)
            self.frames[name] = page
            host.add_page(page)
            self.scroll_hosts[name] = host
        self.nb.bind("<<NotebookTabChanged>>", self._tab_changed)

    def _build_status(self):
        tk.Label(self.root, textvariable=self.status_var, bg=C["green_dark"], fg=C["white"], anchor="w", font=("Consolas", 8), padx=8, pady=4).pack(fill=tk.X, side=tk.BOTTOM)

    # ------------------------------------------------------------------
    # Shared hardware connection
    # ------------------------------------------------------------------
    def _on_hw_state(self, state):
        def apply():
            button_widget = self.hw_buttons.get(state.name)
            if button_widget is None:
                return
            value = state.state.value
            pretty = {
                "CONNECTED": "● CONNECTED",
                "CONNECTING": "● CONNECTING…",
                "ERROR": "● ERROR",
                "OFF": "● OFF",
            }.get(value, f"● {value}")
            if state.detail:
                detail = state.detail.replace("\n", " ")
                if len(detail) > 34:
                    detail = detail[:34] + "…"
                pretty += f"\n{detail}"
            else:
                pretty += "\nCLICK TO CONNECT" if value == "OFF" else "\nCLICK TO DISCONNECT"

            if value == "CONNECTED":
                bg, abg = C["green"], C["green_dark"]
            elif value == "CONNECTING":
                bg, abg = C["yellow"], "#AD7600"
            else:
                bg, abg = C["red"], "#9E1B1B"
            button_widget.config(text=pretty, bg=bg, activebackground=abg)

            if value == "ERROR":
                self.status_var.set(f"{state.name}: {state.error or state.detail}")
            elif value == "CONNECTED":
                self.status_var.set(f"{state.name} connected")
        try:
            self.root.after(0, apply)
        except Exception:
            pass

    def toggle_hardware(self, name):
        try:
            current = self.hw.status(name).state.value
        except Exception as exc:
            self.set_status(f"{name}: cannot read status — {exc}")
            return
        if current == "CONNECTED":
            self.set_status(f"Disconnecting {name}…")
            self._connect_worker(lambda: self.hw.disconnect(name), name)
        elif current == "CONNECTING":
            self.set_status(f"{name} is already connecting…")
        else:
            self.set_status(f"Connecting {name}…")
            self._connect_worker(lambda: self.hw.connect(name), name)

    def use_beam_profiler_area(self):
        frame = self.frames.get("Beam Profiler")
        if frame is None:
            self.set_status("Beam Profiler tab is not available")
            return
        try:
            frame.area_method.set(self.area_method.get())
            frame.apply_area()
            if self.beam_area_cm2:
                self.set_status(f"Beam area loaded: {self.beam_area_cm2:.5g} cm² ({self.area_method.get()})")
            else:
                self.set_status("No beam area yet — draw an ROI in Beam Profiler first")
        except Exception as exc:
            self.set_status(f"Beam area update failed: {exc}")

    def _nd_choice_changed(self, _event=None):
        raw = self.nd_choice.get().split()[0]
        try:
            nd = float(raw)
            ideal = 100.0 * 10 ** (-nd)
        except Exception:
            return
        measured = self.nd_measured.get(nd, None)
        measured_txt = "---" if measured is None else f"{float(measured):.4g}"
        self.nd_label.config(
            text=f"Ideal transmission: {ideal:.4g}%    |    Measured: {measured_txt}%\nUse the selected ND value when interpreting power changes."
        )

    def _connect_worker(self, func, label):
        def worker():
            with self.hw_lock:
                try:
                    func()
                except Exception as exc:
                    self.set_status(f"{label} connection error: {exc}")
        threading.Thread(target=worker, name=f"OMDL-CONNECT-{label}", daemon=True).start()

    def connect_core(self, auto=False):
        if not auto:
            self.set_status("Connecting core optical hardware…")
        self._connect_worker(lambda: self.hw.connect_all(include_motor=False, include_flir=False), "Core")
        if not auto:
            self.root.after(800, lambda: self.set_status("Core connection sequence complete"))

    def connect_motor(self):
        self.set_status("Connecting BSC201 + DRV250…")
        self._connect_worker(lambda: self.hw.connect("Motor"), "Motor")

    def connect_flir(self):
        self.set_status("Connecting FLIR camera…")
        self._connect_worker(lambda: self.hw.connect("Beam Profiler"), "FLIR")

    def disconnect_all(self):
        self.set_status("Disconnecting hardware…")
        self._connect_worker(self.hw.disconnect_all, "Hardware")

    def _refresh_shared_power(self):
        try:
            stats = self.hw.get_latest_power()
            if stats:
                self.set_power_meter(stats.get("power_w", float("nan"))*1000,
                                     stats.get("average_w", float("nan"))*1000,
                                     stats.get("min_w", float("nan"))*1000,
                                     stats.get("max_w", float("nan"))*1000)
        except Exception:
            pass
        self.root.after(300, self._refresh_shared_power)

    # ------------------------------------------------------------------
    # Shared data bus
    # ------------------------------------------------------------------
    def _tab_changed(self, _=None):
        self.active_tab.set(self.nb.tab(self.nb.select(), "text").strip())
        self.measurement_var.set(self._code(self.active_tab.get()))
        self._refresh_filename()
        self.status_var.set(f"Active tab: {self.active_tab.get()}")

    def _code(self, n):
        return {
            "PL / ASE": "PL_ASE",
            "Threshold + Motor Scan": "Threshold_MotorScan",
            "Absorption": "Absorption",
            "VSL / SES": "VSL_SES",
            "Beam Profiler": "Beam",
            "Fourier Analysis": "Fourier",
            "Photostability": "Stability",
        }.get(n, n.replace(" ", "_"))

    def set_status(self, msg):
        self.status_var.set(str(msg))

    def set_spectrum(self, x, y):
        self.wavelength = list(x)
        self.intensity = list(y)

    def set_power_meter(self, power, avg=None, minimum=None, maximum=None, rep=None):
        try:
            self.power_mw = float(power)
        except Exception:
            return
        self.avg_mw = float(avg) if avg is not None else self.power_mw
        self.min_mw = float(minimum) if minimum is not None else self.power_mw
        self.max_mw = float(maximum) if maximum is not None else self.power_mw
        if rep:
            self.rep_hz = float(rep)
        if hasattr(self, "power_metric_labels"):
            self.power_metric_labels["power"].config(text=f"{self.power_mw:.5g} mW")
            self.power_metric_labels["avg"].config(text=f"{self.avg_mw:.5g} mW")
            self.power_metric_labels["min"].config(text=f"{self.min_mw:.5g} mW")
            self.power_metric_labels["max"].config(text=f"{self.max_mw:.5g} mW")
        self._update_density()

    def set_beam_area(self, area_um2):
        if area_um2 and area_um2 > 0:
            self.beam_area_cm2 = float(area_um2) / 1e8
            self._update_density()

    def set_beam_frame(self, frame):
        self.last_beam_frame = frame
        fourier = self.frames.get("Fourier Analysis")
        if fourier is not None:
            try:
                fourier.set_cmos_frame(frame)
            except Exception:
                pass

    def set_absorption(self, *args):
        self.set_status("Absorption result updated")

    def set_vsl_gain(self, *args):
        self.set_status("VSL net gain updated")

    def set_ses_loss(self, *args):
        self.set_status("SES optical loss updated")

    def _update_density(self):
        area = self.beam_area_cm2
        power = self.power_mw
        area_txt = f"{area:.5g} cm²" if area else "--- cm²"
        power_txt = f"{power:.5g} mW" if power is not None else "--- mW"
        rep_txt = f"{self.rep_hz:g} Hz"
        pd_txt = "--- W/cm²"
        ed_txt = "--- J/cm²"
        if area and power is not None and area > 0:
            pd = (power / 1000) / area
            ed = (power / 1000 / max(self.rep_hz, 1)) / area
            pd_txt = f"{pd:.5g} W/cm²"
            ed_txt = f"{ed:.5g} J/cm²"

        labels = getattr(self, "density_metric_labels", {})
        if labels:
            labels["area"].config(text=area_txt)
            labels["power"].config(text=power_txt)
            labels["rep"].config(text=rep_txt)
            labels["power_density"].config(text=pd_txt)
            labels["energy_density"].config(text=ed_txt)

    # ------------------------------------------------------------------
    # Global controls / CSV
    # ------------------------------------------------------------------
    def measure_on(self):
        # Backward-compatible API: measurement start/stop should now be handled by the active tab.
        self.set_status(f"Use the '{self.active_tab.get()}' tab controls to start measurement")

    def measure_off(self):
        self.set_status(f"Use the '{self.active_tab.get()}' tab controls to stop measurement")

    def capture(self):
        # Backward-compatible global capture request.
        frame = self.frames.get(self.active_tab.get())
        fn = getattr(frame, "capture", None)
        if callable(fn):
            try:
                fn()
                return
            except Exception as exc:
                messagebox.showerror("Capture", str(exc))
                return
        self.set_status(f"No capture action defined for {self.active_tab.get()}")

    def open_nd_table(self):
        w = tk.Toplevel(self.root)
        w.title("ND wheel calibration 0.1–4.0")
        w.geometry("600x650")
        w.configure(bg=C["bg"])
        tree = ttk.Treeview(w, columns=("nd", "ideal", "measured"), show="headings")
        tree.heading("nd", text="ND")
        tree.heading("ideal", text="Ideal T (%)")
        tree.heading("measured", text="Measured (%)")
        tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        for i in range(1, 41):
            nd = i / 10
            t = 100 * 10 ** (-nd)
            tree.insert("", tk.END, values=(f"{nd:.1f}", f"{t:.5g}", self.nd_measured.get(nd, "---")))

    def _refresh_filename(self):
        parts = [
            self.date_var.get(), self.sample_var.get() or "Sample", self.material_var.get() or "Material",
            self.amount_var.get() or "Amount", self.geometry_var.get() or "Geometry",
            self.measurement_var.get() or "Measurement", self.condition_var.get() or "Condition",
            f"R{(self.replicate_var.get() or '01').zfill(2)}",
        ]
        clean = ["".join(ch if ch.isalnum() or ch in ".-" else "-" for ch in x) for x in parts]
        self.filename_var.set("_".join(clean) + ".csv")

    def save_csv(self):
        path = os.path.join(self.base_dir, "data", self.filename_var.get())
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                for k, v in [
                    ("Date", self.date_var.get()), ("SampleID", self.sample_var.get()), ("Material", self.material_var.get()),
                    ("Amount", self.amount_var.get()), ("Geometry", self.geometry_var.get()), ("Measurement", self.measurement_var.get()),
                    ("Condition", self.condition_var.get()), ("Replicate", self.replicate_var.get()),
                ]:
                    w.writerow([f"# {k}", v])
                w.writerow([])
                if self.wavelength and self.intensity:
                    w.writerow(["Wavelength_nm", "Intensity_au"])
                    w.writerows(zip(self.wavelength, self.intensity))
                else:
                    w.writerow(["Message", "No spectrum currently available"])
            self.set_status(f"Saved: {path}")
        except Exception as exc:
            messagebox.showerror("CSV save", str(exc))

    def close(self):
        try:
            self.hw.disconnect_all()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OMDL unified measurement GUI")
    parser.add_argument("--demo", "--simulation", action="store_true", help="Run without laboratory hardware")
    args = parser.parse_args()
    root = tk.Tk()
    app = OMDLMainboard(root, simulation=args.demo)
    root.mainloop()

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


class OMDLMainboard:
    """Unified OMDL main front panel with one shared HardwareManager."""

    def __init__(self, root):
        self.root = root
        self.root.title("OMDL | Optical Measurement & Characterization System")
        self.root.geometry("1700x1080")
        self.root.minsize(1250, 820)
        self.root.configure(bg=C["bg"])
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)

        self.hw = HardwareManager(project_dir=self.base_dir)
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
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        # Core optical hardware is safe to initialize automatically; motor and FLIR
        # remain user-controlled so the mainboard never causes a physical movement
        # or starts a camera stream unexpectedly.
        self.root.after(250, lambda: self.connect_core(auto=True))
        self.root.after(300, self._refresh_shared_power)

    # ------------------------------------------------------------------
    # Top-level UI
    # ------------------------------------------------------------------
    def _build_header(self):
        h = tk.Frame(self.root, bg=C["white"], height=68)
        h.pack(fill=tk.X)
        h.pack_propagate(False)
        tk.Frame(h, bg=C["green"], height=6).pack(fill=tk.X)
        r = tk.Frame(h, bg=C["white"])
        r.pack(fill=tk.BOTH, expand=True, padx=14)
        tk.Label(r, text="OMDL", font=("맑은 고딕", 18, "bold"), bg=C["white"], fg=C["green_dark"]).pack(side=tk.LEFT, padx=(3, 10))
        tk.Label(r, text="OPTICAL MEASUREMENT & CHARACTERIZATION SYSTEM", font=("맑은 고딕", 10, "bold"), bg=C["white"], fg=C["text"]).pack(side=tk.LEFT)
        self.global_status = tk.Label(r, text="● STARTING", font=("맑은 고딕", 9, "bold"), bg=C["white"], fg=C["yellow"])
        self.global_status.pack(side=tk.RIGHT)

    def _build_common_panel(self):
        outer = tk.Frame(self.root, bg=C["white"], bd=1, relief=tk.GROOVE)
        outer.pack(fill=tk.X, padx=8, pady=7)

        r1 = tk.Frame(outer, bg=C["white"])
        r1.pack(fill=tk.X, padx=6, pady=5)
        hw = tk.LabelFrame(r1, text=" HARDWARE STATUS ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        hw.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        self.hw_labels = {}
        for name in ["Andor CCD", "Shamrock", "Motor", "SC10 Shutter", "Power Meter", "Beam Profiler"]:
            lab = tk.Label(hw, text=f"● {name}: OFF", font=("Consolas", 7, "bold"), bg=C["white"], fg=C["red"], anchor="w")
            lab.pack(side=tk.LEFT, padx=7, pady=5)
            self.hw_labels[name] = lab

        ctl = tk.LabelFrame(r1, text=" CONNECTION CONTROL ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        ctl.pack(side=tk.LEFT, padx=2)
        button(ctl, "CORE", self.connect_core, kind="green").pack(side=tk.LEFT, padx=2, pady=3)
        button(ctl, "MOTOR", self.connect_motor, kind="green").pack(side=tk.LEFT, padx=2, pady=3)
        button(ctl, "FLIR", self.connect_flir, kind="green").pack(side=tk.LEFT, padx=2, pady=3)
        button(ctl, "DISCONNECT", self.disconnect_all, kind="red").pack(side=tk.LEFT, padx=2, pady=3)

        aq = tk.LabelFrame(r1, text=" ACQUISITION ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        aq.pack(side=tk.LEFT, padx=2)
        self.measure_state = tk.Label(aq, text="OFF", font=("Consolas", 8, "bold"), bg=C["red_light"], fg=C["red"], padx=8)
        self.measure_state.pack(side=tk.LEFT, pady=4)
        button(aq, "ON", self.measure_on, kind="green").pack(side=tk.LEFT, padx=3)
        button(aq, "OFF", self.measure_off, kind="red").pack(side=tk.LEFT, padx=3)
        button(aq, "CAPTURE", self.capture, kind="green").pack(side=tk.LEFT, padx=3)
        button(aq, "SAVE CSV", self.save_csv, kind="green").pack(side=tk.LEFT, padx=3)

        p = tk.LabelFrame(r1, text=" POWER METER ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        p.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        self.power_label = tk.Label(p, text="Power --- mW | Avg --- | Min --- | Max ---", bg=C["green_pale"], fg=C["text"], font=("Consolas", 8, "bold"), padx=7, pady=5)
        self.power_label.pack(fill=tk.X, padx=4, pady=3)

        l = tk.LabelFrame(r1, text=" LASER SPEC ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        l.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        tk.Label(l, text="Pulse: ps  |  Fundamental: 1024 nm  |  Converted: 532 / 355 nm  |  1 kHz", bg=C["white"], fg=C["text"], font=("Consolas", 7, "bold"), padx=7, pady=5).pack(fill=tk.X)

        r2 = tk.Frame(outer, bg=C["white"])
        r2.pack(fill=tk.X, padx=6, pady=(0, 5))
        bd = tk.LabelFrame(r2, text=" BEAM / DENSITY ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        bd.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        self.density_label = tk.Label(bd, text="Area --- cm² | Power density --- W/cm² | Energy density --- J/cm²", bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 8, "bold"), padx=7, pady=5)
        self.density_label.pack(fill=tk.X, padx=4, pady=3)
        self.area_method = tk.StringVar(value="1/e² ellipse")
        ttk.Combobox(bd, textvariable=self.area_method, values=["FWHM ellipse", "1/e² ellipse", "D4σ ellipse"], state="readonly", width=16).pack(side=tk.RIGHT, padx=4, pady=3)

        nd = tk.LabelFrame(r2, text=" GRADATION + ND WHEEL ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        nd.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        self.nd_label = tk.Label(nd, text="ND --- | Ideal T --- % | Measured --- %", bg=C["white"], fg=C["text"], font=("Consolas", 8, "bold"), padx=7, pady=5)
        self.nd_label.pack(side=tk.LEFT)
        button(nd, "CALIBRATION TABLE", self.open_nd_table).pack(side=tk.RIGHT, padx=4, pady=3)

        r3 = tk.Frame(outer, bg=C["white"])
        r3.pack(fill=tk.X, padx=6, pady=(0, 6))
        cb = tk.LabelFrame(r3, text=" CSV / EXPERIMENT METADATA ", font=("맑은 고딕", 8, "bold"), bg=C["white"], fg=C["green_dark"], bd=1, relief=tk.GROOVE)
        cb.pack(fill=tk.X, padx=2)
        defs = [("Date", self.date_var), ("Sample", self.sample_var), ("Material", self.material_var), ("Amount", self.amount_var), ("Geometry", self.geometry_var), ("Measurement", self.measurement_var), ("Condition", self.condition_var), ("Rxx", self.replicate_var)]
        for i, (lab, var) in enumerate(defs):
            tk.Label(cb, text=lab, bg=C["white"], fg=C["text"], font=("맑은 고딕", 7, "bold")).grid(row=0, column=2*i, padx=(4, 1), pady=3)
            e = tk.Entry(cb, textvariable=var, width=10, font=("맑은 고딕", 7))
            e.grid(row=0, column=2*i+1, padx=(0, 4), pady=3)
            e.bind("<KeyRelease>", lambda _e: self._refresh_filename())
        tk.Label(cb, text="File:", bg=C["white"], fg=C["muted"], font=("맑은 고딕", 7, "bold")).grid(row=1, column=0, padx=4, pady=2, sticky="w")
        tk.Label(cb, textvariable=self.filename_var, bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 7), anchor="w").grid(row=1, column=1, columnspan=15, sticky="ew", padx=4, pady=2)
        cb.grid_columnconfigure(15, weight=1)

    def _build_notebook(self):
        box = tk.Frame(self.root, bg=C["white"], bd=1, relief=tk.GROOVE)
        box.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))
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
        for name, cls in builders:
            f = tk.Frame(self.nb, bg=C["bg"])
            self.nb.add(f, text=f"  {name}  ")
            self.tabs[name] = f
            self.frames[name] = cls(f, self)
            self.frames[name].pack(fill=tk.BOTH, expand=True)
        self.nb.bind("<<NotebookTabChanged>>", self._tab_changed)

    def _build_status(self):
        tk.Label(self.root, textvariable=self.status_var, bg=C["green_dark"], fg=C["white"], anchor="w", font=("Consolas", 8), padx=8, pady=4).pack(fill=tk.X, side=tk.BOTTOM)

    # ------------------------------------------------------------------
    # Shared hardware connection
    # ------------------------------------------------------------------
    def _on_hw_state(self, state):
        def apply():
            if state.name not in self.hw_labels:
                return
            label = self.hw_labels[state.name]
            text = state.state.value
            if state.detail:
                detail = state.detail.replace("\n", " ")
                if len(detail) > 28:
                    detail = detail[:28] + "…"
                text += f" | {detail}"
            label.config(text=f"● {state.name}: {text}", fg=C["green"] if state.state.value == "CONNECTED" else C["yellow"] if state.state.value == "CONNECTING" else C["red"])
            if state.state.value == "ERROR":
                self.status_var.set(f"{state.name}: {state.error or state.detail}")
        try:
            self.root.after(0, apply)
        except Exception:
            pass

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
        self.power_label.config(text=f"Power {self.power_mw:.5g} mW | Avg {self.avg_mw:.5g} | Min {self.min_mw:.5g} | Max {self.max_mw:.5g}")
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
        if self.beam_area_cm2 and self.power_mw is not None and self.beam_area_cm2 > 0:
            pd = (self.power_mw / 1000) / self.beam_area_cm2
            ed = (self.power_mw / 1000 / max(self.rep_hz, 1)) / self.beam_area_cm2
            self.density_label.config(text=f"Area {self.beam_area_cm2:.5g} cm² | Power density {pd:.5g} W/cm² | Energy density {ed:.5g} J/cm²")

    # ------------------------------------------------------------------
    # Global controls / CSV
    # ------------------------------------------------------------------
    def measure_on(self):
        self.measure_state.config(text="ON", bg=C["green_light"], fg=C["green"])
        self.global_status.config(text="● MEASURING", fg=C["green"])
        self.set_status("Measurement ON")

    def measure_off(self):
        self.measure_state.config(text="OFF", bg=C["red_light"], fg=C["red"])
        self.global_status.config(text="● READY", fg=C["green"])
        self.set_status("Measurement OFF")
        try:
            self.frames["PL / ASE"].stop_live()
        except Exception:
            pass

    def capture(self):
        frame = self.frames.get(self.active_tab.get())
        fn = getattr(frame, "capture", None)
        if callable(fn):
            try:
                fn()
                return
            except Exception as exc:
                messagebox.showerror("Capture", str(exc))
                return
        self.set_status(f"Capture requested: {self.active_tab.get()}")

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
    root = tk.Tk()
    app = OMDLMainboard(root)
    root.mainloop()

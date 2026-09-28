import threading
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax, trapz


class WavelengthRangeSlider(tk.Frame):
    """Simple dual-handle wavelength range bar for fixed x-axis display."""

    def __init__(self, parent, minimum=200.0, maximum=1100.0, lo=400.0, hi=800.0, command=None):
        super().__init__(parent, bg=C["panel"])
        self.minimum = float(minimum)
        self.maximum = float(maximum)
        self.lo = float(lo)
        self.hi = float(hi)
        self.command = command
        self.canvas = tk.Canvas(self, height=42, bg=C["panel"], highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.X, expand=True)
        self.active = None
        self.pad = 14
        self.bind_events()
        self.canvas.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def bind_events(self):
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: setattr(self, "active", None))

    def set_bounds(self, minimum, maximum, keep_center=True):
        minimum, maximum = float(minimum), float(maximum)
        if maximum <= minimum:
            maximum = minimum + 1.0
        old_lo, old_hi = self.lo, self.hi
        self.minimum, self.maximum = minimum, maximum
        if keep_center:
            lo = max(minimum, min(old_lo, maximum))
            hi = max(minimum, min(old_hi, maximum))
            if hi - lo < 1e-9:
                lo, hi = minimum, maximum
        else:
            lo, hi = minimum, maximum
        self.lo, self.hi = lo, hi
        self._draw()

    def set_values(self, lo, hi, notify=False):
        lo, hi = sorted((float(lo), float(hi)))
        lo = max(self.minimum, min(lo, self.maximum))
        hi = max(self.minimum, min(hi, self.maximum))
        if hi - lo < 1e-9:
            hi = min(self.maximum, lo + max((self.maximum - self.minimum) * 0.01, 0.01))
            if hi <= lo:
                lo = max(self.minimum, self.maximum - max((self.maximum - self.minimum) * 0.01, 0.01))
        self.lo, self.hi = lo, hi
        self._draw()
        if notify and self.command:
            self.command(self.lo, self.hi)

    def get(self):
        return self.lo, self.hi

    def _value_to_x(self, value):
        w = max(self.canvas.winfo_width(), 260)
        return self.pad + (float(value) - self.minimum) / (self.maximum - self.minimum) * (w - 2 * self.pad)

    def _x_to_value(self, x):
        w = max(self.canvas.winfo_width(), 260)
        x = max(self.pad, min(w - self.pad, float(x)))
        return self.minimum + (x - self.pad) / (w - 2 * self.pad) * (self.maximum - self.minimum)

    def _draw(self):
        self.canvas.delete("all")
        w = max(self.canvas.winfo_width(), 260)
        y = 19
        x0, x1 = self.pad, w - self.pad
        xlo, xhi = self._value_to_x(self.lo), self._value_to_x(self.hi)
        self.canvas.create_line(x0, y, x1, y, fill=C["border"], width=8, capstyle=tk.ROUND)
        self.canvas.create_line(xlo, y, xhi, y, fill=C["green"], width=8, capstyle=tk.ROUND)
        for x, tag in ((xlo, "lo"), (xhi, "hi")):
            self.canvas.create_oval(x - 7, y - 7, x + 7, y + 7, fill=C["white"], outline=C["green_dark"], width=2, tags=tag)
        self.canvas.create_text(x0, 38, text=f"{self.minimum:.0f}", anchor="sw", fill=C["muted"], font=("Consolas", 7))
        self.canvas.create_text(x1, 38, text=f"{self.maximum:.0f}", anchor="se", fill=C["muted"], font=("Consolas", 7))

    def _press(self, event):
        xlo, xhi = self._value_to_x(self.lo), self._value_to_x(self.hi)
        self.active = "lo" if abs(event.x - xlo) <= abs(event.x - xhi) else "hi"
        self._drag(event)

    def _drag(self, event):
        if self.active is None:
            return
        value = self._x_to_value(event.x)
        if self.active == "lo":
            self.lo = min(value, self.hi - 1e-6)
        else:
            self.hi = max(value, self.lo + 1e-6)
        self._draw()
        if self.command:
            self.command(self.lo, self.hi)


class PLAseFrame(tk.Frame):
    """LabVIEW-style PL/ASE UI backed by the shared HardwareManager."""

    DEFAULT_SPECTRAL_MIN = 200.0
    DEFAULT_SPECTRAL_MAX = 1100.0

    def __init__(self, parent, app=None):
        super().__init__(parent, bg=C["bg"])
        self.app = app
        self.wavelength = []
        self.intensity = []
        self.captured_wavelength = []
        self.captured_intensity = []
        self.latest_power_mw = None
        self.repetition_rate_hz = 1000.0

        # Display controls
        self.x_mode = tk.StringVar(value="AUTO")
        self.auto_half_range = tk.DoubleVar(value=100.0)
        self.xmin = tk.DoubleVar(value=400.0)
        self.xmax = tk.DoubleVar(value=800.0)
        self.y_mode = tk.StringVar(value="AUTO")
        self.ymin = tk.DoubleVar(value=0.0)
        self.ymax = tk.DoubleVar(value=1000.0)

        # Spectrometer / acquisition controls
        self.exposure = tk.DoubleVar(value=0.02)
        self.center = tk.DoubleVar(value=532.0)
        self.rep = tk.DoubleVar(value=1000.0)
        self.integral_min = tk.DoubleVar(value=500.0)
        self.integral_max = tk.DoubleVar(value=700.0)

        self.available_min = self.DEFAULT_SPECTRAL_MIN
        self.available_max = self.DEFAULT_SPECTRAL_MAX
        self.running = False
        self.worker = None
        self.stop_event = threading.Event()
        self.snapshot_time = None
        self._build()

    @property
    def hw(self):
        return getattr(self.app, "hw", None)

    def _build(self):
        top = tk.Frame(self, bg=C["white"], bd=1, relief=tk.GROOVE)
        top.pack(fill=tk.X, padx=8, pady=8)
        tk.Label(top, text="PL / ASE", font=("맑은 고딕", 13, "bold"), bg=C["white"], fg=C["green_dark"]).pack(side=tk.LEFT, padx=10, pady=8)
        self.status = tk.Label(top, text="STANDBY", bg=C["yellow_light"], fg=C["yellow"], font=("맑은 고딕", 9, "bold"), padx=10, pady=5)
        self.status.pack(side=tk.RIGHT, padx=10)

        body = tk.Frame(self, bg=C["bg"])
        body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        left = tk.Frame(body, bg=C["panel"], width=340, bd=1, relief=tk.RIDGE)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        left.pack_propagate(False)
        right = tk.Frame(body, bg=C["white"], bd=1, relief=tk.RIDGE)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # --------------------------------------------------------------
        # 1. SPECTROMETER
        # --------------------------------------------------------------
        s = section(left, "1. SPECTROMETER — OPTICAL CENTER")
        tk.Label(s, text="Center wavelength = where the spectrograph is pointed.\nIt is NOT the graph x-axis range.",
                 bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7)).pack(fill=tk.X, pady=(0, 4))
        row(s, "Center wavelength", self.center, 9, "nm")
        self.set_center_button = button(s, "SET CENTER WAVELENGTH", self.set_wavelength, kind="green")
        self.set_center_button.pack(fill=tk.X, pady=3)
        self.current_center_label = tk.Label(s, text="Current spectrograph center: --- nm", bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 8, "bold"), anchor="w", padx=6, pady=4)
        self.current_center_label.pack(fill=tk.X, pady=(2, 2))

        acq = section(left, "2. ACQUISITION SETTINGS")
        row(acq, "Exposure", self.exposure, 9, "s")
        row(acq, "Laser repetition", self.rep, 9, "Hz")
        tk.Label(acq, text="Exposure controls CCD integration time.\nLaser repetition is used for energy-density calculations.",
                 bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7)).pack(fill=tk.X, pady=(2, 2))

        # --------------------------------------------------------------
        # 3. DISPLAY SCALE
        # --------------------------------------------------------------
        scale = section(left, "3. WAVELENGTH DISPLAY")
        mode_row = tk.Frame(scale, bg=C["panel"])
        mode_row.pack(fill=tk.X, pady=(0, 4))
        tk.Radiobutton(mode_row, text="AUTO SCALE", variable=self.x_mode, value="AUTO", command=self._scale_mode_changed,
                       bg=C["panel"], activebackground=C["panel"], fg=C["green_dark"], selectcolor=C["white"], font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT)
        tk.Radiobutton(mode_row, text="FIXED SCALE", variable=self.x_mode, value="FIXED", command=self._scale_mode_changed,
                       bg=C["panel"], activebackground=C["panel"], fg=C["green_dark"], selectcolor=C["white"], font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT, padx=(16, 0))

        auto_line = tk.Frame(scale, bg=C["panel"])
        auto_line.pack(fill=tk.X, pady=1)
        tk.Label(auto_line, text="AUTO window", bg=C["panel"], fg=C["text"], font=("맑은 고딕", 7, "bold"), width=14, anchor="w").pack(side=tk.LEFT)
        auto_entry = tk.Entry(auto_line, textvariable=self.auto_half_range, width=8, justify="right", bg=C["white"])
        auto_entry.pack(side=tk.LEFT)
        auto_entry.bind("<Return>", lambda _e: self._redraw())
        auto_entry.bind("<FocusOut>", lambda _e: self._redraw())
        tk.Label(auto_line, text="nm half-width around peak", bg=C["panel"], fg=C["muted"], font=("맑은 고딕", 7)).pack(side=tk.LEFT, padx=4)

        fixed_info = tk.Label(scale, text="FIXED range: drag the two handles below.\nThe bar is limited to the current calibrated spectrometer range.",
                              bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7))
        fixed_info.pack(fill=tk.X, pady=(4, 2))
        self.range_slider = WavelengthRangeSlider(scale, self.available_min, self.available_max, 400.0, 800.0, self._fixed_range_changed)
        self.range_slider.pack(fill=tk.X, pady=1)
        self.fixed_range_label = tk.Label(scale, text="Fixed window: 400.0 – 800.0 nm", bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 8, "bold"), anchor="w", padx=6, pady=4)
        self.fixed_range_label.pack(fill=tk.X, pady=2)
        self.available_range_label = tk.Label(scale, text="Available: 200 – 1100 nm (until first calibrated spectrum)", bg=C["panel"], fg=C["muted"], font=("Consolas", 7), anchor="w")
        self.available_range_label.pack(fill=tk.X, pady=(1, 2))

        y = section(left, "4. INTENSITY SCALE")
        y_mode_row = tk.Frame(y, bg=C["panel"])
        y_mode_row.pack(fill=tk.X, pady=(0, 3))
        tk.Radiobutton(y_mode_row, text="AUTO", variable=self.y_mode, value="AUTO", command=self._redraw,
                       bg=C["panel"], activebackground=C["panel"], fg=C["green_dark"], selectcolor=C["white"], font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT)
        tk.Radiobutton(y_mode_row, text="FIXED", variable=self.y_mode, value="MANUAL", command=self._redraw,
                       bg=C["panel"], activebackground=C["panel"], fg=C["green_dark"], selectcolor=C["white"], font=("맑은 고딕", 8, "bold")).pack(side=tk.LEFT, padx=(16, 0))
        row(y, "Y min", self.ymin, 8)
        row(y, "Y max", self.ymax, 8)
        button(y, "APPLY INTENSITY SCALE", self._redraw).pack(fill=tk.X, pady=2)

        integ = section(left, "5. INTEGRATION")
        tk.Label(integ, text="Area under the spectrum between λ min and λ max.\nUsed by the Threshold measurement when selected.",
                 bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7)).pack(fill=tk.X, pady=(0, 3))
        row(integ, "λ min", self.integral_min, 8, "nm")
        row(integ, "λ max", self.integral_max, 8, "nm")
        button(integ, "CALCULATE INTEGRATED AREA", self._integrated, kind="green").pack(fill=tk.X, pady=3)
        self.integrated_label = tk.Label(integ, text="Integrated: --- a.u.·nm", bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 9, "bold"), anchor="w", padx=6, pady=5)
        self.integrated_label.pack(fill=tk.X)

        # --------------------------------------------------------------
        # 6. MEASUREMENT CONTROL
        # --------------------------------------------------------------
        ctl = section(left, "6. MEASUREMENT CONTROL")
        tk.Label(ctl, text="START LIVE continuously acquires.\nCAPTURE SNAPSHOT stores the current spectrum for later analysis; it does NOT save a CSV.",
                 bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7)).pack(fill=tk.X, pady=(0, 3))
        live_row = tk.Frame(ctl, bg=C["panel"])
        live_row.pack(fill=tk.X)
        self.start_live_button = button(live_row, "START LIVE", self.toggle_live, kind="green")
        self.start_live_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2), pady=2)
        self.stop_live_button = button(live_row, "STOP LIVE", self.stop_live, kind="red")
        self.stop_live_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(2, 0), pady=2)
        button(ctl, "CAPTURE SNAPSHOT", self.capture, kind="green").pack(fill=tk.X, pady=2)
        self.snapshot_label = tk.Label(ctl, text="Snapshot: none", bg=C["white"], fg=C["muted"], font=("Consolas", 8), anchor="w", padx=6, pady=4)
        self.snapshot_label.pack(fill=tk.X, pady=(2, 2))
        button(ctl, "CLEAR DISPLAY", self.clear).pack(fill=tk.X, pady=2)
        self.power_label = tk.Label(ctl, text="Power: --- mW", bg=C["panel"], fg=C["text"], font=("Consolas", 9, "bold"), anchor="w")
        self.power_label.pack(fill=tk.X, pady=3)

        # Simulation-only helper: never show confusing demo control in a real run.
        if getattr(self.app, "simulation", False):
            demo = section(left, "SIMULATION / TEST DATA")
            button(demo, "LOAD SIMULATED SPECTRUM", self.load_demo, kind="yellow").pack(fill=tk.X, pady=2)
            tk.Label(demo, text="Loads synthetic PL/ASE data so the GUI can be tested without hardware.",
                     bg=C["panel"], fg=C["muted"], justify="left", anchor="w", font=("맑은 고딕", 7)).pack(fill=tk.X, pady=(2, 0))

        fig, canvas = make_figure(right, (9.2, 6.0))
        self.fig, self.canvas = fig, canvas
        self.ax = fig.add_subplot(111)
        self._draw_empty()
        self._scale_mode_changed()

    # ------------------------------------------------------------------
    # Scale / wavelength helpers
    # ------------------------------------------------------------------
    def _update_current_center_label(self):
        current = None
        if self.hw and getattr(self.hw.shamrock.state.state, "value", "") == "CONNECTED":
            try:
                current = self.hw.shamrock.get_wavelength()
            except Exception:
                current = None
        if current is None:
            current = self.center.get()
        self.current_center_label.config(text=f"Current spectrograph center: {float(current):.2f} nm")

    def _scale_mode_changed(self):
        self._redraw()

    def _fixed_range_changed(self, lo, hi):
        self.xmin.set(lo)
        self.xmax.set(hi)
        self.fixed_range_label.config(text=f"Fixed window: {lo:.1f} – {hi:.1f} nm")
        if self.x_mode.get() == "FIXED":
            self._redraw()

    def _update_available_range(self, x):
        if np is None or x is None or len(x) < 2:
            return
        lo, hi = float(np.nanmin(x)), float(np.nanmax(x))
        if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
            return
        changed = abs(lo - self.available_min) > 1e-9 or abs(hi - self.available_max) > 1e-9
        if not changed:
            return
        old_lo, old_hi = self.range_slider.get() if hasattr(self, "range_slider") else (lo, hi)
        self.available_min, self.available_max = lo, hi
        self.range_slider.set_bounds(lo, hi, keep_center=True)
        # Keep the last fixed selection meaningful after the bounds change.
        try:
            clipped_lo = max(lo, min(old_lo, hi))
            clipped_hi = max(lo, min(old_hi, hi))
            if clipped_hi <= clipped_lo:
                clipped_lo, clipped_hi = lo, hi
            self.range_slider.set_values(clipped_lo, clipped_hi)
        except Exception:
            self.range_slider.set_values(lo, hi)
        self.xmin.set(self.range_slider.lo)
        self.xmax.set(self.range_slider.hi)
        self.available_range_label.config(text=f"Available calibrated range: {lo:.1f} – {hi:.1f} nm")
        self._fixed_range_changed(self.range_slider.lo, self.range_slider.hi)

    def _draw_empty(self):
        style_ax(self.ax, "PL / ASE Spectrum", "Wavelength (nm)", "Intensity (a.u.)")
        self.ax.text(.5, .5, "NO SPECTRUM\nSTART LIVE or LOAD SIMULATED SPECTRUM", transform=self.ax.transAxes,
                     ha="center", va="center", color=C["muted"], fontsize=11)
        self.canvas.draw_idle()

    def _range(self):
        if not self.wavelength:
            return self.available_min, self.available_max
        x = np.asarray(self.wavelength, dtype=float)
        if self.x_mode.get() == "AUTO":
            y = np.asarray(self.intensity, dtype=float)
            i = int(np.nanargmax(y)); p = float(x[i])
            half = max(float(self.auto_half_range.get()), 1.0)
            lo, hi = p - half, p + half
        else:
            lo, hi = self.range_slider.get()
        return max(self.available_min, lo), min(self.available_max, hi)

    def _redraw(self):
        style_ax(self.ax, "PL / ASE Spectrum", "Wavelength (nm)", "Intensity (a.u.)")
        if not self.wavelength or not self.intensity:
            self.ax.text(.5, .5, "NO SPECTRUM\nSTART LIVE or LOAD SIMULATED SPECTRUM", transform=self.ax.transAxes,
                         ha="center", va="center", color=C["muted"], fontsize=11)
        else:
            x = np.asarray(self.wavelength, dtype=float)
            y = np.asarray(self.intensity, dtype=float)
            self.ax.plot(x, y, linewidth=1.3)
            lo, hi = self._range()
            if hi <= lo:
                lo, hi = self.available_min, self.available_max
            self.ax.set_xlim(lo, hi)
            if self.y_mode.get() == "MANUAL":
                ymin, ymax = float(self.ymin.get()), float(self.ymax.get())
                if ymax <= ymin:
                    ymax = ymin + 1.0
                self.ax.set_ylim(ymin, ymax)
            else:
                finite = y[np.isfinite(y)]
                if len(finite):
                    ymin = float(np.min(finite)); ymax = float(np.max(finite)); pad = max((ymax-ymin)*0.08, 1e-9)
                    self.ax.set_ylim(ymin-pad, ymax+pad)
            i = int(np.nanargmax(y))
            self.ax.scatter([x[i]], [y[i]], s=25, zorder=4)
            self.ax.annotate(f"peak {x[i]:.1f} nm", (x[i], y[i]), fontsize=8)
        self.canvas.draw_idle()

    def update_spectrum(self, wavelength, intensity):
        if np is None:
            return
        x = np.asarray(wavelength, float)
        y = np.asarray(intensity, float)
        mask = np.isfinite(x) & np.isfinite(y)
        self.wavelength = x[mask].tolist()
        self.intensity = y[mask].tolist()
        self._update_available_range(x[mask])
        self._redraw()
        self._update_current_center_label()
        if self.app:
            self.app.set_spectrum(self.wavelength, self.intensity)

    def update_power(self, power_mw, average=None, minimum=None, maximum=None):
        try:
            self.latest_power_mw = float(power_mw)
            self.power_label.config(text=f"Power: {self.latest_power_mw:.5g} mW")
            if self.app:
                self.app.set_power_meter(self.latest_power_mw, average, minimum, maximum, self.rep.get())
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Measurement functions
    # ------------------------------------------------------------------
    def _integrated(self):
        if not self.wavelength:
            if self.app:
                self.app.set_status("No spectrum to integrate.")
            return
        x0, x1 = sorted((self.integral_min.get(), self.integral_max.get()))
        xs, ys = [], []
        for x, y in zip(self.wavelength, self.intensity):
            if x0 <= x <= x1:
                xs.append(x); ys.append(y)
        value = trapz(xs, ys)
        self.integrated_label.config(text=f"Integrated: {value:.5g} a.u.·nm")
        if self.app:
            self.app.set_status(f"Integrated spectrum from {x0:g} to {x1:g} nm")

    def _get_wavelength_axis(self, n):
        if self.hw and self.hw.shamrock.state.state.value == "CONNECTED":
            try:
                return self.hw.shamrock.get_calibration(n)
            except Exception:
                pass
        return np.arange(n, dtype=float)

    def _get_power_mw(self):
        if self.hw:
            try:
                w = self.hw.power_meter.read_power_w()
                return float(w) * 1000
            except Exception:
                pass
        return np.nan

    def _live_worker(self):
        while not self.stop_event.is_set():
            try:
                if self.hw is None or self.hw.andor.state.state.value != "CONNECTED":
                    raise RuntimeError("Andor CCD is not connected.")
                self.hw.andor.set_exposure(self.exposure.get())
                y = self.hw.andor.acquire_spectrum(timeout_s=max(1.0, self.exposure.get() * 4 + 0.5))
                x = self._get_wavelength_axis(len(y))
                p = self._get_power_mw()
                self.after(0, lambda x=x, y=y, p=p: self._update_live(x, y, p))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._live_error(e))
                break
            self.stop_event.wait(0.12)

    def _update_live(self, x, y, p):
        if not self.running:
            return
        self.update_spectrum(x, y)
        if np.isfinite(p):
            self.update_power(p)
        self.status.config(text="LIVE", bg=C["green_light"], fg=C["green"])

    def _live_error(self, msg):
        self.running = False
        self.status.config(text="ERROR", bg=C["red_light"], fg=C["red"])
        if self.app:
            self.app.set_status(f"PL/ASE: {msg}")

    def toggle_live(self):
        if self.running:
            self.stop_live()
            return
        if self.hw is None or self.hw.andor.state.state.value != "CONNECTED":
            if self.app:
                self.app.set_status("Connect Andor CCD first.")
            self.status.config(text="CCD OFF", bg=C["yellow_light"], fg=C["yellow"])
            return
        self.running = True
        self.stop_event.clear()
        self.hw.andor.set_exposure(self.exposure.get())
        self.worker = threading.Thread(target=self._live_worker, name="OMDL-PL-LIVE", daemon=True)
        self.worker.start()
        self.status.config(text="LIVE", bg=C["green_light"], fg=C["green"])
        if self.app:
            self.app.set_status("PL / ASE live acquisition started")

    def stop_live(self):
        self.running = False
        self.stop_event.set()
        self.status.config(text="STOPPED", bg=C["red_light"], fg=C["red"])
        if self.app:
            self.app.set_status("PL / ASE live acquisition stopped")

    def capture(self):
        if not self.wavelength or not self.intensity:
            if self.app:
                self.app.set_status("No spectrum available to capture.")
            return
        self.captured_wavelength = list(self.wavelength)
        self.captured_intensity = list(self.intensity)
        import datetime as _dt
        self.snapshot_time = _dt.datetime.now().strftime("%H:%M:%S")
        self.snapshot_label.config(text=f"Snapshot: SAVED at {self.snapshot_time}  → used by Threshold tab")
        if self.app:
            self.app.set_status("PL / ASE snapshot stored for Threshold analysis")

    def set_wavelength(self):
        if self.hw is None or self.hw.shamrock.state.state.value != "CONNECTED":
            if self.app:
                self.app.set_status("Shamrock is not connected.")
            return
        try:
            actual = self.hw.shamrock.set_wavelength(self.center.get())
            self.center.set(actual)
            self._update_current_center_label()
            if self.app:
                self.app.set_status(f"Spectrograph center wavelength set to {actual:.2f} nm")
        except Exception as exc:
            if self.app:
                self.app.set_status(f"Set center wavelength failed: {exc}")

    def load_demo(self):
        if np is None:
            return
        x = np.linspace(400, 800, 801)
        y = 20 + 400*np.exp(-((x-540)/35)**2) + 1800*np.exp(-((x-625)/13)**2)
        self.update_spectrum(x, y)
        self.update_power(1.25)
        self.status.config(text="SIM DATA", bg=C["yellow_light"], fg=C["yellow"])
        if self.app:
            self.app.set_status("Simulated PL / ASE spectrum loaded")

    def clear(self):
        self.stop_live()
        self.wavelength = []
        self.intensity = []
        self._draw_empty()
        self.power_label.config(text="Power: --- mW")
        if self.app:
            self.app.set_status("PL / ASE display cleared")


class PLAseApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OMDL | PL / ASE")
        self.geometry("1250x820")
        self.configure(bg=C["bg"])
        self.module = PLAseFrame(self)
        self.module.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)


if __name__ == "__main__":
    PLAseApp().mainloop()

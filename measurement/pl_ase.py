import threading
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax, trapz


class PLAseFrame(tk.Frame):
    """LabVIEW-style PL/ASE UI backed by the shared HardwareManager."""

    def __init__(self, parent, app=None):
        super().__init__(parent, bg=C["bg"])
        self.app = app
        self.wavelength = []
        self.intensity = []
        self.captured_wavelength = []
        self.captured_intensity = []
        self.latest_power_mw = None
        self.repetition_rate_hz = 1000.0
        self.x_mode = tk.StringVar(value="AUTO")
        self.x_pad = tk.DoubleVar(value=100.0)
        self.xmin = tk.DoubleVar(value=400.0)
        self.xmax = tk.DoubleVar(value=800.0)
        self.y_mode = tk.StringVar(value="AUTO")
        self.ymin = tk.DoubleVar(value=0.0)
        self.ymax = tk.DoubleVar(value=1000.0)
        self.exposure = tk.DoubleVar(value=0.02)
        self.center = tk.DoubleVar(value=532.0)
        self.rep = tk.DoubleVar(value=1000.0)
        self.integral_min = tk.DoubleVar(value=500.0)
        self.integral_max = tk.DoubleVar(value=700.0)
        self.running = False
        self.worker = None
        self.stop_event = threading.Event()
        self._build()

    @property
    def hw(self):
        return getattr(self.app, "hw", None)

    def _build(self):
        top = tk.Frame(self, bg=C["white"], bd=1, relief=tk.GROOVE); top.pack(fill=tk.X, padx=8, pady=8)
        tk.Label(top, text="PL / ASE", font=("맑은 고딕", 13, "bold"), bg=C["white"], fg=C["green_dark"]).pack(side=tk.LEFT, padx=10, pady=8)
        self.status = tk.Label(top, text="STANDBY", bg=C["yellow_light"], fg=C["yellow"], font=("맑은 고딕", 9, "bold"), padx=10, pady=5); self.status.pack(side=tk.RIGHT, padx=10)

        body = tk.Frame(self, bg=C["bg"]); body.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        left = tk.Frame(body, bg=C["panel"], width=310, bd=1, relief=tk.RIDGE); left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8)); left.pack_propagate(False)
        right = tk.Frame(body, bg=C["white"], bd=1, relief=tk.RIDGE); right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        s = section(left, "SPECTROMETER SETTINGS")
        ttk.Combobox(s, textvariable=self.x_mode, values=["AUTO", "MANUAL"], state="readonly", width=9).pack(anchor="w", pady=2)
        row(s, "Auto half range", self.x_pad, 8, "nm"); row(s, "X min", self.xmin, 8, "nm"); row(s, "X max", self.xmax, 8, "nm")
        row(s, "Center λ", self.center, 8, "nm"); row(s, "Exposure", self.exposure, 8, "s"); row(s, "Rep. rate", self.rep, 8, "Hz")

        y = section(left, "Y-AXIS")
        ttk.Combobox(y, textvariable=self.y_mode, values=["AUTO", "MANUAL"], state="readonly", width=9).pack(anchor="w", pady=2)
        row(y, "Y min", self.ymin, 8); row(y, "Y max", self.ymax, 8)

        integ = section(left, "INTEGRATION")
        row(integ, "λ min", self.integral_min, 8, "nm"); row(integ, "λ max", self.integral_max, 8, "nm")
        button(integ, "CALCULATE INTEGRATED", self._integrated, kind="green").pack(fill=tk.X, pady=3)
        self.integrated_label = tk.Label(integ, text="Integrated: --- a.u.·nm", bg=C["green_pale"], fg=C["green_dark"], font=("Consolas", 9, "bold"), anchor="w", padx=6, pady=5); self.integrated_label.pack(fill=tk.X)

        ctl = section(left, "ACQUISITION")
        button(ctl, "LIVE / STOP", self.toggle_live, kind="green").pack(fill=tk.X, pady=2)
        button(ctl, "CAPTURE", self.capture, kind="green").pack(fill=tk.X, pady=2)
        button(ctl, "SET WAVELENGTH", self.set_wavelength, kind="green").pack(fill=tk.X, pady=2)
        button(ctl, "LOAD DEMO", self.load_demo).pack(fill=tk.X, pady=2)
        button(ctl, "CLEAR", self.clear).pack(fill=tk.X, pady=2)
        self.power_label = tk.Label(ctl, text="Power: --- mW", bg=C["panel"], fg=C["text"], font=("Consolas", 9, "bold"), anchor="w"); self.power_label.pack(fill=tk.X, pady=4)

        fig, canvas = make_figure(right, (9.2, 6.0)); self.fig, self.canvas = fig, canvas; self.ax = fig.add_subplot(111); self._draw_empty()

    def _draw_empty(self):
        style_ax(self.ax, "PL / ASE Spectrum", "Wavelength (nm)", "Intensity (a.u.)")
        self.ax.text(.5, .5, "NO SPECTRUM", transform=self.ax.transAxes, ha="center", va="center", color=C["muted"], fontsize=12)
        self.canvas.draw_idle()

    def _range(self):
        if not self.wavelength: return 200.0, 1100.0
        x = np.asarray(self.wavelength, dtype=float) if np is not None else self.wavelength
        if self.x_mode.get() == "AUTO":
            y = np.asarray(self.intensity, dtype=float)
            i = int(np.nanargmax(y)); p = float(x[i]); lo, hi = p - self.x_pad.get(), p + self.x_pad.get()
        else:
            lo, hi = self.xmin.get(), self.xmax.get()
        return max(200.0, lo), min(1100.0, hi)

    def _redraw(self):
        style_ax(self.ax, "PL / ASE Spectrum", "Wavelength (nm)", "Intensity (a.u.)")
        if not self.wavelength or not self.intensity:
            self.ax.text(.5, .5, "NO SPECTRUM", transform=self.ax.transAxes, ha="center", va="center", color=C["muted"], fontsize=12)
        else:
            x=np.asarray(self.wavelength); y=np.asarray(self.intensity); self.ax.plot(x,y,linewidth=1.3)
            lo,hi=self._range(); self.ax.set_xlim(lo,hi)
            if self.y_mode.get()=="MANUAL": self.ax.set_ylim(self.ymin.get(),self.ymax.get())
            else:
                finite=y[np.isfinite(y)]
                if len(finite):
                    ymin=float(np.min(finite)); ymax=float(np.max(finite)); pad=max((ymax-ymin)*0.08,1e-9); self.ax.set_ylim(ymin-pad,ymax+pad)
            i=int(np.nanargmax(y)); self.ax.scatter([x[i]],[y[i]],s=25,zorder=4); self.ax.annotate(f"peak {x[i]:.1f} nm",(x[i],y[i]),fontsize=8)
        self.canvas.draw_idle()

    def update_spectrum(self,wavelength,intensity):
        if np is None:return
        x=np.asarray(wavelength,float); y=np.asarray(intensity,float); mask=np.isfinite(x)&np.isfinite(y); self.wavelength=x[mask].tolist(); self.intensity=y[mask].tolist(); self._redraw()
        if self.app:self.app.set_spectrum(self.wavelength,self.intensity)

    def update_power(self,power_mw,average=None,minimum=None,maximum=None):
        try:
            self.latest_power_mw=float(power_mw); self.power_label.config(text=f"Power: {self.latest_power_mw:.5g} mW")
            if self.app:self.app.set_power_meter(self.latest_power_mw,average,minimum,maximum,self.rep.get())
        except Exception:pass

    def _integrated(self):
        if not self.wavelength:return
        x0,x1=sorted((self.integral_min.get(),self.integral_max.get())); xs=[];ys=[]
        for x,y in zip(self.wavelength,self.intensity):
            if x0<=x<=x1:xs.append(x);ys.append(y)
        self.integrated_label.config(text=f"Integrated: {trapz(xs,ys):.5g} a.u.·nm")

    def _get_wavelength_axis(self,n):
        if self.hw and self.hw.shamrock.state.state.value == "CONNECTED":
            try:return self.hw.shamrock.get_calibration(n)
            except Exception:pass
        return np.arange(n,dtype=float)

    def _get_power_mw(self):
        if self.hw:
            try:
                w=self.hw.power_meter.read_power_w(); return float(w)*1000
            except Exception:pass
        return np.nan

    def _live_worker(self):
        while not self.stop_event.is_set():
            try:
                if self.hw is None or self.hw.andor.state.state.value != "CONNECTED":
                    raise RuntimeError("Andor CCD is not connected.")
                self.hw.andor.set_exposure(self.exposure.get())
                y=self.hw.andor.acquire_spectrum(timeout_s=max(1.0,self.exposure.get()*4+0.5)); x=self._get_wavelength_axis(len(y)); p=self._get_power_mw()
                self.after(0,lambda x=x,y=y,p=p:self._update_live(x,y,p))
            except Exception as exc:
                self.after(0,lambda e=str(exc):self._live_error(e)); break
            self.stop_event.wait(0.12)

    def _update_live(self,x,y,p):
        if not self.running:return
        self.update_spectrum(x,y)
        if np.isfinite(p):self.update_power(p)
        self.status.config(text="LIVE",bg=C["green_light"],fg=C["green"])

    def _live_error(self,msg):
        self.status.config(text="ERROR",bg=C["red_light"],fg=C["red"])
        if self.app:self.app.set_status(f"PL/ASE: {msg}")

    def toggle_live(self):
        if self.running:self.stop_live();return
        if self.hw is None or self.hw.andor.state.state.value != "CONNECTED":
            if self.app:self.app.set_status("Connect core hardware first (Andor CCD).")
            self.status.config(text="CCD OFF",bg=C["yellow_light"],fg=C["yellow"]); return
        self.running=True;self.stop_event.clear();self.hw.andor.set_exposure(self.exposure.get());
        self.worker=threading.Thread(target=self._live_worker,name="OMDL-PL-LIVE",daemon=True);self.worker.start();self.status.config(text="LIVE",bg=C["green_light"],fg=C["green"])

    def stop_live(self):
        self.running=False;self.stop_event.set();self.status.config(text="STOPPED",bg=C["red_light"],fg=C["red"])

    def capture(self):
        if self.wavelength and self.intensity:
            self.captured_wavelength=list(self.wavelength);self.captured_intensity=list(self.intensity)
            if self.app:self.app.set_status("PL/ASE snapshot captured")

    def set_wavelength(self):
        if self.hw is None or self.hw.shamrock.state.state.value != "CONNECTED":
            if self.app:self.app.set_status("Shamrock is not connected.");return
        actual=self.hw.shamrock.set_wavelength(self.center.get());self.center.set(actual)
        if self.app:self.app.set_status(f"Shamrock set to {actual:.2f} nm")

    def load_demo(self):
        if np is None:return
        x=np.linspace(400,800,801);y=20+400*np.exp(-((x-540)/35)**2)+1800*np.exp(-((x-625)/13)**2);self.update_spectrum(x,y);self.update_power(1.25);self.status.config(text="DEMO",bg=C["yellow_light"],fg=C["yellow"])

    def clear(self):
        self.stop_live();self.wavelength=[];self.intensity=[];self._draw_empty();self.power_label.config(text="Power: --- mW")


class PLAseApp(tk.Tk):
    def __init__(self):
        super().__init__();self.title("OMDL | PL / ASE");self.geometry("1250x820");self.configure(bg=C["bg"]);self.module=PLAseFrame(self);self.module.pack(fill=tk.BOTH,expand=True,padx=8,pady=8)

if __name__=="__main__":PLAseApp().mainloop()

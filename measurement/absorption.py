import threading
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax


class AbsorptionFrame(tk.Frame):
    """Kymera/Andor absorption panel using shared hardware sessions."""

    WINDOW_CENTERS = (334.0, 580.0, 826.0, 1070.0)

    def __init__(self, parent, app=None):
        super().__init__(parent, bg=C["bg"])
        self.app=app; self.wavelength=None; self.dark=None; self.reference=None; self.sample=None; self.transmission=None; self.absorption=None
        self.dark_avg=tk.IntVar(value=3);self.ref_avg=tk.IntVar(value=3);self.sample_avg=tk.IntVar(value=3);self.eps=tk.DoubleVar(value=1e-12)
        self.center=tk.DoubleVar(value=580.0);self.scan_windows=tk.BooleanVar(value=False);self.running=False;self._build()

    @property
    def hw(self): return getattr(self.app,"hw",None)

    def _build(self):
        title=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE);title.pack(fill=tk.X,padx=8,pady=8)
        tk.Label(title,text="ABSORPTION",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8)
        tk.Label(title,text="Kymera 328i  •  300 l/mm  •  shared Andor/Shamrock session",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),padx=8,pady=5).pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8))
        left=tk.Frame(body,bg=C["panel"],width=340,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False)
        right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)

        ref=section(left,"REFERENCE ACQUISITION")
        row(ref,"Dark frames",self.dark_avg,8);row(ref,"Glass frames",self.ref_avg,8);row(ref,"Sample frames",self.sample_avg,8);row(ref,"Center λ",self.center,8,"nm")
        button(ref,"1. CAPTURE DARK",lambda:self.capture_reference("dark"),kind="green").pack(fill=tk.X,pady=2)
        button(ref,"2. CAPTURE GLASS (REFERENCE)",lambda:self.capture_reference("glass"),kind="green").pack(fill=tk.X,pady=2)
        button(ref,"3. CAPTURE SAMPLE",lambda:self.capture_reference("sample"),kind="green").pack(fill=tk.X,pady=2)
        button(ref,"4-WINDOW SCAN (ADVANCED)",self.capture_4_windows,kind="green").pack(fill=tk.X,pady=2)

        formula=tk.LabelFrame(left,text="  CALCULATION — HOW THE RESULT IS OBTAINED  ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"],bd=1,relief=tk.GROOVE,padx=8,pady=8);formula.pack(fill=tk.X,padx=7,pady=(0,7))
        formula_items=[
            ("Transmission", "T(λ) = [ I_sample − I_dark ]\n          / [ I_glass − I_dark ]"),
            ("Absorption", "A(%) = 100 × [ 1 − T(λ) ]"),
            ("Absorbance", "Abs(OD) = − log₁₀ [ T(λ) ]"),
        ]
        for lab,expr in formula_items:
            tk.Label(formula,text=lab,bg=C["white"],fg=C["text"],font=("맑은 고딕",8,"bold"),anchor="w").pack(fill=tk.X)
            tk.Label(formula,text=expr,bg=C["green_pale"],fg=C["green_dark"],font=("Consolas",9,"bold"),anchor="w",justify="left",padx=6,pady=5).pack(fill=tk.X,pady=(2,7))
        tk.Label(formula,text="Use the three measured spectra above: dark, glass reference, and sample.",bg=C["white"],fg=C["muted"],font=("맑은 고딕",7),anchor="w",justify="left",wraplength=285).pack(fill=tk.X,pady=(0,2))

        check=section(left,"MEASUREMENT CHECK")
        self.dark_state=tk.Label(check,text="● DARK   NOT READY",bg=C["panel"],fg=C["red"],anchor="w",font=("Consolas",8,"bold"));self.dark_state.pack(fill=tk.X,pady=2)
        self.ref_state=tk.Label(check,text="● GLASS  NOT READY",bg=C["panel"],fg=C["red"],anchor="w",font=("Consolas",8,"bold"));self.ref_state.pack(fill=tk.X,pady=2)
        self.sample_state=tk.Label(check,text="● SAMPLE NOT READY",bg=C["panel"],fg=C["red"],anchor="w",font=("Consolas",8,"bold"));self.sample_state.pack(fill=tk.X,pady=2)
        button(check,"CALCULATE ABSORPTION",self.calculate,kind="green").pack(fill=tk.X,pady=3)
        self.status_label=tk.Label(check,text="Idle",bg=C["green_pale"],fg=C["text"],font=("Consolas",8,"bold"),anchor="w");self.status_label.pack(fill=tk.X,pady=3)

        fig,canvas=make_figure(right,(9.2,6.0));self.fig,self.canvas=fig,canvas;self.ax=fig.add_subplot(111);self._draw_empty()

    def _set_status(self,msg):
        self.status_label.config(text=msg)
        if self.app:self.app.set_status(msg)

    def _average_acquisition(self,n):
        if np is None or not self.hw: raise RuntimeError("HardwareManager unavailable.")
        if self.hw.andor.state.state.value!="CONNECTED": raise RuntimeError("Andor CCD is not connected.")
        self.hw.andor.set_exposure(0.02)
        frames=[self.hw.andor.acquire_spectrum(timeout_s=2.0) for _ in range(max(1,int(n)))]
        return np.mean(np.vstack(frames),axis=0)

    def _axis(self,n):
        if self.hw and self.hw.shamrock.state.state.value=="CONNECTED":
            try:return np.asarray(self.hw.shamrock.get_calibration(n),float)
            except Exception:pass
        return np.arange(n,dtype=float)

    def capture_reference(self,kind):
        try:
            y=self._average_acquisition(getattr(self,{"dark":"dark_avg","glass":"ref_avg","sample":"sample_avg"}[kind]).get());x=self._axis(len(y));self.wavelength=x
            if kind=="dark":self.dark=y;self.dark_state.config(text="● DARK   READY",fg=C["green"])
            elif kind=="glass":self.reference=y;self.ref_state.config(text="● GLASS  READY",fg=C["green"])
            else:self.sample=y;self.sample_state.config(text="● SAMPLE READY",fg=C["green"])
            self._set_status(f"{kind.capitalize()} captured")
            if self.dark is not None and self.reference is not None and self.sample is not None:self.calculate()
        except Exception as exc:self._set_status(f"Absorption capture error: {exc}")

    def capture_4_windows(self):
        if not self.hw or self.hw.shamrock.state.state.value!="CONNECTED":self._set_status("Connect Shamrock before 4-window scan.");return
        self._set_status("4-window acquisition requires one stable optical condition per reference; run current-window capture sequentially for this release.")
        # The four-window positions are exposed for the user; actual reference/slope
        # stitching depends on the laboratory optical path and is intentionally not guessed.

    def _draw_empty(self):
        style_ax(self.ax,"Absorption spectrum","Wavelength (nm)","Absorption (%)");self.ax.text(.5,.5,"NO REFERENCE / SAMPLE DATA",transform=self.ax.transAxes,ha="center",va="center",color=C["muted"]);self.canvas.draw_idle()

    def set_data(self,wavelength,dark,reference,sample):
        if np is None:return
        self.wavelength=np.asarray(wavelength,float);self.dark=np.asarray(dark,float);self.reference=np.asarray(reference,float);self.sample=np.asarray(sample,float);self.calculate()

    def calculate(self):
        if np is None or self.wavelength is None or self.dark is None or self.reference is None or self.sample is None:return
        den=self.reference-self.dark;num=self.sample-self.dark;T=num/np.where(np.abs(den)<self.eps.get(),np.nan,den);T=np.clip(T,1e-15,1.0);A=100*(1-T);self.transmission=T;self.absorption=A
        style_ax(self.ax,"Absorption spectrum","Wavelength (nm)","Absorption (%)");self.ax.plot(self.wavelength,A,linewidth=1.3);self.canvas.draw_idle();self._set_status("Absorption calculated")
        if self.app:self.app.set_absorption(self.wavelength.tolist(),A.tolist())

    def load_demo(self):
        if np is None:return
        x=np.linspace(200,1100,1801);dark=np.full_like(x,10.0);ref=1000+30*np.sin(x/90);sample=ref*(1-.55*np.exp(-((x-530)/40)**2)-.25*np.exp(-((x-760)/75)**2));self.set_data(x,dark,ref,sample)

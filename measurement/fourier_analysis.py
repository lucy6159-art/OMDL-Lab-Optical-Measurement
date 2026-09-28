import threading
import tkinter as tk
from tkinter import filedialog, ttk

try:
    import numpy as np
except ImportError:
    np = None
try:
    from PIL import Image, ImageTk
except ImportError:
    Image=ImageTk=None

from common.omdl_gui import C, section, row, button, make_figure, style_ax


class FourierAnalysisFrame(tk.Frame):
    """Fourier-space to E-k workflow.

    The default convention shown in this tab is the user's working convention:
      CCD X axis -> kx (Fourier-space coordinate)
      CCD Y axis -> spectrum (lambda), then lambda -> photon energy E

    The UI keeps this axis convention explicit so that detector orientation can
    be checked before a physical data set is interpreted as an E-k diagram.
    """
    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C["bg"])
        self.app=app
        self.cmos_frame=None; self.ccd_frame=None
        self.tk_cmos=None; self.tk_ccd=None
        self.objective=tk.DoubleVar(value=40.0)
        self.tube=tk.DoubleVar(value=200.0)
        self.fourier_lens=tk.DoubleVar(value=200.0)
        self.pixel_um=tk.DoubleVar(value=26.0)
        self.cx=tk.DoubleVar(value=512.0)
        self.cy=tk.DoubleVar(value=127.5)
        self.wavelength=tk.DoubleVar(value=532.0)
        self.lambda_min=tk.DoubleVar(value=500.0)
        self.lambda_max=tk.DoubleVar(value=700.0)
        self.na=tk.DoubleVar(value=.65)
        self.nx=tk.IntVar(value=1024)
        self.ny=tk.IntVar(value=255)
        self.axis_convention=tk.StringVar(value="X → kx   |   Y → λ / E")
        self.slit_mode=tk.StringVar(value="NARROW — single spatial slice")
        self.slit_note=tk.StringVar(value="Slit limits the sampled real-space region before the spectrometer.")
        self.status_var=tk.StringVar(value="WAITING FOR CCD FRAME")
        self._build()

    @property
    def hw(self): return getattr(self.app,"hw",None)

    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE); top.pack(fill=tk.X,padx=8,pady=8)
        tk.Label(top,text="FOURIER ANALYSIS → E–K DIAGRAM",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=7)
        tk.Label(top,text="RAW CCD  →  K MAPPING  →  E(λ)  →  E–K",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),padx=8,pady=5).pack(side=tk.RIGHT,padx=10)

        body=tk.Frame(self,bg=C["bg"]); body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8))
        left=tk.Frame(body,bg=C["panel"],width=330,bd=1,relief=tk.RIDGE); left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8)); left.pack_propagate(False)
        right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE); right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)

        setup=section(left,"1. FOURIER / DETECTOR SETUP")
        row(setup,"Objective",self.objective,8,"x"); row(setup,"Tube lens",self.tube,8,"mm"); row(setup,"Fourier lens",self.fourier_lens,8,"mm"); row(setup,"CCD pixel pitch",self.pixel_um,8,"µm"); row(setup,"Optical λ",self.wavelength,8,"nm"); row(setup,"Objective NA",self.na,8)

        axes=section(left,"2. WHAT EACH CCD AXIS MEANS")
        tk.Label(axes,text="Working convention",bg=C["panel"],fg=C["muted"],font=("맑은 고딕",7,"bold")).pack(anchor="w",padx=5,pady=(1,0))
        tk.Label(axes,textvariable=self.axis_convention,bg=C["green_pale"],fg=C["green_dark"],font=("Consolas",9,"bold"),anchor="w",padx=6,pady=5).pack(fill=tk.X,padx=4,pady=3)
        tk.Label(axes,text="CCD X pixel → emission angle θx → kx\nCCD Y pixel → wavelength λ → photon energy E\n2D intensity therefore becomes I(E, kx)",bg=C["white"],fg=C["text"],font=("맑은 고딕",8),justify="left",anchor="w",padx=6,pady=5).pack(fill=tk.X)

        calib=section(left,"3. SPECTRAL CALIBRATION")
        row(calib,"λ min",self.lambda_min,8,"nm"); row(calib,"λ max",self.lambda_max,8,"nm")
        row(calib,"Center X",self.cx,8,"px"); row(calib,"Center Y",self.cy,8,"px")
        button(calib,"ACQUIRE CCD FRAME",self.acquire_ccd,kind="green").pack(fill=tk.X,pady=2)
        button(calib,"LOAD CCD .NPY / CSV",self.load_ccd).pack(fill=tk.X,pady=2)

        slit=section(left,"4. SPATIAL SLIT / SAMPLE WINDOW")
        ttk.Combobox(slit,textvariable=self.slit_mode,values=["WIDE — more spatial region","NARROW — single spatial slice"],state="readonly",width=27).pack(fill=tk.X,pady=3)
        tk.Label(slit,textvariable=self.slit_note,bg=C["green_pale"],fg=C["text"],font=("맑은 고딕",7),justify="left",anchor="w",padx=6,pady=5).pack(fill=tk.X,pady=2)
        tk.Label(slit,text="NARROW slit: selects a smaller real-space region before the spectrometer, reducing spatial averaging.\nIt is a measurement condition, not a crop of the CCD E–k axes.",bg=C["white"],fg=C["muted"],font=("맑은 고딕",7),justify="left",anchor="w",padx=5,pady=4).pack(fill=tk.X)

        out=section(left,"5. BUILD THE MAP")
        button(out,"BUILD K MAPPING",self._plot_k_mapping,kind="green").pack(fill=tk.X,pady=2)
        button(out,"BUILD E–K DIAGRAM",self.build_ek,kind="green").pack(fill=tk.X,pady=2)
        button(out,"USE CURRENT BEAM CAMERA",self.use_beam_frame).pack(fill=tk.X,pady=2)
        self.status_label=tk.Label(out,textvariable=self.status_var,bg=C["yellow_light"],fg=C["yellow"],font=("맑은 고딕",8,"bold"),anchor="w",padx=6,pady=5); self.status_label.pack(fill=tk.X,pady=(5,2))

        # Explanatory panel: this is the main visual cleanup for the user's conceptual concern.
        logic=tk.LabelFrame(right,text=" HOW TO READ THE FOURIER → E–K MEASUREMENT ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"],bd=1,relief=tk.GROOVE)
        logic.pack(fill=tk.X,padx=6,pady=(6,4))
        logic.grid_columnconfigure(0,weight=1);logic.grid_columnconfigure(1,weight=1);logic.grid_columnconfigure(2,weight=1)
        cards=[
            ("① K MAPPING","Fourier-plane position x → angle θx → kx\n\nkx = (2π/λ) sin θx"),
            ("② SPECTRUM → E","CCD spectral coordinate λ → photon energy\n\nE = hc/λ  (eV = 1239.84 / λ[nm])"),
            ("③ E–K DIAGRAM","Put E on vertical axis and kx on horizontal axis.\nThe CCD intensity becomes I(E, kx)."),
        ]
        for i,(title,txt) in enumerate(cards):
            f=tk.Frame(logic,bg=C["green_pale"],bd=1,relief=tk.FLAT);f.grid(row=0,column=i,sticky="nsew",padx=3,pady=3)
            tk.Label(f,text=title,bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),anchor="w").pack(fill=tk.X,padx=6,pady=(4,1))
            tk.Label(f,text=txt,bg=C["green_pale"],fg=C["text"],font=("Consolas",7),justify="left",anchor="w").pack(fill=tk.X,padx=6,pady=(0,5))

        plots=tk.Frame(right,bg=C["white"]);plots.pack(fill=tk.BOTH,expand=True,padx=6,pady=(0,6))
        topplots=tk.Frame(plots,bg=C["white"]);topplots.pack(fill=tk.BOTH,expand=True,pady=(0,4))
        rawbox=tk.LabelFrame(topplots,text=" 1. RAW CCD — PIXEL SPACE ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"]);rawbox.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(0,3))
        kbox=tk.LabelFrame(topplots,text=" 2. K MAPPING — CCD X → kx ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"]);kbox.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,0))
        self.ccd_canvas=tk.Canvas(rawbox,bg=C["white"],highlightthickness=1,highlightbackground=C["border"]);self.ccd_canvas.pack(fill=tk.BOTH,expand=True,padx=4,pady=4)
        self.k_fig,self.k_cv=make_figure(kbox,(5.2,3.0));self.k_ax=self.k_fig.add_subplot(111)

        bottom=tk.LabelFrame(plots,text=" 3. E–K DIAGRAM — spectral axis + Fourier k axis ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"]);bottom.pack(fill=tk.BOTH,expand=True)
        self.ek_fig,self.ek_cv=make_figure(bottom,(9.0,3.6));self.ek_ax=self.ek_fig.add_subplot(111)
        self._draw_empty()

    def _blank(self,canvas,msg):
        canvas.delete("all"); w=max(20,canvas.winfo_width()); h=max(20,canvas.winfo_height())
        canvas.create_rectangle(1,1,w-2,h-2,outline=C["border"])
        canvas.create_text(w/2,h/2,text=msg,fill=C["muted"],font=("맑은 고딕",10,"bold"),justify="center")

    def _render_img(self,canvas,arr,title):
        if Image is None or arr is None: self._blank(canvas,title); return
        a=np.asarray(arr); a=np.mean(a[...,:3],axis=2) if a.ndim==3 else a
        lo,hi=np.nanpercentile(a,1),np.nanpercentile(a,99.5); d=np.clip((a-lo)/max(hi-lo,1e-12)*255,0,255).astype("uint8")
        im=Image.fromarray(d,"L"); cw=max(20,canvas.winfo_width()); ch=max(20,canvas.winfo_height()); im.thumbnail((cw-8,ch-8),Image.Resampling.BILINEAR)
        tkim=ImageTk.PhotoImage(im); canvas.delete("all"); canvas.create_image((cw-im.width)/2,(ch-im.height)/2,anchor="nw",image=tkim); canvas.image=tkim

    def _draw_empty(self):
        self._blank(self.ccd_canvas,"NO CCD FRAME")
        style_ax(self.k_ax,"K mapping: CCD X pixel → kx","CCD X (pixel)","kx (rad/µm)")
        self.k_ax.text(.5,.5,"K MAPPING NOT BUILT",transform=self.k_ax.transAxes,ha="center",va="center",color=C["muted"])
        self.k_cv.draw_idle()
        style_ax(self.ek_ax,"E–K diagram","kx (rad/µm)","Photon energy E (eV)")
        self.ek_ax.text(.5,.5,"BUILD E–K DIAGRAM",transform=self.ek_ax.transAxes,ha="center",va="center",color=C["muted"])
        self.ek_cv.draw_idle()

    def update_ccd_frame(self,frame):
        if np is None:return
        self.ccd_frame=np.asarray(frame,float).copy(); self.ny.set(self.ccd_frame.shape[0]); self.nx.set(self.ccd_frame.shape[1])
        self._render_img(self.ccd_canvas,self.ccd_frame,"NO CCD FRAME"); self._plot_k_mapping(); self.build_ek()

    def set_cmos_frame(self,frame):
        self.cmos_frame=frame
        if self.app is not None: self.app.last_beam_frame=frame

    def use_beam_frame(self):
        if self.app and getattr(self.app,"last_beam_frame",None) is not None:
            self.set_cmos_frame(self.app.last_beam_frame)
            if self.app:self.app.set_status("Beam Profiler camera frame copied into Fourier Analysis alignment source")
        elif self.app:
            self.app.set_status("No Beam Profiler frame yet — capture a beam image first")

    def load_ccd(self):
        path=filedialog.askopenfilename(filetypes=[("NumPy array","*.npy"),("Text/CSV","*.csv *.txt")])
        if not path:return
        try:
            arr=np.load(path) if path.lower().endswith('.npy') else np.loadtxt(path,delimiter=',')
            self.update_ccd_frame(arr)
        except Exception as exc:
            if self.app:self.app.set_status(f"CCD load error: {exc}")

    def acquire_ccd(self):
        if np is None or not self.hw or self.hw.andor.state.state.value!="CONNECTED":
            if self.app:self.app.set_status("Connect Andor CCD before acquiring the full frame.")
            return
        def worker():
            try:
                frame=self.hw.andor.acquire_image(int(self.nx.get()),int(self.ny.get()),timeout_s=3.0)
                self.after(0,lambda f=frame:self.update_ccd_frame(f)); self.after(0,lambda:self.app and self.app.set_status("Full CCD frame acquired"))
            except Exception as exc:
                self.after(0,lambda e=str(exc): self.app.set_status(f"CCD frame error: {e}") if self.app else None)
        threading.Thread(target=worker,name="OMDL-CCD-FRAME",daemon=True).start()

    def _kx_axis(self):
        fx=max(self.fourier_lens.get(),1e-9); lam_nm=max(self.wavelength.get(),1e-9); lam_um=lam_nm/1000.0
        px_um=self.pixel_um.get(); cx=self.cx.get(); x=(np.arange(int(self.nx.get()),dtype=float)-cx)*px_um
        theta=np.arctan2(x,fx*1000.0)  # pixel and lens both expressed in µm
        return (2*np.pi/lam_um)*np.sin(theta)

    def _energy_axis(self):
        lo=min(self.lambda_min.get(),self.lambda_max.get()); hi=max(self.lambda_min.get(),self.lambda_max.get())
        lambdas=np.linspace(hi,lo,int(self.ny.get()))
        return 1239.841984/np.maximum(lambdas,1e-9)

    def _plot_k_mapping(self):
        if self.ccd_frame is None or np is None:return
        kx=self._kx_axis(); xpix=np.arange(len(kx))
        self.k_ax.clear(); style_ax(self.k_ax,"K mapping: CCD X pixel → kx","CCD X (pixel)","kx (rad/µm)")
        self.k_ax.plot(xpix,kx,linewidth=1.5)
        self.k_ax.axhline(0,linewidth=.8)
        self.k_cv.draw_idle()
        if self.app:self.app.set_status(f"K mapping ready: CCD X {xpix[0]:.0f}…{xpix[-1]:.0f} px → kx {kx[0]:.3g}…{kx[-1]:.3g} rad/µm")

    def build_ek(self):
        if self.ccd_frame is None or np is None:
            return
        data=self.ccd_frame
        # User's working convention: X = k, Y = spectrum/energy.
        kx=self._kx_axis()
        e=self._energy_axis()
        if data.shape != (len(e),len(kx)):
            e=np.linspace(e[0],e[-1],data.shape[0]); kx=np.linspace(kx[0],kx[-1],data.shape[1])
        self.ek_ax.clear(); style_ax(self.ek_ax,"E–K diagram | I(E, kx)","kx (rad/µm)","Photon energy E (eV)")
        self.ek_ax.imshow(data,origin="lower",aspect="auto",extent=[float(kx[0]),float(kx[-1]),float(np.min(e)),float(np.max(e))],interpolation="nearest")
        self.ek_ax.axvline(0,linewidth=.8)
        self.ek_ax.text(.01,.98,f"Slit: {self.slit_mode.get()}",transform=self.ek_ax.transAxes,ha="left",va="top",fontsize=8,bbox=dict(boxstyle="round,pad=.2",fc="white",ec="0.7",alpha=.8))
        self.ek_cv.draw_idle()
        self.status_var.set("E–K DIAGRAM READY — intensity mapped onto kx and photon energy")


import threading
import tkinter as tk
from tkinter import filedialog

try: import numpy as np
except ImportError: np=None
try: from PIL import Image, ImageTk
except ImportError: Image=ImageTk=None

from common.omdl_gui import C, section, row, button, make_figure, style_ax


class FourierAnalysisFrame(tk.Frame):
    """Fourier-plane inspection with shared FLIR/Andor/Shamrock sessions."""
    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C["bg"]);self.app=app;self.cmos_frame=None;self.ccd_frame=None;self.tk_cmos=None;self.tk_ccd=None
        self.objective=tk.DoubleVar(value=40.0);self.tube=tk.DoubleVar(value=200.0);self.fourier_lens=tk.DoubleVar(value=200.0);self.pixel_um=tk.DoubleVar(value=26.0);self.cx=tk.DoubleVar(value=512.0);self.cy=tk.DoubleVar(value=127.5);self.wavelength=tk.DoubleVar(value=532.0);self.na=tk.DoubleVar(value=.65);self.nx=tk.IntVar(value=1024);self.ny=tk.IntVar(value=255);self._build()

    @property
    def hw(self):return getattr(self.app,"hw",None)

    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE);top.pack(fill=tk.X,padx=8,pady=8);tk.Label(top,text="FOURIER ANALYSIS",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8);tk.Label(top,text="CMOS alignment  •  CCD full frame  •  k-space calibration",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),padx=8,pady=5).pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8));left=tk.Frame(body,bg=C["panel"],width=320,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False);right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)
        optics=section(left,"FOURIER SETUP");row(optics,"Objective",self.objective,8,"x");row(optics,"Tube lens",self.tube,8,"mm");row(optics,"Fourier lens",self.fourier_lens,8,"mm");row(optics,"Pixel pitch",self.pixel_um,8,"µm");row(optics,"Wavelength",self.wavelength,8,"nm");row(optics,"Objective NA",self.na,8)
        ccd=section(left,"CCD GEOMETRY");row(ccd,"CCD X pixels",self.nx,8,"px");row(ccd,"CCD Y pixels",self.ny,8,"px");row(ccd,"Center X",self.cx,8,"px");row(ccd,"Center Y",self.cy,8,"px");button(ccd,"ACQUIRE CCD FRAME",self.acquire_ccd,kind="green").pack(fill=tk.X,pady=2);button(ccd,"LOAD CCD .NPY",self.load_ccd).pack(fill=tk.X,pady=2);button(ccd,"USE LAST CMOS",self.use_beam_frame).pack(fill=tk.X,pady=2);button(ccd,"LOAD CMOS IMAGE",self.load_cmos).pack(fill=tk.X,pady=2)
        note=section(left,"ALIGNMENT CHECK");self.check_label=tk.Label(note,text="1. Find optical center\n2. Confirm CCD X / Y direction\n3. Match center pixel to kx=ky=0\n4. Inspect full detector frame",bg=C["green_pale"],fg=C["text"],font=("맑은 고딕",8),justify="left",anchor="w",padx=7,pady=7);self.check_label.pack(fill=tk.X)
        vis=tk.Frame(right,bg=C["white"]);vis.pack(fill=tk.BOTH,expand=True,padx=6,pady=6);cb=tk.LabelFrame(vis,text=" CMOS ALIGNMENT CAMERA ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"]);cb.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(0,3));db=tk.LabelFrame(vis,text=" SPECTROMETER CCD — FULL FRAME ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"]);db.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,0));self.cmos_canvas=tk.Canvas(cb,bg=C["white"],highlightthickness=1,highlightbackground=C["border"]);self.cmos_canvas.pack(fill=tk.BOTH,expand=True,padx=4,pady=4);self.ccd_canvas=tk.Canvas(db,bg=C["white"],highlightthickness=1,highlightbackground=C["border"]);self.ccd_canvas.pack(fill=tk.BOTH,expand=True,padx=4,pady=4);self._blank(self.cmos_canvas,"CMOS OFF\nNO ALIGNMENT FRAME");self._blank(self.ccd_canvas,"CCD FRAME OFF\nNO FULL-FRAME DATA")
        plots=tk.Frame(right,bg=C["white"]);plots.pack(fill=tk.BOTH,expand=True,padx=6,pady=(0,6));kmap=tk.Frame(plots,bg=C["white"]);kmap.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(0,3));cut=tk.Frame(plots,bg=C["white"]);cut.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,0));fm,cm=make_figure(kmap,(5.2,3.5));fc,cc=make_figure(cut,(5.2,3.5));self.am=fm.add_subplot(111);self.ac=fc.add_subplot(111);self.cm=cm;self.cc=cc;self._draw_empty_plots()

    def _blank(self,canvas,msg):canvas.delete("all");w=max(20,canvas.winfo_width());h=max(20,canvas.winfo_height());canvas.create_rectangle(1,1,w-2,h-2,outline=C["border"]);canvas.create_text(w/2,h/2,text=msg,fill=C["muted"],font=("맑은 고딕",10,"bold"),justify="center")
    def _render_img(self,canvas,arr,title):
        if Image is None or arr is None:self._blank(canvas,title);return
        a=np.asarray(arr);a=np.mean(a[...,:3],axis=2) if a.ndim==3 else a;lo,hi=np.nanpercentile(a,1),np.nanpercentile(a,99.5);d=np.clip((a-lo)/max(hi-lo,1e-12)*255,0,255).astype("uint8");im=Image.fromarray(d,"L");cw=max(20,canvas.winfo_width());ch=max(20,canvas.winfo_height());im.thumbnail((cw-8,ch-8),Image.Resampling.BILINEAR);tkim=ImageTk.PhotoImage(im);canvas.delete("all");canvas.create_image((cw-im.width)/2,(ch-im.height)/2,anchor="nw",image=tkim);canvas.image=tkim
    def _draw_empty_plots(self):
        style_ax(self.am,"k-space map","kx (rad/µm)","ky (rad/µm)");self.am.text(.5,.5,"NO CCD FRAME",transform=self.am.transAxes,ha="center",va="center",color=C["muted"]);style_ax(self.ac,"kx / ky center cuts","k coordinate","normalized intensity");self.ac.text(.5,.5,"NO CCD FRAME",transform=self.ac.transAxes,ha="center",va="center",color=C["muted"]);self.cm.draw_idle();self.cc.draw_idle()
    def update_ccd_frame(self,frame):
        if np is None:return
        self.ccd_frame=np.asarray(frame,float).copy();self.ny.set(self.ccd_frame.shape[0]);self.nx.set(self.ccd_frame.shape[1]);self._render_img(self.ccd_canvas,self.ccd_frame,"CCD FRAME OFF");self._plot_ccd()
    def set_cmos_frame(self,frame):self.cmos_frame=frame;self._render_img(self.cmos_canvas,frame,"CMOS OFF")
    def use_beam_frame(self):
        if self.app and getattr(self.app,"last_beam_frame",None) is not None:self.set_cmos_frame(self.app.last_beam_frame)
    def load_cmos(self):
        path=filedialog.askopenfilename(filetypes=[("Image","*.png *.jpg *.jpeg *.bmp")]);
        if not path:return
        try:self.set_cmos_frame(Image.open(path))
        except Exception:pass
    def load_ccd(self):
        path=filedialog.askopenfilename(filetypes=[("NumPy array","*.npy"),("Text","*.csv *.txt")]);
        if not path:return
        try:self.update_ccd_frame(np.load(path) if path.lower().endswith('.npy') else np.loadtxt(path,delimiter=','))
        except Exception as exc:
            if self.app:self.app.set_status(f"CCD load error: {exc}")
    def acquire_ccd(self):
        if np is None or not self.hw or self.hw.andor.state.state.value!="CONNECTED":
            if self.app:self.app.set_status("Connect Andor CCD before acquiring the full frame.");return
        def worker():
            try:
                frame=self.hw.andor.acquire_image(int(self.nx.get()),int(self.ny.get()),timeout_s=3.0);self.after(0,lambda f=frame:self.update_ccd_frame(f));self.after(0,lambda:self.app and self.app.set_status("Full CCD frame acquired"))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self.app.set_status(f"CCD frame error: {e}") if self.app else None)
        threading.Thread(target=worker,name="OMDL-CCD-FRAME",daemon=True).start()
    def _plot_ccd(self):
        if self.ccd_frame is None or np is None:return
        fx=max(self.fourier_lens.get(),1e-9);lam=max(self.wavelength.get()*1e-3,1e-9);cx=self.cx.get();cy=self.cy.get();px=self.pixel_um.get()/1000.0;theta_x=(np.arange(self.nx.get())-cx)*px/fx;theta_y=(np.arange(self.ny.get())-cy)*px/fx;kx=(2*np.pi/lam)*np.sin(theta_x);ky=(2*np.pi/lam)*np.sin(theta_y);self.am.clear();style_ax(self.am,"k-space map","kx (rad/µm)","ky (rad/µm)");self.am.imshow(self.ccd_frame,origin="lower",aspect="auto",extent=[kx[0],kx[-1],ky[0],ky[-1]],interpolation="nearest");self.am.axvline(0,linewidth=.8);self.am.axhline(0,linewidth=.8)
        yi=min(max(int(round(cy)),0),self.ccd_frame.shape[0]-1);xi=min(max(int(round(cx)),0),self.ccd_frame.shape[1]-1);xc=self.ccd_frame[yi,:];yc=self.ccd_frame[:,xi];self.ac.clear();style_ax(self.ac,"kx / ky center cuts","k coordinate","normalized intensity");xn=xc/max(float(np.nanmax(xc)),1e-12);yn=yc/max(float(np.nanmax(yc)),1e-12);self.ac.plot(kx,xn,label="kx cut");self.ac.plot(ky,yn,label="ky cut");self.ac.legend(fontsize=7);self.cm.draw_idle();self.cc.draw_idle()

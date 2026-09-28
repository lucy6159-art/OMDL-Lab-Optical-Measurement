import math
import threading
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax, normalized_profile, width_at_level


class BeamProfilerFrame(tk.Frame):
    """FLIR beam profiler using the shared HardwareManager's PySpin adapter."""

    PIXEL_UM = 3.45

    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C["bg"]);self.app=app;self.running=False;self.frame=None;self.tk_image=None;self.transform=None;self.roi=None;self.drag_start=None;self.roi_rect=None
        self.pixel_um=tk.DoubleVar(value=self.PIXEL_UM);self.area_method=tk.StringVar(value="1/e² ellipse")
        self.fwhm_x=tk.StringVar(value="--- µm");self.fwhm_y=tk.StringVar(value="--- µm");self.e2_x=tk.StringVar(value="--- µm");self.e2_y=tk.StringVar(value="--- µm");self.d4_x=tk.StringVar(value="--- µm");self.d4_y=tk.StringVar(value="--- µm");self.area=tk.StringVar(value="--- mm²");self.peak=tk.StringVar(value="--- px");self.status_var=tk.StringVar(value="CAMERA OFF")
        self.hx=[];self.hp=[];self.vx=[];self.vp=[];self._build()

    @property
    def hw(self): return getattr(self.app,"hw",None)

    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE);top.pack(fill=tk.X,padx=8,pady=8);tk.Label(top,text="BEAM PROFILER",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8);self.status=tk.Label(top,textvariable=self.status_var,bg=C["yellow_light"],fg=C["yellow"],font=("Consolas",8,"bold"),padx=10,pady=5);self.status.pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8));left=tk.Frame(body,bg=C["panel"],width=320,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False);right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)
        cam=section(left,"CAMERA");row(cam,"Pixel pitch",self.pixel_um,8,"µm");button(cam,"CONNECT / START LIVE",self.connect_camera,kind="green").pack(fill=tk.X,pady=2);button(cam,"STOP LIVE",self.stop_live,kind="red").pack(fill=tk.X,pady=2);button(cam,"USE LAST FRAME",self.use_last_frame).pack(fill=tk.X,pady=2);button(cam,"DEMO",self.load_demo).pack(fill=tk.X,pady=2)
        tk.Label(cam,text="No hardware frame? The image area remains explicitly OFF/blank.",bg=C["yellow_light"],fg=C["text"],font=("맑은 고딕",8),justify="left",anchor="w",padx=6,pady=6).pack(fill=tk.X,pady=5)
        metrics=section(left,"ROI / BEAM METRICS")
        for name,var in [("Peak",self.peak),("FWHM X",self.fwhm_x),("FWHM Y",self.fwhm_y),("1/e² X",self.e2_x),("1/e² Y",self.e2_y),("D4σ X",self.d4_x),("D4σ Y",self.d4_y),("Area",self.area)]:
            line=tk.Frame(metrics,bg=C["panel"]);line.pack(fill=tk.X,pady=1);tk.Label(line,text=name,width=12,anchor="w",bg=C["panel"]).pack(side=tk.LEFT);tk.Label(line,textvariable=var,anchor="e",bg=C["white"],relief=tk.SUNKEN,bd=1,width=16,padx=4).pack(side=tk.RIGHT)
        method=section(left,"AREA FOR DENSITY");ttk.Combobox(method,textvariable=self.area_method,values=["FWHM ellipse","1/e² ellipse","D4σ ellipse"],state="readonly",width=20).pack(fill=tk.X,pady=3);button(method,"USE SELECTED AREA",self.apply_area,kind="green").pack(fill=tk.X,pady=2)

        image_box=tk.LabelFrame(right,text=" LIVE FRAME / ROI ",font=("맑은 고딕",9,"bold"),bg=C["white"],fg=C["green_dark"],bd=1,relief=tk.GROOVE);image_box.pack(fill=tk.BOTH,expand=True,padx=6,pady=6)
        self.canvas_image=tk.Canvas(image_box,bg=C["white"],highlightthickness=1,highlightbackground=C["border"]);self.canvas_image.pack(fill=tk.BOTH,expand=True,padx=4,pady=4);self.canvas_image.bind("<ButtonPress-1>",self._roi_start);self.canvas_image.bind("<B1-Motion>",self._roi_drag);self.canvas_image.bind("<ButtonRelease-1>",self._roi_end);self._blank()
        plots=tk.Frame(right,bg=C["white"]);plots.pack(fill=tk.BOTH,expand=True);hb=tk.Frame(plots,bg=C["white"]);hb.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(5,3),pady=3);vb=tk.Frame(plots,bg=C["white"]);vb.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,5),pady=3);fh,ch=make_figure(hb,(5.0,3.4));fv,cv=make_figure(vb,(5.0,3.4));self.ah=fh.add_subplot(111);self.av=fv.add_subplot(111);self.ch=ch;self.cv=cv;self._draw_profiles()

    def _blank(self):
        self.canvas_image.delete("all");w=max(20,self.canvas_image.winfo_width());h=max(20,self.canvas_image.winfo_height());self.canvas_image.create_rectangle(1,1,w-2,h-2,outline=C["border"]);self.canvas_image.create_text(w/2,h/2,text="CAMERA OFF\nNO LIVE FRAME",fill=C["muted"],font=("맑은 고딕",12,"bold"),justify="center");self.transform=None

    def _render(self):
        if Image is None or self.frame is None:self._blank();return
        arr=np.asarray(self.frame).copy();
        if arr.ndim==3:arr=np.mean(arr[...,:3],axis=2)
        lo,hi=np.nanpercentile(arr,1),np.nanpercentile(arr,99.5);disp=np.clip((arr-lo)/max(hi-lo,1e-12)*255,0,255).astype("uint8");pil=Image.fromarray(disp,"L");cw=max(20,self.canvas_image.winfo_width());ch=max(20,self.canvas_image.winfo_height());pil.thumbnail((cw-8,ch-8),Image.Resampling.BILINEAR);self.tk_image=ImageTk.PhotoImage(pil);self.canvas_image.delete("all");ox=(cw-pil.width)/2;oy=(ch-pil.height)/2;self.canvas_image.create_image(ox,oy,anchor="nw",image=self.tk_image);self.transform=(ox,oy,pil.width,pil.height,arr.shape[1],arr.shape[0]);
        if self.roi:self._draw_roi()

    def _to_img(self,x,y):
        if not self.transform:return None
        ox,oy,dw,dh,iw,ih=self.transform;u=(x-ox)/dw;v=(y-oy)/dh
        if not(0<=u<=1 and 0<=v<=1):return None
        return u*(iw-1),v*(ih-1)

    def _roi_start(self,e):
        p=self._to_img(e.x,e.y)
        if p:self.drag_start=p

    def _roi_drag(self,e):
        if self.drag_start is None:return
        p=self._to_img(e.x,e.y)
        if not p:return
        x0,y0=self.drag_start;x1,y1=p;self.roi=(int(min(x0,x1)),int(min(y0,y1)),int(max(x0,x1)),int(max(y0,y1)));self._draw_roi();self._update_profiles()

    def _roi_end(self,e):self._roi_drag(e);self.drag_start=None;self._update_profiles()

    def _draw_roi(self):
        if not self.roi or not self.transform:return
        if self.roi_rect:self.canvas_image.delete(self.roi_rect)
        ox,oy,dw,dh,iw,ih=self.transform;x0,y0,x1,y1=self.roi;px0=ox+x0/max(iw-1,1)*dw;px1=ox+x1/max(iw-1,1)*dw;py0=oy+y0/max(ih-1,1)*dh;py1=oy+y1/max(ih-1,1)*dh;self.roi_rect=self.canvas_image.create_rectangle(px0,py0,px1,py1,outline="#C69C00",width=2)

    def _update_profiles(self):
        if self.frame is None or not self.roi or np is None:return
        arr=np.asarray(self.frame).copy();
        if arr.ndim==3:arr=np.mean(arr[...,:3],axis=2)
        x0,y0,x1,y1=self.roi
        if x1-x0<3 or y1-y0<3:return
        roi=arr[y0:y1+1,x0:x1+1];h=np.nanmean(roi,axis=0);v=np.nanmean(roi,axis=1);self.hx=np.linspace(-1,1,len(h));self.hp=normalized_profile(h);self.vx=np.linspace(-1,1,len(v));self.vp=normalized_profile(v);hx=int(np.nanargmax(h));vx=int(np.nanargmax(v));self.peak.set(f"({x0+hx}, {y0+vx}) px");scale=self.pixel_um.get();fwhmx=width_at_level(h,.5)*scale;fwhmy=width_at_level(v,.5)*scale;e2x=width_at_level(h,math.exp(-2))*scale;e2y=width_at_level(v,math.exp(-2))*scale
        def d4(p):
            idx=np.arange(len(p),dtype=float);den=np.sum(p);mu=np.sum(idx*p)/den if den>0 else np.nan;sig=np.sqrt(np.sum((idx-mu)**2*p)/den) if den>0 else np.nan;return 4*sig
        d4x=d4(h)*scale;d4y=d4(v)*scale;self.fwhm_x.set(f"{fwhmx:.4g} µm");self.fwhm_y.set(f"{fwhmy:.4g} µm");self.e2_x.set(f"{e2x:.4g} µm");self.e2_y.set(f"{e2y:.4g} µm");self.d4_x.set(f"{d4x:.4g} µm");self.d4_y.set(f"{d4y:.4g} µm");areas={"FWHM ellipse":math.pi*(fwhmx/2)*(fwhmy/2),"1/e² ellipse":math.pi*(e2x/2)*(e2y/2),"D4σ ellipse":math.pi*(d4x/2)*(d4y/2)};self.area.set(f"{areas[self.area_method.get()]/1e6:.5g} mm²");self.apply_area(update_only=True);self._draw_profiles()

    def _draw_profiles(self):
        style_ax(self.ah,"Horizontal profile","Normalized position","Normalized intensity");
        if self.hx:self.ah.plot(self.hx,self.hp,linewidth=1.2);i=int(np.argmax(self.hp));self.ah.scatter([self.hx[i]],[self.hp[i]],s=25)
        else:self.ah.text(.5,.5,"NO ROI",transform=self.ah.transAxes,ha="center",va="center",color=C["muted"])
        style_ax(self.av,"Vertical profile","Normalized position","Normalized intensity");
        if self.vx:self.av.plot(self.vx,self.vp,linewidth=1.2);i=int(np.argmax(self.vp));self.av.scatter([self.vx[i]],[self.vp[i]],s=25)
        else:self.av.text(.5,.5,"NO ROI",transform=self.av.transAxes,ha="center",va="center",color=C["muted"])
        self.ch.draw_idle();self.cv.draw_idle()

    def apply_area(self,update_only=False):
        if np is None:return
        def val(var):
            try:return float(var.get().split()[0])
            except Exception:return np.nan
        fx,fy=val(self.fwhm_x),val(self.fwhm_y);ex,ey=val(self.e2_x),val(self.e2_y);dx,dy=val(self.d4_x),val(self.d4_y);areas={"FWHM ellipse":math.pi*(fx/2)*(fy/2),"1/e² ellipse":math.pi*(ex/2)*(ey/2),"D4σ ellipse":math.pi*(dx/2)*(dy/2)};a=areas.get(self.area_method.get(),np.nan)
        if np.isfinite(a) and a>0:
            self.area.set(f"{a/1e6:.5g} mm²")
            if self.app:self.app.set_beam_area(a)

    def _on_frame(self,frame,ts):
        self.after(0,lambda f=frame:self._accept_frame(f))

    def _accept_frame(self,frame):
        self.frame=np.asarray(frame).copy();self.status_var.set("CAMERA LIVE");self.status.config(bg=C["green_light"],fg=C["green"]);self._render();self._update_profiles();
        if self.app:self.app.set_beam_frame(self.frame)

    def connect_camera(self):
        if not self.hw:self.status_var.set("CAMERA OFF");self._blank();return
        if self.hw.flir.state.state.value!="CONNECTED":
            threading.Thread(target=lambda:self.hw.connect("Beam Profiler"),daemon=True).start()
            self.after(600,self._start_stream_when_ready);return
        self._start_stream_when_ready()

    def _start_stream_when_ready(self):
        if not self.hw or self.hw.flir.state.state.value!="CONNECTED":
            self.status_var.set("CAMERA OFF — connect failed/not ready");self._blank();return
        if self.running:return
        try:
            self.hw.flir.start_stream(self._on_frame);self.running=True;self.status_var.set("CAMERA LIVE");self.status.config(bg=C["green_light"],fg=C["green"])
        except Exception as exc:
            self.status_var.set(f"CAMERA OFF — {exc}");self.status.config(bg=C["yellow_light"],fg=C["yellow"]);self._blank()

    def stop_live(self):
        self.running=False
        try:
            if self.hw:self.hw.flir.stop_stream()
        except Exception:pass
        self.status_var.set("CAMERA OFF — NO LIVE FRAME");self.status.config(bg=C["yellow_light"],fg=C["yellow"]);self.frame=None;self.roi=None;self._blank();self._draw_profiles()

    def use_last_frame(self):
        if self.app and self.app.last_beam_frame is not None:self._accept_frame(self.app.last_beam_frame)

    def load_demo(self):
        if np is None:return
        ny,nx=500,800;y,x=np.mgrid[0:ny,0:nx];img=np.exp(-(((x-430)/85)**2+((y-250)/28)**2)*2.0)+.15*np.exp(-(((x-520)/30)**2+((y-225)/40)**2)*2.0);self._accept_frame(img)

    def close_camera(self):self.stop_live()

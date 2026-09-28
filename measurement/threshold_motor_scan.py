import math
import threading
import time
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax, trapz


class ThresholdMotorScanFrame(tk.Frame):
    """Threshold analysis + actual BSC201/DRV250 scan using the shared HardwareManager."""

    def __init__(self, parent, app=None):
        super().__init__(parent, bg=C["bg"])
        self.app = app
        self.pump_start = tk.DoubleVar(value=0)
        self.pump_end = tk.DoubleVar(value=20)
        self.pump_step = tk.DoubleVar(value=1)
        self.signal = tk.StringVar(value="Peak intensity")
        self.int_min = tk.DoubleVar(value=500)
        self.int_max = tk.DoubleVar(value=700)
        self.data_source = tk.StringVar(value="LIVE spectrum")
        self.motor_start = tk.DoubleVar(value=0)
        self.motor_end = tk.DoubleVar(value=10)
        self.motor_step = tk.DoubleVar(value=.1)
        self.speed = tk.DoubleVar(value=.5)
        self.accel = tk.DoubleVar(value=.5)
        self.settle = tk.DoubleVar(value=.2)
        self.full_steps = tk.DoubleVar(value=200)
        self.microstep = tk.DoubleVar(value=8)
        self.lead = tk.DoubleVar(value=2)
        self.records = []
        self.motor_records = []
        self.scan_running = False
        self.stop_event = threading.Event()
        self._build()
        self.recalc_steps()

    @property
    def hw(self):
        return getattr(self.app, "hw", None)

    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE); top.pack(fill=tk.X,padx=8,pady=8)
        tk.Label(top,text="THRESHOLD + MOTOR SCAN",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8)
        tk.Label(top,text="Threshold characterization / spatial scan",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),padx=8,pady=5).pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8))
        left=tk.Frame(body,bg=C["panel"],width=325,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False)
        right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)

        t=section(left,"THRESHOLD DATA")
        ttk.Combobox(t,textvariable=self.signal,values=["Peak intensity","Integrated PL/ASE","FWHM","Peak wavelength"],state="readonly").pack(fill=tk.X,pady=2)
        ttk.Combobox(t,textvariable=self.data_source,values=["LIVE spectrum","CAPTURED snapshot","DEMO"],state="readonly").pack(fill=tk.X,pady=2)
        row(t,"Pump fluence",self.pump_start,8,"µJ/cm²"); row(t,"Pump step",self.pump_step,8,"µJ/cm²")
        row(t,"Integration λ min",self.int_min,8,"nm"); row(t,"Integration λ max",self.int_max,8,"nm")
        button(t,"ADD CURRENT POINT",self.add_current,kind="green").pack(fill=tk.X,pady=2); button(t,"CLEAR THRESHOLD",self.clear_threshold).pack(fill=tk.X,pady=2)

        m=section(left,"MOTOR SCAN")
        row(m,"Start",self.motor_start,8,"mm");row(m,"End",self.motor_end,8,"mm");row(m,"Step",self.motor_step,8,"mm")
        row(m,"Speed",self.speed,8,"mm/s");row(m,"Accel",self.accel,8,"mm/s²");row(m,"Settle",self.settle,8,"s")
        button(m,"HOME",self.home_motor,kind="green").pack(fill=tk.X,pady=2)
        button(m,"START SCAN",self.start_scan,kind="green").pack(fill=tk.X,pady=2)
        button(m,"STOP",self.stop_scan,kind="red").pack(fill=tk.X,pady=2)
        self.motor_status=tk.Label(m,text="Motor: idle",bg=C["panel"],fg=C["text"],font=("Consolas",8,"bold"),anchor="w");self.motor_status.pack(fill=tk.X,pady=3)

        calc=section(left,"STEP CALCULATION")
        row(calc,"Full steps/rev",self.full_steps,8);row(calc,"Microstep",self.microstep,8);row(calc,"Lead screw pitch",self.lead,8,"mm/rev")
        self.step_label=tk.Label(calc,text="Steps/mm: ---\nCommand steps: ---",bg=C["green_pale"],fg=C["green_dark"],font=("Consolas",8,"bold"),anchor="w",justify="left",padx=6,pady=6);self.step_label.pack(fill=tk.X,pady=3)
        button(calc,"RECALCULATE",self.recalc_steps).pack(fill=tk.X,pady=2)

        grid=tk.Frame(right,bg=C["white"]);grid.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.figures=[];self.axes=[];self.canvases=[];titles=[("Peak intensity","Peak"),("Integrated PL/ASE","Integrated"),("FWHM","FWHM (nm)"),("Peak wavelength","Peak λ (nm)")]
        for idx,(title,ylabel) in enumerate(titles):
            box=tk.Frame(grid,bg=C["white"]);box.grid(row=idx//2,column=idx%2,sticky="nsew",padx=3,pady=3);f,c=make_figure(box,(4.7,2.7));ax=f.add_subplot(111);style_ax(ax,title,"Pump fluence (µJ/cm²)",ylabel);self.figures.append(f);self.canvases.append(c);self.axes.append(ax)
        mgrid=tk.Frame(grid,bg=C["white"]);mgrid.grid(row=2,column=0,columnspan=2,sticky="nsew",padx=3,pady=3)
        b1=tk.Frame(mgrid,bg=C["white"]);b1.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(0,3));b2=tk.Frame(mgrid,bg=C["white"]);b2.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,0))
        f1,c1=make_figure(b1,(4.7,3.0));f2,c2=make_figure(b2,(4.7,3.0));self.motor_ax1=f1.add_subplot(111);self.motor_ax2=f2.add_subplot(111);self.motor_can1=c1;self.motor_can2=c2
        style_ax(self.motor_ax1,"Motor Position → Signal","Position (mm)","Signal (a.u.)");style_ax(self.motor_ax2,"Motor Position → Power","Position (mm)","Power (mW)")
        grid.grid_columnconfigure(0,weight=1);grid.grid_columnconfigure(1,weight=1)
        for r in range(3):grid.grid_rowconfigure(r,weight=1)

    def recalc_steps(self):
        lead=max(self.lead.get(),1e-12);spm=self.full_steps.get()*self.microstep.get()/lead;travel=abs(self.motor_end.get()-self.motor_start.get());self.step_label.config(text=f"Steps/mm: {spm:,.0f}\nCommand steps: {travel*spm:,.0f}");return spm

    def _status(self,s):
        if self.app:self.app.set_status(s)

    def _source_spectrum(self):
        if np is None:return None,None
        src=self.data_source.get()
        if src=="CAPTURED snapshot":
            frame=self.app.frames.get("PL / ASE") if self.app else None
            if frame and frame.captured_wavelength:return np.asarray(frame.captured_wavelength),np.asarray(frame.captured_intensity)
        elif src=="LIVE spectrum":
            if self.app and self.app.wavelength:return np.asarray(self.app.wavelength),np.asarray(self.app.intensity)
        return None,None

    def add_current(self):
        if np is None:return
        x,y=self._source_spectrum()
        if x is None or len(y)==0:
            if self.data_source.get()=="DEMO":
                flu=self.pump_start.get()+len(self.records)*self.pump_step.get();peak=1+20*max(flu-4,0)**1.3;integ=peak*6;fwhm=5+.8*math.sqrt(max(flu,0));pwl=620+5*math.exp(-((flu-12)/5)**2)
            else:
                self._status("No selected spectrum available.");return
        else:
            i0=int(np.nanargmax(y));peak=float(y[i0]);pwl=float(x[i0]);x0,x1=sorted((self.int_min.get(),self.int_max.get()));mask=(x>=x0)&(x<=x1);integ=trapz(x[mask].tolist(),y[mask].tolist()) if mask.sum()>=2 else 0.0
            half=peak/2.0;inds=np.where(y>=half)[0];fwhm=float(abs(x[inds[-1]]-x[inds[0]])) if len(inds)>=2 else float("nan")
            flu=self.pump_start.get()+len(self.records)*self.pump_step.get()
        self.records.append((flu,peak,integ,fwhm,pwl));self._plot_threshold();self._status(f"Threshold point added: {flu:g} µJ/cm²")

    def _plot_threshold(self):
        if not self.records:return
        x=np.asarray([r[0] for r in self.records]);ys=[np.asarray([r[i] for r in self.records]) for i in range(1,5)]
        labels=["Peak","Integrated","FWHM","Peak λ"]
        for ax,c,y,title in zip(self.axes,self.canvases,ys,labels):
            style_ax(ax,ax.get_title().get_text(),"Pump fluence (µJ/cm²)",title);ax.plot(x,y,marker='o',markersize=3);c.draw_idle()

    def clear_threshold(self):
        self.records=[];self._plot_clear(self.axes,self.canvases)

    def _plot_clear(self,axes,canvases):
        titles=[("Peak intensity","Peak"),("Integrated PL/ASE","Integrated"),("FWHM","FWHM (nm)"),("Peak wavelength","Peak λ (nm)")]
        for ax,c,(t,y) in zip(axes,canvases,titles):style_ax(ax,t,"Pump fluence (µJ/cm²)",y);c.draw_idle()

    def load_demo(self):
        self.clear_threshold();self.data_source.set("DEMO");self.pump_start.set(0);self.pump_step.set(1)
        for _ in range(15):self.add_current()
        self.data_source.set("LIVE spectrum")

    def home_motor(self):
        if not self.hw or self.hw.motor.state.state.value!="CONNECTED":self._status("Connect Motor before HOME.");return
        self.hw.motor.home(wait=True);self._status("Motor HOME complete")

    def start_scan(self):
        if self.scan_running:return
        if not self.hw or self.hw.motor.state.state.value!="CONNECTED":self._status("Connect BSC201 before scan.");return
        if not self.hw.andor.state.state.value=="CONNECTED":self._status("Connect Andor CCD before scan.");return
        self.scan_running=True;self.stop_event.clear();self.motor_records=[];self._status("Motor threshold scan started")
        threading.Thread(target=self._scan_worker,name="OMDL-MOTOR-SCAN",daemon=True).start()

    def _scan_worker(self):
        try:
            start,end,step=self.motor_start.get(),self.motor_end.get(),self.motor_step.get();direction=1 if end>=start else -1;step=abs(step)*direction
            positions=list(np.arange(start,end+direction*abs(step)/2,step)) if np is not None else []
            self.hw.motor.setup_velocity(max_velocity=self.speed.get(),acceleration=self.accel.get())
            for pos in positions:
                if self.stop_event.is_set():break
                self.hw.motor.move_to(float(pos),wait=True);time.sleep(max(0,self.settle.get()))
                y=self.hw.andor.acquire_spectrum(timeout_s=max(1.5,self.settle.get()+1.0))
                p=float("nan")
                try:p=self.hw.power_meter.read_power_w()*1000
                except Exception:pass
                x=self.app.frames["PL / ASE"]._get_wavelength_axis(len(y)) if self.app else np.arange(len(y))
                i=int(np.nanargmax(y));sig=float(y[i]);
                self.motor_records.append((float(pos),sig,p))
                self.after(0,self._redraw_motor)
        except Exception as exc:
            self.after(0,lambda e=str(exc):self._status(f"Motor scan error: {e}"))
        finally:
            self.scan_running=False;self.after(0,lambda:self.motor_status.config(text="Motor: idle"));self._status("Motor scan stopped / complete")

    def _redraw_motor(self):
        if not self.motor_records:return
        x=np.asarray([r[0] for r in self.motor_records]);s=np.asarray([r[1] for r in self.motor_records]);p=np.asarray([r[2] for r in self.motor_records])
        style_ax(self.motor_ax1,"Motor Position → Signal","Position (mm)","Signal (a.u.)");self.motor_ax1.plot(x,s,marker='o',markersize=2);self.motor_can1.draw_idle()
        style_ax(self.motor_ax2,"Motor Position → Power","Position (mm)","Power (mW)");mask=np.isfinite(p);self.motor_ax2.plot(x[mask],p[mask],marker='o',markersize=2);self.motor_can2.draw_idle();self.motor_status.config(text=f"Motor: {len(x)} points")

    def stop_scan(self):
        self.stop_event.set();self.scan_running=False; 
        try:
            if self.hw:self.hw.motor.stop()
        except Exception:pass
        self._status("Motor STOP requested")

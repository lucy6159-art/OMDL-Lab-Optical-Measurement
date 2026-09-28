import threading
import time
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
    from scipy.optimize import curve_fit
except ImportError:
    np = None
    curve_fit = None

from common.omdl_gui import C, section, row, button, make_figure, style_ax, trapz


class EdgeEmissionFrame(tk.Frame):
    """VSL/SES analysis plus optional BSC201/DRV250 acquisition using shared hardware."""

    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C["bg"]);self.app=app
        self.vsl_L=[];self.vsl_I=[];self.ses_x=[];self.ses_I=[]
        self.gain_var=tk.StringVar(value="Net gain G = --- cm⁻¹");self.loss_var=tk.StringVar(value="Optical loss α = --- cm⁻¹")
        self.gamma=tk.DoubleVar(value=1.0)
        self.vsl_slit=tk.DoubleVar(value=50.0);self.vsl_start=tk.DoubleVar(value=0.0);self.vsl_end=tk.DoubleVar(value=1000.0);self.vsl_step=tk.DoubleVar(value=50.0)
        self.ses_slit=tk.DoubleVar(value=50.0);self.ses_start=tk.DoubleVar(value=0.0);self.ses_end=tk.DoubleVar(value=1000.0);self.ses_step=tk.DoubleVar(value=50.0)
        self.wavelength=tk.DoubleVar(value=650.0);self.bandwidth=tk.DoubleVar(value=5.0);        self.vsl_next_um=tk.DoubleVar(value=self.vsl_start.get());self.ses_next_um=tk.DoubleVar(value=self.ses_start.get());        self.vsl_point_status=tk.StringVar(value="No VSL points measured");        self.ses_point_status=tk.StringVar(value="No SES points measured");        self.running=False;self.stop_event=threading.Event();self._build()

    @property
    def hw(self): return getattr(self.app,"hw",None)

    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE);top.pack(fill=tk.X,padx=8,pady=8)
        tk.Label(top,text="VSL / SES",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8)
        tk.Label(top,text="Net gain G  +  Optical loss α",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",8,"bold"),padx=8,pady=5).pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8))
        left=tk.Frame(body,bg=C["panel"],width=320,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False)
        right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)

        vs=section(left,"VSL SETTINGS")
        row(vs,"Slit width",self.vsl_slit,8,"µm");row(vs,"Start",self.vsl_start,8,"µm");row(vs,"End",self.vsl_end,8,"µm");row(vs,"Step",self.vsl_step,8,"µm");row(vs,"Target λ",self.wavelength,8,"nm");row(vs,"Integration",self.bandwidth,8,"nm");row(vs,"Γ",self.gamma,8)
        self.vsl_measure_button=button(vs,"MEASURE VSL POINT  •  1 CLICK = 1 POINT",self.measure_vsl,kind="green")
        self.vsl_measure_button.pack(fill=tk.X,pady=(5,2))
        tk.Label(vs,text="Each click moves to the next stripe length, acquires one spectrum,\nand adds exactly one VSL data point to the plot/table.",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",7,"bold"),justify=tk.LEFT,anchor="w",padx=6,pady=5).pack(fill=tk.X,pady=(0,3))
        tk.Label(vs,textvariable=self.vsl_point_status,bg=C["white"],fg=C["green_dark"],font=("Consolas",8,"bold"),anchor="w").pack(fill=tk.X,pady=(0,3))
        button(vs,"LOAD VSL DEMO",self.load_vsl).pack(fill=tk.X,pady=2);button(vs,"FIT VSL G",self.fit_vsl,kind="green").pack(fill=tk.X,pady=2)

        ss=section(left,"SES SETTINGS")
        row(ss,"Slit width",self.ses_slit,8,"µm");row(ss,"Distance start",self.ses_start,8,"µm");row(ss,"Distance end",self.ses_end,8,"µm");row(ss,"Distance step",self.ses_step,8,"µm")
        self.ses_measure_button=button(ss,"MEASURE SES POINT  •  1 CLICK = 1 POINT",self.measure_ses,kind="green")
        self.ses_measure_button.pack(fill=tk.X,pady=(5,2))
        tk.Label(ss,text="Each click moves to the next distance, acquires one spectrum,\nand adds exactly one SES data point to the plot/table.",bg=C["green_pale"],fg=C["green_dark"],font=("맑은 고딕",7,"bold"),justify=tk.LEFT,anchor="w",padx=6,pady=5).pack(fill=tk.X,pady=(0,3))
        tk.Label(ss,textvariable=self.ses_point_status,bg=C["white"],fg=C["green_dark"],font=("Consolas",8,"bold"),anchor="w").pack(fill=tk.X,pady=(0,3))
        button(ss,"LOAD SES DEMO",self.load_ses).pack(fill=tk.X,pady=2);button(ss,"FIT SES α",self.fit_ses,kind="green").pack(fill=tk.X,pady=2);button(ss,"STOP",self.stop,kind="red").pack(fill=tk.X,pady=2)

        result=section(left,"RESULT");tk.Label(result,textvariable=self.gain_var,bg=C["green_light"],fg=C["green_dark"],font=("Consolas",11,"bold"),anchor="w",padx=7,pady=7).pack(fill=tk.X,pady=2);tk.Label(result,textvariable=self.loss_var,bg=C["red_light"],fg=C["red"],font=("Consolas",11,"bold"),anchor="w",padx=7,pady=7).pack(fill=tk.X,pady=2);self.material_label=tk.Label(result,text="Material gain g = (G+α)/Γ : --- cm⁻¹",bg=C["panel"],fg=C["text"],font=("Consolas",8,"bold"),anchor="w");self.material_label.pack(fill=tk.X,pady=3);button(result,"CLEAR",self.clear).pack(fill=tk.X,pady=2)

        plotrow=tk.Frame(right,bg=C["white"]);plotrow.pack(fill=tk.BOTH,expand=True)
        vbox=tk.Frame(plotrow,bg=C["white"]);vbox.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(5,3),pady=5);sbox=tk.Frame(plotrow,bg=C["white"]);sbox.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=(3,5),pady=5)
        fv,cv=make_figure(vbox,(5.3,4.6));fs,cs=make_figure(sbox,(5.3,4.6));self.fv,self.cv=fv,cv;self.fs,self.cs=fs,cs;self.av=fv.add_subplot(111);self.ae=fs.add_subplot(111);self._draw()

    def _draw(self):
        style_ax(self.av,"VSL","Stripe length (cm)","Edge emission (a.u.)");self.av.set_title("VSL",loc="left",fontsize=10,fontweight="bold")
        if self.vsl_L:self.av.plot(self.vsl_L,self.vsl_I,marker="o",markersize=3)
        else:self.av.text(.5,.5,"NO VSL DATA",transform=self.av.transAxes,ha="center",va="center",color=C["muted"])
        style_ax(self.ae,"SES","Distance (cm)","ln(I)")
        if self.ses_x:self.ae.plot(self.ses_x,self.ses_I,marker="o",markersize=3)
        else:self.ae.text(.5,.5,"NO SES DATA",transform=self.ae.transAxes,ha="center",va="center",color=C["muted"])
        self.cv.draw_idle();self.cs.draw_idle()

    def _get_axis(self,n):
        if self.hw and self.hw.shamrock.state.state.value=="CONNECTED":
            try:return np.asarray(self.hw.shamrock.get_calibration(n),float)
            except Exception:pass
        return np.arange(n,dtype=float)

    def _scalar_from_spectrum(self,x,y):
        if len(y)==0:return float("nan")
        bw=max(float(self.bandwidth.get()),0.1);target=float(self.wavelength.get());mask=np.abs(x-target)<=bw/2
        if np.sum(mask)>=2:return trapz(x[mask].tolist(),y[mask].tolist())
        return float(np.nanmax(y))

    def measure_vsl(self):
        if self.running:
            return
        if not self.hw or self.hw.motor.state.state.value!="CONNECTED" or self.hw.andor.state.state.value!="CONNECTED":
            if self.app:self.app.set_status("Connect BSC201 and Andor before measuring one VSL point.")
            return
        try:
            current=float(self.vsl_next_um.get()); end=float(self.vsl_end.get()); step=abs(float(self.vsl_step.get()))
            if current > end + 1e-9:
                if self.app:self.app.set_status("VSL scan range complete — no more points to measure.")
                return
            self.running=True; self.stop_event.clear()
            threading.Thread(target=self._vsl_point_worker,args=(current,step),name="OMDL-VSL-POINT",daemon=True).start()
        except Exception as exc:
            if self.app:self.app.set_status(f"VSL point setup error: {exc}")

    def _vsl_point_worker(self, um, step):
        try:
            if self.hw.shamrock.state.state.value=="CONNECTED":
                try:self.wavelength.set(self.hw.shamrock.set_wavelength(self.wavelength.get()))
                except Exception:pass
            self.hw.motor.setup_velocity(max_velocity=0.3,acceleration=0.3)
            self.hw.motor.move_to(float(um)/1000.0,wait=True)
            time.sleep(.15)
            y=self.hw.andor.acquire_spectrum(timeout_s=2.0);x=self._get_axis(len(y));I=self._scalar_from_spectrum(x,y)
            self.vsl_L.append(float(um)/10000.0);self.vsl_I.append(I)
            next_um=um+step
            self.after(0,lambda: self._finish_vsl_point(um,next_um))
            self.after(0,self._draw)
        except Exception as exc:
            self.after(0, lambda e=str(exc): self.app.set_status(f"VSL point error: {e}") if self.app else None)
        finally:
            self.running=False

    def _finish_vsl_point(self, measured_um, next_um):
        self.vsl_next_um.set(next_um)
        n=len(self.vsl_L);total=max(int((self.vsl_end.get()-self.vsl_start.get())/max(abs(self.vsl_step.get()),1e-12))+1,1)
        if measured_um <= self.vsl_end.get()+1e-9:
            state="READY FOR NEXT POINT" if next_um <= self.vsl_end.get()+1e-9 else "RANGE COMPLETE"
            self.vsl_point_status.set(f"Point {n} / {total}   Measured: {measured_um:g} µm   →   Next: {next_um:g} µm   [{state}]")
            if self.app:self.app.set_status(f"VSL point {n} measured at {measured_um:g} µm")

    def measure_ses(self):
        if self.running:
            return
        if not self.hw or self.hw.motor.state.state.value!="CONNECTED" or self.hw.andor.state.state.value!="CONNECTED":
            if self.app:self.app.set_status("Connect BSC201 and Andor before measuring one SES point.")
            return
        try:
            current=float(self.ses_next_um.get()); end=float(self.ses_end.get()); step=abs(float(self.ses_step.get()))
            if current > end + 1e-9:
                if self.app:self.app.set_status("SES scan range complete — no more points to measure.")
                return
            self.running=True; self.stop_event.clear()
            threading.Thread(target=self._ses_point_worker,args=(current,step),name="OMDL-SES-POINT",daemon=True).start()
        except Exception as exc:
            if self.app:self.app.set_status(f"SES point setup error: {exc}")

    def _ses_point_worker(self, um, step):
        try:
            self.hw.motor.setup_velocity(max_velocity=0.3,acceleration=0.3)
            self.hw.motor.move_to(float(um)/1000.0,wait=True)
            time.sleep(.15)
            y=self.hw.andor.acquire_spectrum(timeout_s=2.0);x=self._get_axis(len(y));I=max(self._scalar_from_spectrum(x,y),1e-15)
            value=(float(um)/10000.0,float(np.log(I)))
            self.ses_x.append(value[0]);self.ses_I.append(value[1])
            next_um=um+step
            self.after(0,lambda: self._finish_ses_point(um,next_um))
            self.after(0,self._draw)
        except Exception as exc:
            self.after(0, lambda e=str(exc): self.app.set_status(f"SES point error: {e}") if self.app else None)
        finally:
            self.running=False

    def _finish_ses_point(self, measured_um, next_um):
        self.ses_next_um.set(next_um)
        n=len(self.ses_x);total=max(int((self.ses_end.get()-self.ses_start.get())/max(abs(self.ses_step.get()),1e-12))+1,1)
        if measured_um <= self.ses_end.get()+1e-9:
            state="READY FOR NEXT POINT" if next_um <= self.ses_end.get()+1e-9 else "RANGE COMPLETE"
            self.ses_point_status.set(f"Point {n} / {total}   Measured: {measured_um:g} µm   →   Next: {next_um:g} µm   [{state}]")
            if self.app:self.app.set_status(f"SES point {n} measured at {measured_um:g} µm")

    def stop(self):
        self.stop_event.set();self.running=False
        try:
            if self.hw:self.hw.motor.stop()
        except Exception:pass
        if self.app:self.app.set_status("VSL / SES measurement stopped — current point-by-point progress kept")

    def load_vsl(self):
        if np is None:return
        L=np.linspace(.001,.10,18);g=.35;A=1.8;B=.1;I=A/g*(np.exp(g*L)-1)+B;self.vsl_L=L.tolist();self.vsl_I=I.tolist();self.fit_vsl()

    def load_ses(self):
        if np is None:return
        x=np.linspace(.01,.8,18);alpha=2.6;I0=5e3;I=np.log(I0*np.exp(-alpha*x))+np.random.default_rng(4).normal(0,.025,len(x));self.ses_x=x.tolist();self.ses_I=I.tolist();self.fit_ses()

    def fit_vsl(self):
        if np is None or len(self.vsl_L)<3:return
        x=np.asarray(self.vsl_L);y=np.asarray(self.vsl_I)
        def model(L,A,g,B):return A*np.where(np.abs(g)<1e-12,L,(np.exp(g*L)-1)/g)+B
        try:
            p,_=curve_fit(model,x,y,p0=[max(float(np.max(y)),1),1,.1],maxfev=20000) if curve_fit else (None,None)
            if p is not None:
                g=float(p[1]);self.gain_var.set(f"Net gain G = {g:.4g} cm⁻¹");xf=np.linspace(x.min(),x.max(),200);self.av.clear();style_ax(self.av,"VSL","Stripe length (cm)","Edge emission (a.u.)");self.av.plot(x,y,'o',markersize=3);self.av.plot(xf,model(xf,*p),'--',linewidth=1.2);self.cv.draw_idle()
        except Exception:pass
        self._draw();
        if self.app:self.app.set_vsl_gain(self.gain_var.get())
        self._update_material_gain()

    def fit_ses(self):
        if np is None or len(self.ses_x)<3:return
        x=np.asarray(self.ses_x);y=np.asarray(self.ses_I);p=np.polyfit(x,y,1);alpha=-float(p[0]);self.loss_var.set(f"Optical loss α = {alpha:.4g} cm⁻¹");xf=np.linspace(x.min(),x.max(),100);self.ae.clear();style_ax(self.ae,"SES","Distance (cm)","ln(I)");self.ae.plot(x,y,'o',markersize=3);self.ae.plot(xf,np.polyval(p,xf),'--',linewidth=1.2);self.cs.draw_idle();self._draw();self._update_material_gain()
        if self.app:self.app.set_ses_loss(self.loss_var.get())

    def _update_material_gain(self):
        try:
            G=float(self.gain_var.get().split('=')[1].split()[0]);a=float(self.loss_var.get().split('=')[1].split()[0]);g=(G+a)/max(self.gamma.get(),1e-12);self.material_label.config(text=f"Material gain g = (G+α)/Γ : {g:.4g} cm⁻¹")
        except Exception:pass

    def clear(self):
        self.stop();self.vsl_L=[];self.vsl_I=[];self.ses_x=[];self.ses_I=[];        self.vsl_next_um.set(self.vsl_start.get());self.ses_next_um.set(self.ses_start.get());        self.vsl_point_status.set("No VSL points measured");self.ses_point_status.set("No SES points measured");        self.gain_var.set("Net gain G = --- cm⁻¹");self.loss_var.set("Optical loss α = --- cm⁻¹");self.material_label.config(text="Material gain g = (G+α)/Γ : --- cm⁻¹");self._draw()

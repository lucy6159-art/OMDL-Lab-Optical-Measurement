import threading
import time
import tkinter as tk
from common.omdl_gui import C, section, row, button, make_figure, style_ax

try: import numpy as np
except ImportError: np=None


class StabilityFrame(tk.Frame):
    """Photostability measurement using the shared Andor/Shamrock/SC10 session."""
    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C["bg"]);self.app=app;self.duration=tk.DoubleVar(value=10);self.interval=tk.DoubleVar(value=2);self.avg=tk.IntVar(value=3);self.target=tk.DoubleVar(value=650);self.exposure=tk.DoubleVar(value=.05);self.normalize=tk.BooleanVar(value=True);self.running=False;self.stop_event=threading.Event();self.t=[];self.y=[];self._build()
    @property
    def hw(self):return getattr(self.app,"hw",None)
    def _build(self):
        top=tk.Frame(self,bg=C["white"],bd=1,relief=tk.GROOVE);top.pack(fill=tk.X,padx=8,pady=8);tk.Label(top,text="PHOTOSTABILITY",font=("맑은 고딕",13,"bold"),bg=C["white"],fg=C["green_dark"]).pack(side=tk.LEFT,padx=10,pady=8);self.status=tk.Label(top,text="STANDBY",bg=C["yellow_light"],fg=C["yellow"],font=("Consolas",8,"bold"),padx=10,pady=5);self.status.pack(side=tk.RIGHT,padx=10)
        body=tk.Frame(self,bg=C["bg"]);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8));left=tk.Frame(body,bg=C["panel"],width=310,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False);right=tk.Frame(body,bg=C["white"],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)
        s=section(left,"MEASUREMENT SETTINGS");row(s,"Total duration",self.duration,8,"min");row(s,"Sampling interval",self.interval,8,"s");row(s,"Frames / point",self.avg,8);row(s,"Target λ",self.target,8,"nm");row(s,"Exposure",self.exposure,8,"s");tk.Checkbutton(s,text="Normalize to first point",variable=self.normalize,bg=C["panel"],fg=C["text"],selectcolor=C["white"]).pack(anchor="w",pady=3)
        ctl=section(left,"CONTROL");button(ctl,"START",self.start,kind="green").pack(fill=tk.X,pady=2);button(ctl,"STOP",self.stop,kind="red").pack(fill=tk.X,pady=2);button(ctl,"DEMO",self.demo).pack(fill=tk.X,pady=2);button(ctl,"CLEAR",self.clear).pack(fill=tk.X,pady=2)
        res=section(left,"RESULT");self.points_label=tk.Label(res,text="Points: 0",bg=C["panel"],fg=C["text"],font=("Consolas",9,"bold"),anchor="w");self.points_label.pack(fill=tk.X,pady=2);self.deg_label=tk.Label(res,text="Degradation: --- %",bg=C["green_pale"],fg=C["green_dark"],font=("Consolas",10,"bold"),anchor="w",padx=6,pady=6);self.deg_label.pack(fill=tk.X,pady=2)
        fig,can=make_figure(right,(9.2,6));self.fig,self.can=fig,can;self.ax=fig.add_subplot(111);self._draw()
    def _draw(self):
        style_ax(self.ax,"Photostability / Degradation","Time (min)","Normalized intensity" if self.normalize.get() else "Intensity (a.u.)");
        if self.t:self.ax.plot(self.t,self.y,marker='o',markersize=3);self.ax.set_ylim(bottom=0)
        else:self.ax.text(.5,.5,"NO STABILITY DATA",transform=self.ax.transAxes,ha='center',va='center',color=C["muted"])
        self.can.draw_idle()
    def start(self):
        if self.running:return
        if not self.hw or self.hw.andor.state.state.value!="CONNECTED":
            if self.app:self.app.set_status("Connect Andor CCD before stability measurement.");return
        self.running=True;self.stop_event.clear();self.t=[];self.y=[];self.status.config(text="RUNNING",bg=C["green_light"],fg=C["green"]);threading.Thread(target=self._worker,name="OMDL-STABILITY",daemon=True).start()
    def _axis(self,n):
        if self.hw and self.hw.shamrock.state.state.value=="CONNECTED":
            try:return np.asarray(self.hw.shamrock.get_calibration(n),float)
            except Exception:pass
        return np.arange(n,dtype=float)
    def _worker(self):
        t0=time.monotonic();duration=max(0,float(self.duration.get())*60);interval=max(.1,float(self.interval.get()));
        try:
            self.hw.andor.set_exposure(self.exposure.get())
            while not self.stop_event.is_set() and time.monotonic()-t0<=duration:
                frames=[self.hw.andor.acquire_spectrum(timeout_s=max(1.5,self.exposure.get()*4+.5)) for _ in range(max(1,int(self.avg.get())))];y=np.mean(np.vstack(frames),axis=0);x=self._axis(len(y));idx=int(np.argmin(np.abs(x-self.target.get())));val=float(y[idx]);tm=(time.monotonic()-t0)/60.0
                self.t.append(tm);self.y.append(val);self.after(0,self._update_plot);remaining=interval-(time.monotonic()-t0)%interval;self.stop_event.wait(max(.05,remaining))
        except Exception as exc:self.after(0,lambda e=str(exc):self.app.set_status(f"Stability error: {e}") if self.app else None)
        finally:self.running=False;self.after(0,lambda:self.status.config(text="STOPPED",bg=C["red_light"],fg=C["red"]))
    def _update_plot(self):
        if self.y and self.normalize.get():
            yy=np.asarray(self.y,float);base=max(abs(yy[0]),1e-15);plot_y=(yy/base).tolist();deg=(1-plot_y[-1])*100;self.deg_label.config(text=f"Degradation: {deg:.4g} %")
        else:
            plot_y=self.y;self.deg_label.config(text="Degradation: --- %" if not self.y else f"Degradation: {(1-self.y[-1]/max(self.y[0],1e-15))*100:.4g} %")
        self.points_label.config(text=f"Points: {len(self.t)}");old=self.y;self.y=plot_y;self._draw();self.y=old
    def stop(self):self.stop_event.set();self.running=False
    def demo(self):
        if np is None:return
        self.t=np.linspace(0,self.duration.get(),max(2,int(self.duration.get()*60/self.interval.get())+1)).tolist();self.y=(np.exp(-.035*np.asarray(self.t))*(1+.01*np.sin(np.asarray(self.t)*2))).tolist();self._update_plot();self.status.config(text="DEMO",bg=C["yellow_light"],fg=C["yellow"])
    def clear(self):self.stop();self.t=[];self.y=[];self.points_label.config(text="Points: 0");self.deg_label.config(text="Degradation: --- %");self._draw()

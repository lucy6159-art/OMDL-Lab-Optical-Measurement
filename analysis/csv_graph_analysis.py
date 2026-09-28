import csv
import os
import tkinter as tk
from tkinter import filedialog, ttk
try:
    import numpy as np
except ImportError: np=None
from common.omdl_gui import C, section, row, button, make_figure, style_ax

class CSVAnalysisFrame(tk.Frame):
    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C['bg']);self.app=app;self.path=tk.StringVar();self.xcol=tk.StringVar(value='Wavelength_nm');self.ycol=tk.StringVar(value='Intensity_au');self.rows=[];self._build()
    def _build(self):
        top=tk.Frame(self,bg=C['white'],bd=1,relief=tk.GROOVE);top.pack(fill=tk.X,padx=8,pady=8);tk.Label(top,text='CSV / DATA ANALYSIS',font=('맑은 고딕',13,'bold'),bg=C['white'],fg=C['green_dark']).pack(side=tk.LEFT,padx=10,pady=8)
        body=tk.Frame(self,bg=C['bg']);body.pack(fill=tk.BOTH,expand=True,padx=8,pady=(0,8));left=tk.Frame(body,bg=C['panel'],width=300,bd=1,relief=tk.RIDGE);left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,8));left.pack_propagate(False);right=tk.Frame(body,bg=C['white'],bd=1,relief=tk.RIDGE);right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)
        s=section(left,'LOAD');button(s,'OPEN CSV',self.open,kind='green').pack(fill=tk.X,pady=2);tk.Label(s,textvariable=self.path,bg=C['green_pale'],fg=C['green_dark'],wraplength=260,justify='left',anchor='w',padx=5,pady=5).pack(fill=tk.X,pady=3)
        cs=section(left,'PLOT');row(cs,'X column',self.xcol,20);row(cs,'Y column',self.ycol,20);button(cs,'PLOT',self.plot,kind='green').pack(fill=tk.X,pady=2);button(cs,'CLEAR',self.clear).pack(fill=tk.X,pady=2)
        fig,can=make_figure(right,(9.2,6));self.fig,self.can=fig,can;self.ax=fig.add_subplot(111);self._draw()
    def open(self):
        p=filedialog.askopenfilename(filetypes=[('CSV','*.csv')]);
        if not p:return
        self.path.set(p)
        try:
            with open(p,'r',encoding='utf-8-sig',newline='') as f:
                lines=[r for r in csv.reader(f) if r and not r[0].startswith('#')]
            if not lines:return
            self.headers=lines[0];self.rows=lines[1:];self.xcol.set(self.headers[0]);self.ycol.set(self.headers[1] if len(self.headers)>1 else self.headers[0]);self.plot()
        except Exception:pass
    def plot(self):
        if not self.rows:return
        try:
            ix=self.headers.index(self.xcol.get());iy=self.headers.index(self.ycol.get());x=np.asarray([float(r[ix]) for r in self.rows if len(r)>max(ix,iy)],float);y=np.asarray([float(r[iy]) for r in self.rows if len(r)>max(ix,iy)],float)
            style_ax(self.ax,'CSV Data',self.xcol.get(),self.ycol.get());self.ax.plot(x,y,linewidth=1.2);self.can.draw_idle()
        except Exception:pass
    def clear(self):self.rows=[];self._draw()
    def _draw(self):style_ax(self.ax,'CSV Data',self.xcol.get(),self.ycol.get());self.ax.text(.5,.5,'NO CSV DATA',transform=self.ax.transAxes,ha='center',va='center',color=C['muted']);self.can.draw_idle()

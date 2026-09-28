import tkinter as tk
from common.omdl_gui import C,section,row,button
class MotorCalibrationFrame(tk.Frame):
    def __init__(self,parent,app=None):
        super().__init__(parent,bg=C['bg']);self.steps_rev=tk.DoubleVar(value=200);self.micro=tk.DoubleVar(value=8);self.pitch=tk.DoubleVar(value=2);self._build()
    def _build(self):
        box=tk.Frame(self,bg=C['white'],bd=1,relief=tk.GROOVE);box.pack(fill=tk.X,padx=10,pady=10);tk.Label(box,text='MOTOR CALIBRATION',font=('맑은 고딕',13,'bold'),bg=C['white'],fg=C['green_dark']).pack(anchor='w',padx=10,pady=8)
        s=section(self,'BSC201 + DRV250 CALIBRATION');row(s,'Full steps/rev',self.steps_rev);row(s,'Microstep',self.micro);row(s,'Lead screw pitch',self.pitch,'2');button(s,'CALCULATE',self.calc,kind='green').pack(fill=tk.X,pady=3);self.result=tk.Label(s,text='Steps/mm: ---',bg=C['green_pale'],fg=C['green_dark'],font=('Consolas',10,'bold'),anchor='w',padx=6,pady=7);self.result.pack(fill=tk.X)
    def calc(self):self.result.config(text=f'Steps/mm: {self.steps_rev.get()*self.micro.get()/self.pitch.get():,.0f}')

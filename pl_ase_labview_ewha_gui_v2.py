import ctypes, os, time, json, sys, tkinter as tk, threading
from tkinter import messagebox, filedialog, ttk
from pathlib import Path
import numpy as np

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    Image = ImageTk = None
    HAS_PIL = False
import serial
from serial.tools import list_ports

try:
    from pylablib.devices import Thorlabs
    HAS_THORLABS = True
except ImportError:
    Thorlabs = None
    HAS_THORLABS = False

try:
    import pyvisa
    HAS_VISA=True
except ImportError:
    HAS_VISA=False

BEAM_STATE_FILE = Path.home() / 'Documents' / 'OMDL' / 'beam_profiler_live.json'

class PLAseAcquisitionVI:
    ANDOR_SUCCESS=20002
    ANDOR_ACQUIRING=20073
    def __init__(self, window):
        self.window=window; self.window.title('OMDL PL / ASE Acquisition'); self.window.geometry('1250x820'); self.window.minsize(1050,700); self.window.config(bg='#ECEFF1')
        self.andor=self.shamrock=self.shutter=self.pm=self.rm=None
        self.camera_initialized=self.spec_initialized=False; self.is_live=False; self.num_channels=1024

        # Project/Python paths used by the tabbed launcher.
        self.current_python = sys.executable
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)
        self.latest_spectrum=self.latest_wavelength=None; self.captured_spectrum=self.captured_wavelength=None; self.captured_power_mw=None; self.captured_density=None; self.live_job=None
        self.latest_power_mw=np.nan; self.beam_area_mm2=np.nan; self.beam_area_cm2=np.nan; self.pulse_energy_uj=np.nan; self.energy_density_j_cm2=np.nan; self.beam_state_time=0.0
        # Motor: Thorlabs BSC201 + DRV250 (기존 장비 설정 유지)
        self.motor = None
        self.motor_serial = None
        self.motor_initialized = False
        self.MOTOR_CONTROLLER_MODEL = "BSC201"
        self.MOTOR_SERIAL_EXPECTED = "40368774"
        self.MOTOR_CHANNEL = 1
        self.MOTOR_STEPS_PER_MM = 409600.0
        self.MOTOR_VELOCITY_UNITS_PER_MM_S = 21987328.0
        self.MOTOR_ACCEL_UNITS_PER_MM_S2 = 4506.0
        self.MOTOR_SCALE = (
            self.MOTOR_STEPS_PER_MM,
            self.MOTOR_VELOCITY_UNITS_PER_MM_S,
            self.MOTOR_ACCEL_UNITS_PER_MM_S2,
        )
        self.MOTOR_TRAVEL_MM = 50.0
        self.MOTOR_DEFAULT_SPEED_MM_S = 0.5
        self.MOTOR_DEFAULT_ACCEL_MM_S2 = 0.5

        self.motor_scan_running = False
        self.motor_stop_event = threading.Event()
        self.motor_results = []
        self.motor_scan_thread = None
        self.beam_method_values = {'FWHM': np.nan, '1/e²': np.nan, 'Encircled / fitted': np.nan}
        self.vsl_points=[]; self.vsl_G=np.nan; self.vsl_alpha=np.nan
        self.build_ui(); self.draw_empty_chart(); self.window.protocol('WM_DELETE_WINDOW',self.on_closing); self.window.after(150,self.initialize_all_hardware)

    def build_ui(self):
        """OMDL front panel: persistent global control area + tab-specific panels."""
        C={
            "green":"#00664B","green2":"#0B7A5E","green_light":"#E8F2EE",
            "green_pale":"#F3F8F5","black":"#1E1E1E","gray900":"#303030",
            "gray700":"#555555","gray600":"#6B7280","gray500":"#858585",
            "gray400":"#B7B7B7","gray300":"#D4D4D4","gray200":"#E6E6E6",
            "gray100":"#F2F2F2","white":"#FFFFFF","red":"#C62828",
            "red_light":"#FDECEC","yellow":"#D9A300","yellow_light":"#FFF7D6",
            "orange":"#E86F00","blue":"#315A7D","graph":"#FFFFFF",
            "grid":"#D9D9D9","grid_minor":"#EEEEEE"
        }
        self.COLORS=C
        self.window.title('OMDL Optical Characterization & Measurement System')
        sw,sh=self.window.winfo_screenwidth(),self.window.winfo_screenheight()
        w=min(1680,max(1180,sw-70)); h=min(980,max(760,sh-100))
        self.window.geometry(f'{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2)}')
        self.window.minsize(1120,720); self.window.configure(bg=C['gray300'])
        try:
            dpi=self.window.winfo_fpixels('1i'); self.window.tk.call('tk','scaling',max(.90,min(1.08,dpi/96.0)))
        except Exception: pass

        style=ttk.Style(self.window)
        try: style.theme_use('clam')
        except tk.TclError: pass
        style.configure('Lab.TNotebook',background=C['gray300'],borderwidth=1)
        style.configure('Lab.TNotebook.Tab',background=C['gray200'],foreground=C['black'],padding=(13,7),font=('맑은 고딕',9,'bold'))
        style.map('Lab.TNotebook.Tab',background=[('selected',C['green_light'])],foreground=[('selected',C['green'])])
        style.configure('Lab.TCombobox',fieldbackground=C['white'],background=C['gray200'],foreground=C['black'],padding=2)

        # Header
        header=tk.Frame(self.window,bg=C['green'],height=60,bd=1,relief=tk.RAISED)
        header.pack(fill=tk.X,padx=6,pady=(6,0)); header.pack_propagate(False)
        tk.Label(header,text='🔬 OMDL',bg=C['green'],fg=C['white'],font=('맑은 고딕',18,'bold')).pack(side=tk.LEFT,padx=(18,10),pady=11)
        tk.Label(header,text='OPTICAL CHARACTERIZATION & MEASUREMENT SYSTEM',bg=C['green'],fg=C['white'],font=('Consolas',11,'bold')).pack(side=tk.LEFT,pady=13)
        self.header_info=tk.Label(header,text='PL / ASE • Absorption • VSL / SES • Fourier • Beam • Stability',bg=C['green'],fg='#E8F2EE',font=('맑은 고딕',8),anchor='e')
        self.header_info.pack(side=tk.RIGHT,padx=14,pady=10)

        # Persistent global panel. It stays visible when the notebook tab changes.
        global_panel=tk.Frame(self.window,bg=C['gray200'],bd=1,relief=tk.SUNKEN)
        global_panel.pack(fill=tk.X,padx=6,pady=6)
        self.global_panel=global_panel

        row1=tk.Frame(global_panel,bg=C['gray200']); row1.pack(fill=tk.X,padx=5,pady=(5,3))
        row2=tk.Frame(global_panel,bg=C['gray200']); row2.pack(fill=tk.X,padx=5,pady=(0,5))

        def section(parent,title,width=None):
            f=tk.LabelFrame(parent,text=f' {title} ',bg=C['white'],fg=C['green'],font=('맑은 고딕',9,'bold'),bd=2,relief=tk.GROOVE,padx=6,pady=4)
            if width: f.config(width=width); f.pack_propagate(False)
            f.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=3)
            return f
        def small_entry(parent,default,width=8):
            e=tk.Entry(parent,width=width,justify='center',bg=C['white'],font=('Consolas',8)); e.insert(0,default); return e

        # Hardware
        hw=section(row1,'장치 연결',370)
        self.hw_buttons={}
        defs=[('Andor CCD','ccd',self.connect_ccd),('Spectrometer','spec',self.connect_shamrock),('SC10 Shutter','shutter',self.connect_shutter),('Power Meter','pm',self.connect_powermeter),('Motor Stage','motor',self.connect_motor)]
        for i,(label,key,cmd) in enumerate(defs):
            tk.Label(hw,text=label,bg=C['white'],fg=C['black'],font=('맑은 고딕',8,'bold'),width=14,anchor='w').grid(row=i//5,column=(i%5)*2,padx=(2,1),pady=2)
            b=tk.Button(hw,text='WAIT',width=11,bg=C['gray500'],fg=C['white'],font=('맑은 고딕',7,'bold'),command=cmd)
            b.grid(row=i//5,column=(i%5)*2+1,padx=(1,4),pady=2)
            self.hw_buttons[key]=b
        tk.Label(hw,text='COM',bg=C['white'],fg=C['black'],font=('Consolas',8,'bold')).grid(row=1,column=0,padx=(2,1),pady=2)
        self.com_var=tk.StringVar()
        self.com_combo=ttk.Combobox(hw,textvariable=self.com_var,state='readonly',width=9,style='Lab.TCombobox')
        self.com_combo.grid(row=1,column=1,padx=(1,4),pady=2)
        tk.Button(hw,text='↻ PORTS',bg=C['gray700'],fg=C['white'],font=('맑은 고딕',7,'bold'),command=self.refresh_com_ports).grid(row=1,column=2,padx=2,pady=2)
        tk.Button(hw,text='↻ CONNECT ALL',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.initialize_all_hardware).grid(row=1,column=8,columnspan=2,padx=3,pady=2)

        # Global graph controls
        go=section(row1,'그래프 옵션',300)
        self.auto_scale_var=tk.BooleanVar(value=True); self.auto_y_var=tk.BooleanVar(value=True)
        tk.Checkbutton(go,text='X Auto',variable=self.auto_scale_var,bg=C['white'],activebackground=C['white'],selectcolor=C['green_light'],font=('맑은 고딕',8,'bold'),command=self.on_x_mode_changed).grid(row=0,column=0,padx=2)
        tk.Checkbutton(go,text='Y Auto',variable=self.auto_y_var,bg=C['white'],activebackground=C['white'],selectcolor=C['green_light'],font=('맑은 고딕',8,'bold'),command=self.redraw_current).grid(row=0,column=1,padx=2)
        tk.Label(go,text='X min',bg=C['white'],font=('Consolas',8)).grid(row=1,column=0)
        self.xmin_entry=small_entry(go,'400'); self.xmin_entry.grid(row=1,column=1)
        tk.Label(go,text='X max',bg=C['white'],font=('Consolas',8)).grid(row=1,column=2)
        self.xmax_entry=small_entry(go,'700'); self.xmax_entry.grid(row=1,column=3)
        tk.Button(go,text='APPLY',bg=C['green'],fg=C['white'],font=('맑은 고딕',7,'bold'),command=self.apply_manual_x_range).grid(row=1,column=4,padx=3)
        self.x_range_status=tk.Label(go,text='Auto: peak ±100 nm',bg=C['green_light'],fg=C['green'],font=('Consolas',7,'bold'),anchor='w',padx=4)
        self.x_range_status.grid(row=2,column=0,columnspan=5,sticky='ew',pady=(3,0))

        # Live power/laser
        po=section(row1,'Power / Laser',360)
        self.power_label=tk.Label(po,text='POWER ---- mW',bg=C['white'],fg=C['black'],font=('Consolas',10,'bold'),padx=5); self.power_label.grid(row=0,column=0,sticky='w')
        self.density_label=tk.Label(po,text='DENSITY ---- J/cm²',bg=C['green_light'],fg=C['green'],font=('Consolas',10,'bold'),padx=5); self.density_label.grid(row=0,column=1,sticky='w')
        tk.Label(po,text='ps class • 1 kHz • 1024→532/355 nm',bg=C['green_pale'],fg=C['black'],font=('Consolas',8),padx=5).grid(row=1,column=0,columnspan=2,sticky='ew',pady=(4,0))
        tk.Label(po,text='Rep',bg=C['white'],font=('Consolas',7)).grid(row=2,column=0,sticky='e')
        self.rep_entry=small_entry(po,'1000'); self.rep_entry.grid(row=2,column=1,sticky='w')

        # Measurement control
        mc=section(row1,'측정 제어',260)
        self.global_live_button=tk.Button(mc,text='● LIVE OFF',bg=C['red'],fg=C['white'],font=('맑은 고딕',8,'bold'),width=12,command=self.toggle_live_measurement); self.global_live_button.grid(row=0,column=0,padx=3)
        tk.Button(mc,text='CAPTURE',bg=C['yellow'],fg=C['black'],font=('맑은 고딕',8,'bold'),command=self.capture_current).grid(row=0,column=1,padx=3)
        tk.Button(mc,text='SAVE CSV',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.save_capture_csv).grid(row=0,column=2,padx=3)
        self.measure_state_label=tk.Label(mc,text='IDLE',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8,'bold'),padx=6); self.measure_state_label.grid(row=1,column=0,columnspan=3,sticky='ew',pady=(3,0))

        # Row 2: beam, ND, CSV metadata
        beam=section(row2,'Beam / Energy Density',330)
        self.beam_link_label=tk.Label(beam,text='FLIR profiler: waiting',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w',padx=4); self.beam_link_label.grid(row=0,column=0,columnspan=2,sticky='ew')
        self.beam_area_choice=tk.StringVar(value='1/e²')
        tk.Label(beam,text='Area method',bg=C['white'],font=('맑은 고딕',7,'bold')).grid(row=1,column=0,sticky='w',pady=(3,0))
        beam_combo=ttk.Combobox(beam,textvariable=self.beam_area_choice,values=['FWHM','1/e²','Encircled / fitted'],state='readonly',width=15,style='Lab.TCombobox')
        beam_combo.grid(row=1,column=1,padx=3,pady=(3,0))
        beam_combo.bind('<<ComboboxSelected>>',lambda e:self.apply_beam_area_choice())
        tk.Label(beam,text='Area selected → pulse energy → J/cm²',bg=C['green_pale'],fg=C['green'],font=('Consolas',7),anchor='w').grid(row=2,column=0,columnspan=2,sticky='ew',pady=(3,0))

        nd=section(row2,'Gradient Filter + ND Wheel',370)
        tk.Label(nd,text='ND 0.1–4.0 | motor position ↔ measured power | calibration data',bg=C['yellow_light'],fg=C['black'],font=('맑은 고딕',8,'bold'),padx=5).pack(fill=tk.X,pady=(0,3))
        nd_frame=tk.Frame(nd,bg=C['white']); nd_frame.pack(fill=tk.BOTH,expand=True)
        nd_canvas=tk.Canvas(nd_frame,height=92,bg=C['white'],highlightthickness=0)
        nd_scroll=ttk.Scrollbar(nd_frame,orient='vertical',command=nd_canvas.yview)
        nd_inner=tk.Frame(nd_canvas,bg=C['white']); nd_win=nd_canvas.create_window((0,0),window=nd_inner,anchor='nw')
        nd_canvas.configure(yscrollcommand=nd_scroll.set)
        nd_canvas.pack(side=tk.LEFT,fill=tk.BOTH,expand=True); nd_scroll.pack(side=tk.RIGHT,fill=tk.Y)
        nd_inner.bind('<Configure>',lambda e: nd_canvas.configure(scrollregion=nd_canvas.bbox('all')))
        nd_canvas.bind('<Configure>',lambda e: nd_canvas.itemconfigure(nd_win,width=nd_canvas.winfo_width()))
        for j,tv in enumerate(['ND','Power mW','Relative','Status']):
            tk.Label(nd_inner,text=tv,bg=C['gray200'],fg=C['black'],font=('맑은 고딕',7,'bold')).grid(row=0,column=j,sticky='ew',padx=1,pady=1)
        self.nd_rows={}
        for i in range(40):
            v=round(0.1+i*0.1,1); row={}
            for j,val in enumerate([f'{v:.1f}','--','--','pending']):
                lab=tk.Label(nd_inner,text=val,bg=C['white'] if i%2==0 else C['gray100'],fg=C['gray700'],font=('Consolas',7))
                lab.grid(row=i+1,column=j,sticky='ew',padx=1,pady=1)
                if j==1: row['power']=lab
                elif j==2: row['relative']=lab
                elif j==3: row['status']=lab
            self.nd_rows[v]=row
        for j in range(4): nd_inner.grid_columnconfigure(j,weight=1)

        csvb=section(row2,'CSV Metadata',360)
        self.csv_fields={}
        for i,(label,key,default) in enumerate([('Sample','sample_label',''),('Amount mol','amount_mol',''),('Date','date',time.strftime('%Y-%m-%d')),('Operator','operator',''),('Note','note','')]):
            tk.Label(csvb,text=label,bg=C['white'],font=('맑은 고딕',7,'bold'),width=9,anchor='w').grid(row=i//3,column=(i%3)*2,padx=2,pady=2)
            e=small_entry(csvb,default,12); e.grid(row=i//3,column=(i%3)*2+1,padx=2,pady=2); self.csv_fields[key]=e

        # Notebook below persistent controls
        right=tk.Frame(self.window,bg=C['white'],bd=1,relief=tk.SUNKEN)
        right.pack(fill=tk.BOTH,expand=True,padx=6,pady=(0,6))
        self.main_notebook=ttk.Notebook(right,style='Lab.TNotebook'); self.main_notebook.pack(fill=tk.BOTH,expand=True,padx=6,pady=6)

        self._build_pl_tab(C)
        self._build_threshold_tab(C)
        self._build_motor_tab(C)
        self._build_absorption_tab(C)
        self._build_vsl_ses_tab(C)
        self._build_fourier_tab(C)
        self._build_beam_tab(C)
        self._build_stability_tab(C)
        self._make_module_tab('CSV / Data Analysis','PL • ASE • Absorption • Beam • VSL • SES • Fourier • Stability • Motor Scan',os.path.join('analysis','csv_graph_analysis.py'),'▶ OPEN DATA ANALYSIS')
        self._make_module_tab('Motor Calibration','BSC201 / DRV250 • ND filter calibration scan',os.path.join('hardware','motor_test.py'),'▶ OPEN CALIBRATION')

        self.status_label=tk.Label(self.window,text='상태: 초기화 중...',bg=C['gray900'],fg=C['white'],font=('맑은 고딕',8,'bold'),anchor='w',padx=8,pady=4)
        self.status_label.pack(fill=tk.X,padx=6,pady=(0,6))

        self.refresh_com_ports(); self.refresh_motor_ports(); self.on_x_mode_changed()
        self.window.after(100,self._adapt_header)
        self.window.bind('<Configure>',lambda e:self.window.after_idle(self._adapt_header))

    def _tab_split(self, title, description=''):
        tab=tk.Frame(self.main_notebook,bg=self.COLORS['gray100'])
        self.main_notebook.add(tab,text=f'  {title}  ')
        if description:
            head=tk.Frame(tab,bg=self.COLORS['white'],height=40); head.pack(fill=tk.X,padx=6,pady=(6,3)); head.pack_propagate(False)
            tk.Label(head,text=title.upper(),bg=self.COLORS['white'],fg=self.COLORS['green'],font=('맑은 고딕',10,'bold')).pack(side=tk.LEFT,padx=8,pady=9)
            tk.Label(head,text=description,bg=self.COLORS['white'],fg=self.COLORS['gray700'],font=('Consolas',8)).pack(side=tk.LEFT,padx=8,pady=9)
        body=tk.Frame(tab,bg=self.COLORS['gray100']); body.pack(fill=tk.BOTH,expand=True,padx=6,pady=3)
        left=tk.Frame(body,bg=self.COLORS['gray200'],width=320,bd=1,relief=tk.SUNKEN); left.pack(side=tk.LEFT,fill=tk.Y,padx=(0,5)); left.pack_propagate(False)
        right=tk.Frame(body,bg=self.COLORS['white'],bd=1,relief=tk.SUNKEN); right.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True)
        return tab,left,right

    def _box(self,parent,title):
        f=tk.LabelFrame(parent,text=f' {title} ',bg=self.COLORS['white'],fg=self.COLORS['green'],font=('맑은 고딕',9,'bold'),bd=2,relief=tk.GROOVE,padx=7,pady=6)
        f.pack(fill=tk.X,padx=6,pady=5); return f

    def _entry(self,parent,label,default,width=10,attr=None):
        r=tk.Frame(parent,bg=self.COLORS['white']); r.pack(fill=tk.X,pady=2)
        tk.Label(r,text=label,bg=self.COLORS['white'],fg=self.COLORS['black'],font=('맑은 고딕',8,'bold'),width=16,anchor='w').pack(side=tk.LEFT)
        e=tk.Entry(r,width=width,justify='center',bg=self.COLORS['white'],font=('Consolas',8)); e.insert(0,default); e.pack(side=tk.RIGHT)
        if attr: setattr(self,attr,e)
        return e

    def _build_pl_tab(self,C):
        tab,left,right=self._tab_split('PL / ASE','SC10 → Andor CCD → Shamrock spectrum')
        self.pl_tab=tab
        b=self._box(left,'PL / ASE SETTINGS')
        self._entry(b,'Exposure (s)','0.02',10,'exp_entry')
        self.exp_status=tk.Label(b,text='Applied: --',bg=C['white'],fg=C['green'],font=('Consolas',7),anchor='w'); self.exp_status.pack(fill=tk.X,padx=2)
        self._entry(b,'Center wavelength (nm)','520',10,'wave_entry')
        self.wave_status=tk.Label(b,text='Spectrometer: manual mode',bg=C['white'],fg=C['gray700'],font=('Consolas',7),anchor='w'); self.wave_status.pack(fill=tk.X,padx=2)
        self._entry(b,'Rep. rate (Hz)','1000',10,'rep_entry_tab')
        self._entry(b,'Y max (manual)','5000',10,'ymax_entry')
        tk.Label(b,text='X축은 상단 Global Graph Options에서 설정\nAuto X = spectral peak ±100 nm',bg=C['green_pale'],fg=C['green'],font=('맑은 고딕',8),anchor='w',justify='left',padx=6,pady=5).pack(fill=tk.X,pady=(5,0))
        b2=self._box(left,'ACQUISITION')
        tk.Button(b2,text='APPLY EXPOSURE',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.apply_ccd_exposure).pack(fill=tk.X,pady=2)
        tk.Button(b2,text='SET WAVELENGTH',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.set_wavelength).pack(fill=tk.X,pady=2)
        tk.Button(b2,text='CAPTURE CURRENT',bg=C['yellow'],fg=C['black'],font=('맑은 고딕',8,'bold'),command=self.capture_current).pack(fill=tk.X,pady=2)
        self.pl_note=tk.Label(b2,text='Live spectrum / captured reference shown at right.',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),justify='left',anchor='w',padx=5,pady=5); self.pl_note.pack(fill=tk.X,pady=3)
        self.canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        cap=tk.LabelFrame(right,text=' CAPTURED / REFERENCE ',bg=C['white'],fg=C['yellow'],font=('맑은 고딕',9,'bold'),bd=2,relief=tk.GROOVE,width=300); cap.pack(side=tk.RIGHT,fill=tk.Y,padx=5,pady=5); cap.pack_propagate(False)
        self.capture_canvas=tk.Canvas(cap,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.capture_canvas.pack(fill=tk.BOTH,expand=True,padx=4,pady=4)
        self.capture_label=tk.Label(cap,text='Captured: --',bg=C['white'],fg=C['gray700'],font=('Consolas',8,'bold'),justify='left',anchor='w',padx=5,pady=5); self.capture_label.pack(fill=tk.X,padx=5,pady=(0,5))

    def _build_threshold_tab(self,C):
        tab,left,right=self._tab_split('Threshold','PL / ASE threshold / drive dependence')
        b=self._box(left,'THRESHOLD SETTINGS')
        self.threshold_vars={}
        for label,key,default in [('Pump / Drive','drive','0'),('Step','step','1'),('Integration (s)','integration','0.1'),('Threshold criterion','threshold','0'),('Peak window (nm)','window','20')]:
            e=self._entry(b,label,default,10); self.threshold_vars[key]=e
        tk.Button(b,text='ADD CURRENT POINT',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.add_threshold_point).pack(fill=tk.X,pady=4)
        tk.Button(b,text='CLEAR',bg=C['gray700'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.clear_threshold_points).pack(fill=tk.X,pady=2)
        self.threshold_status=tk.Label(b,text='Points: 0',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w',padx=5,pady=5); self.threshold_status.pack(fill=tk.X,pady=3)
        self.threshold_points=[]
        self.threshold_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.threshold_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.draw_threshold_plot()

    def _build_motor_tab(self,C):
        tab,left,right=self._tab_split('Motor Scan','BSC201 + DRV250 • position → PL/ASE peak')
        self.motor_tab=tab
        b=self._box(left,'MOTOR SPEC / SCALE')
        for label,val in [('Controller',self.MOTOR_CONTROLLER_MODEL),('Stage','DRV250'),('S/N',self.MOTOR_SERIAL_EXPECTED),('Travel (mm)',str(self.MOTOR_TRAVEL_MM)),('Steps / mm',f'{self.MOTOR_STEPS_PER_MM:.0f}'),('Velocity DU/mm/s',f'{self.MOTOR_VELOCITY_UNITS_PER_MM_S:.0f}'),('Accel DU/mm²',f'{self.MOTOR_ACCEL_UNITS_PER_MM_S2:.0f}')]:
            r=tk.Frame(b,bg=C['white']); r.pack(fill=tk.X,pady=1); tk.Label(r,text=label,bg=C['white'],font=('맑은 고딕',7,'bold'),width=17,anchor='w').pack(side=tk.LEFT); tk.Label(r,text=val,bg=C['green_pale'],fg=C['green'],font=('Consolas',8,'bold'),anchor='e').pack(side=tk.RIGHT,padx=2)
        self.motor_status_label=tk.Label(b,text='Motor: Not connected',bg=C['white'],fg=C['red'],font=('Consolas',8,'bold'),anchor='w'); self.motor_status_label.pack(fill=tk.X,pady=3)
        tk.Button(b,text='CONNECT MOTOR',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.connect_motor).pack(fill=tk.X)
        b2=self._box(left,'SCAN / STEP CALCULATION')
        settings=[('Start (mm)','motor_start_entry','0.0'),('End (mm)','motor_end_entry','10.0'),('Step (mm)','motor_step_entry','1.0'),('Settle (s)','motor_settle_entry','0.5'),('Speed (mm/s)','motor_speed_entry','0.5'),('Accel (mm/s²)','motor_accel_entry','0.5')]
        for lab,attr,default in settings:self._entry(b2,lab,default,10,attr)
        self.motor_manual_entry=self._entry(b2,'Manual position (mm)','0.0',10)
        tk.Button(b2,text='MOVE',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.manual_motor_move).pack(fill=tk.X,pady=2)
        tk.Button(b2,text='START SCAN',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.start_motor_scan).pack(fill=tk.X,pady=2)
        self.motor_stop_button=tk.Button(b2,text='STOP',bg=C['red'],fg=C['white'],state=tk.DISABLED,font=('맑은 고딕',8,'bold'),command=self.stop_motor_scan); self.motor_stop_button.pack(fill=tk.X,pady=2)
        self.motor_save_button=tk.Button(b2,text='SAVE SCAN CSV',bg=C['green2'],fg=C['white'],state=tk.DISABLED,font=('맑은 고딕',8,'bold'),command=self.save_motor_scan_csv); self.motor_save_button.pack(fill=tk.X,pady=2)
        self.motor_scan_status=tk.Label(b2,text='Scan idle',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w',wraplength=285,padx=5,pady=5); self.motor_scan_status.pack(fill=tk.X,pady=3)
        tk.Label(b2,text='N = floor(|End−Start|/Step)+1\n마지막 위치가 End와 다르면 End를 한 번 더 추가',bg=C['green_pale'],fg=C['green'],font=('Consolas',7),justify='left',anchor='w',padx=5,pady=5).pack(fill=tk.X)
        self.motor_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.motor_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.draw_motor_scan_plot()

    def _build_absorption_tab(self,C):
        tab,left,right=self._tab_split('Absorption','Dark / substrate reference → transmittance → absorbance')
        b=self._box(left,'REFERENCE ACQUISITION')
        tk.Label(b,text='권장 순서\n1) Dark: shutter CLOSED\n2) Glass substrate: blank substrate + illumination\n3) Sample: sample + illumination',bg=C['yellow_light'],fg=C['black'],font=('맑은 고딕',8),justify='left',anchor='w',padx=6,pady=6).pack(fill=tk.X,pady=(0,5))
        tk.Button(b,text='CAPTURE DARK',bg=C['gray900'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.capture_abs_dark).pack(fill=tk.X,pady=2)
        tk.Button(b,text='CAPTURE GLASS REFERENCE',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.capture_abs_reference).pack(fill=tk.X,pady=2)
        tk.Button(b,text='CAPTURE SAMPLE',bg=C['yellow'],fg=C['black'],font=('맑은 고딕',8,'bold'),command=self.capture_abs_sample).pack(fill=tk.X,pady=2)
        self.abs_dark_status=tk.Label(b,text='Dark: --',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w'); self.abs_dark_status.pack(fill=tk.X,pady=2)
        self.abs_ref_status=tk.Label(b,text='Glass: --',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w'); self.abs_ref_status.pack(fill=tk.X,pady=2)
        self.abs_sample_status=tk.Label(b,text='Sample: --',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w'); self.abs_sample_status.pack(fill=tk.X,pady=2)
        b2=self._box(left,'ABSORBANCE SETTINGS')
        self.abs_reference_name=tk.StringVar(value='Glass substrate')
        ttk.Combobox(b2,textvariable=self.abs_reference_name,values=['Glass substrate','Air / open beam'],state='readonly',style='Lab.TCombobox').pack(fill=tk.X,pady=2)
        self.abs_smoothing=self._entry(b2,'Smoothing points','1',10)
        tk.Label(b2,text='T(λ) = (Sample − Dark) / (Glass − Dark)\nA(λ) = −log10[T(λ)]',bg=C['green_pale'],fg=C['green'],font=('Consolas',8),justify='left',anchor='w',padx=6,pady=6).pack(fill=tk.X,pady=(5,0))
        self.abs_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.abs_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.abs_dark=self.abs_ref=self.abs_sample=None; self.abs_wavelength=None
        self.draw_absorption_plot()

    def _build_vsl_ses_tab(self,C):
        tab,left,right=self._tab_split('VSL / SES','Slit / blade scan → Net Gain G and Optical Loss α')
        b=self._box(left,'SCAN PARAMETERS')
        self._entry(b,'Slit size (µm)','30',10,'vsl_slit_entry')
        self._entry(b,'Step size (µm)','100',10,'vsl_step_entry')
        self._entry(b,'Start position (µm)','0',10,'vsl_start_entry')
        self._entry(b,'End position (µm)','1000',10,'vsl_end_entry')
        self._entry(b,'Integration (s)','0.1',10,'vsl_int_entry')
        tk.Button(b,text='ADD CURRENT SPECTRUM',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.add_vsl_point).pack(fill=tk.X,pady=3)
        tk.Button(b,text='CLEAR POINTS',bg=C['gray700'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.clear_vsl_points).pack(fill=tk.X,pady=2)
        self.vsl_points=[]
        self.vsl_result_label=tk.Label(b,text='G = -- cm⁻¹\nα = -- cm⁻¹',bg=C['green_pale'],fg=C['green'],font=('Consolas',10,'bold'),justify='left',anchor='w',padx=6,pady=7); self.vsl_result_label.pack(fill=tk.X,pady=5)
        tk.Label(b,text='VSL: I(L) ≈ I₀[exp(G·L)−1]\nSES: I(x) = I₀ exp(−αx)',bg=C['yellow_light'],fg=C['black'],font=('Consolas',8),justify='left',anchor='w',padx=6,pady=6).pack(fill=tk.X)
        self.vsl_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.vsl_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.draw_vsl_plot()

    def _build_fourier_tab(self,C):
        tab,left,right=self._tab_split('Fourier / k-space','SOLLAB CMOS preview → Fourier plane calibration → kx / ky')
        b=self._box(left,'FOURIER SETUP')
        setup=[('Wavelength (nm)','532'),('Objective','40× Nikon'),('Objective NA','0.65'),('Tube / Fourier lens (mm)','200'),('CMOS pixel pitch (µm)','3.45'),('Image center X (px)','512'),('Image center Y (px)','128'),('Magnification','1.0')]
        self.fourier_entries={}
        for lab,default in setup:
            e=self._entry(b,lab,default,10); self.fourier_entries[lab]=e
        tk.Label(b,text='셋업 체크\n• SOLLAB CMOS로 real-space / Fourier-plane spot 위치 확인\n• CCD 축 방향과 CMOS x/y 방향을 기록\n• 중심점(cx,cy)을 지정한 뒤 k-space로 변환',bg=C['green_pale'],fg=C['green'],font=('맑은 고딕',8),justify='left',anchor='w',padx=6,pady=6).pack(fill=tk.X,pady=(5,3))
        tk.Button(b,text='LOAD CMOS IMAGE',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.load_fourier_image).pack(fill=tk.X,pady=2)
        tk.Button(b,text='CALCULATE k-SPACE',bg=C['green2'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.calculate_fourier).pack(fill=tk.X,pady=2)
        self.fourier_status=tk.Label(b,text='Image: --',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w',wraplength=285,padx=5,pady=5); self.fourier_status.pack(fill=tk.X,pady=3)
        self.fourier_image=None; self.fourier_array=None
        left2=self._box(left,'AXIS / CALIBRATION')
        self._entry(left2,'CCD x direction','+x',10)
        self._entry(left2,'CCD y direction','+y',10)
        tk.Label(left2,text='오른쪽에는 (1) CMOS image, (2) log|FFT| / kx-ky map을 함께 표시하도록 구성',bg=C['yellow_light'],fg=C['black'],font=('맑은 고딕',8),justify='left',anchor='w',padx=5,pady=5).pack(fill=tk.X)
        self.fourier_left_canvas=tk.Canvas(right,bg=C['black'],highlightthickness=1,highlightbackground=C['gray400']); self.fourier_left_canvas.pack(side=tk.LEFT,fill=tk.BOTH,expand=True,padx=4,pady=4)
        self.fourier_k_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.fourier_k_canvas.pack(side=tk.RIGHT,fill=tk.BOTH,expand=True,padx=4,pady=4)
        self.draw_fourier_placeholder()

    def _build_beam_tab(self,C):
        tab,left,right=self._tab_split('Beam Profiler','FWHM / 1/e² / fitted area → selected area → energy density')
        b=self._box(left,'AREA METHOD')
        self.beam_tab_choice=tk.StringVar(value='1/e²')
        ttk.Combobox(b,textvariable=self.beam_tab_choice,values=['FWHM','1/e²','Encircled / fitted'],state='readonly',style='Lab.TCombobox').pack(fill=tk.X,pady=2)
        self.beam_area_entries={}
        for method in ['FWHM','1/e²','Encircled / fitted']:
            self.beam_area_entries[method]=self._entry(b,f'{method} area (mm²)','',10)
        tk.Button(b,text='APPLY TO GLOBAL ENERGY DENSITY',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.apply_beam_area_choice).pack(fill=tk.X,pady=3)
        self.beam_method_values={m:np.nan for m in ['FWHM','1/e²','Encircled / fitted']}
        self.beam_area_result=tk.Label(b,text='Selected area: -- mm²\nEnergy density: -- J/cm²',bg=C['green_pale'],fg=C['green'],font=('Consolas',9,'bold'),justify='left',anchor='w',padx=6,pady=7); self.beam_area_result.pack(fill=tk.X,pady=4)
        b2=self._box(left,'LIVE LINK')
        tk.Label(b2,text='Shared state: beam_profiler_live.json\nPower: global power meter\nPulse energy = P / f\nDensity = pulse energy / selected area',bg=C['white'],fg=C['gray700'],font=('Consolas',8),justify='left',anchor='w',padx=6,pady=6).pack(fill=tk.X)
        self.beam_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.beam_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.draw_beam_placeholder()

    def _build_stability_tab(self,C):
        tab,left,right=self._tab_split('Photostability','PL / ASE vs time • degradation / drift')
        b=self._box(left,'STABILITY SETTINGS')
        self._entry(b,'Total time (min)','30',10,'stability_duration_entry')
        self._entry(b,'Interval (s)','10',10,'stability_interval_entry')
        self._entry(b,'Exposure (s)','0.02',10,'stability_exposure_entry')
        self._entry(b,'Wavelength center (nm)','520',10,'stability_wave_entry')
        self.stability_metric=tk.StringVar(value='Peak intensity')
        ttk.Combobox(b,textvariable=self.stability_metric,values=['Peak intensity','Integrated intensity','Power (mW)','Energy density (J/cm²)'],state='readonly',style='Lab.TCombobox').pack(fill=tk.X,pady=3)
        tk.Button(b,text='START STABILITY',bg=C['green'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.start_stability).pack(fill=tk.X,pady=2)
        self.stability_stop_button=tk.Button(b,text='STOP',bg=C['red'],fg=C['white'],state=tk.DISABLED,font=('맑은 고딕',8,'bold'),command=self.stop_stability); self.stability_stop_button.pack(fill=tk.X,pady=2)
        tk.Button(b,text='SAVE STABILITY CSV',bg=C['green2'],fg=C['white'],font=('맑은 고딕',8,'bold'),command=self.save_stability_csv).pack(fill=tk.X,pady=2)
        self.stability_status=tk.Label(b,text='Idle',bg=C['gray100'],fg=C['gray700'],font=('Consolas',8),anchor='w',wraplength=285,padx=5,pady=5); self.stability_status.pack(fill=tk.X,pady=3)
        tk.Label(b,text='권장 변수: total duration, sampling interval, exposure, wavelength, metric.\n필요하면 later: pump duty cycle / neutral density / temperature도 metadata로 추가.',bg=C['yellow_light'],fg=C['black'],font=('맑은 고딕',8),justify='left',anchor='w',padx=5,pady=5).pack(fill=tk.X)
        self.stability_running=False; self.stability_stop_event=threading.Event(); self.stability_results=[]
        self.stability_canvas=tk.Canvas(right,bg=C['white'],highlightthickness=1,highlightbackground=C['gray400']); self.stability_canvas.pack(fill=tk.BOTH,expand=True,padx=5,pady=5)
        self.draw_stability_plot()

    def _make_module_tab(self,title,description,relative_path,button_text):
        tab=tk.Frame(self.main_notebook,bg=self.COLORS['gray100']); self.main_notebook.add(tab,text=f'  {title}  ')
        box=tk.LabelFrame(tab,text=f' {title.upper()} ',bg=self.COLORS['white'],fg=self.COLORS['green'],font=('맑은 고딕',10,'bold'),bd=2,relief=tk.GROOVE,padx=14,pady=14); box.pack(fill=tk.X,padx=12,pady=12)
        tk.Label(box,text=description,bg=self.COLORS['green_pale'],fg=self.COLORS['black'],font=('맑은 고딕',10),anchor='w',justify='left',padx=10,pady=10).pack(fill=tk.X,pady=(0,8))
        tk.Label(box,text=f'Module: {relative_path}',bg=self.COLORS['white'],fg=self.COLORS['gray700'],font=('Consolas',9),anchor='w').pack(fill=tk.X,padx=4,pady=4)
        tk.Button(box,text=button_text,bg=self.COLORS['green'],fg=self.COLORS['white'],font=('맑은 고딕',10,'bold'),command=lambda p=relative_path:self.open_external_module(p)).pack(anchor='w',padx=4,pady=8)

    def _adapt_header(self):
        try:
            width=self.window.winfo_width()
            self.header_info.config(font=('맑은 고딕',7 if width<1250 else 8),wraplength=max(260,width//3))
        except Exception: pass

    def _set_motor_hw_status(self,ok,text=None):
        if hasattr(self,'motor_hw_button'):
            self.motor_hw_button.config(text=text or ('CONNECTED' if ok else 'NOT CONNECTED'),bg=self.COLORS['green'] if ok else self.COLORS['red'],fg=self.COLORS['white'])

    def toggle_live_measurement(self):
        if self.is_live:self.shutter_off()
        else:self.shutter_on()

    def on_x_mode_changed(self):
        auto=self.auto_scale_var.get(); state='disabled' if auto else 'normal'
        for w in (self.xmin_entry,self.xmax_entry): w.config(state=state)
        if auto:
            self.x_range_status.config(text='Auto: spectral peak ±100 nm',bg=self.COLORS['green_light'],fg=self.COLORS['green'])
        else:
            self.x_range_status.config(text='Manual X range',bg=self.COLORS['yellow_light'],fg=self.COLORS['gray900'])
        self.redraw_current()

    def _data_x_limits(self):
        if self.latest_wavelength is None:return None
        x=np.asarray(self.latest_wavelength,dtype=float); x=x[np.isfinite(x)]
        return (float(np.min(x)),float(np.max(x))) if len(x)>1 else None

    def _set_manual_x_entries(self,xmin,xmax):
        self.xmin_entry.config(state='normal'); self.xmax_entry.config(state='normal')
        self.xmin_entry.delete(0,tk.END); self.xmax_entry.delete(0,tk.END); self.xmin_entry.insert(0,f'{xmin:.1f}'); self.xmax_entry.insert(0,f'{xmax:.1f}')
        if self.auto_scale_var.get(): self.xmin_entry.config(state='disabled'); self.xmax_entry.config(state='disabled')

    def apply_manual_x_range(self):
        try:xmin=float(self.xmin_entry.get()); xmax=float(self.xmax_entry.get())
        except Exception: messagebox.showerror('X축 범위','X min / X max를 숫자로 입력하세요.'); return
        if xmax<=xmin: messagebox.showerror('X축 범위','X max는 X min보다 커야 합니다.'); return
        self.auto_scale_var.set(False); self.on_x_mode_changed(); self._set_manual_x_entries(xmin, xmax); self.redraw_current()

    def _set_global_beam_area(self, area_mm2):
        if np.isfinite(area_mm2) and area_mm2>0:
            self.beam_area_mm2=float(area_mm2); self.beam_area_cm2=self.beam_area_mm2*0.01

    def apply_beam_area_choice(self):
        if hasattr(self,'beam_area_entries'):
            for method,entry in self.beam_area_entries.items():
                raw=entry.get().strip()
                if raw:
                    try:self.beam_method_values[method]=float(raw)
                    except ValueError:pass
        choice=self.beam_tab_choice.get() if hasattr(self,'beam_tab_choice') else self.beam_area_choice.get()
        val=self.beam_method_values.get(choice,np.nan)
        if not np.isfinite(val) or val<=0:
            messagebox.showwarning('Beam area','선택한 면적값(mm²)을 입력하세요.')
            return
        self.beam_area_choice.set(choice)
        self._set_global_beam_area(val); self.update_energy_density(self.latest_power_mw); self.draw_beam_placeholder()

    def _get_selected_beam_area(self):
        choice=self.beam_area_choice.get() if hasattr(self,'beam_area_choice') else '1/e²'
        return self.beam_method_values.get(choice,np.nan)

    def _add_point(self,points,canvas,draw):
        if self.latest_spectrum is None:
            messagebox.showwarning('데이터 없음','먼저 LIVE spectrum을 받아 주세요.'); return
        draw()

    def add_threshold_point(self):
        if self.latest_spectrum is None:return messagebox.showwarning('데이터 없음','현재 spectrum이 없습니다.')
        try:drive=float(self.threshold_vars['drive'].get())
        except: drive=float(len(self.threshold_points))
        peak=float(np.max(self.latest_spectrum)); integ=float(np.sum(self.latest_spectrum)); self.threshold_points.append((drive,peak,integ)); self.threshold_status.config(text=f'Points: {len(self.threshold_points)}'); self.draw_threshold_plot()
    def clear_threshold_points(self): self.threshold_points=[]; self.threshold_status.config(text='Points: 0'); self.draw_threshold_plot()
    def draw_threshold_plot(self): self._plot_xy(self.threshold_canvas,getattr(self,'threshold_points',[]),'Drive / Pump','Intensity (a.u.)','Threshold data')

    def add_vsl_point(self):
        if self.latest_spectrum is None:return messagebox.showwarning('데이터 없음','현재 spectrum이 없습니다.')
        try: pos=float(self.vsl_start_entry.get()) + len(self.vsl_points)*float(self.vsl_step_entry.get())
        except: pos=float(len(self.vsl_points))
        intensity=float(np.max(self.latest_spectrum)); self.vsl_points.append((pos,intensity)); self._update_vsl_results(); self.draw_vsl_plot()
    def clear_vsl_points(self): self.vsl_points=[]; self._update_vsl_results(); self.draw_vsl_plot()
    def _update_vsl_results(self):
        if len(self.vsl_points)<2:
            self.vsl_result_label.config(text='G = -- cm⁻¹\nα = -- cm⁻¹'); return
        x=np.array([p[0] for p in self.vsl_points],float)/1e4 # µm → cm
        I=np.maximum(np.array([p[1] for p in self.vsl_points],float),1e-12)
        # SES alpha: ln(I) = ln(I0) - alpha*x
        slope=np.polyfit(x,np.log(I),1)[0]; alpha=max(0.0,-slope)
        # VSL gain fit: I(L)=A[exp(G L)-1]. For each candidate G, solve the
        # optimal scale A analytically and choose the minimum least-squares error.
        span=max(float(x.max()-x.min()),1e-9)
        gmax=20.0/span
        candidates=np.linspace(0.0,gmax,400)
        best=(np.inf,0.0)
        for Gc in candidates:
            basis=np.expm1(np.clip(Gc*x,-700,700))
            den=float(np.dot(basis,basis))
            if den<=0:continue
            A=float(np.dot(I,basis)/den); err=float(np.mean((I-A*basis)**2))
            if err<best[0]:best=(err,Gc)
        G=max(0.0,best[1])
        self.vsl_G=G; self.vsl_alpha=alpha; self.vsl_result_label.config(text=f'G = {G:.4g} cm⁻¹\nα = {alpha:.4g} cm⁻¹\nPoints = {len(self.vsl_points)}')
    def draw_vsl_plot(self): self._plot_xy(self.vsl_canvas,getattr(self,'vsl_points',[]),'Slit / blade position (µm)','Peak intensity (a.u.)',f'VSL / SES  G={getattr(self,"vsl_G",np.nan):.3g}  α={getattr(self,"vsl_alpha",np.nan):.3g}')

    def _plot_xy(self,canvas,points,xlabel,ylabel,title):
        canvas.delete('all'); W=max(canvas.winfo_width(),650); H=max(canvas.winfo_height(),430); pl,pr,pt,pb=65,20,28,48; gw,gh=W-pl-pr,H-pt-pb
        for i in range(11):
            f=i/10; xx=pl+f*gw; yy=pt+f*gh; canvas.create_line(xx,pt,xx,H-pb,fill=self.COLORS['grid']); canvas.create_line(pl,yy,W-pr,yy,fill=self.COLORS['grid']); canvas.create_text(xx,H-pb+13,text=str(i*10),fill=self.COLORS['gray700'],font=('Consolas',7),anchor='n')
        if points:
            x=np.array([p[0] for p in points],float); y=np.array([p[1] for p in points],float); xmin,xmax=float(x.min()),float(x.max()); ymin,ymax=float(y.min()),float(y.max());
            if xmax<=xmin:xmax=xmin+1
            if ymax<=ymin:ymax=ymin+1
            ymin=max(0,ymin-.05*(ymax-ymin)); ymax=ymax+.1*(ymax-ymin)
            pts=[(pl+(a-xmin)/(xmax-xmin)*gw,H-pb-(b-ymin)/(ymax-ymin)*gh) for a,b in zip(x,y)]
            for a,b in zip(pts[:-1],pts[1:]):canvas.create_line(a[0],a[1],b[0],b[1],fill=self.COLORS['black'],width=2)
            for px,py in pts:canvas.create_oval(px-3,py-3,px+3,py+3,fill=self.COLORS['red'],outline=self.COLORS['black'])
        canvas.create_line(pl,pt,pl,H-pb,fill=self.COLORS['black'],width=2); canvas.create_line(pl,H-pb,W-pr,H-pb,fill=self.COLORS['black'],width=2)
        canvas.create_text(W/2,H-15,text=xlabel,fill=self.COLORS['black'],font=('맑은 고딕',8,'bold')); canvas.create_text(20,H/2,text=ylabel,fill=self.COLORS['black'],font=('맑은 고딕',8,'bold'),angle=90); canvas.create_text(W/2,12,text=title,fill=self.COLORS['green'],font=('맑은 고딕',9,'bold'))

    def capture_abs_dark(self):
        try:
            self.send_shutter_cmd('dis'); self.update_shutter_buttons(False); s=self.acquire_single_spectrum()
            if s is None: raise RuntimeError('CCD acquisition failed')
            self.abs_dark=s.copy(); self.abs_wavelength=self.get_wavelength_axis().copy(); self.abs_dark_status.config(text='Dark: captured') ; self.draw_absorption_plot()
        except Exception as e: messagebox.showerror('Dark reference',str(e))
    def capture_abs_reference(self):
        if self.abs_dark is None:return messagebox.showwarning('Reference','먼저 Dark reference를 찍으세요.')
        if not self.shutter or not self.shutter.is_open:return messagebox.showwarning('Shutter','Glass reference를 찍기 전에 SC10을 OPEN하세요.')
        s=self.acquire_single_spectrum()
        if s is None:return
        self.abs_ref=s.copy(); self.abs_ref_status.config(text='Glass: captured'); self.draw_absorption_plot()
    def capture_abs_sample(self):
        if self.abs_dark is None or self.abs_ref is None:return messagebox.showwarning('Reference','Dark와 Glass reference를 먼저 찍으세요.')
        if not self.shutter or not self.shutter.is_open:return messagebox.showwarning('Shutter','Sample measurement 전에 SC10을 OPEN하세요.')
        s=self.acquire_single_spectrum()
        if s is None:return
        self.abs_sample=s.copy(); self.abs_sample_status.config(text='Sample: captured'); self.draw_absorption_plot()
    def draw_absorption_plot(self):
        c=getattr(self,'abs_canvas',None)
        if c is None:return
        c.delete('all'); W=max(c.winfo_width(),700); H=max(c.winfo_height(),450); pl,pr,pt,pb=65,20,28,48; gw,gh=W-pl-pr,H-pt-pb
        for i in range(11):
            f=i/10; xx=pl+f*gw; yy=pt+f*gh; c.create_line(xx,pt,xx,H-pb,fill=self.COLORS['grid']); c.create_line(pl,yy,W-pr,yy,fill=self.COLORS['grid'])
        if getattr(self,'abs_sample',None) is not None and self.abs_ref is not None and self.abs_dark is not None:
            d=np.asarray(self.abs_dark,float); r=np.asarray(self.abs_ref,float); s=np.asarray(self.abs_sample,float); T=(s-d)/(r-d+1e-12); A=-np.log10(np.clip(T,1e-12,None)); x=np.asarray(self.abs_wavelength,float); mask=np.isfinite(x)&np.isfinite(A); x=x[mask]; A=A[mask]
            if len(x)>1:
                xmin,xmax=x.min(),x.max(); ymin,ymax=np.nanmin(A),np.nanmax(A); ymax=max(ymax,ymin+1e-6); pts=[(pl+(a-xmin)/(xmax-xmin)*gw,H-pb-(b-ymin)/(ymax-ymin)*gh) for a,b in zip(x,A)];
                for a,b in zip(pts[:-1],pts[1:]):c.create_line(a[0],a[1],b[0],b[1],fill=self.COLORS['green'],width=2)
                c.create_text(W/2,12,text='Absorbance A(λ) = −log10[(Sample−Dark)/(Reference−Dark)]',fill=self.COLORS['green'],font=('맑은 고딕',9,'bold'))
        else:c.create_text(W/2,H/2,text='Capture Dark → Glass Reference → Sample',fill=self.COLORS['gray600'],font=('Consolas',12,'bold'))
        c.create_line(pl,pt,pl,H-pb,fill=self.COLORS['black'],width=2); c.create_line(pl,H-pb,W-pr,H-pb,fill=self.COLORS['black'],width=2); c.create_text(W/2,H-15,text='Wavelength (nm)',font=('맑은 고딕',8,'bold')); c.create_text(20,H/2,text='Absorbance',angle=90,font=('맑은 고딕',8,'bold'))

    def load_fourier_image(self):
        if not HAS_PIL:return messagebox.showerror('Fourier','Pillow(PIL)가 설치되어 있지 않습니다.')
        path=filedialog.askopenfilename(filetypes=[('Image','*.png *.jpg *.jpeg *.bmp *.tif *.tiff')])
        if not path:return
        try:
            im=Image.open(path).convert('L'); self.fourier_array=np.asarray(im,float); self.fourier_status.config(text=f'Image: {im.width}×{im.height}'); self.draw_fourier_image(self.fourier_array)
        except Exception as e:messagebox.showerror('Fourier image',str(e))
    def draw_fourier_placeholder(self):
        self.fourier_left_canvas.delete('all'); self.fourier_left_canvas.create_text(250,180,text='SOLLAB CMOS image',fill='white',font=('Consolas',12,'bold')); self.fourier_k_canvas.delete('all'); self.fourier_k_canvas.create_text(250,180,text='log |FFT|  /  kx–ky map',fill=self.COLORS['gray600'],font=('Consolas',12,'bold'))
    def draw_fourier_image(self,arr):
        if not HAS_PIL:return
        c=self.fourier_left_canvas; c.delete('all'); W=max(c.winfo_width(),350); H=max(c.winfo_height(),350); im=Image.fromarray(np.uint8(255*(arr-arr.min())/(np.ptp(arr)+1e-12))); im.thumbnail((W-10,H-10)); self.fourier_photo=ImageTk.PhotoImage(im); c.create_image(W/2,H/2,image=self.fourier_photo)
    def calculate_fourier(self):
        if self.fourier_array is None:return messagebox.showwarning('Fourier','먼저 CMOS image를 불러오세요.')
        try:
            wl=float(self.fourier_entries['Wavelength (nm)'].get())*1e-9; pitch=float(self.fourier_entries['CMOS pixel pitch (µm)'].get())*1e-6; cx=float(self.fourier_entries['Image center X (px)'].get()); cy=float(self.fourier_entries['Image center Y (px)'].get()); f=float(self.fourier_entries['Tube / Fourier lens (mm)'].get())*1e-3
        except Exception as e:return messagebox.showerror('Fourier settings',str(e))
        a=self.fourier_array.copy();
        # Re-center the measured Fourier spot around the user-defined optical axis.
        cx_i=int(round(cx)); cy_i=int(round(cy)); cy_i=max(0,min(a.shape[0]-1,cy_i)); cx_i=max(0,min(a.shape[1]-1,cx_i))
        shifted=np.roll(a,a.shape[0]//2-cy_i,axis=0); shifted=np.roll(shifted,a.shape[1]//2-cx_i,axis=1)
        F=np.fft.fftshift(np.fft.fft2(shifted-shifted.mean())); mag=np.log1p(np.abs(F)); self.fourier_fft=mag
        ny,nx=a.shape; fx=np.fft.fftshift(np.fft.fftfreq(nx,d=pitch)); fy=np.fft.fftshift(np.fft.fftfreq(ny,d=pitch))
        # For a Fourier-plane camera: x_F = f * lambda * f_x,
        # so k_parallel = 2*pi*f_x. Report kx/ky in rad/m.
        kx=2*np.pi*fx; ky=2*np.pi*fy
        self.fourier_kx=kx; self.fourier_ky=ky; self.fourier_focal_length=f
        self.draw_fourier_kspace(mag,kx,ky)
        self.fourier_status.config(text=f'FFT ready | kx {kx.min():.2g}…{kx.max():.2g} rad/m | ky {ky.min():.2g}…{ky.max():.2g} rad/m')
    def draw_fourier_kspace(self,mag,kx,ky):
        if not HAS_PIL:return
        c=self.fourier_k_canvas; c.delete('all'); W=max(c.winfo_width(),350); H=max(c.winfo_height(),350); m=mag-mag.min(); im=Image.fromarray(np.uint8(255*m/(np.ptp(m)+1e-12))); im.thumbnail((W-50,H-50)); self.fourier_k_photo=ImageTk.PhotoImage(im); c.create_image(W/2,H/2,image=self.fourier_k_photo); c.create_text(W/2,H-10,text='kx / ky  (FFT coordinate; calibrate center & pixel pitch)',fill=self.COLORS['black'],font=('Consolas',8,'bold'))

    def draw_beam_placeholder(self):
        c=getattr(self,'beam_canvas',None)
        if c is None:return
        c.delete('all'); W=max(c.winfo_width(),650); H=max(c.winfo_height(),430); c.create_text(W/2,40,text='Beam profile summary',fill=self.COLORS['green'],font=('맑은 고딕',11,'bold'))
        vals=[('FWHM',self.beam_method_values.get('FWHM',np.nan)),('1/e²',self.beam_method_values.get('1/e²',np.nan)),('Encircled / fitted',self.beam_method_values.get('Encircled / fitted',np.nan))]
        y=100
        for label,val in vals:
            txt=f'{label:20s} {val:.5g} mm²' if np.isfinite(val) else f'{label:20s} --'
            c.create_text(40,y,text=txt,anchor='w',fill=self.COLORS['black'],font=('Consolas',10,'bold')); y+=32
        area=self._get_selected_beam_area(); dens=self.energy_density_j_cm2
        self.beam_area_result.config(text=f'Selected area: {area:.5g} mm²\nEnergy density: {dens:.5g} J/cm²' if np.isfinite(area) and np.isfinite(dens) else 'Selected area: -- mm²\nEnergy density: -- J/cm²')

    def start_stability(self):
        if self.stability_running:return
        if not self.camera_initialized:return messagebox.showwarning('CCD','Andor CCD를 먼저 연결하세요.')
        if not self.shutter or not self.shutter.is_open:return messagebox.showwarning('SC10','Photostability 측정 전에 SC10을 OPEN하세요.')
        try:
            duration=float(self.stability_duration_entry.get())*60; interval=max(.2,float(self.stability_interval_entry.get()))
            stab_exp=float(self.stability_exposure_entry.get()); stab_wave=float(self.stability_wave_entry.get())
        except:return messagebox.showerror('Stability','시간/간격/노출/파장 값을 확인하세요.')
        # Use the stability tab's acquisition settings for the run.
        self.exp_entry.delete(0,tk.END); self.exp_entry.insert(0,str(stab_exp)); self.apply_ccd_exposure(True)
        self.wave_entry.delete(0,tk.END); self.wave_entry.insert(0,str(stab_wave))
        if self.shamrock:
            try:self.set_wavelength()
            except Exception:pass
        self.stability_results=[]; self.stability_running=True; self.stability_stop_event.clear(); self.stability_stop_button.config(state=tk.NORMAL); self.stability_status.config(text='Running...')
        threading.Thread(target=self._stability_loop,args=(duration,interval),daemon=True).start()
    def _stability_loop(self,duration,interval):
        t0=time.time()
        try:
            while not self.stability_stop_event.is_set() and time.time()-t0<=duration:
                s=self.acquire_single_spectrum()
                if s is None:break
                elapsed=time.time()-t0; peak=float(np.max(s)); integ=float(np.sum(s)); power=self.get_power_mw(); self.update_energy_density(power)
                metric=self.stability_metric.get(); val={'Peak intensity':peak,'Integrated intensity':integ,'Power (mW)':power,'Energy density (J/cm²)':self.energy_density_j_cm2}.get(metric,peak)
                self.stability_results.append((elapsed,float(val) if np.isfinite(val) else np.nan)); self.window.after(0,self.draw_stability_plot); self.window.after(0,lambda n=len(self.stability_results):self.stability_status.config(text=f'Running: {n} points'))
                time.sleep(interval)
        finally:
            self.stability_running=False; self.window.after(0,lambda:self.stability_stop_button.config(state=tk.DISABLED)); self.window.after(0,lambda:self.stability_status.config(text=f'Finished: {len(self.stability_results)} points'))
    def stop_stability(self): self.stability_stop_event.set(); self.stability_status.config(text='Stopping...')
    def draw_stability_plot(self): self._plot_xy(self.stability_canvas,getattr(self,'stability_results',[]),'Time (s)','Selected metric','Photostability')
    def save_stability_csv(self):
        if not getattr(self,'stability_results',[]):return messagebox.showwarning('Stability','저장할 데이터가 없습니다.')
        path=filedialog.asksaveasfilename(defaultextension='.csv',initialfile='Photostability.csv',filetypes=[('CSV','*.csv')]);
        if not path:return
        with open(path,'w',encoding='utf-8-sig') as f:
            f.write('Time_s,Value\n'); [f.write(f'{x:.6f},{y:.8g}\n') for x,y in self.stability_results]
        self.set_status('Photostability CSV 저장 완료',self.COLORS['green'])

    def open_external_module(self, relative_path):
        """Launch a project module using the same Python environment."""
        target_path = os.path.abspath(
            os.path.join(self.base_dir, relative_path)
        )

        if not os.path.isfile(target_path):
            messagebox.showerror(
                "Module not found",
                f"Python module을 찾을 수 없습니다.\n\n{target_path}",
            )
            return

        try:
            env = os.environ.copy()
            old_pythonpath = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                self.base_dir
                if not old_pythonpath
                else self.base_dir + os.pathsep + old_pythonpath
            )

            subprocess.Popen(
                [self.current_python, target_path],
                cwd=self.base_dir,
                env=env,
                shell=False,
            )
        except Exception as e:
            messagebox.showerror(
                "실행 오류",
                f"모듈 실행 중 오류가 발생했습니다.\n\n{e}",
            )

    def set_hw_status(self, key, ok, text=None):
        label = text or ("CONNECTED" if ok else "NOT CONNECTED")

        if key in getattr(self, "hw_buttons", {}):
            self.hw_buttons[key].config(
                text=label,
                bg=self.COLORS["green"] if ok else self.COLORS["red"],
                fg="white",
            )

        if key == "motor":
            self._set_motor_hw_status(ok, label)
    def set_status(self,text,color='#1565C0'): self.window.after(0,lambda:self.status_label.config(text=f'상태: {text}',fg=color))
    def refresh_com_ports(self):
        ports=[p.device for p in list_ports.comports()]; cur=self.com_var.get().strip(); self.com_combo['values']=ports
        if cur in ports: self.com_var.set(cur)
        elif ports: self.com_var.set(ports[0])


    def refresh_motor_ports(self):
        """Kinesis는 일반 COM 선택 방식이 아니라 USB/Kinesis 장치 검색으로 연결합니다."""
        if hasattr(self, "motor_status_label") and not self.motor_initialized:
            self.motor_status_label.config(
                text="Motor: Kinesis device search",
                fg="#546E7A"
            )

    def connect_motor(self):
        """Thorlabs BSC201 (S/N 40368774) + DRV250 전용 연결."""
        if self.motor is not None:
            try:
                self.motor.stop(immediate=True)
            except Exception:
                pass
            try:
                self.motor.close()
            except Exception:
                pass
            self.motor = None
            self.motor_initialized = False

        if not HAS_THORLABS:
            self.motor_status_label.config(
                text="Motor: pylablib missing",
                fg="#C62828"
            )
            messagebox.showerror(
                "Motor 연결 오류",
                "pylablib의 Thorlabs Kinesis 지원이 설치되어 있지 않습니다."
            )
            return False

        try:
            devices = Thorlabs.list_kinesis_devices()
            if not devices:
                raise RuntimeError("연결된 Kinesis 장치를 찾지 못했습니다.")

            expected = str(self.MOTOR_SERIAL_EXPECTED)
            matching = [d for d in devices if str(d[0]) == expected]
            if not matching:
                found = [str(d[0]) for d in devices]
                raise RuntimeError(
                    f"BSC201 S/N {expected}를 찾지 못했습니다. 발견된 S/N={found}"
                )

            serial_no = matching[0][0]
            self.motor_serial = str(serial_no)

            self.motor = Thorlabs.KinesisMotor(
                serial_no,
                scale=self.MOTOR_SCALE,
                default_channel=self.MOTOR_CHANNEL
            )

            self.motor.setup_velocity(
                max_velocity=self.MOTOR_DEFAULT_SPEED_MM_S,
                acceleration=self.MOTOR_DEFAULT_ACCEL_MM_S2
            )

            try:
                stage_name = self.motor.get_stage()
            except Exception:
                stage_name = None

            pos = float(self.motor.get_position())
            print(
                f"🟢 Motor 연결 성공 | Controller={self.MOTOR_CONTROLLER_MODEL} | "
                f"S/N={self.motor_serial} | Stage={stage_name} | "
                f"Position={pos:.6f} mm"
            )
            print(
                f"   DRV250 scale = {self.MOTOR_STEPS_PER_MM:.0f} microsteps/mm | "
                f"Velocity DU/mm/s = {self.MOTOR_VELOCITY_UNITS_PER_MM_S:.0f} | "
                f"Accel DU/mm² = {self.MOTOR_ACCEL_UNITS_PER_MM_S2:.0f}"
            )

            self.motor_initialized = True
            self.motor_status_label.config(
                text=f"Motor: Connected ({self.motor_serial})",
                fg="#00664B"
            )
            self.set_hw_status("motor", True, "CONNECTED")
            self.motor_scan_status.config(
                text=f"BSC201 + DRV250 ready | position={pos:.4f} mm"
            )
            return True

        except Exception as e:
            print(f"❌ Motor 연결 실패: {e}")
            self.motor = None
            self.motor_serial = None
            self.motor_initialized = False
            self.motor_status_label.config(
                text="Motor: Not connected",
                fg="#C62828"
            )
            self.set_hw_status("motor", False, "NOT CONNECTED")
            messagebox.showerror(
                "Motor 연결 오류",
                str(e)
            )
            return False

    def move_motor_position(self, position_mm, speed=None, acceleration=None):
        if not self.motor_initialized or self.motor is None:
            raise RuntimeError("Thorlabs BSC201/DRV250가 연결되어 있지 않습니다.")

        if not (0.0 <= float(position_mm) <= self.MOTOR_TRAVEL_MM):
            raise ValueError(
                f"DRV250 commanded position은 0~{self.MOTOR_TRAVEL_MM:.1f} mm 범위여야 합니다."
            )

        if speed is not None or acceleration is not None:
            self.motor.setup_velocity(
                max_velocity=float(speed) if speed is not None else self.MOTOR_DEFAULT_SPEED_MM_S,
                acceleration=float(acceleration) if acceleration is not None else self.MOTOR_DEFAULT_ACCEL_MM_S2
            )

        self.motor.move_to(float(position_mm))

    def stop_motor_controller(self):
        if self.motor is None:
            return
        try:
            self.motor.stop(immediate=True)
        except Exception as e:
            print("[Motor STOP]", e)

    def manual_motor_move(self):
        try:
            position = float(self.motor_manual_entry.get().strip())
        except Exception:
            messagebox.showerror("Motor 이동 오류", "위치(mm)를 숫자로 입력하세요.")
            return

        if not (0.0 <= position <= self.MOTOR_TRAVEL_MM):
            messagebox.showerror(
                "Motor 이동 오류",
                f"위치는 0~{self.MOTOR_TRAVEL_MM:.1f} mm 범위여야 합니다."
            )
            return

        try:
            self.move_motor_position(position)
            self.motor_scan_status.config(
                text=f"Manual move: {position:.4f} mm"
            )
        except Exception as e:
            messagebox.showerror("Motor 이동 오류", str(e))

    def _generate_motor_positions(self, start, end, step):
        if step == 0:
            raise ValueError("Step은 0이 될 수 없습니다.")

        if end > start and step < 0:
            raise ValueError(
                "End > Start이면 Step은 양수여야 합니다."
            )

        if end < start and step > 0:
            raise ValueError(
                "End < Start이면 Step은 음수여야 합니다."
            )

        count = int(
            np.floor(
                abs((end - start) / step)
            )
        )

        positions = [
            start + i * step
            for i in range(count + 1)
        ]

        if positions and not np.isclose(
            positions[-1],
            end
        ):
            positions.append(end)

        return positions

    def start_motor_scan(self):
        if self.motor_scan_running:
            return

        if not self.motor_initialized or self.motor is None:
            messagebox.showwarning(
                "Motor 미연결",
                "BSC201 + DRV250를 먼저 CONNECT KINESIS 하세요."
            )
            return

        if not self.shutter or not self.shutter.is_open:
            messagebox.showwarning(
                "SC10 미연결",
                "모터 스캔은 레이저 조명을 사용하므로 SC10 셔터를 먼저 연결하세요."
            )
            return

        if not self.camera_initialized:
            messagebox.showwarning(
                "CCD 미연결",
                "Andor CCD를 먼저 연결하세요."
            )
            return

        try:
            start_pos = float(self.motor_start_entry.get())
            end_pos = float(self.motor_end_entry.get())
            step = float(self.motor_step_entry.get())
            settle = float(self.motor_settle_entry.get())
            speed = float(self.motor_speed_entry.get())
            accel = float(self.motor_accel_entry.get())
        except Exception:
            messagebox.showerror(
                "Scan 설정 오류",
                "Start / End / Step / Settle / Speed / Accel 값을 확인하세요."
            )
            return

        if not (0.0 <= start_pos <= self.MOTOR_TRAVEL_MM and 0.0 <= end_pos <= self.MOTOR_TRAVEL_MM):
            messagebox.showerror(
                "Scan 설정 오류",
                f"Start / End는 0~{self.MOTOR_TRAVEL_MM:.1f} mm 범위여야 합니다."
            )
            return

        if settle < 0 or speed <= 0 or accel <= 0:
            messagebox.showerror(
                "Scan 설정 오류",
                "Settle은 0 이상, Speed/Accel은 0보다 커야 합니다."
            )
            return

        try:
            positions = self._generate_motor_positions(start_pos, end_pos, step)
        except ValueError as e:
            messagebox.showerror("Scan 설정 오류", str(e))
            return

        if len(positions) < 1:
            messagebox.showwarning("Scan 설정 오류", "스캔 위치가 없습니다.")
            return

        try:
            self.motor.setup_velocity(
                max_velocity=speed,
                acceleration=accel
            )
        except Exception as e:
            messagebox.showerror("Motor 설정 오류", f"Velocity 설정 실패:\n{e}")
            return

        self.motor_scan_config = {
            "positions": positions,
            "settle": settle,
            "speed": speed,
            "acceleration": accel,
        }

        self.motor_results = []
        self.motor_stop_event.clear()
        self.motor_scan_running = True
        self.motor_stop_button.config(state=tk.NORMAL)
        self.motor_save_button.config(state=tk.DISABLED)
        self.motor_scan_status.config(
            text=f"Scan started: {len(positions)} positions | {start_pos:.3f}→{end_pos:.3f} mm"
        )

        # Scan whole duration: laser ON.
        self.send_shutter_cmd("ens")
        self.update_shutter_buttons(True)

        self.motor_scan_thread = threading.Thread(
            target=self._motor_scan_loop,
            daemon=True
        )
        self.motor_scan_thread.start()

    def _send_motor_scan_position(self, position_mm):
        if not self.motor_initialized or self.motor is None:
            raise RuntimeError("BSC201 + DRV250 연결이 끊어졌습니다.")

        self.motor.move_to(float(position_mm))

        # 실제 이동 완료까지 대기
        while self.motor.is_moving():
            if self.motor_stop_event.is_set():
                self.motor.stop(immediate=True)
                return
            time.sleep(0.01)

    def _motor_scan_loop(self):
        positions = self.motor_scan_config["positions"]
        settle = self.motor_scan_config["settle"]
        scan_start = time.time()

        try:
            for idx, position in enumerate(positions):

                if self.motor_stop_event.is_set():
                    break

                self.window.after(
                    0,
                    lambda p=position, i=idx, n=len(positions):
                    self.motor_scan_status.config(
                        text=f"Moving to {p:.4f} mm  ({i + 1}/{n})"
                    )
                )

                self._send_motor_scan_position(position)
                time.sleep(settle)

                if self.motor_stop_event.is_set():
                    break

                spectrum = self.acquire_single_spectrum()

                if spectrum is None:
                    raise RuntimeError(
                        "Motor scan 중 스펙트럼 획득에 실패했습니다."
                    )

                wavelength = self.get_wavelength_axis()
                power = self.get_power_mw()
                peak = float(np.max(spectrum))
                integrated = float(np.sum(spectrum))

                result = {
                    "time_sec": time.time() - scan_start,
                    "position_mm": float(position),
                    "spectrum": np.asarray(
                        spectrum,
                        dtype=float
                    ).copy(),
                    "wavelength": np.asarray(
                        wavelength,
                        dtype=float
                    ).copy(),
                    "power_mw": float(power)
                    if np.isfinite(power)
                    else np.nan,
                    "peak": peak,
                    "integrated": integrated,
                }

                self.motor_results.append(result)

                self.window.after(
                    0,
                    self.draw_motor_scan_plot
                )

            stopped = self.motor_stop_event.is_set()

        except Exception as e:
            stopped = True
            self.window.after(
                0,
                lambda err=str(e):
                messagebox.showerror(
                    "Motor Scan 오류",
                    err
                )
            )

        finally:
            # Always close shutter after scan.
            try:
                self.send_shutter_cmd("dis")
            except Exception:
                pass

            self.window.after(
                0,
                lambda: self.update_shutter_buttons(False)
            )

            self.motor_scan_running = False

            def finish_ui():
                self.motor_stop_button.config(
                    state=tk.DISABLED
                )

                if self.motor_results:
                    self.motor_save_button.config(
                        state=tk.NORMAL
                    )

                if stopped:
                    self.motor_scan_status.config(
                        text=f"Scan stopped. {len(self.motor_results)} point(s) acquired."
                    )
                else:
                    self.motor_scan_status.config(
                        text=f"Scan complete. {len(self.motor_results)} point(s) acquired."
                    )

            self.window.after(
                0,
                finish_ui
            )

    def stop_motor_scan(self):
        if not self.motor_scan_running:
            return

        self.motor_stop_event.set()
        self.stop_motor_controller()

        try:
            self.send_shutter_cmd("dis")
            self.update_shutter_buttons(False)
        except Exception:
            pass

        self.motor_scan_status.config(
            text="Stopping motor scan..."
        )

    def draw_motor_scan_plot(self):
        canvas = self.motor_canvas
        canvas.delete("all")

        W = max(canvas.winfo_width(), 760)
        H = max(canvas.winfo_height(), 420)

        if not self.motor_results:
            canvas.create_text(
                W / 2, H / 2,
                text="MOTOR SCAN RESULTS",
                fill="#667788",
                font=("Consolas", 12, "bold"),
            )
            return

        pl, pr, pt, pb = 72, 25, 30, 50
        gw, gh = W - pl - pr, H - pt - pb

        x = np.array([r["position_mm"] for r in self.motor_results], dtype=float)
        y = np.array([r["peak"] for r in self.motor_results], dtype=float)

        xmin = float(np.min(x))
        xmax = float(np.max(x))
        ymin = 0.0
        ymax = max(float(np.max(y)), 1.0) * 1.1

        if xmax <= xmin:
            xmax = xmin + 1.0

        for i in range(6):
            f = i / 5.0
            xx = pl + f * gw
            yy = pt + f * gh

            canvas.create_line(xx, pt, xx, H - pb, fill=self.COLORS["grid"])
            canvas.create_line(pl, yy, W - pr, yy, fill=self.COLORS["grid"])

            canvas.create_text(
                xx, H - pb + 14,
                text=f"{xmin + f * (xmax - xmin):.3g}",
                fill="#404040",
                font=("Consolas", 8),
                anchor="n",
            )
            canvas.create_text(
                pl - 8, yy,
                text=f"{ymax - f * (ymax - ymin):.3g}",
                fill="#404040",
                font=("Consolas", 8),
                anchor="e",
            )

        points = []
        for xi, yi in zip(x, y):
            px = pl + (xi - xmin) / (xmax - xmin) * gw
            py = H - pb - (yi - ymin) / max(ymax - ymin, 1e-12) * gh
            points.append((px, py))

        for a, b in zip(points[:-1], points[1:]):
            canvas.create_line(
                a[0], a[1], b[0], b[1],
                fill="#1565C0",
                width=2,
            )

        for px, py in points:
            canvas.create_oval(
                px - 3, py - 3, px + 3, py + 3,
                fill="#1565C0",
                outline="#0D47A1",
            )

        canvas.create_line(pl, pt, pl, H - pb, fill="#4A4A4A", width=2)
        canvas.create_line(pl, H - pb, W - pr, H - pb, fill="#4A4A4A", width=2)

        canvas.create_text(
            pl + gw / 2,
            H - 14,
            text="Motor Position (mm)",
            fill="#222222",
            font=("맑은 고딕", 9, "bold"),
        )
        canvas.create_text(
            24,
            pt + gh / 2,
            text="Peak Intensity (a.u.)",
            fill="#222222",
            angle=90,
            font=("맑은 고딕", 9, "bold"),
        )

    def save_motor_scan_csv(self):
        if not self.motor_results:
            messagebox.showwarning(
                "데이터 없음",
                "저장할 Motor Scan 데이터가 없습니다."
            )
            return

        p = filedialog.asksaveasfilename(
            initialfile="Motor_Scan_PL_ASE.csv",
            defaultextension=".csv",
            filetypes=[
                ("CSV files", "*.csv")
            ]
        )

        if not p:
            return

        try:
            with open(
                p,
                "w",
                encoding="utf-8-sig",
                newline=""
            ) as f:
                f.write(
                    "# OMDL PL / ASE Motor Scan\n"
                )
                f.write(
                    f"# Motor positions = {len(self.motor_results)}\n"
                )
                f.write(
                    "Position_mm,Time_sec,Power_mW,Peak_Intensity_a.u.,Integrated_Intensity,Wavelength_nm,Intensity_Count\n"
                )

                for result in self.motor_results:
                    power = (
                        f"{result['power_mw']:.8g}"
                        if np.isfinite(result["power_mw"])
                        else ""
                    )

                    for wavelength, intensity in zip(
                        result["wavelength"],
                        result["spectrum"]
                    ):
                        f.write(
                            f"{result['position_mm']:.8f},"
                            f"{result['time_sec']:.4f},"
                            f"{power},"
                            f"{result['peak']:.6f},"
                            f"{result['integrated']:.6f},"
                            f"{wavelength:.8f},"
                            f"{intensity:.6f}\\n"
                        )

            messagebox.showinfo(
                "저장 완료",
                f"Motor Scan CSV 저장 완료.\\n{p}"
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                str(e)
            )

    def initialize_all_hardware(self):
        self.set_status('장비 연결 확인 중...'); self.connect_ccd(); self.connect_shamrock(); self.connect_shutter(); self.connect_powermeter()
        n=sum([self.camera_initialized,self.spec_initialized,self.shutter is not None,self.pm is not None]); self.set_status(f'연결 확인 완료 ({n}/4)' if n<4 else '모든 장비 연결 완료','#2E7D32' if n==4 else '#E65100')

    def connect_ccd(self):
        self.set_hw_status('ccd',False,'CONNECTING...'); self.camera_initialized=False
        if self.andor:
            try:self.andor.ShutDown()
            except:pass
        self.andor=None; here=os.path.dirname(os.path.abspath(__file__)); solis=r'C:\Program Files\Andor Solis'
        for d in [here,solis]:
            try:
                if os.path.isdir(d): os.add_dll_directory(d)
            except:pass
        dll=None
        for p in [os.path.join(here,'atmcd64d.dll'),os.path.join(solis,'atmcd64d.dll'),'atmcd64d.dll']:
            try:dll=ctypes.windll.LoadLibrary(p); break
            except:pass
        try:
            if dll is None: raise RuntimeError('atmcd64d.dll을 찾을 수 없습니다.')
            self.andor=dll; ret=self.andor.Initialize(solis.encode())
            if ret!=self.ANDOR_SUCCESS:
                ret2=self.andor.Initialize(here.encode())
                if ret2!=self.ANDOR_SUCCESS: raise RuntimeError(f'Initialize 실패: {ret}/{ret2}')
            self.andor.SetAcquisitionMode(1); self.andor.SetReadMode(4); x=ctypes.c_int(); y=ctypes.c_int(); self.andor.GetDetector(ctypes.byref(x),ctypes.byref(y)); self.num_channels=int(x.value); self.camera_initialized=True; self.apply_ccd_exposure(True); self.set_hw_status('ccd',True,f'CCD {self.num_channels}px'); self.set_status(f'Andor CCD 연결 완료 ({self.num_channels} channels)','#2E7D32')
        except Exception as e:
            self.andor=None; self.set_hw_status('ccd',False); self.set_status(f'CCD 연결 실패: {e}','#C62828'); print('[CCD]',e)

    def connect_shamrock(self):
        self.set_hw_status('spec',False,'CONNECTING...'); self.shamrock=None; here=os.path.dirname(os.path.abspath(__file__)); solis=r'C:\Program Files\Andor Solis'
        for d in [here,solis]:
            try:
                if os.path.isdir(d): os.add_dll_directory(d)
            except:pass
        for p in [os.path.join(solis,'ShamrockCIF.dll'),os.path.join(here,'ShamrockCIF.dll'),os.path.join(solis,'Shamrock64.dll'),os.path.join(here,'Shamrock64.dll')]:
            try:
                if os.path.exists(p): self.shamrock=ctypes.windll.LoadLibrary(p); break
            except:pass
        if self.shamrock is None:
            for name in ['ShamrockCIF.dll','Shamrock64.dll','ATSpectrograph64.dll']:
                try:self.shamrock=ctypes.windll.LoadLibrary(name); break
                except:pass
        try:
            if self.shamrock is None: raise RuntimeError('Shamrock DLL을 찾을 수 없습니다.')
            fn=getattr(self.shamrock,'ShamrockInitialize',None)
            if fn is None: raise RuntimeError('ShamrockInitialize 없음')
            ret=fn(solis.encode()); print('[Shamrock] Initialize=',ret)
            cw=ctypes.c_float(); get=getattr(self.shamrock,'ShamrockGetWavelength',None)
            if get: get(0,ctypes.byref(cw)); self.wave_entry.delete(0,tk.END); self.wave_entry.insert(0,f'{cw.value:.2f}'); self.wave_status.config(text=f'Spectrometer: {cw.value:.2f} nm',fg='#2E7D32')
            self.spec_initialized=True; self.set_hw_status('spec',True,'CONNECTED'); self.set_status('Shamrock 연결 완료','#2E7D32')
        except Exception as e:self.shamrock=None; self.spec_initialized=False; self.set_hw_status('spec',False); self.wave_status.config(text='Spectrometer: manual mode',fg='#C62828'); self.set_status(f'Shamrock 연결 실패: {e}','#C62828'); print('[Shamrock]',e)

    def connect_shutter(self):
        self.set_hw_status('shutter',False,'CONNECTING...')
        if self.shutter:
            try:self.shutter.close()
            except:pass
        self.shutter=None; port=self.com_var.get().strip()
        if not port:self.refresh_com_ports(); port=self.com_var.get().strip()
        try:
            if not port: raise RuntimeError('COM 포트가 없습니다.')
            self.shutter=serial.Serial(port,9600,timeout=.5,write_timeout=.5); self.shutter.reset_input_buffer(); self.send_shutter_cmd('ens?',True); self.set_hw_status('shutter',True,port); self.set_status(f'SC10 연결 완료 ({port})','#2E7D32')
        except Exception as e:self.shutter=None; self.set_hw_status('shutter',False); self.set_status(f'SC10 연결 실패: {e}','#C62828'); print('[SC10]',e)

    def connect_powermeter(self):
        self.set_hw_status('pm',False,'CONNECTING...')
        if self.pm:
            try:self.pm.close()
            except:pass
        self.pm=None
        if not HAS_VISA:self.set_status('PyVISA가 설치되지 않았습니다.','#C62828'); return
        try:
            self.rm=pyvisa.ResourceManager()
            for res in self.rm.list_resources():
                if 'USB' not in res.upper(): continue
                inst=None
                try:
                    inst=self.rm.open_resource(res); inst.timeout=1000; idn=inst.query('*IDN?').strip()
                    if 'THORLABS' in idn.upper() or 'POWER' in idn.upper(): self.pm=inst; self.set_hw_status('pm',True,'CONNECTED'); self.set_status(f'Power Meter 연결 완료: {idn}','#2E7D32'); return
                    inst.close()
                except:
                    try:
                        if inst:inst.close()
                    except:pass
            self.set_hw_status('pm',False); self.set_status('Power Meter 응답 장비를 찾지 못했습니다.','#E65100')
        except Exception as e:self.set_hw_status('pm',False); self.set_status(f'PyVISA 오류: {e}','#C62828'); print('[PM]',e)

    def apply_ccd_exposure(self,silent=False):
        if not self.andor:return False
        try:
            v=float(self.exp_entry.get());
            if v<=0:raise ValueError
            self.andor.SetExposureTime(ctypes.c_float(v)); a=ctypes.c_float(); b=ctypes.c_float(); c=ctypes.c_float(); self.andor.GetAcquisitionTimings(ctypes.byref(a),ctypes.byref(b),ctypes.byref(c)); self.exp_status.config(text=f'Applied: {a.value:.6f} s',fg='#2E7D32');
            if not silent:self.set_status('CCD 실제 노출시간 적용 완료','#2E7D32')
            return True
        except Exception as e:
            if not silent:messagebox.showerror('Exposure 오류',f'노출 시간 적용 실패:\n{e}')
            return False

    def set_wavelength(self):
        if not self.shamrock:messagebox.showwarning('장비 미연결','Shamrock이 연결되어 있지 않습니다.'); return
        try:
            target=float(self.wave_entry.get()); fn=getattr(self.shamrock,'ShamrockSetWavelength',None)
            if fn is None:raise RuntimeError('ShamrockSetWavelength 없음')
            self.set_status(f'Shamrock {target:.2f} nm 이동 중...'); fn(0,ctypes.c_float(target)); time.sleep(.4); a=ctypes.c_float(); get=getattr(self.shamrock,'ShamrockGetWavelength',None); get(0,ctypes.byref(a)) if get else None; actual=a.value if get else target; self.wave_entry.delete(0,tk.END); self.wave_entry.insert(0,f'{actual:.2f}'); self.wave_status.config(text=f'Spectrometer: {actual:.2f} nm',fg='#2E7D32'); self.set_status(f'파장 설정 확인 완료: {actual:.2f} nm','#2E7D32')
        except Exception as e:messagebox.showerror('파장 제어 오류',f'Shamrock 파장 설정 실패:\n{e}')

    def send_shutter_cmd(self,cmd,wait_resp=False):
        if not self.shutter or not self.shutter.is_open:return ''
        try:
            self.shutter.reset_input_buffer(); self.shutter.write((cmd+'\r').encode('ascii')); self.shutter.flush();
            if wait_resp:time.sleep(.08); return self.shutter.read_all().decode(errors='ignore').strip()
        except Exception as e:print('[SC10]',cmd,e)
        return ''

    def shutter_on(self):
        if not self.shutter or not self.shutter.is_open:
            messagebox.showerror(
                "SC10 미연결",
                "먼저 SC10 셔터를 연결해 주세요."
            )
            return

        self.send_shutter_cmd("ens")
        self.update_shutter_buttons(True)
        self.is_live = True
        self.measure_state_label.config(
            text="LIVE",
            bg=self.COLORS["green_light"],
            fg=self.COLORS["green"]
        )
        self.global_live_button.config(
            text="●  LIVE ON",
            bg=self.COLORS["green"],
            fg=self.COLORS["white"]
        )
        self.live_loop()
        self.set_status("셔터 OPEN / LIVE 측정 중", self.COLORS["green"])

    def shutter_off(self):
        if not self.shutter or not self.shutter.is_open:
            messagebox.showerror(
                "SC10 미연결",
                "SC10 셔터가 연결되어 있지 않습니다."
            )
            return

        self.send_shutter_cmd("dis")
        self.is_live = False
        self.update_shutter_buttons(False)
        self.measure_state_label.config(
            text="IDLE",
            bg=self.COLORS["gray100"],
            fg=self.COLORS["gray700"]
        )
        self.global_live_button.config(
            text="●  LIVE OFF",
            bg=self.COLORS["red"],
            fg=self.COLORS["white"]
        )
        self.set_status("셔터 CLOSED / LIVE 정지", self.COLORS["orange"])

    def update_shutter_buttons(self, opened):
        # Kept for compatibility with the existing SC10 control calls.
        if hasattr(self, "on_btn"):
            self.on_btn.config(
                bg=self.COLORS["green"] if opened else self.COLORS["green2"],
                fg="white",
                relief=tk.SUNKEN if opened else tk.RAISED
            )
        if hasattr(self, "off_btn"):
            self.off_btn.config(
                bg=self.COLORS["red"],
                fg="white",
                relief=tk.RAISED if opened else tk.SUNKEN
            )

    def acquire_single_spectrum(self):
        if not self.andor:return None
        self.andor.StartAcquisition(); status=ctypes.c_int()
        for _ in range(500):
            self.andor.GetStatus(ctypes.byref(status))
            if status.value!=self.ANDOR_ACQUIRING:break
            time.sleep(.003)
        buf=(ctypes.c_long*self.num_channels)(); ret=self.andor.GetAcquiredData(buf,ctypes.c_ulong(self.num_channels))
        if ret!=self.ANDOR_SUCCESS:print('[Andor] GetAcquiredData=',ret); return None
        return np.asarray(buf[:],dtype=float)

    def get_wavelength_axis(self):
        n=self.num_channels
        if self.shamrock:
            try:
                fn=getattr(self.shamrock,'ShamrockGetCalibration',None)
                if fn:
                    arr=(ctypes.c_float*n)(); fn(0,n,arr); w=np.asarray(arr[:],dtype=float)
                    if np.all(np.isfinite(w)) and np.ptp(w)>0:return w
            except:pass
            try:
                fn=getattr(self.shamrock,'ShamrockGetPixelCalibration',None); a=ctypes.c_float(); b=ctypes.c_float(); fn(0,1,ctypes.byref(a)); fn(0,n,ctypes.byref(b));
                if a.value>0 and b.value>a.value:return np.linspace(a.value,b.value,n)
            except:pass
        return np.arange(n,dtype=float)

    def get_power_mw(self):
        if not self.pm:return np.nan
        for q in ['MEASURE:SCALAR:POW?','READ?']:
            try:
                v=float(self.pm.query(q).strip()); return v*1000 if abs(v)<100 else v
            except:pass
        return np.nan

    def live_loop(self):
        self.live_job=None
        if not self.is_live or not self.andor:return
        try:
            s=self.acquire_single_spectrum()
            if s is not None:
                self.latest_spectrum=s; self.latest_wavelength=self.get_wavelength_axis(); self.latest_power_mw=self.get_power_mw(); self.update_energy_density(self.latest_power_mw); self.redraw_spectrum(s,self.latest_wavelength,self.latest_power_mw)
        except Exception as e:print('[Acquisition]',e)
        if self.is_live:self.live_job=self.window.after(80,self.live_loop)

    def read_beam_profiler_state(self):
        """Read the FLIR profiler's latest beam area from the shared live-state JSON."""
        try:
            if not BEAM_STATE_FILE.exists():
                return
            with BEAM_STATE_FILE.open('r', encoding='utf-8') as f:
                d=json.load(f)
            t=float(d.get('timestamp',0))
            self.beam_state_time=t
            area_um2=float(d.get('area_1e2_um2', float('nan')))
            if np.isfinite(area_um2) and area_um2>0:
                # Legacy profiler JSON publishes the 1/e² area. Keep it as
                # one candidate; the user-selected method controls density.
                self.beam_method_values['1/e²']=area_um2*1e-6
                selected=self._get_selected_beam_area()
                if not np.isfinite(selected):
                    selected=area_um2*1e-6
                self._set_global_beam_area(selected)
            else:
                self.beam_area_cm2=np.nan; self.beam_area_mm2=np.nan
        except Exception:
            pass

    def update_energy_density(self, power_mw):
        self.read_beam_profiler_state()

        try:
            rep = float(self.rep_entry.get())
        except Exception:
            rep = np.nan

        if np.isfinite(power_mw) and np.isfinite(rep) and rep > 0:
            self.pulse_energy_uj = (power_mw / rep) * 1000.0
        else:
            self.pulse_energy_uj = np.nan

        if (
            np.isfinite(self.pulse_energy_uj)
            and np.isfinite(self.beam_area_cm2)
            and self.beam_area_cm2 > 0
        ):
            self.energy_density_j_cm2 = (
                self.pulse_energy_uj * 1e-6
            ) / self.beam_area_cm2
        else:
            self.energy_density_j_cm2 = np.nan

        power_txt = f"{power_mw:.5g} mW" if np.isfinite(power_mw) else "---- mW"
        pulse_txt = (
            f"{self.pulse_energy_uj:.5g} µJ"
            if np.isfinite(self.pulse_energy_uj)
            else "---- µJ"
        )
        area_txt = (
            f"{self.beam_area_mm2:.5g} mm²"
            if np.isfinite(self.beam_area_mm2)
            else "---- mm²"
        )
        density_txt = (
            f"{self.energy_density_j_cm2:.5g} J/cm²"
            if np.isfinite(self.energy_density_j_cm2)
            else "---- J/cm²"
        )

        self.power_label.config(text=f"POWER  {power_txt}")
        self.density_label.config(text=f"DENSITY  {density_txt}")
        if hasattr(self, "beam_link_label"):
            if np.isfinite(self.beam_area_mm2):
                self.beam_link_label.config(
                    text=f"Selected beam area: {self.beam_area_mm2:.5g} mm²",
                    bg=self.COLORS["green_light"],
                    fg=self.COLORS["green"]
                )
            else:
                self.beam_link_label.config(
                    text="FLIR profiler: waiting for live state",
                    bg=self.COLORS["gray100"],
                    fg=self.COLORS["gray700"]
                )

        if hasattr(self, "density_readout"):
            self.density_readout.config(
                text=(
                    f"ENERGY DENSITY\n{density_txt}\n\n"
                    f"BEAM AREA  {area_txt}\n"
                    f"PULSE ENERGY {pulse_txt}\n"
                    f"REP RATE   {rep:.5g} Hz\n"
                    f"SOURCE: FLIR PROFILER"
                )
            )

    def capture_current(self):
        if self.latest_spectrum is None:messagebox.showwarning('데이터 없음','먼저 SHUTTER OPEN으로 실제 스펙트럼을 받아 주세요.'); return
        self.captured_spectrum=self.latest_spectrum.copy(); self.captured_wavelength=self.latest_wavelength.copy(); self.captured_power_mw=self.latest_power_mw; self.captured_density=self.energy_density_j_cm2
        self.capture_label.config(
            text=(
                f"Captured\n"
                f"Power = {self.captured_power_mw:.4g} mW\n"
                f"Peak = {np.max(self.captured_spectrum):.1f}\n"
                f"Integrated = {np.sum(self.captured_spectrum):.1f}\n"
                f"Energy density = {self.captured_density:.5g} J/cm²"
            ) if np.isfinite(self.captured_power_mw) and np.isfinite(self.captured_density)
            else (
                f"Captured\n"
                f"Power = {self.captured_power_mw:.4g} mW\n"
                f"Peak = {np.max(self.captured_spectrum):.1f}\n"
                f"Integrated = {np.sum(self.captured_spectrum):.1f}\n"
                f"Energy density = ----"
            )
        )
        self.draw_captured_spectrum()
        self.set_status('현재 스펙트럼 CAPTURE 완료','#2E7D32')

    def draw_captured_spectrum(self):
        c = self.capture_canvas
        c.delete("all")

        if self.captured_spectrum is None:
            return

        W = max(c.winfo_width(), 320)
        H = max(c.winfo_height(), 340)
        pl, pr, pt, pb = 46, 14, 18, 42
        gw, gh = W - pl - pr, H - pt - pb

        y = np.nan_to_num(self.captured_spectrum, nan=0.0)
        x = np.asarray(self.captured_wavelength, dtype=float)

        xmin, xmax = float(np.min(x)), float(np.max(x))
        xmax = xmax if xmax > xmin else xmin + 1.0
        ymin = 0.0
        ymax = max(float(np.max(y)), 1.0) * 1.08

        for i in range(5):
            f = i / 4.0
            xx = pl + f * gw
            yy = pt + f * gh

            c.create_line(xx, pt, xx, H - pb, fill=self.COLORS["grid"])
            c.create_line(pl, yy, W - pr, yy, fill=self.COLORS["grid"])

            c.create_text(
                xx, H - pb + 12,
                text=f"{xmin + f * (xmax - xmin):.0f}",
                fill="#444444",
                font=("Consolas", 7),
                anchor="n",
            )
            c.create_text(
                pl - 5, yy,
                text=f"{ymax - f * ymax:.0f}",
                fill="#444444",
                font=("Consolas", 7),
                anchor="e",
            )

        pts = [
            (
                pl + (xi - xmin) / (xmax - xmin) * gw,
                H - pb - (yi / ymax) * gh,
            )
            for xi, yi in zip(x, y)
        ]

        for a, b in zip(pts[:-1], pts[1:]):
            c.create_line(
                a[0], a[1], b[0], b[1],
                fill="#D97706",
                width=2,
            )

        c.create_line(pl, pt, pl, H - pb, fill="#4A4A4A", width=2)
        c.create_line(pl, H - pb, W - pr, H - pb, fill="#4A4A4A", width=2)
        c.create_text(
            W / 2, H - 12,
            text="Wavelength (nm)",
            fill="#222222",
            font=("맑은 고딕", 8, "bold"),
        )

    def redraw_current(self):
        if self.latest_spectrum is not None:
            self.update_energy_density(self.latest_power_mw)
            self.redraw_spectrum(self.latest_spectrum,self.latest_wavelength,self.latest_power_mw)
            self.draw_captured_spectrum()
        else:self.draw_empty_chart()

    def redraw_spectrum(self, spectrum, wavelength, power):
        self.canvas.delete("all")

        W = max(self.canvas.winfo_width(), 760)
        H = max(self.canvas.winfo_height(), 480)
        pl, pr, pt, pb = 72, 24, 30, 54
        gw, gh = W - pl - pr, H - pt - pb

        y = np.nan_to_num(np.asarray(spectrum, dtype=float), nan=0.0)
        x = (
            np.asarray(wavelength, dtype=float)
            if wavelength is not None and len(wavelength) == len(y)
            else np.arange(len(y), dtype=float)
        )

        valid = np.isfinite(x) & np.isfinite(y)
        x = x[valid]
        y = y[valid]

        if len(x) < 2:
            self.draw_empty_chart()
            return

        xlabel = "Wavelength (nm)" if wavelength is not None else "Pixel"

        data_xmin = float(np.min(x))
        data_xmax = float(np.max(x))
        data_span = max(data_xmax - data_xmin, 1.0)

        # ----------------------------------------------------------
        # X axis
        # Auto: center on spectral peak, approximately ±100 nm.
        # Manual: user entry / horizontal range sliders.
        # ----------------------------------------------------------
        if self.auto_scale_var.get() and wavelength is not None:
            i_peak = int(np.nanargmax(y))
            peak_x = float(x[i_peak])
            xmin = max(data_xmin, peak_x - 100.0)
            xmax = min(data_xmax, peak_x + 100.0)

            # If the available detector range is narrower than 200 nm,
            # show the whole available region instead.
            if xmax <= xmin:
                xmin, xmax = data_xmin, data_xmax

            self._set_manual_x_entries(xmin, xmax)
            self.x_range_status.config(
                text=f"X: auto  |  peak {peak_x:.1f} nm  |  {xmin:.1f}–{xmax:.1f} nm",
                bg=self.COLORS["green_light"],
                fg=self.COLORS["green"]
            )
        elif self.auto_scale_var.get():
            xmin, xmax = data_xmin, data_xmax
        else:
            try:
                xmin = float(self.xmin_entry.get())
                xmax = float(self.xmax_entry.get())
            except Exception:
                xmin, xmax = data_xmin, data_xmax

            xmin = max(data_xmin, xmin)
            xmax = min(data_xmax, xmax)
            if xmax <= xmin:
                xmin, xmax = data_xmin, data_xmax

        # Only draw the visible spectral segment.
        visible = (x >= xmin) & (x <= xmax)
        if np.count_nonzero(visible) >= 2:
            xv = x[visible]
            yv = y[visible]
        else:
            xv, yv = x, y

        # ----------------------------------------------------------
        # Y axis
        # Auto Y is useful here because CCD intensity is arbitrary and
        # can change by exposure/gain/sample. It follows the currently
        # visible X range, not the entire 1024-pixel array.
        # ----------------------------------------------------------
        if self.auto_y_var.get():
            ymin = float(np.min(yv))
            ymax_data = float(np.max(yv))
            yrange = max(ymax_data - ymin, 1.0)
            ymin = max(0.0, ymin - 0.05 * yrange)
            ymax = ymax_data + 0.10 * yrange
        else:
            ymin = 0.0
            try:
                ymax = max(float(self.ymax_entry.get()), 1.0)
            except Exception:
                ymax = 5000.0

        if ymax <= ymin:
            ymax = ymin + 1.0

        # ----------------------------------------------------------
        # Major + minor grid
        # ----------------------------------------------------------
        for i in range(11):
            f = i / 10.0
            xx = pl + f * gw
            yy = pt + f * gh

            self.canvas.create_line(
                xx, pt, xx, H - pb,
                fill=self.COLORS["grid"], width=1
            )
            self.canvas.create_line(
                pl, yy, W - pr, yy,
                fill=self.COLORS["grid"], width=1
            )

            if i < 10:
                f2 = (i + 0.5) / 10.0
                xx2 = pl + f2 * gw
                yy2 = pt + f2 * gh
                self.canvas.create_line(
                    xx2, pt, xx2, H - pb,
                    fill=self.COLORS["grid_minor"], width=1
                )
                self.canvas.create_line(
                    pl, yy2, W - pr, yy2,
                    fill=self.COLORS["grid_minor"], width=1
                )

            self.canvas.create_text(
                xx, H - pb + 15,
                text=f"{xmin + f * (xmax - xmin):.0f}",
                fill=self.COLORS["gray700"],
                font=("Consolas", 8),
                anchor="n",
            )
            self.canvas.create_text(
                pl - 8, yy,
                text=f"{ymax - f * (ymax - ymin):.0f}",
                fill=self.COLORS["gray700"],
                font=("Consolas", 8),
                anchor="e",
            )

        # Axes
        self.canvas.create_line(
            pl, pt, pl, H - pb,
            fill=self.COLORS["black"], width=2
        )
        self.canvas.create_line(
            pl, H - pb, W - pr, H - pb,
            fill=self.COLORS["black"], width=2
        )

        self.canvas.create_text(
            24, pt + gh / 2,
            text="Intensity (a.u.)",
            fill=self.COLORS["black"],
            angle=90,
            font=("맑은 고딕", 9, "bold")
        )
        self.canvas.create_text(
            pl + gw / 2, H - 16,
            text=xlabel,
            fill=self.COLORS["black"],
            font=("맑은 고딕", 9, "bold")
        )

        # Spectrum
        pts = []
        denom_x = max(xmax - xmin, 1e-12)
        denom_y = max(ymax - ymin, 1e-12)

        for xi, yi in zip(xv, yv):
            px = pl + (xi - xmin) / denom_x * gw
            py = H - pb - (yi - ymin) / denom_y * gh
            pts.append((px, py))

        for a, b in zip(pts[:-1], pts[1:]):
            self.canvas.create_line(
                a[0], a[1], b[0], b[1],
                fill=self.COLORS["black"], width=1.7
            )

        # Peak marker
        try:
            i_peak = int(np.nanargmax(yv))
            px, py = pts[i_peak]
            peak_x = float(xv[i_peak])
            peak_y = float(yv[i_peak])

            self.canvas.create_oval(
                px - 4, py - 4, px + 4, py + 4,
                fill=self.COLORS["red"],
                outline=self.COLORS["black"]
            )
            self.canvas.create_text(
                min(W - pr - 50, px + 10),
                max(pt + 12, py - 14),
                text=f"Peak {peak_x:.1f} nm",
                fill=self.COLORS["red"],
                font=("Consolas", 8, "bold"),
                anchor="w"
            )
        except Exception:
            peak_x = np.nan
            peak_y = np.nan

        peak = float(np.max(yv))
        integ = float(np.sum(yv))

        if np.isfinite(power):
            self.power_label.config(text=f"POWER  {power:.4g} mW")
        else:
            self.power_label.config(text="POWER  ---- mW")

        if hasattr(self,'measure_state_label'):
            state='LIVE' if self.is_live else 'READY'
            self.measure_state_label.config(text=f"{state} | Peak {peak:.1f} | Integrated {integ:.1f}")

    def draw_empty_chart(self):
        self.canvas.delete("all")

        W = max(self.canvas.winfo_width(), 760)
        H = max(self.canvas.winfo_height(), 480)
        pl, pr, pt, pb = 72, 24, 30, 54
        gw, gh = W - pl - pr, H - pt - pb

        for i in range(11):
            f = i / 10.0
            xx = pl + f * gw
            yy = pt + f * gh

            self.canvas.create_line(
                xx, pt, xx, H - pb,
                fill=self.COLORS["grid"]
            )
            self.canvas.create_line(
                pl, yy, W - pr, yy,
                fill=self.COLORS["grid"]
            )

        self.canvas.create_line(
            pl, pt, pl, H - pb,
            fill=self.COLORS["black"], width=2
        )
        self.canvas.create_line(
            pl, H - pb, W - pr, H - pb,
            fill=self.COLORS["black"], width=2
        )

        self.canvas.create_text(
            W / 2, H / 2,
            text="WAITING FOR SC10 OPEN / ANDOR ACQUISITION",
            fill=self.COLORS["gray600"],
            font=("Consolas", 12, "bold")
        )
        self.canvas.create_text(
            24, pt + gh / 2,
            text="Intensity (a.u.)",
            fill=self.COLORS["black"],
            angle=90,
            font=("맑은 고딕", 9, "bold")
        )
        self.canvas.create_text(
            W / 2, H - 16,
            text="Wavelength (nm)",
            fill=self.COLORS["black"],
            font=("맑은 고딕", 9, "bold")
        )

    def save_capture_csv(self):
        if self.captured_spectrum is None:
            messagebox.showwarning(
                "데이터 없음",
                "먼저 CAPTURE를 눌러 주세요."
            )
            return

        p = filedialog.asksaveasfilename(
            initialfile="PL_ASE_Captured.csv",
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )
        if not p:
            return

        try:
            metadata = {
                "Sample_label": self.csv_fields["sample_label"].get().strip(),
                "Amount_mol": self.csv_fields["amount_mol"].get().strip(),
                "Date": self.csv_fields["date"].get().strip(),
                "Operator": self.csv_fields["operator"].get().strip(),
                "Note": self.csv_fields["note"].get().strip(),
                "Exposure_s": self.exp_entry.get().strip(),
                "Center_wavelength_nm": self.wave_entry.get().strip(),
                "Rep_rate_Hz": self.rep_entry.get().strip(),
                "Power_mW": self.captured_power_mw,
                "Pulse_energy_uJ": self.pulse_energy_uj,
                "Beam_area_mm2": self.beam_area_mm2,
                "Energy_density_J_cm2": self.captured_density,
            }

            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                f.write("# OMDL PL / ASE Acquisition\n")
                for key, value in metadata.items():
                    f.write(f"# {key},{value}\n")

                f.write(
                    "Wavelength_nm,Intensity_Count\n"
                )
                for x, y in zip(
                    self.captured_wavelength,
                    self.captured_spectrum
                ):
                    f.write(f"{x:.8f},{y:.6f}\n")

            messagebox.showinfo(
                "저장 완료",
                f"Captured PL/ASE 스펙트럼을 저장했습니다.\n{p}"
            )
            self.set_status("CSV 저장 완료", self.COLORS["green"])

        except Exception as e:
            messagebox.showerror("저장 오류", str(e))

    def on_closing(self):
        self.is_live=False
        if self.live_job:
            try:self.window.after_cancel(self.live_job)
            except:pass
        if self.shutter:
            try:self.send_shutter_cmd('dis'); self.shutter.close()
            except:pass
        if self.andor:
            try:self.andor.AbortAcquisition()
            except:pass
            try:self.andor.ShutDown()
            except:pass
        if self.shamrock:
            try:
                fn=getattr(self.shamrock,'ShamrockClose',None)
                if fn:fn()
            except:pass
        if self.pm:
            try:self.pm.close()
            except:pass
        if self.rm:
            try:self.rm.close()
            except:pass
        if self.motor:
            try:self.motor.stop(immediate=True)
            except:pass
            try:self.motor.close()
            except:pass
        self.motor = None
        self.motor_serial = None
        self.motor_initialized = False
        self.window.destroy()

if __name__=='__main__':
    root=tk.Tk(); app=PLAseAcquisitionVI(root); root.mainloop()

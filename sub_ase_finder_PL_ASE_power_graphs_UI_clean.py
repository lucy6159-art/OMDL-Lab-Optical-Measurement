import ctypes, os, time, json, tkinter as tk
from tkinter import messagebox, filedialog, ttk
from pathlib import Path
import numpy as np
import serial
from serial.tools import list_ports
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
        self.hw_connected={'ccd':False,'spec':False,'shutter':False,'pm':False}
        self.camera_initialized=self.spec_initialized=False; self.is_live=False; self.num_channels=1024
        self.latest_spectrum=self.latest_wavelength=None; self.captured_spectrum=self.captured_wavelength=None; self.captured_power_mw=None; self.captured_density=None; self.live_job=None
        self.capture_history=[]
        self.capture_colors=['#00E5FF','#FF9800','#76FF03','#E040FB','#FF5252','#40C4FF','#FFD740','#69F0AE','#FF4081','#B388FF']
        self.latest_power_mw=np.nan; self.beam_area_mm2=np.nan; self.beam_area_cm2=np.nan; self.pulse_energy_uj=np.nan; self.energy_density_j_cm2=np.nan; self.beam_state_time=0.0
        self.build_ui(); self.draw_empty_chart(); self.window.protocol('WM_DELETE_WINDOW',self.on_closing); self.window.after(150,self.initialize_all_hardware)

    def build_ui(self):
        # ============================================================
        # Clean PL / ASE acquisition UI
        # ============================================================
        top = tk.Frame(self.window, bg="#263238", height=52)
        top.pack(fill=tk.X)
        top.pack_propagate(False)

        tk.Label(
            top,
            text="🔬 OMDL  PL / ASE ACQUISITION",
            fg="white",
            bg="#263238",
            font=("Consolas", 16, "bold")
        ).pack(side=tk.LEFT, padx=16, pady=10)

        tk.Label(
            top,
            text="Andor CCD  •  Shamrock  •  SC10  •  Power Meter",
            fg="#B0BEC5",
            bg="#263238",
            font=("맑은 고딕", 9)
        ).pack(side=tk.RIGHT, padx=16)

        main = tk.Frame(self.window, bg="#ECEFF1")
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # ------------------------------------------------------------
        # LEFT: compact control / status panel
        # ------------------------------------------------------------
        self.left = tk.Frame(
            main, width=340, bg="#F7F8F9",
            bd=1, relief=tk.RIDGE
        )
        self.left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        self.left.pack_propagate(False)

        # ---------- 1. Hardware ----------
        hw = tk.LabelFrame(
            self.left,
            text=" 1. HARDWARE ",
            bg="#F7F8F9",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        hw.pack(fill=tk.X, padx=10, pady=(10, 6))
        hw.grid_columnconfigure(0, weight=1)
        hw.grid_columnconfigure(1, weight=1)

        self.hw_buttons = {}
        hw_specs = [
            ("Andor CCD", "ccd", self.connect_ccd),
            ("Shamrock", "spec", self.connect_shamrock),
            ("SC10 Shutter", "shutter", self.connect_shutter),
            ("Power Meter", "pm", self.connect_powermeter),
        ]

        for i, (label, key, cmd) in enumerate(hw_specs):
            r, c = divmod(i, 2)
            card = tk.Frame(hw, bg="#FFFFFF", bd=1, relief=tk.GROOVE)
            card.grid(row=r, column=c, sticky="ew", padx=4, pady=4)

            tk.Label(
                card, text=label,
                bg="#FFFFFF", fg="#37474F",
                font=("맑은 고딕", 8, "bold")
            ).pack(anchor="w", padx=8, pady=(5, 0))

            btn = tk.Button(
                card,
                text="● DISCONNECTED",
                bg="#CFD8DC", fg="#455A64",
                activebackground="#B0BEC5",
                relief=tk.FLAT,
                font=("Consolas", 8, "bold"),
                command=cmd
            )
            btn.pack(fill=tk.X, padx=6, pady=5)
            self.hw_buttons[key] = btn

        hw_bottom = tk.Frame(hw, bg="#F7F8F9")
        hw_bottom.grid(row=2, column=0, columnspan=2, sticky="ew", padx=4, pady=(5, 4))
        self.hw_summary = tk.Label(
            hw_bottom,
            text="0 / 4 devices ready",
            bg="#F7F8F9",
            fg="#607D8B",
            font=("Consolas", 9, "bold")
        )
        self.hw_summary.pack(side=tk.LEFT, padx=4)

        tk.Button(
            hw_bottom,
            text="↻ CONNECT ALL",
            bg="#607D8B", fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.initialize_all_hardware
        ).pack(side=tk.RIGHT, padx=4)

        # ---------- 2. Measurement ----------
        meas = tk.LabelFrame(
            self.left,
            text=" 2. MEASUREMENT ",
            bg="#F7F8F9",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        meas.pack(fill=tk.X, padx=10, pady=6)
        meas.grid_columnconfigure(1, weight=1)

        def add_row(row, label, var_or_widget, button_text=None, command=None):
            tk.Label(
                meas, text=label,
                bg="#F7F8F9", fg="#455A64",
                font=("맑은 고딕", 8, "bold")
            ).grid(row=row, column=0, sticky="w", padx=8, pady=4)

            if isinstance(var_or_widget, tk.Widget):
                entry = var_or_widget
            else:
                entry = tk.Entry(meas, textvariable=var_or_widget, justify="center", width=11)
            entry.grid(row=row, column=1, sticky="ew", padx=4, pady=4)

            if button_text:
                tk.Button(
                    meas, text=button_text,
                    bg="#607D8B", fg="white",
                    font=("맑은 고딕", 8, "bold"),
                    relief=tk.FLAT,
                    command=command
                ).grid(row=row, column=2, padx=5, pady=4)

        self.exp_entry = tk.Entry(meas, justify="center", width=11)
        self.exp_entry.insert(0, "0.02")
        add_row(0, "Exposure (s)", self.exp_entry, "APPLY", self.apply_ccd_exposure)

        self.exp_status = tk.Label(
            meas, text="CCD: not connected",
            bg="#F7F8F9", fg="#78909C",
            font=("Consolas", 8)
        )
        self.exp_status.grid(row=1, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 4))

        self.wave_entry = tk.Entry(meas, justify="center", width=11)
        self.wave_entry.insert(0, "520.0")
        add_row(2, "Center WL (nm)", self.wave_entry, "SET", self.set_wavelength)

        self.wave_status = tk.Label(
            meas, text="Shamrock: not connected",
            bg="#F7F8F9", fg="#78909C",
            font=("Consolas", 8)
        )
        self.wave_status.grid(row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 4))

        self.rep_entry = tk.Entry(meas, justify="center", width=11)
        self.rep_entry.insert(0, "1000")
        add_row(4, "Rep. rate (Hz)", self.rep_entry)

        # ---------- 3. Shutter / live ----------
        sh = tk.LabelFrame(
            self.left,
            text=" 3. SHUTTER / LIVE ",
            bg="#F7F8F9",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        sh.pack(fill=tk.X, padx=10, pady=6)
        sh.grid_columnconfigure(0, weight=1)
        sh.grid_columnconfigure(1, weight=1)

        tk.Label(
            sh, text="SC10 COM",
            bg="#F7F8F9", fg="#455A64",
            font=("맑은 고딕", 8, "bold")
        ).grid(row=0, column=0, sticky="w", padx=8, pady=5)

        self.com_var = tk.StringVar(value="COM6")
        self.com_combo = ttk.Combobox(
            sh, textvariable=self.com_var,
            width=10, state="normal"
        )
        self.com_combo.grid(row=0, column=1, padx=4, pady=5, sticky="ew")

        tk.Button(
            sh, text="↻",
            width=3, bg="#607D8B", fg="white",
            relief=tk.FLAT,
            command=self.refresh_com_ports
        ).grid(row=0, column=2, padx=4, pady=5)

        self.on_btn = tk.Button(
            sh, text="🟢 OPEN",
            height=2,
            bg="#4CAF50", fg="white",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=self.shutter_on
        )
        self.on_btn.grid(row=1, column=0, columnspan=2, sticky="ew", padx=5, pady=5)

        self.off_btn = tk.Button(
            sh, text="🔴 CLOSE",
            height=2,
            bg="#5C0E0E", fg="#EF9A9A",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=self.shutter_off
        )
        self.off_btn.grid(row=1, column=2, sticky="ew", padx=5, pady=5)

        # ---------- 4. Energy density live readout ----------
        density = tk.LabelFrame(
            self.left,
            text=" 4. LIVE ENERGY DENSITY ",
            bg="#102027",
            fg="#76FF03",
            font=("맑은 고딕", 9, "bold")
        )
        density.pack(fill=tk.X, padx=10, pady=6)

        self.density_readout = tk.Label(
            density,
            text=(
                "ENERGY DENSITY\n"
                "---- J/cm²\n\n"
                "BEAM AREA   ---- mm²\n"
                "PULSE ENERGY ---- µJ\n"
                "SOURCE: FLIR PROFILER"
            ),
            bg="#102027", fg="#76FF03",
            font=("Consolas", 10, "bold"),
            justify="left", anchor="w",
            padx=10, pady=8
        )
        self.density_readout.pack(fill=tk.X)

        # ---------- 5. Capture / save ----------
        cap = tk.LabelFrame(
            self.left,
            text=" 5. CAPTURE / SAVE ",
            bg="#F7F8F9",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        cap.pack(fill=tk.X, padx=10, pady=6)

        capture_buttons = [
            ("🛑 CAPTURE CURRENT", "#E65100", self.capture_current),
            ("💾 SAVE LATEST CSV", "#FF9800", self.save_capture_csv),
            ("💾 SAVE ALL CAPTURES", "#1565C0", self.save_accumulated_csv),
            ("🖼 SAVE GRAPH PNG", "#546E7A", self.save_graph_png),
            ("🧹 CLEAR HISTORY", "#757575", self.clear_capture_history),
        ]
        for label, color, cmd in capture_buttons:
            tk.Button(
                cap, text=label, bg=color, fg="white",
                font=("맑은 고딕", 8, "bold"),
                relief=tk.FLAT, command=cmd
            ).pack(fill=tk.X, padx=8, pady=2)

        # Bottom compact status line
        self.status_label = tk.Label(
            self.left,
            text="상태: 장비 연결 중...",
            bg="#F7F8F9", fg="#1565C0",
            font=("맑은 고딕", 8, "bold"),
            wraplength=310,
            justify="left"
        )
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=10)

        # ------------------------------------------------------------
        # RIGHT: clean 2×2 analysis dashboard
        # ------------------------------------------------------------
        right = tk.Frame(main, bg="#1E1E1E", padx=8, pady=8)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        dash = tk.Frame(right, bg="#1E1E1E")
        dash.pack(fill=tk.X, pady=(0, 6))

        self.power_label = tk.Label(
            dash, text="POWER: ---- mW",
            bg="#1E1E1E", fg="#00FFFF",
            font=("Consolas", 17, "bold")
        )
        self.power_label.pack(side=tk.LEFT, padx=10)

        self.density_label = tk.Label(
            dash, text="ENERGY DENSITY: ---- J/cm²",
            bg="#1E1E1E", fg="#76FF03",
            font=("Consolas", 17, "bold")
        )
        self.density_label.pack(side=tk.RIGHT, padx=10)

        graphs = tk.Frame(right, bg="#1E1E1E")
        graphs.pack(fill=tk.BOTH, expand=True)
        graphs.grid_rowconfigure(0, weight=2)
        graphs.grid_rowconfigure(1, weight=1)
        graphs.grid_columnconfigure(0, weight=1)
        graphs.grid_columnconfigure(1, weight=1)

        livef = tk.LabelFrame(
            graphs, text=" LIVE PL / ASE SPECTRUM ",
            fg="#00FF66", bg="#1E1E1E",
            font=("맑은 고딕", 10, "bold")
        )
        livef.grid(row=0, column=0, sticky="nsew", padx=(0, 4), pady=(0, 4))
        self.canvas = tk.Canvas(
            livef, bg="#1E1E1E",
            highlightthickness=0
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)

        capf = tk.LabelFrame(
            graphs, text=" CAPTURED / REFERENCE (ACCUMULATED) ",
            fg="#FF9800", bg="#1E1E1E",
            font=("맑은 고딕", 10, "bold")
        )
        capf.grid(row=0, column=1, sticky="nsew", padx=(4, 0), pady=(0, 4))
        self.capture_canvas = tk.Canvas(
            capf, bg="#1E1E1E",
            highlightthickness=0
        )
        self.capture_canvas.pack(fill=tk.BOTH, expand=True)
        self.capture_label = tk.Label(
            capf, text="Captured history: 0",
            bg="#1E1E1E", fg="#FF9800",
            font=("Consolas", 9, "bold"),
            justify="left", anchor="w"
        )
        self.capture_label.pack(fill=tk.X, padx=10, pady=3)
        self.capture_hint = tk.Label(
            capf, text="CAPTURE마다 다른 색으로 누적 표시",
            bg="#1E1E1E", fg="#90A4AE",
            font=("맑은 고딕", 8)
        )
        self.capture_hint.pack(fill=tk.X, padx=10, pady=(0, 4))

        peakf = tk.LabelFrame(
            graphs, text=" POWER vs PEAK INTENSITY ",
            fg="#FF5252", bg="#1E1E1E",
            font=("맑은 고딕", 9, "bold")
        )
        peakf.grid(row=1, column=0, sticky="nsew", padx=(0, 4), pady=(4, 0))
        self.power_peak_canvas = tk.Canvas(
            peakf, bg="#1E1E1E",
            highlightthickness=0
        )
        self.power_peak_canvas.pack(fill=tk.BOTH, expand=True)

        intf = tk.LabelFrame(
            graphs, text=" POWER vs INTEGRATED INTENSITY ",
            fg="#69F0AE", bg="#1E1E1E",
            font=("맑은 고딕", 9, "bold")
        )
        intf.grid(row=1, column=1, sticky="nsew", padx=(4, 0), pady=(4, 0))
        self.power_integrated_canvas = tk.Canvas(
            intf, bg="#1E1E1E",
            highlightthickness=0
        )
        self.power_integrated_canvas.pack(fill=tk.BOTH, expand=True)

        self.refresh_com_ports()

    def set_hw_status(self,key,ok,text=None):
        self.hw_connected[key] = bool(ok)
        label = text or ('CONNECTED' if ok else 'DISCONNECTED')
        self.hw_buttons[key].config(
            text=f'● {label}',
            bg='#2E7D32' if ok else '#CFD8DC',
            fg='white' if ok else '#455A64'
        )
        if hasattr(self, 'hw_summary'):
            n = sum(self.hw_connected.values())
            self.hw_summary.config(
                text=f'{n} / 4 devices ready',
                fg='#2E7D32' if n == 4 else ('#E65100' if n > 0 else '#607D8B')
            )
    def set_status(self,text,color='#1565C0'): self.window.after(0,lambda:self.status_label.config(text=f'상태: {text}',fg=color))
    def refresh_com_ports(self):
        ports=[p.device for p in list_ports.comports()]; cur=self.com_var.get().strip(); self.com_combo['values']=ports
        if cur in ports: self.com_var.set(cur)
        elif ports: self.com_var.set(ports[0])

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
        if not self.shutter or not self.shutter.is_open:messagebox.showerror('SC10 미연결','먼저 SC10 셔터를 연결해 주세요.'); return
        self.send_shutter_cmd('ens'); self.update_shutter_buttons(True); self.is_live=True; self.live_loop(); self.set_status('셔터 OPEN / LIVE 측정 중','#2E7D32')
    def shutter_off(self):
        if not self.shutter or not self.shutter.is_open:messagebox.showerror('SC10 미연결','SC10 셔터가 연결되어 있지 않습니다.'); return
        self.send_shutter_cmd('dis'); self.is_live=False; self.update_shutter_buttons(False); self.set_status('셔터 CLOSED / LIVE 정지','#D35400')
    def update_shutter_buttons(self,opened):
        self.on_btn.config(bg='#1B5E20' if opened else '#4CAF50',fg='#A5D6A7' if opened else 'white',relief=tk.SUNKEN if opened else tk.RAISED); self.off_btn.config(bg='#D32F2F' if opened else '#5C0E0E',fg='white' if opened else '#EF9A9A',relief=tk.RAISED if opened else tk.SUNKEN)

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
                self.beam_area_cm2=area_um2*1e-8
                self.beam_area_mm2=area_um2*1e-6
            else:
                self.beam_area_cm2=np.nan; self.beam_area_mm2=np.nan
        except Exception:
            pass

    def update_energy_density(self, power_mw):
        self.read_beam_profiler_state()
        try: rep=float(self.rep_entry.get())
        except Exception: rep=np.nan
        if np.isfinite(power_mw) and np.isfinite(rep) and rep>0:
            self.pulse_energy_uj=(power_mw/rep)*1000.0
        else:
            self.pulse_energy_uj=np.nan
        if np.isfinite(self.pulse_energy_uj) and np.isfinite(self.beam_area_cm2) and self.beam_area_cm2>0:
            self.energy_density_j_cm2=(self.pulse_energy_uj*1e-6)/self.beam_area_cm2
        else:
            self.energy_density_j_cm2=np.nan
        if np.isfinite(self.energy_density_j_cm2):
            density=f'{self.energy_density_j_cm2:.5g}'
            self.density_label.config(text=f'ENERGY DENSITY: {density} J/cm²')
            self.density_readout.config(text=f'ENERGY DENSITY\n{density} J/cm²\n\nBEAM AREA  {self.beam_area_mm2:.5g} mm²\nPULSE ENERGY {self.pulse_energy_uj:.5g} µJ\nREP RATE   {rep:.5g} Hz\nSOURCE: FLIR PROFILER')
        else:
            self.density_label.config(text='ENERGY DENSITY: ---- J/cm²')
            area_txt=f'{self.beam_area_mm2:.5g} mm²' if np.isfinite(self.beam_area_mm2) else '---- mm²'
            pulse_txt=f'{self.pulse_energy_uj:.5g} µJ' if np.isfinite(self.pulse_energy_uj) else '---- µJ'
            self.density_readout.config(text=f'ENERGY DENSITY\n---- J/cm²\n\nBEAM AREA  {area_txt}\nPULSE ENERGY {pulse_txt}\nSOURCE: FLIR PROFILER')

    def capture_current(self):
        if self.latest_spectrum is None:
            messagebox.showwarning(
                '데이터 없음',
                '먼저 SHUTTER OPEN으로 실제 스펙트럼을 받아 주세요.'
            )
            return

        # Capture 당시의 독립 복사본을 history에 추가
        spectrum = self.latest_spectrum.copy()
        wavelength = (
            self.latest_wavelength.copy()
            if self.latest_wavelength is not None
            else self.get_wavelength_axis()
        )
        power = float(self.latest_power_mw) if np.isfinite(self.latest_power_mw) else np.nan
        density = float(self.energy_density_j_cm2) if np.isfinite(self.energy_density_j_cm2) else np.nan

        capture = {
            'index': len(self.capture_history) + 1,
            'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
            'spectrum': spectrum,
            'wavelength': wavelength,
            'power_mw': power,
            'density_j_cm2': density,
            'peak': float(np.max(spectrum)),
            'integrated': float(np.sum(spectrum)),
        }
        self.capture_history.append(capture)

        # 마지막 캡처는 기존 변수에도 유지
        self.captured_spectrum = spectrum.copy()
        self.captured_wavelength = wavelength.copy()
        self.captured_power_mw = power
        self.captured_density = density

        density_txt = (
            f'{density:.5g} J/cm²'
            if np.isfinite(density) else '----'
        )
        power_txt = (
            f'{power:.4g} mW'
            if np.isfinite(power) else '----'
        )

        self.capture_label.config(
            text=(
                f'Captured history: {len(self.capture_history)}\n'
                f'Latest: #{capture["index"]}  {capture["timestamp"]}\n'
                f'Power = {power_txt}\n'
                f'Peak = {capture["peak"]:.1f}\n'
                f'Integrated = {capture["integrated"]:.1f}\n'
                f'Energy density = {density_txt}'
            )
        )

        self.draw_captured_spectrum()
        self.draw_power_relationships()
        self.set_status(
            f'CAPTURE #{capture["index"]} 저장 완료 — 누적 {len(self.capture_history)}개',
            '#2E7D32'
        )

    def clear_capture_history(self):
        if not self.capture_history:
            return

        if not messagebox.askyesno(
            '누적 데이터 삭제',
            f'현재 누적된 캡처 {len(self.capture_history)}개를 모두 지울까요?'
        ):
            return

        self.capture_history.clear()
        self.captured_spectrum = None
        self.captured_wavelength = None
        self.captured_power_mw = None
        self.captured_density = None
        self.capture_label.config(text='Captured history: 0')
        self.capture_canvas.delete('all')
        self.power_peak_canvas.delete('all')
        self.power_integrated_canvas.delete('all')
        self.set_status('누적 캡처 데이터를 모두 삭제했습니다.', '#757575')

    def draw_captured_spectrum(self):
        c = self.capture_canvas
        c.delete('all')

        if not self.capture_history:
            c.create_text(
                max(c.winfo_width(), 320) / 2,
                max(c.winfo_height(), 300) / 2,
                text='NO CAPTURED SPECTRA',
                fill='#475569',
                font=('Consolas', 11, 'bold')
            )
            return

        W = max(c.winfo_width(), 380)
        H = max(c.winfo_height(), 350)
        pl, pr, pt, pb = 48, 15, 25, 48
        gw, gh = W - pl - pr, H - pt - pb

        # 모든 누적 스펙트럼의 x/y 범위를 공통으로 잡아 같은 그래프 위에 겹침
        valid_caps = []
        for cap in self.capture_history:
            x = np.asarray(cap['wavelength'], dtype=float)
            y = np.nan_to_num(np.asarray(cap['spectrum'], dtype=float), nan=0.0)
            if len(x) == len(y) and len(x) > 1:
                valid_caps.append((cap, x, y))

        if not valid_caps:
            return

        xmin = min(float(np.min(x)) for _, x, _ in valid_caps)
        xmax = max(float(np.max(x)) for _, x, _ in valid_caps)
        ymax_raw = max(float(np.max(y)) for _, _, y in valid_caps)
        if xmax <= xmin:
            xmax = xmin + 1.0
        ymax = ymax_raw * 1.08 if ymax_raw > 0 else 1.0

        # Grid
        for i in range(6):
            f = i / 5.0
            xx = pl + f * gw
            yy = pt + f * gh

            c.create_line(xx, pt, xx, H - pb, fill='#252525')
            c.create_line(pl, yy, W - pr, yy, fill='#252525')

            xv = xmin + f * (xmax - xmin)
            yv = ymax - f * ymax

            c.create_text(
                xx, H - pb + 13,
                text=f'{xv:.0f}',
                fill='#777777',
                font=('Consolas', 7),
                anchor='n'
            )
            c.create_text(
                pl - 5, yy,
                text=f'{yv:.0f}',
                fill='#777777',
                font=('Consolas', 7),
                anchor='e'
            )

        c.create_line(pl, pt, pl, H - pb, fill='#777777')
        c.create_line(pl, H - pb, W - pr, H - pb, fill='#777777')
        c.create_text(
            pl + gw / 2, H - 13,
            text='Wavelength (nm)',
            fill='white',
            font=('맑은 고딕', 8, 'bold')
        )
        c.create_text(
            14, pt + gh / 2,
            text='Intensity',
            fill='white',
            angle=90,
            font=('맑은 고딕', 8, 'bold')
        )

        # 누적 스펙트럼을 서로 다른 색으로 overlay
        for idx, (cap, x, y) in enumerate(valid_caps):
            color = self.capture_colors[idx % len(self.capture_colors)]
            pts = []

            for xi, yi in zip(x, y):
                px = pl + (xi - xmin) / (xmax - xmin) * gw
                py = H - pb - (yi / ymax) * gh
                py = max(pt, min(H - pb, py))
                pts.append((px, py))

            for a, b in zip(pts[:-1], pts[1:]):
                c.create_line(
                    a[0], a[1], b[0], b[1],
                    fill=color, width=1.8
                )

        # 범례: 최근 캡처부터 최대 10개
        legend_x = pl + 8
        legend_y = pt + 8
        legend_w = min(gw * 0.46, 180)

        c.create_rectangle(
            legend_x - 4, legend_y - 4,
            legend_x + legend_w, legend_y + min(150, 18 * len(valid_caps)) + 4,
            fill='#121212', outline='#333333'
        )

        for idx, (cap, _, _) in enumerate(valid_caps[-10:]):
            actual_idx = len(valid_caps) - 10 + idx if len(valid_caps) > 10 else idx
            color = self.capture_colors[actual_idx % len(self.capture_colors)]
            yy = legend_y + idx * 18

            c.create_line(
                legend_x, yy + 6,
                legend_x + 16, yy + 6,
                fill=color, width=3
            )
            ptxt = (
                f'{cap["power_mw"]:.2f} mW'
                if np.isfinite(cap["power_mw"]) else 'Power --'
            )
            c.create_text(
                legend_x + 21, yy + 6,
                text=f'#{cap["index"]}  {ptxt}',
                fill='#E0E0E0',
                font=('Consolas', 7),
                anchor='w'
            )

    def draw_power_relationships(self):
        """Draw Power vs Peak and Power vs Integrated intensity from captures."""
        def draw_scatter(canvas, xs, ys, title_x, title_y, point_color):
            canvas.delete('all')
            W = max(canvas.winfo_width(), 320)
            H = max(canvas.winfo_height(), 220)
            pl, pr, pt, pb = 58, 18, 18, 42
            gw, gh = W - pl - pr, H - pt - pb

            if len(xs) == 0:
                canvas.create_text(
                    W/2, H/2,
                    text='NO CAPTURE DATA',
                    fill='#475569',
                    font=('Consolas', 10, 'bold')
                )
                return

            x = np.asarray(xs, dtype=float)
            y = np.asarray(ys, dtype=float)
            good = np.isfinite(x) & np.isfinite(y)
            x, y = x[good], y[good]

            if len(x) == 0:
                canvas.create_text(
                    W/2, H/2,
                    text='NO VALID DATA',
                    fill='#475569',
                    font=('Consolas', 10, 'bold')
                )
                return

            xmin, xmax = float(np.min(x)), float(np.max(x))
            ymin, ymax = float(np.min(y)), float(np.max(y))

            if xmax <= xmin:
                dx = max(abs(xmin) * 0.1, 1.0)
                xmin -= dx
                xmax += dx
            else:
                xpad = 0.08 * (xmax - xmin)
                xmin -= xpad
                xmax += xpad

            if ymax <= ymin:
                dy = max(abs(ymax) * 0.1, 1.0)
                ymin -= 0.02 * dy
                ymax += dy
            else:
                ypad = 0.10 * (ymax - ymin)
                ymin = max(0.0, ymin - 0.03 * ypad)
                ymax += ypad

            # Grid and tick labels
            for i in range(5):
                f = i / 4.0
                gx = pl + f * gw
                gy = pt + f * gh
                xv = xmin + f * (xmax - xmin)
                yv = ymax - f * (ymax - ymin)

                canvas.create_line(gx, pt, gx, H - pb, fill='#252525')
                canvas.create_line(pl, gy, W - pr, gy, fill='#252525')
                canvas.create_text(
                    gx, H - pb + 12,
                    text=f'{xv:.3g}',
                    fill='#777777',
                    font=('Consolas', 7),
                    anchor='n'
                )
                canvas.create_text(
                    pl - 5, gy,
                    text=f'{yv:.3g}',
                    fill='#777777',
                    font=('Consolas', 7),
                    anchor='e'
                )

            canvas.create_line(pl, pt, pl, H-pb, fill='#777777')
            canvas.create_line(pl, H-pb, W-pr, H-pb, fill='#777777')

            canvas.create_text(
                pl + gw/2, H - 11,
                text=title_x,
                fill='white',
                font=('맑은 고딕', 8, 'bold')
            )
            canvas.create_text(
                13, pt + gh/2,
                text=title_y,
                fill='white',
                angle=90,
                font=('맑은 고딕', 8, 'bold')
            )

            # Keep capture colors tied to capture index.
            for cap in self.capture_history:
                px = cap['power_mw']
                py = cap['peak'] if title_y.startswith('Peak') else cap['integrated']
                if not np.isfinite(px) or not np.isfinite(py):
                    continue

                sx = pl + (px - xmin) / (xmax - xmin) * gw
                sy = H - pb - (py - ymin) / (ymax - ymin) * gh
                color = self.capture_colors[(cap['index'] - 1) % len(self.capture_colors)]

                canvas.create_oval(
                    sx-4, sy-4, sx+4, sy+4,
                    fill=color, outline='#FFFFFF'
                )
                canvas.create_text(
                    sx + 6, sy - 7,
                    text=f'#{cap["index"]}',
                    fill='#D0D0D0',
                    font=('Consolas', 7),
                    anchor='w'
                )

            # Linear fit when there are at least two valid points.
            if len(x) >= 2:
                try:
                    slope, intercept = np.polyfit(x, y, 1)
                    xa, xb = xmin, xmax
                    ya, yb = slope*xa + intercept, slope*xb + intercept
                    sa = pl + (xa-xmin)/(xmax-xmin)*gw
                    sb = pl + (xb-xmin)/(xmax-xmin)*gw
                    sy_a = H-pb-(ya-ymin)/(ymax-ymin)*gh
                    sy_b = H-pb-(yb-ymin)/(ymax-ymin)*gh
                    canvas.create_line(
                        sa, sy_a, sb, sy_b,
                        fill=point_color, width=1, dash=(4, 3)
                    )
                except Exception:
                    pass

            # Summary text
            canvas.create_text(
                pl + 7, pt + 6,
                text=f'N = {len(x)}',
                fill='#AAAAAA',
                font=('Consolas', 7),
                anchor='nw'
            )

        powers = [cap['power_mw'] for cap in self.capture_history]
        peaks = [cap['peak'] for cap in self.capture_history]
        integrals = [cap['integrated'] for cap in self.capture_history]

        draw_scatter(
            self.power_peak_canvas,
            powers, peaks,
            'Power (mW)',
            'Peak Intensity',
            '#FF5252'
        )
        draw_scatter(
            self.power_integrated_canvas,
            powers, integrals,
            'Power (mW)',
            'Integrated Intensity',
            '#69F0AE'
        )

    def save_accumulated_csv(self):
        if not self.capture_history:
            messagebox.showwarning(
                '데이터 없음',
                '누적된 CAPTURE가 없습니다.'
            )
            return

        path = filedialog.asksaveasfilename(
            initialfile='PL_ASE_Accumulated_Spectra.csv',
            defaultextension='.csv',
            filetypes=[('CSV files', '*.csv')]
        )
        if not path:
            return

        try:
            # Wavelength를 첫 캡처의 축으로 사용하고,
            # 각 캡처를 별도 intensity 열로 저장
            base_wavelength = np.asarray(
                self.capture_history[0]['wavelength'],
                dtype=float
            )

            with open(path, 'w', encoding='utf-8-sig') as f:
                f.write('# OMDL PL / ASE accumulated spectra\n')
                f.write(f'# Number_of_captures,{len(self.capture_history)}\n')

                for cap in self.capture_history:
                    density = (
                        f'{cap["density_j_cm2"]:.10g}'
                        if np.isfinite(cap["density_j_cm2"]) else ''
                    )
                    power = (
                        f'{cap["power_mw"]:.10g}'
                        if np.isfinite(cap["power_mw"]) else ''
                    )
                    f.write(
                        f'# Capture_{cap["index"]},'
                        f'Time={cap["timestamp"]},'
                        f'Power_mW={power},'
                        f'EnergyDensity_J_cm2={density},'
                        f'Peak={cap["peak"]:.10g},'
                        f'Integrated={cap["integrated"]:.10g}\n'
                    )

                headers = ['Wavelength_nm']
                spectra = []

                # 길이가 다른 경우에는 각 캡처 축을 그대로 따로 저장하기 어려우므로
                # 공통 축이 같은 경우에 우선 누적 열 형식으로 저장
                same_axis = True
                for cap in self.capture_history:
                    x = np.asarray(cap['wavelength'], dtype=float)
                    if len(x) != len(base_wavelength) or not np.allclose(
                        x, base_wavelength, rtol=1e-7, atol=1e-7
                    ):
                        same_axis = False
                        break

                if same_axis:
                    for cap in self.capture_history:
                        headers.append(
                            f'Capture_{cap["index"]}_Power_mW_{cap["power_mw"]:.4g}'
                        )
                        spectra.append(np.asarray(cap['spectrum'], dtype=float))

                    f.write(','.join(headers) + '\n')
                    for i, wl in enumerate(base_wavelength):
                        row = [f'{wl:.8f}']
                        row.extend(f'{s[i]:.6f}' for s in spectra)
                        f.write(','.join(row) + '\n')
                else:
                    # 파장축이 다른 경우: 긴 형식(long format)으로 저장
                    f.write(
                        'Capture,Timestamp,Power_mW,EnergyDensity_J_cm2,'
                        'Wavelength_nm,Intensity\n'
                    )
                    for cap in self.capture_history:
                        for wl, inten in zip(
                            cap['wavelength'],
                            cap['spectrum']
                        ):
                            f.write(
                                f'{cap["index"]},{cap["timestamp"]},'
                                f'{cap["power_mw"]:.10g},'
                                f'{cap["density_j_cm2"]:.10g},'
                                f'{wl:.8f},{inten:.6f}\n'
                            )

            messagebox.showinfo(
                '저장 완료',
                f'누적 스펙트럼 {len(self.capture_history)}개를 저장했습니다.'
            )
            self.set_status('누적 PL/ASE CSV 저장 완료', '#2E7D32')

        except Exception as e:
            messagebox.showerror(
                '저장 오류',
                f'누적 CSV 저장 실패:\n{e}'
            )

    def redraw_current(self):
        if self.latest_spectrum is not None:
            self.update_energy_density(self.latest_power_mw)
            self.redraw_spectrum(
                self.latest_spectrum,
                self.latest_wavelength,
                self.latest_power_mw
            )
            self.draw_captured_spectrum()
            self.draw_power_relationships()
        else:
            self.draw_empty_chart()
            self.draw_power_relationships()

    def redraw_spectrum(self,spectrum,wavelength,power):
        self.canvas.delete('all'); W=max(self.canvas.winfo_width(),700); H=max(self.canvas.winfo_height(),500); pl,pr,pt,pb=70,25,35,55; gw,gh=W-pl-pr,H-pt-pb; y=np.nan_to_num(np.asarray(spectrum,float),nan=0); x=np.asarray(wavelength,float) if wavelength is not None and len(wavelength)==len(y) else np.arange(len(y),dtype=float); xlabel='Wavelength (nm)' if wavelength is not None and len(wavelength)==len(y) else 'Pixel'; xmin,xmax=float(np.min(x)),float(np.max(x)); xmax=xmax if xmax>xmin else xmin+1
        if self.auto_scale_var.get():
            ymin,ymax=float(np.min(y)),float(np.max(y)); ymax=ymax if ymax>ymin else ymin+1; m=max((ymax-ymin)*.08,1); ymin-=m*.15; ymax+=m
        else:ymin=0; ymax=float(self.ymax_entry.get() or 5000); ymax=max(ymax,1)
        for i in range(6):
            f=i/5; xx=pl+f*gw; yy=pt+f*gh; self.canvas.create_line(xx,pt,xx,H-pb,fill='#252525'); self.canvas.create_line(pl,yy,W-pr,yy,fill='#252525'); self.canvas.create_text(xx,H-pb+16,text=f'{xmin+f*(xmax-xmin):.1f}',fill='#888',font=('Consolas',8),anchor='n'); self.canvas.create_text(pl-8,yy,text=f'{ymax-f*(ymax-ymin):.0f}',fill='#888',font=('Consolas',8),anchor='e')
        self.canvas.create_line(pl,pt,pl,H-pb,fill='#888',width=1.5); self.canvas.create_line(pl,H-pb,W-pr,H-pb,fill='#888',width=1.5); self.canvas.create_text(22,pt+gh/2,text='Intensity (a.u.)',fill='white',angle=90,font=('맑은 고딕',10,'bold')); self.canvas.create_text(pl+gw/2,H-17,text=xlabel,fill='white',font=('맑은 고딕',10,'bold'))
        pts=[]
        for xi,yi in zip(x,y): pts.append((pl+(xi-xmin)/(xmax-xmin)*gw,H-pb-(yi-ymin)/(ymax-ymin)*gh))
        for a,b in zip(pts[:-1],pts[1:]):self.canvas.create_line(a[0],a[1],b[0],b[1],fill='#00FF66',width=1.5)
        peak=float(np.max(y)); integ=float(np.sum(y)); self.power_label.config(text=f'POWER: {power:.4f} mW' if np.isfinite(power) else 'POWER: ---- mW'); self.readout.config(text=f'POWER: {power:.4g} mW\nPEAK: {peak:.1f}\nINTEGRATED: {integ:.1f}' if np.isfinite(power) else f'POWER: ---- mW\nPEAK: {peak:.1f}\nINTEGRATED: {integ:.1f}')

    def draw_empty_chart(self):
        self.canvas.delete('all'); W=max(self.canvas.winfo_width(),700); H=max(self.canvas.winfo_height(),500); pl,pr,pt,pb=70,25,35,55; self.canvas.create_line(pl,pt,pl,H-pb,fill='#666'); self.canvas.create_line(pl,H-pb,W-pr,H-pb,fill='#666'); self.canvas.create_text(W/2,H/2,text='WAITING FOR SC10 OPEN / ANDOR ACQUISITION',fill='#475569',font=('Consolas',12,'bold')); self.canvas.create_text(22,H/2,text='Intensity (a.u.)',fill='white',angle=90,font=('맑은 고딕',10,'bold')); self.canvas.create_text(W/2,H-17,text='Wavelength (nm)',fill='white',font=('맑은 고딕',10,'bold'))

    def save_capture_csv(self):
        if self.captured_spectrum is None:messagebox.showwarning('데이터 없음','먼저 CAPTURE CURRENT를 눌러 주세요.'); return
        p=filedialog.asksaveasfilename(initialfile='PL_ASE_Captured.csv',defaultextension='.csv',filetypes=[('CSV files','*.csv')]);
        if not p:return
        try:
            with open(p,'w',encoding='utf-8-sig') as f:
                f.write('# OMDL PL / ASE Acquisition\n'); f.write(f'# Power_mW,{self.captured_power_mw}\n'); f.write(f'# Pulse_energy_uJ,{self.pulse_energy_uj}\n'); f.write(f'# Beam_area_mm2,{self.beam_area_mm2}\n'); f.write(f'# Energy_density_J_cm2,{self.captured_density}\n'); f.write('Wavelength_nm,Intensity_Count\n');
                for x,y in zip(self.captured_wavelength,self.captured_spectrum):f.write(f'{x:.8f},{y:.6f}\n')
            messagebox.showinfo('저장 완료','Captured PL/ASE 스펙트럼을 CSV로 저장했습니다.')
        except Exception as e:messagebox.showerror('저장 오류',str(e))

    def save_graph_png(self):
        try:from PIL import ImageGrab
        except ImportError:messagebox.showerror('Pillow 필요','PNG 저장에는 Pillow가 필요합니다.'); return
        p=filedialog.asksaveasfilename(initialfile='PL_ASE_Spectrum.png',defaultextension='.png',filetypes=[('PNG files','*.png')]);
        if not p:return
        try:
            x,y,w,h=self.canvas.winfo_rootx(),self.canvas.winfo_rooty(),self.canvas.winfo_width(),self.canvas.winfo_height(); ImageGrab.grab(bbox=(x,y,x+w,y+h)).save(p); messagebox.showinfo('저장 완료','그래프 PNG를 저장했습니다.')
        except Exception as e:messagebox.showerror('저장 오류',str(e))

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
        self.window.destroy()

if __name__=='__main__':
    root=tk.Tk(); app=PLAseAcquisitionVI(root); root.mainloop()

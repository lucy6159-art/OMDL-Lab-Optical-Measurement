import ctypes
import os
import time
import csv
import threading
import tkinter as tk
from tkinter import messagebox, filedialog, ttk
import numpy as np
import serial
import pyvisa

# 고해상도 모니터 캡처 밀림 방지
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except:
    pass

try:
    from PIL import ImageGrab
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    from pylablib.devices import Thorlabs
    HAS_PYLABLIB = True
except ImportError:
    HAS_PYLABLIB = False

class DiscreteStepScanSuiteVI:
    def __init__(self, window):
        self.window = window
        self.window.title("OMDL Integrated Auto-Scan & Spectral Analysis Suite")
        self.window.geometry("1650x980")
        self.window.config(bg="#ECEFF1")

        self.motor = None
        self.andor = None
        self.shamrock = None
        self.shutter = None
        self.rm = None
        self.pm = None

        self.num_channels = 1024
        self.is_running = False
        self.scan_results = []
        self.overlay_colors = ["#D32F2F", "#1B5E20", "#311B92", "#E65100", "#006064", "#0D47A1", "#C2185B", "#F57C00", "#5D4037", "#455A64"]

        # ==========================================
        # 1. 최상단 타이틀 바
        # ==========================================
        self.top_bar = tk.Frame(self.window, bg="#37474F", height=45)
        self.top_bar.pack(fill=tk.X, side=tk.TOP)
        self.top_bar.pack_propagate(False)

        title_lbl = tk.Label(
            self.top_bar, 
            text="DISCRETE POWER-DRIVEN SCAN & SPECTROMETRY SUITE (SMART FEEDBACK)", 
            fg="#FFFFFF", bg="#37474F", font=("Consolas", 14, "bold")
        )
        title_lbl.pack(side=tk.LEFT, padx=15, pady=10)

        self.main_container = tk.Frame(self.window, bg="#ECEFF1")
        self.main_container.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # ==========================================
        # 2. 좌측 제어 사이드바 (Left Bar) - 표 포함
        # ==========================================
        self.sidebar = tk.Frame(self.main_container, width=380, bg="#FFFFFF", bd=1, relief=tk.RIDGE)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 5))
        self.sidebar.pack_propagate(False)

        # [2-1] 하드웨어 연결 상태
        self.hw_frame = tk.LabelFrame(self.sidebar, text=" 1. Hardware Connection ", bg="#FFFFFF", font=("맑은 고딕", 9, "bold"), fg="#1565C0")
        self.hw_frame.pack(fill=tk.X, padx=10, pady=2)
        
        hw_list = [("Step Motor", "motor"), ("Andor CCD", "ccd"), ("Spectrometer", "spec"), ("Shutter", "shutter"), ("Power Meter", "pm")]
        self.status_widgets = {}
        for idx, (label_text, key) in enumerate(hw_list):
            tk.Label(self.hw_frame, text=label_text, font=("Consolas", 9, "bold"), bg="#FFFFFF").grid(row=idx, column=0, padx=10, pady=2, sticky="w")
            btn = tk.Button(self.hw_frame, text="Wait", font=("맑은 고딕", 8, "bold"), bg="#E53935", fg="white", width=12, relief=tk.SOLID, bd=1)
            btn.grid(row=idx, column=1, padx=10, pady=2)
            self.status_widgets[key] = btn

        # [2-2] 광학 및 스캔 파라미터
        self.opt_frame = tk.LabelFrame(self.sidebar, text=" 2. Optical & Scan Params ", bg="#FFFFFF", font=("맑은 고딕", 9, "bold"), fg="#1565C0")
        self.opt_frame.pack(fill=tk.X, padx=10, pady=2)

        params = [
            ("Motor Serial", "27260520", "entry_motor_serial"),
            ("Shutter Port", "COM8", "entry_shutter_port"),
            ("Exposure (s)", "0.1", "entry_exp"),
            ("Start Pwr(mW)", "5.0", "entry_start"),
            ("End Pwr(mW)", "30.0", "entry_end"),
            ("Step Pwr(mW)", "5.0", "entry_step"),
            ("Tol (±mW)", "0.5", "entry_tol")
        ]
        
        for idx, (label_text, default_val, attr_name) in enumerate(params):
            color = "#D32F2F" if "Exposure" in label_text else "black"
            tk.Label(self.opt_frame, text=label_text, font=("Consolas", 9, "bold"), fg=color, bg="#FFFFFF").grid(row=idx, column=0, padx=10, pady=2, sticky="w")
            entry = tk.Entry(self.opt_frame, width=12, justify="center", font=("Consolas", 9, "bold"))
            entry.insert(0, default_val)
            entry.grid(row=idx, column=1, padx=10, pady=2)
            setattr(self, attr_name, entry)

        # [2-3] 작동 버튼부 (모두 흰색 글자)
        self.btn_frame = tk.Frame(self.sidebar, bg="#FFFFFF")
        self.btn_frame.pack(fill=tk.X, padx=10, pady=5)

        self.btn_start_scan = tk.Button(self.btn_frame, text="▶ START SCAN", font=("Consolas", 11, "bold"), bg="#1976D2", fg="white", height=2, command=self.start_scan)
        self.btn_start_scan.pack(fill=tk.X, pady=(0, 2))
        
        self.btn_stop_scan = tk.Button(self.btn_frame, text="■ STOP SCAN", font=("Consolas", 11, "bold"), bg="#E53935", fg="white", height=2, state=tk.DISABLED, command=self.stop_scan)
        self.btn_stop_scan.pack(fill=tk.X, pady=(0, 5))

        self.btn_clear = tk.Button(self.btn_frame, text="🗑️ CLEAR ALL", font=("Consolas", 9, "bold"), bg="#757575", fg="white", command=self.clear_all_data)
        self.btn_clear.pack(fill=tk.X, pady=(0, 2))

        # [2-4] 히스토리 표 (왼쪽 바로 이동)
        self.f_history = tk.LabelFrame(self.sidebar, text=" 3. Target Power Scan History ", font=("맑은 고딕", 9, "bold"), bg="#FFFFFF", fg="#424242")
        self.f_history.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        # 💡 [요청사항] 1. Label, 2. Power, 3. Peak Int, 4. Integ Area
        cols = ("Label", "Power(mW)", "Peak Int.", "Integ.Area")
        self.tree_history = ttk.Treeview(self.f_history, columns=cols, show="headings", height=8)
        self.tree_history.heading("Label", text="Label")
        self.tree_history.heading("Power(mW)", text="Power")
        self.tree_history.heading("Peak Int.", text="Peak Int.")
        self.tree_history.heading("Integ.Area", text="Integ.Area")
        
        self.tree_history.column("Label", width=50, anchor="center")
        self.tree_history.column("Power(mW)", width=60, anchor="center")
        self.tree_history.column("Peak Int.", width=70, anchor="center")
        self.tree_history.column("Integ.Area", width=80, anchor="center")
        self.tree_history.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)


        # ==========================================
        # 3. 우측 디스플레이 영역 (그래프 3개 - 각각 스케일 제어 및 저장 버튼 추가)
        # ==========================================
        self.right_content = tk.Frame(self.main_container, bg="#ECEFF1")
        self.right_content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.right_content.grid_rowconfigure(0, weight=1) 
        self.right_content.grid_rowconfigure(1, weight=1) 
        self.right_content.grid_columnconfigure(0, weight=1)

        # ---------------------------------------------------------
        # [Chart 1] Accumulated Spectra (상단 100%)
        # ---------------------------------------------------------
        self.f_chart1_outer = tk.LabelFrame(self.right_content, text=" [1] Accumulated Spectra ", font=("맑은 고딕", 9, "bold"), bg="#FFFFFF", fg="#1565C0")
        self.f_chart1_outer.grid(row=0, column=0, sticky="nsew", pady=(0, 5))
        
        self.canvas_chart1 = tk.Canvas(self.f_chart1_outer, bg="#1E1E1E", highlightthickness=0)
        self.canvas_chart1.pack(fill=tk.BOTH, expand=True, padx=5, pady=(5,0))
        
        self.c1_scale_var = tk.StringVar(value="Auto")
        self.c1_logx_var = tk.BooleanVar(value=False)
        self.c1_logy_var = tk.BooleanVar(value=False)

        self.toolbar1 = tk.Frame(self.f_chart1_outer, bg="#FFFFFF")
        self.toolbar1.pack(fill=tk.X, side=tk.BOTTOM, padx=5, pady=2)
        
        tk.Radiobutton(self.toolbar1, text="Auto Scale", variable=self.c1_scale_var, value="Auto", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Radiobutton(self.toolbar1, text="Fixed(65535)", variable=self.c1_scale_var, value="Fixed", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Checkbutton(self.toolbar1, text="Log X", variable=self.c1_logx_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT, padx=5)
        tk.Checkbutton(self.toolbar1, text="Log Y", variable=self.c1_logy_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        
        tk.Button(self.toolbar1, text="📸 PNG", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", command=lambda: self.save_png(self.canvas_chart1, "Chart1_Spectra")).pack(side=tk.RIGHT, padx=2)
        tk.Button(self.toolbar1, text="💾 CSV", font=("맑은 고딕", 8, "bold"), bg="#1E88E5", fg="white", command=self.save_c1_csv).pack(side=tk.RIGHT, padx=2)


        # 하단 50% 분할 프레임
        self.bottom_frame = tk.Frame(self.right_content, bg="#ECEFF1")
        self.bottom_frame.grid(row=1, column=0, sticky="nsew", pady=0)
        self.bottom_frame.grid_columnconfigure(0, weight=1)
        self.bottom_frame.grid_columnconfigure(1, weight=1)
        self.bottom_frame.grid_rowconfigure(0, weight=1)

        # ---------------------------------------------------------
        # [Chart 2] Peak Intensity vs Power (하단 좌측)
        # ---------------------------------------------------------
        self.f_chart2_outer = tk.LabelFrame(self.bottom_frame, text=" [2] Peak Intensity vs Power ", font=("맑은 고딕", 9, "bold"), bg="#FFFFFF", fg="#B71C1C")
        self.f_chart2_outer.grid(row=0, column=0, sticky="nsew", padx=(0, 2))
        
        self.canvas_chart2 = tk.Canvas(self.f_chart2_outer, bg="#1E1E1E", highlightthickness=0)
        self.canvas_chart2.pack(fill=tk.BOTH, expand=True, padx=5, pady=(5,0))

        self.c2_scale_var = tk.StringVar(value="Auto")
        self.c2_logx_var = tk.BooleanVar(value=False)
        self.c2_logy_var = tk.BooleanVar(value=False)

        self.toolbar2 = tk.Frame(self.f_chart2_outer, bg="#FFFFFF")
        self.toolbar2.pack(fill=tk.X, side=tk.BOTTOM, padx=5, pady=2)

        tk.Radiobutton(self.toolbar2, text="Auto", variable=self.c2_scale_var, value="Auto", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Radiobutton(self.toolbar2, text="Fixed", variable=self.c2_scale_var, value="Fixed", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Checkbutton(self.toolbar2, text="LogX", variable=self.c2_logx_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Checkbutton(self.toolbar2, text="LogY", variable=self.c2_logy_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)

        tk.Button(self.toolbar2, text="📸", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", command=lambda: self.save_png(self.canvas_chart2, "Chart2_Peak")).pack(side=tk.RIGHT, padx=1)
        tk.Button(self.toolbar2, text="💾", font=("맑은 고딕", 8, "bold"), bg="#1E88E5", fg="white", command=self.save_c2_csv).pack(side=tk.RIGHT, padx=1)


        # ---------------------------------------------------------
        # [Chart 3] Integrated Area vs Power (하단 우측)
        # ---------------------------------------------------------
        self.f_chart3_outer = tk.LabelFrame(self.bottom_frame, text=" [3] Integrated Area vs Power ", font=("맑은 고딕", 9, "bold"), bg="#FFFFFF", fg="#2E7D32")
        self.f_chart3_outer.grid(row=0, column=1, sticky="nsew", padx=(2, 0))
        
        self.canvas_chart3 = tk.Canvas(self.f_chart3_outer, bg="#1E1E1E", highlightthickness=0)
        self.canvas_chart3.pack(fill=tk.BOTH, expand=True, padx=5, pady=(5,0))

        self.c3_scale_var = tk.StringVar(value="Auto")
        self.c3_logx_var = tk.BooleanVar(value=False)
        self.c3_logy_var = tk.BooleanVar(value=False)

        self.toolbar3 = tk.Frame(self.f_chart3_outer, bg="#FFFFFF")
        self.toolbar3.pack(fill=tk.X, side=tk.BOTTOM, padx=5, pady=2)

        tk.Radiobutton(self.toolbar3, text="Auto", variable=self.c3_scale_var, value="Auto", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Radiobutton(self.toolbar3, text="Fixed", variable=self.c3_scale_var, value="Fixed", bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT) # 사실 면적은 고정스케일 의미가 적지만 UI 통일성 유지
        tk.Checkbutton(self.toolbar3, text="LogX", variable=self.c3_logx_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)
        tk.Checkbutton(self.toolbar3, text="LogY", variable=self.c3_logy_var, bg="#FFFFFF", font=("Consolas", 8, "bold"), command=self.update_charts).pack(side=tk.LEFT)

        tk.Button(self.toolbar3, text="📸", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", command=lambda: self.save_png(self.canvas_chart3, "Chart3_Area")).pack(side=tk.RIGHT, padx=1)
        tk.Button(self.toolbar3, text="💾", font=("맑은 고딕", 8, "bold"), bg="#1E88E5", fg="white", command=self.save_c3_csv).pack(side=tk.RIGHT, padx=1)

        # 시스템 초기화 연결
        self.status_widgets["motor"].config(command=self.connect_motor)
        self.status_widgets["ccd"].config(command=self.connect_spectrometer)
        self.status_widgets["spec"].config(command=self.connect_spectrometer)
        self.status_widgets["shutter"].config(command=self.connect_shutter)
        self.status_widgets["pm"].config(command=self.connect_powermeter)

        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(100, self.init_all_hardwares)

    # --------------------------------------------------------
    # 🔌 하드웨어 초기화 모듈 (터미널 디버깅 및 가짜연결 방지)
    # --------------------------------------------------------
    def init_all_hardwares(self):
        self.connect_motor()
        self.connect_shutter()
        self.connect_spectrometer()
        self.connect_powermeter()

    def update_hw_ui(self, key, connected):
        if connected:
            self.status_widgets[key].config(text="Connected", bg="#43A047", fg="white")
        else:
            self.status_widgets[key].config(text="Error/Wait", bg="#E53935", fg="white")

    def connect_motor(self):
        print("\n[스텝 모터 연결 시도]")
        if self.motor:
            try: self.motor.close()
            except: pass
            self.motor = None

        if HAS_PYLABLIB:
            serial_no = self.entry_motor_serial.get().strip()
            try:
                self.motor = Thorlabs.KinesisMotor(serial_no)
                self.update_hw_ui("motor", True)
                print(f" 🟢 [성공] 모터 시리얼 {serial_no} 연결 완료.")
            except Exception as e:
                print(f" 🔴 [실패] 모터 통신 에러 발생:\n -> {e}")
                self.update_hw_ui("motor", False)
        else:
            print(" 🔴 [실패] pylablib 라이브러리가 없습니다.")
            self.update_hw_ui("motor", False)

    def connect_shutter(self):
        print("\n[셔터 연결 시도]")
        if self.shutter:
            try: self.shutter.close()
            except: pass
            self.shutter = None

        user_port = self.entry_shutter_port.get().strip()
        ports = [user_port] if user_port else ["COM8", "COM6", "COM3"]
        
        for p in ports:
            if not p: continue
            try:
                self.shutter = serial.Serial(p, 9600, timeout=0.5)
                self.update_hw_ui("shutter", True)
                print(f" 🟢 [성공] 셔터 포트 {p} 연결 완료.")
                return
            except Exception as e: 
                print(f" 🟡 [경고] 포트 {p} 연결 실패: {e}")
                
        print(" 🔴 [실패] 사용 가능한 셔터 포트가 없습니다.")
        self.update_hw_ui("shutter", False)

    def connect_spectrometer(self):
        print("\n[분광기 및 카메라 연결 시도]")
        current_dir = os.path.dirname(os.path.abspath(__file__))
        andor_driver_path = r"C:\Program Files\Andor SOLIS"
        try:
            os.add_dll_directory(current_dir)
            os.add_dll_directory(andor_driver_path)
        except AttributeError: pass
        os.environ['PATH'] = current_dir + os.pathsep + andor_driver_path + os.pathsep + os.environ['PATH']

        try:
            possible_dlls = [os.path.join(current_dir, "atmcd64d.dll"), "atmcd64d.dll"]
            for dll in possible_dlls:
                try:
                    self.andor = ctypes.windll.LoadLibrary(dll)
                    ret = self.andor.Initialize(current_dir.encode('utf-8'))
                    if ret not in [20002, 20003]: ret = self.andor.Initialize(andor_driver_path.encode('utf-8'))
                    if ret in [20002, 20003]:
                        self.andor.SetAcquisitionMode(1)
                        self.andor.SetReadMode(0)  
                        self.update_hw_ui("ccd", True)
                        self.camera_initialized = True
                        print(" 🟢 [성공] Andor CCD 초기화 완료.")
                        break
                except Exception as e: 
                    print(f" 🟡 [경고] CCD DLL 로드 에러: {e}")
        except Exception as e:
            print(f" 🔴 [실패] CCD 치명적 에러: {e}")
            self.andor = None
            self.update_hw_ui("ccd", False)

        try:
            for name in ["ATSpectrograph", "ATSpectrograph64", "Shamrock64"]:
                try:
                    self.shamrock = ctypes.windll.LoadLibrary(name)
                    if hasattr(self.shamrock, "ATSpectrographInitialize"):
                        if getattr(self.shamrock, "ATSpectrographInitialize")(b"") == 20202:
                            self.update_hw_ui("spec", True)
                            self.spec_initialized = True
                            print(" 🟢 [성공] Shamrock 스펙트로미터 초기화 완료.")
                            return
                except: pass
            print(" 🔴 [실패] 스펙트로미터 연결 실패.")
            self.update_hw_ui("spec", False)
        except:
            self.update_hw_ui("spec", False)

    def connect_powermeter(self):
        print("\n[파워미터 연결 시도]")
        if self.pm:
            try: self.pm.close()
            except: pass
            self.pm = None
            
        try:
            self.rm = pyvisa.ResourceManager()
            for res in self.rm.list_resources():
                if "USB" in res and ("PM" in res or "0x1313" in res):
                    try:
                        temp_pm = self.rm.open_resource(res)
                        temp_pm.timeout = 1000
                        idn = temp_pm.query("*IDN?")
                        print(f" 🟢 [성공] 파워미터 정상 응답: {idn.strip()}")
                        self.pm = temp_pm
                        self.update_hw_ui("pm", True)
                        return
                    except Exception as e:
                        print(f" 🟡 [경고] 응답 없는 가짜 포트 무시됨: {e}")
                        try: temp_pm.close()
                        except: pass
            print(" 🔴 [실패] 연결 가능한 파워미터를 찾을 수 없습니다.")
            self.update_hw_ui("pm", False)
        except Exception as e:
            print(f" 🔴 [실패] PyVISA 에러: {e}")
            self.update_hw_ui("pm", False)

    # --------------------------------------------------------
    # ⚙️ 파워미터 피드백 오토 스캔 로직
    # --------------------------------------------------------
    def start_scan(self):
        if self.is_running: return
        try:
            start_pwr = float(self.entry_start.get())
            end_pwr = float(self.entry_end.get())
            step_pwr = float(self.entry_step.get())
            if step_pwr == 0: raise ValueError("Step cannot be zero.")
        except ValueError:
            messagebox.showerror("Error", "스캔 파라미터를 숫자로 정확히 입력하세요.")
            return

        self.is_running = True
        self.btn_start_scan.config(state=tk.DISABLED, bg="#90CAF9")
        self.btn_stop_scan.config(state=tk.NORMAL, bg="#E53935")
        self.clear_all_data()

        self.scan_thread = threading.Thread(target=self.scan_worker, args=(start_pwr, end_pwr, step_pwr), daemon=True)
        self.scan_thread.start()

    def stop_scan(self):
        self.is_running = False

    def get_pm_value(self):
        if self.pm:
            try:
                return float(self.pm.query("MEASURE:SCALAR:POW?")) * 1000.0
            except: pass
        return -1.0

    def auto_seek_target_power(self, target_mw, tol_mw):
        print(f"\n▶ [파워 탐색 시작] 목표: {target_mw:.2f} mW (±{tol_mw:.2f}mW)")
        current_mw = self.get_pm_value()
        
        if current_mw < 0:
            print("⚠️ 파워미터 읽기 에러.")
            return False

        if abs(current_mw - target_mw) <= tol_mw:
            print(f"✅ 이미 목표 파워 도달: {current_mw:.2f} mW")
            return True

        test_step = 0.5
        if self.motor:
            try:
                self.motor.move_by(test_step)
                self.motor.wait_for_stop()
                time.sleep(0.3)
            except Exception as e:
                print(f"⚠️ 모터 구동 에러: {e}")
                return False
                
        new_mw = self.get_pm_value()
        dp_dx = (new_mw - current_mw) / test_step
        current_mw = new_mw

        max_iters = 30
        for i in range(max_iters):
            if not self.is_running: return False
            
            error = target_mw - current_mw
            if abs(error) <= tol_mw:
                print(f"🎯 [탐색 성공] {current_mw:.2f} mW")
                return True

            if abs(dp_dx) > 0.001:
                move_mm = error / dp_dx
            else:
                move_mm = 0.5 if error > 0 else -0.5

            move_mm = max(-2.0, min(2.0, move_mm))

            if self.motor:
                try:
                    self.motor.move_by(move_mm)
                    self.motor.wait_for_stop()
                except: pass
            time.sleep(0.3)

            next_mw = self.get_pm_value()
            if move_mm != 0:
                dp_dx = (next_mw - current_mw) / move_mm
            current_mw = next_mw
            
            print(f"  └ [{i+1}회차] 현재: {current_mw:.2f} mW (목표: {target_mw:.2f})")

        print("❌ [탐색 실패] 현재 위치에서 측정을 강행합니다.")
        return True 

    def scan_worker(self, start_pwr, end_pwr, step_pwr):
        try: tol_pwr = float(self.entry_tol.get())
        except: tol_pwr = 0.5
        
        try: exp_time = float(self.entry_exp.get())
        except: exp_time = 0.1

        target_powers = np.arange(start_pwr, end_pwr + (step_pwr/2.0), step_pwr)

        for step_idx, target in enumerate(target_powers):
            if not self.is_running: break

            success = self.auto_seek_target_power(target, tol_pwr)
            if not success and self.is_running:
                break

            actual_pwr = self.get_pm_value()

            spec_data = np.zeros(self.num_channels, dtype=np.float32)
            if self.andor and self.camera_initialized:
                try:
                    if self.shutter:
                        self.shutter.write(b"ens\r")
                        time.sleep(0.1)

                    self.andor.SetExposureTime(ctypes.c_float(exp_time))
                    self.andor.StartAcquisition()
                    
                    status = ctypes.c_int()
                    timeout_counter = 0
                    while True:
                        self.andor.GetStatus(ctypes.byref(status))
                        if status.value == 20073: break
                        if timeout_counter > 400: break
                        time.sleep(0.005)
                        timeout_counter += 1

                    raw_data = (ctypes.c_long * self.num_channels)()
                    ret_get = self.andor.GetAcquiredData(raw_data, ctypes.c_ulong(self.num_channels))
                    if ret_get == 20002:
                        spec_data = np.array(raw_data[:], dtype=np.float32)

                    if self.shutter:
                        self.shutter.write(b"dis\r")
                except Exception as e:
                    print(f"Camera error: {e}")

            # 💡 [요청사항] 1. Label, 2. Power, 3. Peak Int, 4. 적분값(Integrated Area)
            peak_val = np.max(spec_data)
            integ_val = np.sum(spec_data)

            result = {
                "label": f"Step {step_idx + 1}",
                "power_mw": actual_pwr,
                "spectrum": spec_data,
                "peak_int": peak_val,
                "integ_area": integ_val
            }
            self.scan_results.append(result)

            self.window.after(0, self.update_history_table, result)
            self.window.after(0, self.update_charts)

        self.window.after(0, self.finish_scan)

    def update_history_table(self, res):
        self.tree_history.insert("", "end", values=(res["label"], f"{res['power_mw']:.2f}", f"{res['peak_int']:.1f}", f"{res['integ_area']:.1f}"))
        self.tree_history.yview_moveto(1)

    def finish_scan(self):
        self.is_running = False
        self.btn_start_scan.config(state=tk.NORMAL, bg="#1976D2")
        self.btn_stop_scan.config(state=tk.DISABLED, bg="#EF9A9A")
        messagebox.showinfo("완료", "목표 파워 기반 오토 스캔이 완료되었습니다.")

    # --------------------------------------------------------
    # 📈 각 차트 개별 스케일 및 렌더링 엔진 
    # --------------------------------------------------------
    def _transform(self, val, is_log):
        if is_log: return np.log10(max(float(val), 1e-4))
        return float(val)

    def clear_all_data(self):
        self.scan_results.clear()
        self.tree_history.delete(*self.tree_history.get_children())
        self.canvas_chart1.delete("all")
        self.canvas_chart2.delete("all")
        self.canvas_chart3.delete("all")

    def update_charts(self):
        if not self.scan_results: return
        self.canvas_chart1.delete("all")
        self.canvas_chart2.delete("all")
        self.canvas_chart3.delete("all")

        x_wave = np.linspace(690, 830, self.num_channels)
        powers = [r["power_mw"] for r in self.scan_results]
        peaks = [r["peak_int"] for r in self.scan_results]
        areas = [r["integ_area"] for r in self.scan_results]

        # [Chart 1] Spectra
        is_fixed1 = (self.c1_scale_var.get() == "Fixed")
        log_x1 = self.c1_logx_var.get()
        log_y1 = self.c1_logy_var.get()
        max_y1 = 65535.0 if is_fixed1 else max([np.max(r["spectrum"]) for r in self.scan_results]) * 1.15
        if max_y1 <= 0: max_y1 = 10.0
        
        self.draw_grid(self.canvas_chart1, 690, 830, 0, max_y1, log_x1, log_y1)
        for r in self.scan_results:
            self.draw_line(self.canvas_chart1, x_wave, r["spectrum"], 690, 830, 0, max_y1, log_x1, log_y1, "#00E5FF")

        # [Chart 2] LL Curve (Peak vs Power)
        is_fixed2 = (self.c2_scale_var.get() == "Fixed")
        log_x2 = self.c2_logx_var.get()
        log_y2 = self.c2_logy_var.get()
        max_p = max(powers) * 1.1 if powers and max(powers) > 0 else 10.0
        max_y2 = 65535.0 if is_fixed2 else (max(peaks) * 1.1 if peaks and max(peaks) > 0 else 100.0)
        
        self.draw_grid(self.canvas_chart2, 0, max_p, 0, max_y2, log_x2, log_y2)
        self.draw_scatter_line(self.canvas_chart2, powers, peaks, 0, max_p, 0, max_y2, log_x2, log_y2, "#FF5252")

        # [Chart 3] Integrated Area vs Power
        is_fixed3 = (self.c3_scale_var.get() == "Fixed")
        log_x3 = self.c3_logx_var.get()
        log_y3 = self.c3_logy_var.get()
        max_y3 = max(areas) * 1.1 if areas and max(areas) > 0 else 100.0
        
        self.draw_grid(self.canvas_chart3, 0, max_p, 0, max_y3, log_x3, log_y3)
        self.draw_scatter_line(self.canvas_chart3, powers, areas, 0, max_p, 0, max_y3, log_x3, log_y3, "#69F0AE")

    def draw_grid(self, canvas, min_x, max_x, min_y, max_y, is_log_x, is_log_y):
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        pad_l, pad_r, pad_t, pad_b = 65, 20, 15, 30
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        tx_min = self._transform(min_x, is_log_x)
        tx_max = self._transform(max_x, is_log_x)
        ty_min = self._transform(min_y, is_log_y)
        ty_max = self._transform(max_y, is_log_y)
        if tx_min == tx_max: tx_max += 1
        if ty_min == ty_max: ty_max += 1

        for i in range(5):
            cx = pad_l + i * (gw / 4)
            canvas.create_line(cx, pad_t, cx, H - pad_b, fill="#333", width=1)
            val_x = tx_min + i * ((tx_max - tx_min) / 4)
            lbl_x = f"1e{val_x:.1f}" if is_log_x else f"{val_x:.1f}"
            canvas.create_text(cx, H - pad_b + 12, text=lbl_x, font=("Consolas", 8), fill="#888")
            
            cy = pad_t + i * (gh / 4)
            canvas.create_line(pad_l, cy, W - pad_r, cy, fill="#333", width=1)
            val_y = ty_max - i * ((ty_max - ty_min) / 4)
            lbl_y = f"1e{val_y:.1f}" if is_log_y else (f"{val_y:.1e}" if val_y > 10000 else f"{val_y:.1f}")
            canvas.create_text(pad_l - 8, cy, text=lbl_y, font=("Consolas", 8), fill="#888", anchor="e")
            
        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#555", width=2)
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#555", width=2)

    def draw_line(self, canvas, x_vals, y_vals, min_x, max_x, min_y, max_y, is_log_x, is_log_y, color):
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10 or len(x_vals) == 0: return
        pad_l, pad_r, pad_t, pad_b = 65, 20, 15, 30
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        tx_min, tx_max = self._transform(min_x, is_log_x), self._transform(max_x, is_log_x)
        ty_min, ty_max = self._transform(min_y, is_log_y), self._transform(max_y, is_log_y)
        if tx_min == tx_max: tx_max += 1
        if ty_min == ty_max: ty_max += 1

        pts = []
        for i in range(len(x_vals)):
            vx = self._transform(x_vals[i], is_log_x)
            vy = self._transform(y_vals[i], is_log_y)
            cx = pad_l + ((vx - tx_min) / (tx_max - tx_min)) * gw
            cy = pad_t + gh - ((vy - ty_min) / (ty_max - ty_min)) * gh
            pts.append((cx, max(pad_t, min(H - pad_b, cy))))
        
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.2)

    def draw_scatter_line(self, canvas, x_vals, y_vals, min_x, max_x, min_y, max_y, is_log_x, is_log_y, color):
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10 or len(x_vals) == 0: return
        pad_l, pad_r, pad_t, pad_b = 65, 20, 15, 30
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        tx_min, tx_max = self._transform(min_x, is_log_x), self._transform(max_x, is_log_x)
        ty_min, ty_max = self._transform(min_y, is_log_y), self._transform(max_y, is_log_y)
        if tx_min == tx_max: tx_max += 1
        if ty_min == ty_max: ty_max += 1

        pts = []
        for i in range(len(x_vals)):
            vx = self._transform(x_vals[i], is_log_x)
            vy = self._transform(y_vals[i], is_log_y)
            cx = pad_l + ((vx - tx_min) / (tx_max - tx_min)) * gw
            cy = pad_t + gh - ((vy - ty_min) / (ty_max - ty_min)) * gh
            pts.append((cx, max(pad_t, min(H - pad_b, cy))))
            canvas.create_oval(cx-3, cy-3, cx+3, cy+3, fill=color, outline="")

        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.5)

    # --------------------------------------------------------
    # 💾 개별 그래프 PNG/CSV 저장 로직
    # --------------------------------------------------------
    def save_png(self, canvas, default_name):
        if not HAS_PIL:
            messagebox.showerror("오류", "Pillow 라이브러리가 필요합니다 (pip install pillow)")
            return
        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        file_path = filedialog.asksaveasfilename(initialdir=desktop_path, initialfile=f"{default_name}.png", defaultextension=".png", filetypes=[("PNG Image", "*.png")])
        if file_path:
            try:
                x = canvas.winfo_rootx()
                y = canvas.winfo_rooty()
                w = canvas.winfo_width()
                h = canvas.winfo_height()
                img = ImageGrab.grab(bbox=(x, y, x+w, y+h))
                img.save(file_path)
                messagebox.showinfo("저장 완료", "이미지가 저장되었습니다.")
            except Exception as e: messagebox.showerror("오류", f"저장 실패: {e}")

    def save_c1_csv(self):
        if not self.scan_results: return
        file_path = filedialog.asksaveasfilename(initialfile="Chart1_Spectra_Stack.csv", defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if file_path:
            try:
                x_wave = np.linspace(690, 830, self.num_channels)
                with open(file_path, "w", encoding="utf-8-sig", newline='') as f:
                    writer = csv.writer(f)
                    headers = ["Wavelength(nm)"] + [f"{r['label']}({r['power_mw']:.2f}mW)" for r in self.scan_results]
                    writer.writerow(headers)
                    for i in range(self.num_channels):
                        row = [f"{x_wave[i]:.4f}"] + [f"{r['spectrum'][i]:.2f}" for r in self.scan_results]
                        writer.writerow(row)
                messagebox.showinfo("저장 완료", "Chart 1 CSV가 저장되었습니다.")
            except Exception as e: messagebox.showerror("오류", str(e))

    def save_c2_csv(self):
        if not self.scan_results: return
        file_path = filedialog.asksaveasfilename(initialfile="Chart2_Peak_LL_Curve.csv", defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8-sig", newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(["Power(mW)", "Peak Intensity(Count)"])
                    for r in self.scan_results:
                        writer.writerow([r["power_mw"], r["peak_int"]])
                messagebox.showinfo("저장 완료", "Chart 2 CSV가 저장되었습니다.")
            except Exception as e: messagebox.showerror("오류", str(e))

    def save_c3_csv(self):
        if not self.scan_results: return
        file_path = filedialog.asksaveasfilename(initialfile="Chart3_Integrated_Area.csv", defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8-sig", newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow(["Power(mW)", "Integrated Area(Count)"])
                    for r in self.scan_results:
                        writer.writerow([r["power_mw"], r["integ_area"]])
                messagebox.showinfo("저장 완료", "Chart 3 CSV가 저장되었습니다.")
            except Exception as e: messagebox.showerror("오류", str(e))

    def on_closing(self):
        self.is_running = False
        if self.motor:
            try: self.motor.close()
            except: pass
        if self.andor and self.camera_initialized:
            try: self.andor.ShutDown()
            except: pass
        if self.shamrock and self.spec_initialized:
            try:
                close_func = getattr(self.shamrock, "ATSpectrographClose", None) or getattr(self.shamrock, "ATSpectrograph_Close", None) or getattr(self.shamrock, "ShamrockClose", None)
                if close_func: close_func()
            except: pass
        if self.pm:
            try: self.pm.close()
            except: pass
        if self.shutter:
            try:
                self.shutter.write(b"dis\r")
                self.shutter.close()
            except: pass
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = DiscreteStepScanSuiteVI(root)
    root.mainloop()

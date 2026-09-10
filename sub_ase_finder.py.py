import ctypes
import os
import time
import csv
import tkinter as tk
from tkinter import messagebox, filedialog, ttk, simpledialog
import numpy as np
import serial
import pyvisa
import threading

try:
    from pylablib.devices import Thorlabs
    HAS_THORLABS = True
except ImportError:
    Thorlabs = None
    HAS_THORLABS = False

# 고해상도 모니터 캡처 밀림 방지 및 PIL 임포트
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except:
    pass

try:
    from PIL import ImageGrab
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

class ThorlabsSerialASEFinderVI:
    def __init__(self, window):
        self.window = window
        self.window.title("Sub VI 1: Hybrid Emission & Spectra System (Advanced)")
        self.window.geometry("1550x950") 
        self.window.config(bg="#ECEFF1")

        # 하드웨어 제어 및 데이터 변수
        self.andor = None
        self.shamrock = None 
        self.shutter = None  
        self.rm = None
        self.pm = None

        # Thorlabs Kinesis motor
        self.motor = None
        self.motor_serial = None
        self.motor_initialized = False

        # 모터/스캔 설정
        # 실제 장비: Thorlabs DRV250 Stepper Motor Actuator
        # DRV250 + BSC201/BSC202/BSC203/MST602 계열 컨트롤러에서는
        # 1.0 mm = 409,600 microsteps(이론값)입니다.
        # 34,304는 MTS25-Z8/MTS50-Z8 계열 값이므로 DRV250에는 사용하지 않습니다.
        self.MOTOR_CONTROLLER_MODEL = "BSC201"
        self.MOTOR_SERIAL_EXPECTED = "40368774"
        self.MOTOR_CHANNEL = 1
        # BSC201 + DRV250 APT scaling.
        # Explicit 3-tuple is used so position/velocity/acceleration all use
        # the exact APT conversion rather than relying on controller autodetection.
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
        self.SCAN_DEFAULT_DISTANCE_MM = 10.0
        self.SCAN_DEFAULT_SAMPLE_INTERVAL_S = 0.15
        self.SCAN_DIRECTION_DEFAULT = +1
        self.ASE_CHANNEL_START = 0
        self.ASE_CHANNEL_END = 1024

        self.scan_running = False
        self.scan_stop_event = threading.Event()
        self.scan_thread = None
        self.scan_data = []
        self.last_scan_threshold = None
        self.last_scan_threshold_power = None

        self.camera_initialized = False
        self.spec_initialized = False

        self.is_live = False
        self.num_channels = 1024
        
        self.latest_spectrum = None
        self.frozen_spectrum = None       
        
        self.saved_spectra_list = []      
        
        # 3단계 에너지 디스플레이를 위한 변수 분리
        self.current_meter_str = "---- μJ"  
        self.current_pulse_energy_str = "---- μJ"  
        self.current_density_str = "---- μJ/cm²" 
        
        self.overlay_colors = ["#D32F2F", "#1B5E20", "#311B92", "#E65100", "#006064", "#0D47A1", "#C2185B", "#F57C00", "#5D4037", "#455A64"]

        # ==========================================
        # 1. 최상단 타이틀 바
        # ==========================================
        self.top_bar = tk.Frame(self.window, bg="#37474F", height=45)
        self.top_bar.pack(fill=tk.X, side=tk.TOP)
        self.top_bar.pack_propagate(False)

        title_lbl = tk.Label(self.top_bar, text="HYBRID EMISSION & SPECTROMETRY LAB SUITE (REALTIME ANALYSIS)", fg="#FFFFFF", bg="#37474F", font=("Consolas", 12, "bold"))
        title_lbl.pack(side=tk.LEFT, padx=15, pady=10)

        # ==========================================
        # 2. 상단 가로형 통합 제어 콘솔 프레임 
        # ==========================================
        self.upper_control_panel = tk.Frame(self.window, bg="#FFFFFF", bd=1, relief=tk.GROOVE)
        self.upper_control_panel.pack(fill=tk.X, side=tk.TOP, padx=10, pady=5)

        # --- (1) 하드웨어 상태 보드 ---
        self.status_board = tk.Frame(self.upper_control_panel, bg="#FFFFFF")
        self.status_board.pack(side=tk.LEFT, padx=(10, 5), pady=10)
        
        status_items = [("Andor CCD", "ccd"), ("Spectrometer", "spec"), ("SC10 Shutter", "shutter"), ("Power Meter", "pm"), ("Motor", "motor")]
        self.status_widgets = {}
        for idx, (label_text, key) in enumerate(status_items):
            tk.Label(self.status_board, text=label_text, font=("맑은 고딕", 8, "bold"), bg="#FFFFFF").grid(row=0, column=idx, padx=3, pady=2)
            btn = tk.Button(self.status_board, text="● 연결 대기", font=("맑은 고딕", 8, "bold"), bg="#FFCDD2", fg="#B71C1C", width=12, relief=tk.SOLID, bd=1)
            btn.grid(row=1, column=idx, padx=3, pady=2)
            self.status_widgets[key] = btn

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10, pady=5)

        # --- (2) 광학 파라미터 & 노출 시간(Exposure) ---
        self.beam_frame = tk.Frame(self.upper_control_panel, bg="#FFFFFF")
        self.beam_frame.pack(side=tk.LEFT, padx=5, pady=10)

        params = [
            ("Pumping 파장(nm)", "355", "wave_entry"),
            ("Rep.Rate(Hz)", "1000", "entry_rep_rate"),
            ("Beam Length(μm)", "500", "entry_beam_len"),
            ("Beam Width(μm)", "40", "entry_beam_wid"),
            ("Exposure(s)", "0.1", "entry_exp") 
        ]
        
        for idx, (label_text, default_val, attr_name) in enumerate(params):
            if label_text == "Exposure(s)":
                tk.Label(self.beam_frame, text=label_text, font=("맑은 고딕", 8, "bold"), fg="#D32F2F", bg="#FFFFFF").grid(row=0, column=idx, padx=3, pady=2)
            else:
                tk.Label(self.beam_frame, text=label_text, font=("맑은 고딕", 8, "bold"), bg="#FFFFFF").grid(row=0, column=idx, padx=3, pady=2)
            
            entry = tk.Entry(self.beam_frame, justify='center', font=("Consolas", 9, "bold"), width=9, bd=1, relief=tk.SOLID)
            entry.insert(0, default_val)
            entry.grid(row=1, column=idx, padx=3, pady=2, ipady=1)
            setattr(self, attr_name, entry)

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10, pady=5)

        # --- (3) 통신 포트 및 저장 모드 ---
        self.comm_frame = tk.Frame(self.upper_control_panel, bg="#FFFFFF")
        self.comm_frame.pack(side=tk.LEFT, padx=5, pady=10)

        tk.Label(self.comm_frame, text="셔터 포트", font=("맑은 고딕", 8, "bold"), bg="#FFFFFF").grid(row=0, column=0, padx=5, pady=2)
        self.entry_shutter_port = tk.Entry(self.comm_frame, justify='center', font=("Consolas", 9), width=8, bd=1, relief=tk.SOLID)
        self.entry_shutter_port.insert(0, "COM8") 
        self.entry_shutter_port.grid(row=1, column=0, padx=5, pady=2, ipady=1)

        self.save_mode_var = tk.StringVar(value="Surface")
        tk.Label(self.comm_frame, text="데이터 저장 모드 선택", font=("맑은 고딕", 8, "bold"), bg="#FFFFFF").grid(row=0, column=1, columnspan=2, padx=5, pady=2)
        tk.Radiobutton(self.comm_frame, text="Surface Emission", variable=self.save_mode_var, value="Surface", bg="#FFFFFF", font=("맑은 고딕", 8)).grid(row=1, column=1, padx=2)
        tk.Radiobutton(self.comm_frame, text="Edge Emission", variable=self.save_mode_var, value="Edge", bg="#FFFFFF", font=("맑은 고딕", 8)).grid(row=1, column=2, padx=2)

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10, pady=5)

        # --- (4) 실시간 계측 루프 제어 스위치 버튼 ---
        self.act_frame = tk.Frame(self.upper_control_panel, bg="#FFFFFF")
        self.act_frame.pack(side=tk.LEFT, padx=10, pady=10)

        self.btn_live_on = tk.Button(self.act_frame, text="🟢 LIVE ON", font=("맑은 고딕", 9, "bold"), bg="#4CAF50", fg="white", disabledforeground="#A5D6A7", width=12, relief=tk.SOLID, bd=1, command=self.start_live)
        self.btn_live_on.pack(side=tk.LEFT, padx=3, pady=(12, 0))
        
        self.btn_pause = tk.Button(self.act_frame, text="🟡 STOP (FREEZE)", font=("맑은 고딕", 9, "bold"), bg="#FF9800", fg="white", disabledforeground="#FFE082", width=16, relief=tk.SOLID, bd=1, state=tk.DISABLED, command=self.pause_live)
        self.btn_pause.pack(side=tk.LEFT, padx=3, pady=(12, 0))
        
        self.btn_off = tk.Button(self.act_frame, text="🔴 OFF", font=("맑은 고딕", 9, "bold"), bg="#D32F2F", fg="white", disabledforeground="#FFCDD2", width=8, relief=tk.SOLID, bd=1, state=tk.DISABLED, command=self.stop_live)
        self.btn_off.pack(side=tk.LEFT, padx=3, pady=(12, 0))

        # Gradient filter scan controls (기존 UI를 유지하면서 필요한 버튼만 추가)
        self.btn_scan_start = tk.Button(self.act_frame, text="🔵 GRADIENT SCAN", font=("맑은 고딕", 9, "bold"), bg="#1976D2", fg="white", disabledforeground="#BBDEFB", width=17, relief=tk.SOLID, bd=1, command=self.start_gradient_scan)
        self.btn_scan_start.pack(side=tk.LEFT, padx=3, pady=(12, 0))

        self.btn_scan_stop = tk.Button(self.act_frame, text="🛑 SCAN STOP", font=("맑은 고딕", 9, "bold"), bg="#C62828", fg="white", disabledforeground="#FFCDD2", width=12, relief=tk.SOLID, bd=1, state=tk.DISABLED, command=self.stop_gradient_scan)
        self.btn_scan_stop.pack(side=tk.LEFT, padx=3, pady=(12, 0))
        self.btn_motor_test = tk.Button(self.act_frame, text="🔧 1 mm MOTOR TEST", font=("맑은 고딕", 9, "bold"), bg="#6A1B9A", fg="white", disabledforeground="#E1BEE7", width=17, relief=tk.SOLID, bd=1, command=self.start_motor_1mm_test)
        self.btn_motor_test.pack(side=tk.LEFT, padx=3, pady=(12, 0))

        # ==========================================
        # 3. 메인 하단 그래픽스 디스플레이 영역
        # ==========================================
        self.main_display_frame = tk.Frame(self.window, bg="#ECEFF1")
        self.main_display_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # [좌측 메인]: 실시간 스펙트럼 
        self.live_graph_container = tk.LabelFrame(self.main_display_frame, text=" [1] MAIN REALTIME LIVE SPECTRUM ", fg="#1565C0", bg="#FFFFFF", font=("맑은 고딕", 10, "bold"))
        self.live_graph_container.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 5))

        self.canvas_spectrum = tk.Canvas(self.live_graph_container, bg="#1E1E1E", highlightthickness=0)
        self.canvas_spectrum.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.canvas_spectrum.bind("<Configure>", lambda e: self.draw_empty_canvas(self.canvas_spectrum, "REALTIME SPECTRUM WAITING"))

        # [우측 패널]: 3분할 세로 배치
        self.right_side_panel = tk.Frame(self.main_display_frame, bg="#ECEFF1", width=440)
        self.right_side_panel.pack_propagate(False)
        self.right_side_panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(5, 0))

        self.right_side_panel.grid_rowconfigure(0, weight=1)
        self.right_side_panel.grid_rowconfigure(1, weight=1)
        self.right_side_panel.grid_rowconfigure(2, weight=0) # 하단 UI 크기 고정을 위해 weight 0
        self.right_side_panel.grid_columnconfigure(0, weight=1)

        # --- [2] FROZEN SNAPSHOT SPEC ---
        self.freeze_graph_container = tk.LabelFrame(self.right_side_panel, text=" [2] FROZEN SNAPSHOT SPEC ", fg="#B71C1C", bg="#FFFFFF", font=("맑은 고딕", 9, "bold"))
        self.freeze_graph_container.grid(row=0, column=0, sticky="nsew", pady=(0, 3))
        
        self.lbl_frozen_annotation = tk.Label(self.freeze_graph_container, text="Energy At Stop: ---- μJ", font=("Consolas", 8, "bold"), fg="#D32F2F", bg="#FFFFFF", anchor="w")
        self.lbl_frozen_annotation.pack(fill=tk.X, padx=5, pady=1)

        self.canvas_frozen_snapshot = tk.Canvas(self.freeze_graph_container, bg="#1E1E1E", highlightthickness=0)
        self.canvas_frozen_snapshot.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 2))

        self.snapshot_btn_frame = tk.Frame(self.freeze_graph_container, bg="#FFFFFF")
        self.snapshot_btn_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=5, pady=2)
        self.btn_clear_snapshot = tk.Button(self.snapshot_btn_frame, text="🔄 스냅샷 Clear", font=("맑은 고딕", 8, "bold"), bg="#E53935", fg="white", disabledforeground="#FFCDD2", command=self.clear_frozen_snapshot)
        self.btn_clear_snapshot.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2))
        self.btn_save_snapshot = tk.Button(self.snapshot_btn_frame, text="💾 스냅샷 CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#1E88E5", fg="white", disabledforeground="#BBDEFB", state=tk.DISABLED, command=self.save_individual_dataset)
        self.btn_save_snapshot.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(2, 0))

        # --- [3] ACCUMULATED STACKS SPEC ---
        self.stack_graph_container = tk.LabelFrame(self.right_side_panel, text=" [3] ACCUMULATED STACKS SPEC ", fg="#1B5E20", bg="#FFFFFF", font=("맑은 고딕", 9, "bold"))
        self.stack_graph_container.grid(row=1, column=0, sticky="nsew", pady=3)

        self.canvas_power = tk.Canvas(self.stack_graph_container, bg="#1E1E1E", highlightthickness=0)
        self.canvas_power.pack(fill=tk.BOTH, expand=True, padx=5, pady=2)

        # 에러를 일으키던 font 속성을 빼고 생성 (안전성 강화)
        self.stack_listbox = tk.Listbox(self.stack_graph_container, height=4, font=("Consolas", 8, "bold"), bg="#F5F5F5", bd=1, relief=tk.SOLID)
        self.stack_listbox.pack(fill=tk.X, padx=5, pady=2)

        self.stack_btn_frame = tk.Frame(self.stack_graph_container, bg="#FFFFFF")
        self.stack_btn_frame.pack(fill=tk.X, side=tk.BOTTOM, padx=5, pady=2)
        self.btn_clear_stack = tk.Button(self.stack_btn_frame, text="🔄 스택 Clear", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", command=self.clear_accumulated_stacks)
        self.btn_clear_stack.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 2))
        self.btn_save_all_stacks = tk.Button(self.stack_btn_frame, text="💾 전체 스택 CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#43A047", fg="white", disabledforeground="#C8E6C9", state=tk.DISABLED, command=self.save_all_accumulated_stacks)
        self.btn_save_all_stacks.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(2, 0))

        # --- [4] ENERGY DENSITY CALCULATION ENGINE (3단계 분리형) ---
        self.text_info_board = tk.LabelFrame(self.right_side_panel, text=" [4] ENERGY DENSITY CALCULATION ENGINE ", fg="#E65100", bg="#FFFFFF", font=("맑은 고딕", 9, "bold"))
        self.text_info_board.grid(row=2, column=0, sticky="nsew", pady=(3, 0))

        # 1단계: Meter Raw Value (사용자 요청: 수식 안바꾸고 그대로 μJ 출력)
        self.f_step1 = tk.Frame(self.text_info_board, bg="#FFFFFF")
        self.f_step1.pack(fill=tk.X, pady=(8, 2), padx=10)
        tk.Label(self.f_step1, text="[1] Meter Raw Value :", font=("Consolas", 10, "bold"), fg="#546E7A", bg="#FFFFFF", width=21, anchor="e").pack(side=tk.LEFT)
        self.lbl_meter_raw = tk.Label(self.f_step1, text="---- μJ", font=("Consolas", 13, "bold"), fg="#1E88E5", bg="#FFFFFF")
        self.lbl_meter_raw.pack(side=tk.LEFT, padx=5)

        # 2단계: Calculated Pulse Energy
        self.f_step2 = tk.Frame(self.text_info_board, bg="#FFFFFF")
        self.f_step2.pack(fill=tk.X, pady=2, padx=10)
        tk.Label(self.f_step2, text="[2] Pulse Energy :", font=("Consolas", 10, "bold"), fg="#546E7A", bg="#FFFFFF", width=21, anchor="e").pack(side=tk.LEFT)
        self.lbl_pulse_energy = tk.Label(self.f_step2, text="---- μJ", font=("Consolas", 14, "bold"), fg="#43A047", bg="#FFFFFF")
        self.lbl_pulse_energy.pack(side=tk.LEFT, padx=5)

        # 3단계: Energy Density
        self.f_step3 = tk.Frame(self.text_info_board, bg="#FFFFFF")
        self.f_step3.pack(fill=tk.X, pady=(2, 8), padx=10)
        tk.Label(self.f_step3, text="[3] Energy Density :", font=("Consolas", 10, "bold"), fg="#546E7A", bg="#FFFFFF", width=21, anchor="e").pack(side=tk.LEFT)
        self.lbl_density_value = tk.Label(self.f_step3, text="---- μJ/cm²", font=("Consolas", 18, "bold"), fg="#E53935", bg="#FFFFFF")
        self.lbl_density_value.pack(side=tk.LEFT, padx=5)

        # 하드웨어 초기화 이벤트 바인딩
        self.status_widgets["ccd"].config(command=self.connect_spectrometer)
        self.status_widgets["spec"].config(command=self.connect_spectrometer)
        self.status_widgets["shutter"].config(command=self.connect_shutter)
        self.status_widgets["pm"].config(command=self.connect_powermeter)
        self.status_widgets["motor"].config(command=self.connect_motor)

        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(100, self.init_all_hardwares)

    # --------------------------------------------------------
    # 🔌 하드웨어 초기화 모듈
    # --------------------------------------------------------
    def init_all_hardwares(self):
        """프로그램 시작 시 장비를 독립적으로 연결합니다.
        한 장비가 실패해도 나머지 장비 초기화가 중단되지 않도록 각 함수가 독립적으로 실패를 처리합니다.
        """
        print("\n================ HARDWARE INITIALIZATION ================")
        self.connect_shutter()
        self.connect_spectrometer()
        self.connect_powermeter()
        self.connect_motor()
        print("==========================================================\n")

    def update_hw_ui(self, key, connected):
        if connected:
            self.status_widgets[key].config(text="● 정상 연동", bg="#C8E6C9", fg="#1B5E20")
        else:
            self.status_widgets[key].config(text="● 연결 실패", bg="#FFCDD2", fg="#B71C1C")

    def connect_shutter(self):
        if self.shutter:
            try: self.shutter.close()
            except Exception: pass
            self.shutter = None

        user_port = self.entry_shutter_port.get().strip()
        ports = [user_port] if user_port else ["COM8", "COM6", "COM3"]
        
        for p in ports:
            if not p: continue
            try:
                self.shutter = serial.Serial(p, 9600, timeout=0.5) 
                self.update_hw_ui("shutter", True)
                return
            except Exception: 
                pass
        self.update_hw_ui("shutter", False)

    def connect_spectrometer(self):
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
                        self.andor.SetReadMode(0)  # 분광 1D FVB 모드 (가짜 연동 방지용)
                        self.update_hw_ui("ccd", True)
                        self.camera_initialized = True
                        break
                except: pass
        except:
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
                            return
                except: pass
            self.update_hw_ui("spec", False)
        except:
            self.update_hw_ui("spec", False)

    def connect_powermeter(self):
        if self.pm:
            try: self.pm.close()
            except: pass
            self.pm = None
            
        print("\n[파워미터 연결 테스트 시작]")
        try:
            self.rm = pyvisa.ResourceManager()
            resources = self.rm.list_resources()
            for res in resources:
                if "USB" in res and ("PM" in res or "0x1313" in res):
                    try:
                        temp_pm = self.rm.open_resource(res)
                        temp_pm.timeout = 1000  
                        idn = temp_pm.query("*IDN?")
                        print(f" 🟢 [연결 완벽 성공] 파워미터 인식됨: {idn.strip()}")
                        self.pm = temp_pm
                        self.update_hw_ui("pm", True)
                        return
                    except Exception as e:
                        print(f" 🟡 [가짜 연결 방지] 기기가 응답하지 않음: {e}")
                        try: temp_pm.close()
                        except: pass
            
            self.update_hw_ui("pm", False)
        except Exception:
            self.update_hw_ui("pm", False)

    # --------------------------------------------------------
    # 🤖 Thorlabs Kinesis Motor 연결 / Gradient Filter Scan
    # --------------------------------------------------------
    def connect_motor(self):
        """Thorlabs BSC201 (S/N 40368774) + DRV250 전용 연결.

        DRV250은 BSC20x 계열에서 409600 microsteps/mm를 사용합니다.
        pyLabLib의 KinesisMotor에 scale=409600을 주면 position은 mm,
        velocity는 mm/s, acceleration은 mm/s²로 다룰 수 있습니다.
        실제 BSC201에 전달되는 내부 변환값은 각각 21987328/mm/s,
        4506/mm/s²입니다.
        """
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
            print("❌ Motor: pylablib Thorlabs 모듈이 설치되어 있지 않습니다.")
            self.update_hw_ui("motor", False)
            return False

        try:
            devices = Thorlabs.list_kinesis_devices()
            if not devices:
                print("❌ Motor: 연결된 Kinesis 장치를 찾지 못했습니다.")
                self.update_hw_ui("motor", False)
                return False

            print(f"🔎 Kinesis 장치 검색 결과: {devices}")

            # 연구실에 다른 Kinesis 장치가 연결되어 있어도 엉뚱한 모터를
            # 잡지 않도록 BSC201 S/N 40368774를 정확히 지정합니다.
            expected = str(self.MOTOR_SERIAL_EXPECTED)
            matching = [d for d in devices if str(d[0]) == expected]
            if not matching:
                found_serials = [str(d[0]) for d in devices]
                print(
                    f"❌ Motor: 지정한 BSC201 S/N {expected}를 찾지 못했습니다. "
                    f"발견된 S/N={found_serials}"
                )
                self.update_hw_ui("motor", False)
                return False

            serial_no = matching[0][0]
            self.motor_serial = str(serial_no)

            # BSC201의 1번 채널에 DRV250이 연결된 구성.
            # position / velocity / acceleration을 모두 명시적인 APT 값으로
            # 지정하여 pyLabLib이 정확히 mm, mm/s, mm/s²로 변환하도록 합니다.
            self.motor = Thorlabs.KinesisMotor(
                serial_no,
                scale=self.MOTOR_SCALE,
                default_channel=self.MOTOR_CHANNEL
            )

            # 실제 적용된 scaling 확인
            try:
                actual_scale = tuple(float(x) for x in self.motor.get_scale())
                print(f"   - Applied Kinesis scale = {actual_scale}")
                if any(abs(a - b) > 1e-6 * max(1.0, abs(b)) for a, b in zip(actual_scale, self.MOTOR_SCALE)):
                    raise RuntimeError(
                        f"Kinesis scale mismatch: expected={self.MOTOR_SCALE}, actual={actual_scale}"
                    )
            except AttributeError:
                pass

            # 보수적인 초기 속도. GUI에서 변경할 수 있습니다.
            self.motor.setup_velocity(
                max_velocity=self.MOTOR_DEFAULT_SPEED_MM_S,
                acceleration=self.MOTOR_DEFAULT_ACCEL_MM_S2
            )

            # 실제 연결 장치 정보 확인
            device_info = None
            try:
                device_info = self.motor.get_device_info()
                print(f"   - Device info: {device_info}")
                model_no = str(getattr(device_info, "model_no", ""))
                if model_no and model_no != self.MOTOR_CONTROLLER_MODEL:
                    print(
                        f"⚠️ 경고: 예상 컨트롤러는 {self.MOTOR_CONTROLLER_MODEL}인데 "
                        f"연결 장치가 {model_no}로 보고되었습니다."
                    )
            except Exception as info_error:
                print(f"⚠️ Device info 확인 실패(연결 자체는 계속 시도): {info_error}")

            try:
                stage_name = self.motor.get_stage()
            except Exception:
                stage_name = None

            pos = self.motor.get_position()
            print(f"🟢 Motor 연결 성공 | Controller={self.MOTOR_CONTROLLER_MODEL} | "
                  f"S/N={self.motor_serial} | Stage={stage_name} | "
                  f"현재 위치={pos:.6f} mm")
            print(f"   - DRV250 scale = {self.MOTOR_STEPS_PER_MM:.0f} microsteps/mm")
            print(f"   - 1 microstep = {1.0 / self.MOTOR_STEPS_PER_MM * 1e6:.3f} nm (theoretical)")
            print(f"   - Velocity conversion = {self.MOTOR_VELOCITY_UNITS_PER_MM_S:.0f} units/(mm/s)")
            print(f"   - Acceleration conversion = {self.MOTOR_ACCEL_UNITS_PER_MM_S2:.0f} units/(mm/s²)")
            print(f"   - DRV250 nominal travel = {self.MOTOR_TRAVEL_MM:.1f} mm")
            print(f"   - Scan default speed = {self.MOTOR_DEFAULT_SPEED_MM_S:.3f} mm/s")
            print("   - Feedback = None (open-loop actuator; get_position() is commanded position)")

            self.motor_initialized = True
            self.update_hw_ui("motor", True)
            return True

        except Exception as e:
            print(f"❌ Motor 연결 실패: {e}")
            self.motor = None
            self.motor_initialized = False
            self.update_hw_ui("motor", False)
            return False

    def _read_power_mw(self):
        """기존 프로그램/모터 테스트와 동일한 방식으로 Power를 mW로 읽습니다."""
        if self.pm is None:
            return 0.0
        try:
            # 모터 테스트 코드와 동일한 명령을 사용
            return float(self.pm.query('MEAS:POW?')) * 1000.0
        except Exception:
            try:
                # 기존 LIVE 코드와 동일한 명령을 fallback으로 사용
                return float(self.pm.query('MEASURE:SCALAR:POW?')) * 1000.0
            except Exception:
                return 0.0

    def _acquire_single_spectrum(self, exp_time):
        """Andor FVB 1024-channel spectrum을 한 번 취득합니다."""
        spec_data = np.zeros(self.num_channels, dtype=np.float32)
        if not (self.andor and self.camera_initialized):
            return spec_data

        try:
            self.andor.SetExposureTime(ctypes.c_float(float(exp_time)))
            self.andor.SetShutter(1, 1, 0, 0)
            self.andor.StartAcquisition()

            status = ctypes.c_int()
            start_wait = time.monotonic()
            while True:
                self.andor.GetStatus(ctypes.byref(status))
                if status.value == 20073:  # DRV_ACQUIRING? / acquisition complete status used by original code
                    break
                if time.monotonic() - start_wait > max(2.0, float(exp_time) + 1.5):
                    break
                time.sleep(0.005)

            raw_data = (ctypes.c_long * self.num_channels)()
            ret_get = self.andor.GetAcquiredData(raw_data, ctypes.c_ulong(self.num_channels))
            if ret_get == 20002:
                spec_data = np.array(raw_data[:], dtype=np.float32)
        except Exception as e:
            print(f"⚠️ Andor scan acquisition error: {e}")

        return spec_data

    def _calculate_ase_proxy(self, spectrum):
        """ASE 영역을 지정하지 않은 현재 원본 프로그램을 위해 'ASE proxy'를 계산합니다.

        기본값은 1024채널 전체 적분입니다. 실제 ASE 파장대가 정해져 있다면
        ASE_CHANNEL_START / ASE_CHANNEL_END를 해당 구간으로 바꾸는 것이 좋습니다.
        이 값은 물리적으로 정의된 ASE threshold 자체가 아니라 스캔용 신호 지표입니다.
        """
        start = max(0, min(int(self.ASE_CHANNEL_START), len(spectrum)))
        end = max(start + 1, min(int(self.ASE_CHANNEL_END), len(spectrum)))
        region = np.asarray(spectrum[start:end], dtype=np.float64)
        if region.size == 0:
            return 0.0

        # baseline(중앙값)을 빼고 양수 부분만 적분 → 단순 dark-count offset 영향을 조금 줄임
        baseline = float(np.median(region))
        signal = np.clip(region - baseline, 0.0, None)
        return float(np.sum(signal))

    def _calculate_threshold(self, scan_data):
        """낮은 Power 구간을 baseline으로 삼아 자동 ASE threshold를 계산합니다.

        방법: power 기준 하위 20%의 ASE proxy를 baseline으로 사용하고
        threshold = median + 3*std 로 계산합니다.
        이는 '실험적으로 정해진 ASE 임계값'이 아니므로 결과창/CSV에 AUTO로 표시합니다.
        """
        if len(scan_data) < 3:
            return None, None

        sorted_by_power = sorted(scan_data, key=lambda d: d["power_mW"])
        n_base = max(3, int(round(len(sorted_by_power) * 0.20)))
        baseline_items = sorted_by_power[:n_base]
        baseline_values = np.array([d["ase_proxy"] for d in baseline_items], dtype=float)

        baseline_median = float(np.median(baseline_values))
        baseline_std = float(np.std(baseline_values))
        threshold = baseline_median + 3.0 * baseline_std
        if threshold <= baseline_median:
            threshold = baseline_median + max(1.0, abs(baseline_median) * 0.05)

        # 낮은 Power -> 높은 Power 순으로 보면서 threshold를 처음 넘는 Power를 찾음
        threshold_power = None
        for item in sorted_by_power:
            if item["ase_proxy"] >= threshold:
                threshold_power = float(item["power_mW"])
                break

        return threshold, threshold_power

    def start_motor_1mm_test(self):
        """DRV250 + BSC201의 첫 실험용 1 mm 저속 왕복 테스트.

        주의: DRV250은 encoder가 없는 open-loop actuator입니다.
        따라서 프로그램에서 읽는 position은 commanded position입니다.
        처음에는 필터/스테이지의 실제 이동 방향을 눈으로 확인합니다.
        """
        if self.scan_running:
            messagebox.showwarning("Motor Test", "현재 Gradient Scan이 실행 중입니다. 먼저 중지하세요.")
            return
        if not self.motor_initialized or self.motor is None:
            messagebox.showwarning("Motor Test", "Motor가 연결되지 않았습니다. Motor 상태를 먼저 확인하세요.")
            return

        try:
            speed = simpledialog.askfloat(
                "1 mm Motor Test",
                "Motor speed (mm/s)\n권장: 0.2 ~ 0.5 mm/s",
                initialvalue=0.2, minvalue=0.05, maxvalue=1.0, parent=self.window
            )
            if speed is None:
                return

            direction = simpledialog.askinteger(
                "1 mm Motor Test",
                "이동 방향을 입력하세요: +1 또는 -1",
                initialvalue=1, parent=self.window
            )
            if direction not in (1, -1):
                messagebox.showwarning("Motor Test", "방향은 +1 또는 -1이어야 합니다.")
                return

            current_pos = float(self.motor.get_position())
            target_pos = current_pos + direction * 1.0
            if not (0.0 <= target_pos <= self.MOTOR_TRAVEL_MM):
                messagebox.showerror(
                    "Motor Test",
                    f"목표 위치 {target_pos:.3f} mm가 0~{self.MOTOR_TRAVEL_MM:.1f} mm 범위를 벗어납니다.\n"
                    "현재 위치를 확인한 후 방향을 반대로 선택하세요."
                )
                return

            ok = messagebox.askyesno(
                "실제 모터 이동 확인",
                f"DRV250을 실제로 1.0 mm 이동합니다.\n\n"
                f"현재 commanded position: {current_pos:.6f} mm\n"
                f"목표 commanded position: {target_pos:.6f} mm\n"
                f"속도: {speed:.3f} mm/s\n\n"
                "필터/스테이지가 움직일 공간이 확보되어 있는지 확인하세요.\n"
                "처음 테스트라면 움직임을 직접 관찰하세요.\n\n"
                "계속하시겠습니까?"
            )
            if not ok:
                return

            threading.Thread(
                target=self._motor_1mm_test_worker,
                args=(target_pos, speed),
                daemon=True
            ).start()

        except Exception as e:
            messagebox.showerror("Motor Test", f"1 mm 테스트 준비 중 오류가 발생했습니다.\n\n{e}")

    def _motor_1mm_test_worker(self, target_pos, speed):
        try:
            self.motor.setup_velocity(
                max_velocity=float(speed),
                acceleration=min(float(self.MOTOR_DEFAULT_ACCEL_MM_S2), float(speed))
            )
            start_pos = float(self.motor.get_position())
            print("\n================ 1 mm MOTOR TEST START ================")
            print(f"[MOTOR TEST] Start commanded position = {start_pos:.6f} mm")
            print(f"[MOTOR TEST] Target commanded position = {target_pos:.6f} mm")
            print(f"[MOTOR TEST] Speed = {speed:.3f} mm/s")
            print("[MOTOR TEST] DRV250 is open-loop: position is commanded position.")

            self.motor.move_to(float(target_pos))
            while self.motor.is_moving():
                if self.scan_stop_event.is_set():
                    self.motor.stop(immediate=True)
                    break
                time.sleep(0.05)

            self.motor.wait_for_stop()
            final_pos = float(self.motor.get_position())
            print(f"[MOTOR TEST] Final commanded position = {final_pos:.6f} mm")
            print("================ 1 mm MOTOR TEST END ==================\n")

            self.window.after(0, lambda: messagebox.showinfo(
                "1 mm Motor Test 완료",
                f"모터 테스트가 끝났습니다.\n\n"
                f"시작 위치: {start_pos:.6f} mm\n"
                f"최종 위치: {final_pos:.6f} mm\n"
                f"이동량: {abs(final_pos - start_pos):.6f} mm\n\n"
                "실제로 필터가 1 mm 이동했는지 확인하세요.\n"
                "방향이 반대라면 다음 테스트에서 -1을 선택하면 됩니다."
            ))
        except Exception as e:
            print(f"❌ [MOTOR TEST ERROR] {e}")
            try:
                if self.motor is not None:
                    self.motor.stop(immediate=True)
            except Exception:
                pass
            self.window.after(0, lambda: messagebox.showerror("Motor Test 오류", str(e)))

    def start_gradient_scan(self):
        """Gradient filter 연속 이동 + Power + Andor spectrum 동시 기록을 시작합니다."""
        if self.scan_running:
            return

        if not self.motor_initialized or self.motor is None:
            messagebox.showwarning("Motor", "Motor가 연결되지 않았습니다. 상단 Motor 상태 버튼을 확인하세요.")
            return
        if self.pm is None:
            messagebox.showwarning("Power Meter", "Power Meter가 연결되지 않았습니다.")
            return
        if not (self.andor and self.camera_initialized):
            messagebox.showwarning("Andor", "Andor CCD가 연결되지 않았습니다.")
            return

        # Live acquisition과 scan acquisition의 동시 접근을 피하기 위해 LIVE를 끕니다.
        if self.is_live:
            self.is_live = False
            time.sleep(0.2)

        # 스캔 설정 다이얼로그: 메인 UI는 그대로 유지
        distance_mm = simpledialog.askfloat(
            "Gradient Filter Scan",
            "스캔 거리 (mm):",
            initialvalue=self.SCAN_DEFAULT_DISTANCE_MM,
            minvalue=0.1,
            maxvalue=self.MOTOR_TRAVEL_MM
        )
        if distance_mm is None:
            return

        if distance_mm > self.MOTOR_TRAVEL_MM:
            messagebox.showerror(
                "Gradient Scan",
                f"스캔 거리는 DRV250 nominal travel {self.MOTOR_TRAVEL_MM:.1f} mm를 넘을 수 없습니다."
            )
            return

        speed_mm_s = simpledialog.askfloat(
            "Gradient Filter Scan",
            "모터 속도 (mm/s):\n권장: 0.2 ~ 1.0 mm/s",
            initialvalue=self.MOTOR_DEFAULT_SPEED_MM_S,
            minvalue=0.05,
            maxvalue=2.0
        )
        if speed_mm_s is None:
            return

        sample_interval_s = simpledialog.askfloat(
            "Gradient Filter Scan",
            "측정 간격 (s):\nExposure보다 너무 작게 설정하지 마세요.",
            initialvalue=self.SCAN_DEFAULT_SAMPLE_INTERVAL_S,
            minvalue=0.05,
            maxvalue=5.0
        )
        if sample_interval_s is None:
            return

        direction = simpledialog.askinteger(
            "Gradient Filter Scan",
            "이동 방향 (+1 또는 -1):\n+1 = 현재 위치에서 양의 방향\n-1 = 반대 방향",
            initialvalue=self.SCAN_DIRECTION_DEFAULT
        )
        if direction not in (-1, 1):
            messagebox.showwarning("Scan", "이동 방향은 +1 또는 -1이어야 합니다.")
            return

        try:
            exp_time = float(self.entry_exp.get())
            rep_rate = float(self.entry_rep_rate.get())
            beam_len_um = float(self.entry_beam_len.get())
            beam_wid_um = float(self.entry_beam_wid.get())
        except Exception:
            messagebox.showerror("Scan", "Exposure / Rep.Rate / Beam Length / Beam Width 값을 확인하세요.")
            return

        if exp_time <= 0 or rep_rate <= 0 or beam_len_um <= 0 or beam_wid_um <= 0:
            messagebox.showerror("Scan", "광학 파라미터는 0보다 커야 합니다.")
            return

        # 너무 빠르게 움직이지 않도록 stage 기준으로 보수적으로 제한
        if speed_mm_s > 1.0:
            answer = messagebox.askyesno(
                "속도 확인",
                f"설정 속도 {speed_mm_s:.3f} mm/s 입니다.\n처음 스캔이라면 0.5~1.0 mm/s를 권장합니다.\n그래도 진행할까요?"
            )
            if not answer:
                return

        try:
            self.motor.setup_velocity(
                max_velocity=float(speed_mm_s),
                acceleration=min(float(self.MOTOR_DEFAULT_ACCEL_MM_S2), float(speed_mm_s))
            )
        except Exception as e:
            messagebox.showerror("Motor", f"속도 설정 실패:\n{e}")
            return

        try:
            start_pos_mm = float(self.motor.get_position())
        except Exception as e:
            messagebox.showerror("Motor", f"현재 모터 위치를 읽을 수 없습니다:\n{e}")
            return

        self.scan_data = []
        self.last_scan_threshold = None
        self.last_scan_threshold_power = None
        self.scan_stop_event.clear()
        self.scan_running = True

        config = {
            "distance_mm": float(distance_mm),
            "speed_mm_s": float(speed_mm_s),
            "sample_interval_s": float(sample_interval_s),
            "direction": int(direction),
            "start_pos_mm": start_pos_mm,
            "exp_time": exp_time,
            "rep_rate": rep_rate,
            "beam_len_um": beam_len_um,
            "beam_wid_um": beam_wid_um,
        }

        self.btn_scan_start.config(state=tk.DISABLED, bg="#78909C")
        self.btn_scan_stop.config(state=tk.NORMAL)
        self.btn_live_on.config(state=tk.DISABLED)
        self.btn_pause.config(state=tk.DISABLED)
        self.btn_off.config(state=tk.DISABLED)

        self.scan_thread = threading.Thread(
            target=self._gradient_scan_worker,
            args=(config,),
            daemon=True
        )
        self.scan_thread.start()

        print("\n================ GRADIENT FILTER SCAN START ================")
        print(f"Start position : {start_pos_mm:.6f} mm")
        print(f"Distance       : {distance_mm:.3f} mm")
        print(f"Direction      : {direction:+d}")
        print(f"Speed          : {speed_mm_s:.3f} mm/s")
        print(f"Sample interval: {sample_interval_s:.3f} s")
        print("============================================================\n")

    def stop_gradient_scan(self):
        if not self.scan_running:
            return
        self.scan_stop_event.set()
        try:
            if self.motor is not None:
                self.motor.stop(immediate=True)
        except Exception as e:
            print(f"⚠️ Motor stop error: {e}")
        self._set_scan_ui_safe("SCAN STOP 요청됨...")

    def _set_scan_ui_safe(self, message):
        try:
            self.window.after(0, lambda: self._set_scan_ui(message))
        except Exception:
            pass

    def _set_scan_ui(self, message):
        print(f"[SCAN] {message}")

    def _gradient_scan_worker(self, config):
        csv_file_path = None
        scan_error = None
        completed_normally = False

        try:
            start_pos = config["start_pos_mm"]
            target_pos = start_pos + config["direction"] * config["distance_mm"]

            print(f"[SCAN] Target position = {target_pos:.6f} mm")
            print("[SCAN] NOTE: DRV250 has no encoder; position is commanded position.")
            self.motor.move_to(target_pos)

            next_sample_time = time.monotonic()
            sample_index = 0

            # CSV는 측정 시작과 동시에 생성하고 flush하여 중간에 중단해도 데이터가 남도록 합니다.
            desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
            filename = f"GradientFilterScan_{time.strftime('%Y%m%d_%H%M%S')}.csv"
            csv_file_path = os.path.join(desktop_path if os.path.isdir(desktop_path) else os.getcwd(), filename)

            with open(csv_file_path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow([
                    "Sample", "Absolute_Position_mm", "Relative_Position_mm",
                    "Power_mW", "Pulse_Energy_uJ", "Energy_Density_uJ_cm2", "ASE_Proxy_Counts"
                ])
                file.flush()

                while self.motor.is_moving() and not self.scan_stop_event.is_set():
                    now = time.monotonic()
                    if now < next_sample_time:
                        time.sleep(min(0.005, next_sample_time - now))
                        continue

                    sample_index += 1
                    current_pos = float(self.motor.get_position())
                    relative_pos = abs(current_pos - start_pos)

                    # 1) Power
                    power_mw = self._read_power_mw()
                    pulse_energy_uj = (power_mw / config["rep_rate"]) * 1000.0 if config["rep_rate"] > 0 else 0.0

                    # 2) Energy density: 기존 프로그램과 동일한 면적 식
                    area_cm2 = (
                        (config["beam_len_um"] * 1e-4) *
                        (config["beam_wid_um"] * 1e-4)
                    )
                    density_uj_cm2 = pulse_energy_uj / area_cm2 if area_cm2 > 0 else 0.0

                    # 3) Andor spectrum → ASE proxy
                    spectrum = self._acquire_single_spectrum(config["exp_time"])
                    ase_proxy = self._calculate_ase_proxy(spectrum)

                    row = {
                        "sample": sample_index,
                        "position_mm": current_pos,
                        "relative_position_mm": relative_pos,
                        "power_mW": power_mw,
                        "pulse_energy_uJ": pulse_energy_uj,
                        "density_uJ_cm2": density_uj_cm2,
                        "ase_proxy": ase_proxy,
                        "spectrum": spectrum.copy(),
                    }
                    self.scan_data.append(row)

                    writer.writerow([
                        sample_index,
                        f"{current_pos:.6f}",
                        f"{relative_pos:.6f}",
                        f"{power_mw:.6f}",
                        f"{pulse_energy_uj:.6f}",
                        f"{density_uj_cm2:.6f}",
                        f"{ase_proxy:.3f}",
                    ])
                    file.flush()

                    print(
                        f"📍 {relative_pos:7.3f} mm | "
                        f"Power {power_mw:9.4f} mW | "
                        f"Pulse {pulse_energy_uj:9.4f} µJ | "
                        f"ASE* {ase_proxy:12.1f}"
                    )

                    next_sample_time = now + config["sample_interval_s"]

                # stop 요청으로 끝난 경우 모터를 확실히 정지
                if self.scan_stop_event.is_set():
                    try:
                        self.motor.stop(immediate=True)
                    except Exception:
                        pass
                else:
                    self.motor.wait_for_stop()
                    completed_normally = True

        except Exception as e:
            scan_error = str(e)
            print(f"❌ [SCAN ERROR] {scan_error}")
            try:
                if self.motor is not None:
                    self.motor.stop(immediate=True)
            except Exception:
                pass

        finally:
            if self.scan_data:
                self.last_scan_threshold, self.last_scan_threshold_power = self._calculate_threshold(self.scan_data)

            self.scan_running = False
            self.scan_stop_event.clear()

            # 메인 UI에서 결과 표시/버튼 복구
            def finish_on_ui():
                self.btn_scan_start.config(state=tk.NORMAL, bg="#1976D2")
                self.btn_scan_stop.config(state=tk.DISABLED)
                self.btn_live_on.config(state=tk.NORMAL, bg="#4CAF50")
                self.btn_pause.config(state=tk.DISABLED)
                self.btn_off.config(state=tk.DISABLED)

                if csv_file_path:
                    print(f"💾 Scan CSV saved: {csv_file_path}")

                if scan_error:
                    messagebox.showerror("Gradient Scan", f"스캔 중 오류가 발생했습니다.\n\n{scan_error}")
                elif completed_normally:
                    if self.last_scan_threshold is not None:
                        threshold_msg = f"Threshold: {self.last_scan_threshold:.3f} counts"
                    else:
                        threshold_msg = "Threshold: 계산 불가"
                    messagebox.showinfo(
                        "Gradient Scan 완료",
                        f"Gradient filter scan이 완료되었습니다.\n\n"
                        f"측정 포인트: {len(self.scan_data)}\n"
                        f"CSV: {csv_file_path}\n\n"
                        f"{threshold_msg}"
                    )
                    self.show_scan_result_window()
                else:
                    messagebox.showinfo(
                        "Gradient Scan 중지",
                        f"사용자에 의해 스캔이 정지되었습니다.\n\n"
                        f"저장된 포인트: {len(self.scan_data)}\nCSV: {csv_file_path or '생성 전 중단'}"
                    )
                    if self.scan_data:
                        self.show_scan_result_window()

            try:
                self.window.after(0, finish_on_ui)
            except Exception:
                pass

    def _draw_scan_axes(self, canvas, W, H, pad_l, pad_r, pad_t, pad_b, x_min, x_max, y_min, y_max, x_label, y_label, title):
        canvas.delete("all")
        gw = max(1, W - pad_l - pad_r)
        gh = max(1, H - pad_t - pad_b)

        canvas.create_text(W / 2, 12, text=title, fill="#E2E8F0", font=("맑은 고딕", 9, "bold"))
        canvas.create_text(W / 2, H - 10, text=x_label, fill="#94A3B8", font=("맑은 고딕", 8, "bold"))
        canvas.create_text(12, H / 2, text=y_label, fill="#94A3B8", font=("맑은 고딕", 8, "bold"), angle=90)

        for i in range(6):
            frac = i / 5.0
            x = pad_l + frac * gw
            y = H - pad_b - frac * gh
            canvas.create_line(x, pad_t, x, H - pad_b, fill="#334155", width=1)
            canvas.create_line(pad_l, y, W - pad_r, y, fill="#334155", width=1)

            xv = x_min + frac * (x_max - x_min)
            yv = y_min + frac * (y_max - y_min)
            canvas.create_text(x, H - pad_b + 12, text=f"{xv:.2f}", fill="#94A3B8", font=("Consolas", 7))
            canvas.create_text(pad_l - 8, y, text=f"{yv:.2g}", fill="#94A3B8", font=("Consolas", 7), anchor="e")

        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#64748B", width=2)
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#64748B", width=2)

    def _safe_range(self, values, pad_ratio=0.08):
        arr = np.asarray(values, dtype=float)
        if arr.size == 0:
            return 0.0, 1.0
        lo = float(np.min(arr))
        hi = float(np.max(arr))
        if hi <= lo:
            delta = max(1.0, abs(lo) * 0.1)
            return lo - delta, hi + delta
        pad = (hi - lo) * pad_ratio
        return lo - pad, hi + pad

    def show_scan_result_window(self):
        if not self.scan_data:
            return

        win = tk.Toplevel(self.window)
        win.title("Gradient Filter Scan Result")
        win.geometry("1100x800")
        win.config(bg="#ECEFF1")

        top = tk.Frame(win, bg="#37474F", height=42)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Label(top, text="GRADIENT FILTER SCAN RESULT", fg="white", bg="#37474F", font=("Consolas", 11, "bold")).pack(side=tk.LEFT, padx=12, pady=8)

        info = tk.Label(win, text="", bg="#FFFFFF", fg="#263238", font=("Consolas", 9, "bold"), anchor="w")
        info.pack(fill=tk.X, padx=8, pady=6)

        canvas1 = tk.Canvas(win, bg="#1E1E1E", highlightthickness=0, height=320)
        canvas1.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

        canvas2 = tk.Canvas(win, bg="#1E1E1E", highlightthickness=0, height=320)
        canvas2.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))

        def redraw(_event=None):
            data = self.scan_data
            positions = np.array([d["relative_position_mm"] for d in data], dtype=float)
            powers = np.array([d["power_mW"] for d in data], dtype=float)
            ase = np.array([d["ase_proxy"] for d in data], dtype=float)

            W1, H1 = max(canvas1.winfo_width(), 100), max(canvas1.winfo_height(), 100)
            p_l, p_r, p_t, p_b = 75, 25, 28, 42
            x0, x1 = self._safe_range(positions)
            y0, y1 = self._safe_range(powers, 0.12)
            self._draw_scan_axes(canvas1, W1, H1, p_l, p_r, p_t, p_b, x0, x1, y0, y1, "Position (mm)", "Power (mW)", "POWER vs FILTER POSITION")

            gw = W1 - p_l - p_r
            gh = H1 - p_t - p_b
            pts = []
            for x, y in zip(positions, powers):
                px = p_l + (x - x0) / max(1e-12, x1 - x0) * gw
                py = p_t + gh - (y - y0) / max(1e-12, y1 - y0) * gh
                pts.append((px, py))
            for i in range(len(pts) - 1):
                canvas1.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill="#29B6F6", width=2)
            for px, py in pts[::max(1, len(pts)//80)]:
                canvas1.create_oval(px-2, py-2, px+2, py+2, fill="#29B6F6", outline="")

            W2, H2 = max(canvas2.winfo_width(), 100), max(canvas2.winfo_height(), 100)
            ase_x = powers
            a0, a1 = self._safe_range(ase_x, 0.08)
            b0, b1 = self._safe_range(ase, 0.12)
            self._draw_scan_axes(canvas2, W2, H2, p_l, p_r, p_t, p_b, a0, a1, b0, b1, "Power (mW)", "ASE proxy (counts)", "ASE PROXY vs POWER + AUTO THRESHOLD")

            gw2 = W2 - p_l - p_r
            gh2 = H2 - p_t - p_b
            pts2 = []
            for x, y in zip(ase_x, ase):
                px = p_l + (x - a0) / max(1e-12, a1 - a0) * gw2
                py = p_t + gh2 - (y - b0) / max(1e-12, b1 - b0) * gh2
                pts2.append((px, py))
            for i in range(len(pts2) - 1):
                canvas2.create_line(pts2[i][0], pts2[i][1], pts2[i+1][0], pts2[i+1][1], fill="#FF7043", width=2)
            for px, py in pts2[::max(1, len(pts2)//80)]:
                canvas2.create_oval(px-2, py-2, px+2, py+2, fill="#FF7043", outline="")

            if self.last_scan_threshold is not None:
                ty = p_t + gh2 - (self.last_scan_threshold - b0) / max(1e-12, b1 - b0) * gh2
                canvas2.create_line(p_l, ty, W2 - p_r, ty, fill="#FFD54F", width=2, dash=(6, 4))
                canvas2.create_text(W2 - p_r - 4, ty - 8, text=f"AUTO TH = {self.last_scan_threshold:.3g}", fill="#FFD54F", font=("Consolas", 8, "bold"), anchor="e")

            if self.last_scan_threshold_power is not None:
                tx = p_l + (self.last_scan_threshold_power - a0) / max(1e-12, a1 - a0) * gw2
                canvas2.create_line(tx, p_t, tx, H2 - p_b, fill="#81D4FA", width=2, dash=(4, 4))
                canvas2.create_text(tx + 5, p_t + 10, text=f"Pth={self.last_scan_threshold_power:.3f} mW", fill="#81D4FA", font=("Consolas", 8, "bold"), anchor="w")

        def save_scan_csv_again():
            desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
            fp = filedialog.asksaveasfilename(
                parent=win,
                initialdir=desktop_path,
                initialfile="GradientFilterScan_Result.csv",
                defaultextension=".csv",
                filetypes=[("CSV Files", "*.csv")]
            )
            if not fp:
                return
            try:
                with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["Sample", "Absolute_Position_mm", "Relative_Position_mm", "Power_mW", "Pulse_Energy_uJ", "Energy_Density_uJ_cm2", "ASE_Proxy_Counts", "Auto_ASE_Threshold_Counts", "Threshold_Power_mW"])
                    for d in self.scan_data:
                        w.writerow([
                            d["sample"], f"{d['position_mm']:.6f}", f"{d['relative_position_mm']:.6f}",
                            f"{d['power_mW']:.6f}", f"{d['pulse_energy_uJ']:.6f}", f"{d['density_uJ_cm2']:.6f}",
                            f"{d['ase_proxy']:.3f}",
                            "" if self.last_scan_threshold is None else f"{self.last_scan_threshold:.3f}",
                            "" if self.last_scan_threshold_power is None else f"{self.last_scan_threshold_power:.6f}"
                        ])
                messagebox.showinfo("저장 완료", "Gradient scan CSV가 저장되었습니다.")
            except Exception as e:
                messagebox.showerror("저장 실패", str(e))

        btn_frame = tk.Frame(win, bg="#ECEFF1")
        btn_frame.pack(fill=tk.X, padx=8, pady=(0, 8))
        tk.Button(btn_frame, text="💾 Scan CSV 다시 저장", command=save_scan_csv_again, bg="#1E88E5", fg="white", font=("맑은 고딕", 9, "bold")).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        tk.Button(btn_frame, text="창 닫기", command=win.destroy, bg="#546E7A", fg="white", font=("맑은 고딕", 9, "bold")).pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))

        threshold_text = "AUTO threshold 계산 불가"
        if self.last_scan_threshold is not None:
            threshold_text = f"AUTO threshold={self.last_scan_threshold:.3f} counts"
            if self.last_scan_threshold_power is not None:
                threshold_text += f" | estimated threshold power={self.last_scan_threshold_power:.6f} mW"
        info.config(text=f"Points={len(self.scan_data)} | {threshold_text} | ASE metric=integrated positive spectrum counts")
        canvas1.bind("<Configure>", redraw)
        canvas2.bind("<Configure>", redraw)
        win.after(50, redraw)

    # --------------------------------------------------------
    # ⚙️ 계측 제어 및 실시간 렌더링 엔진 (3단계 에너지 로직 적용)
    # --------------------------------------------------------
    def start_live(self):
        if not self.is_live:
            self.is_live = True
            self.btn_live_on.config(state=tk.DISABLED, bg="#475569")
            self.btn_pause.config(state=tk.NORMAL)
            self.btn_off.config(state=tk.NORMAL)
            
            self.acquisition_thread = threading.Thread(target=self.async_acquisition_worker, daemon=True)
            self.acquisition_thread.start()
            self.refresh_gui_loop()

    def async_acquisition_worker(self):
        while self.is_live:
            
            # --- [Step 1] 파워미터 읽기 (계산 원본 유지, 라벨만 μJ로 출력) ---
            if self.pm:
                try: 
                    raw_val = float(self.pm.query("MEASURE:SCALAR:POW?"))
                    meter_raw_val = raw_val * 1000.0  # 기존 코드 유지
                except Exception as e: 
                    print(f"⚠️ [파워미터 에러]: {e}")
                    meter_raw_val = 0.0
            else:
                meter_raw_val = 0.0
            
            self.current_meter_str = f"{meter_raw_val:.3f} μJ"

            # --- [Step 2] 펄스 에너지 변환 ---
            try:
                rep = float(self.entry_rep_rate.get())
                # 원본 값을 기반으로 펄스당 에너지(μJ) 산출
                pulse_energy_val = (meter_raw_val / rep) * 1000.0 if rep > 0 else 0.0
            except: 
                pulse_energy_val = 0.0
                
            self.current_pulse_energy_str = f"{pulse_energy_val:.3f} μJ"

            # --- [Step 3] 에너지 밀도 계산 ---
            try:
                area_cm2 = (float(self.entry_beam_len.get()) * 1e-4) * (float(self.entry_beam_wid.get()) * 1e-4)
                # 펄스 에너지를 면적으로 나눔
                density_val = (pulse_energy_val / area_cm2) if area_cm2 > 0 else 0.0
            except: 
                density_val = 0.0
                
            self.current_density_str = f"{density_val:.3f} μJ/cm²"


            # 카메라 스펙트럼 수집 로직
            try: exp_time = float(self.entry_exp.get())
            except: exp_time = 0.1

            spec_data = np.zeros(self.num_channels, dtype=np.float32)
            
            if self.andor and self.camera_initialized:
                try:
                    self.andor.SetExposureTime(ctypes.c_float(exp_time))
                    self.andor.SetShutter(1, 1, 0, 0) 
                    self.andor.StartAcquisition()
                    
                    status = ctypes.c_int()
                    timeout = 0
                    while True:
                        self.andor.GetStatus(ctypes.byref(status))
                        if status.value == 20073: break
                        if timeout > 400: break # 타임아웃 무한루프 방지
                        time.sleep(0.005)
                        timeout += 1
                        
                    raw_data = (ctypes.c_long * self.num_channels)()
                    ret_get = self.andor.GetAcquiredData(raw_data, ctypes.c_ulong(self.num_channels))
                    if ret_get == 20002:
                        spec_data = np.array(raw_data[:], dtype=np.float32)
                except Exception:
                    pass

            self.latest_spectrum = spec_data
            time.sleep(0.05)

    def refresh_gui_loop(self):
        if not self.is_live: return
        # 3단계 UI 갱신
        self.lbl_meter_raw.config(text=self.current_meter_str)
        self.lbl_pulse_energy.config(text=self.current_pulse_energy_str)
        self.lbl_density_value.config(text=self.current_density_str)
        
        self.draw_spectral_data()
        self.draw_stacked_spectra_chart()
        self.window.after(80, self.refresh_gui_loop)

    def pause_live(self):
        try:
            if self.is_live and self.latest_spectrum is not None:
                self.frozen_spectrum = self.latest_spectrum.copy()
                
                # 스냅샷 라벨은 진정한 물리량인 "펄스 에너지"를 기준으로 표시합니다.
                self.lbl_frozen_annotation.config(text=f"Energy At Stop: {self.current_pulse_energy_str}")
                self.btn_save_snapshot.config(state=tk.NORMAL)
                
                self.saved_spectra_list.append({
                    "spectrum": self.latest_spectrum.copy(),
                    "pulse_energy": self.current_pulse_energy_str,
                    "density": self.current_density_str,
                    "geometry": self.save_mode_var.get()
                })
                
                if len(self.saved_spectra_list) > 10: 
                    self.saved_spectra_list.pop(0)
                self.btn_save_all_stacks.config(state=tk.NORMAL)
                
                self.update_legend_tables()
            
            self.is_live = False
            self.btn_live_on.config(state=tk.NORMAL, bg="#4CAF50")
            self.btn_pause.config(state=tk.DISABLED)
            self.btn_off.config(state=tk.NORMAL)
            
            self.draw_frozen_snapshot_chart()
            self.draw_stacked_spectra_chart()
        except Exception as e:
            print(f"Pause error: {e}")
            self.is_live = False
            self.btn_live_on.config(state=tk.NORMAL)

    def stop_live(self):
        self.is_live = False
        self.btn_live_on.config(state=tk.NORMAL, bg="#4CAF50")
        self.btn_pause.config(state=tk.DISABLED)
        self.btn_off.config(state=tk.DISABLED)

    # --------------------------------------------------------
    # 📈 회색 격자 모눈 배경 가동 (Auto Scale 포함)
    # --------------------------------------------------------
    def draw_axis_grid_lines(self, canvas, W, H, pad_l, pad_r, pad_t, pad_b, min_x, max_x, min_y, max_y):
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        for i in range(5):
            cx = pad_l + i * (gw / 4)
            canvas.create_line(cx, pad_t, cx, H - pad_b, fill="#334155", width=1)
            val_x = min_x + i * ((max_x - min_x) / 4)
            canvas.create_text(cx, H - pad_b + 12, text=f"{val_x:.1f}", font=("Consolas", 8), fill="#94A3B8", anchor="n")

        for i in range(5):
            cy = pad_t + i * (gh / 4)
            canvas.create_line(pad_l, cy, W - pad_r, cy, fill="#334155", width=1)
            val_y = max_y - i * ((max_y - min_y) / 4)
            text_y = f"{val_y:.1e}" if val_y >= 10000 else f"{int(val_y)}"
            canvas.create_text(pad_l - 8, cy, text=text_y, font=("Consolas", 8), fill="#94A3B8", anchor="e")

        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#475569", width=2)
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#475569", width=2)

    def draw_spectral_data(self):
        canvas = self.canvas_spectrum
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        
        pad_l, pad_r, pad_t, pad_b = 85, 40, 30, 45 
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        try: center_w = float(self.wave_entry.get())
        except: center_w = 532.0
        min_x, max_x = center_w - 50, center_w + 50

        if self.latest_spectrum is not None:
            max_y = max(np.max(self.latest_spectrum) * 1.15, 10.0)
        else:
            max_y = 6000.0

        self.draw_axis_grid_lines(canvas, W, H, pad_l, pad_r, pad_t, pad_b, min_x, max_x, 0, max_y)

        if self.latest_spectrum is not None:
            pts = []
            for i, val in enumerate(self.latest_spectrum):
                cx = pad_l + (i / (len(self.latest_spectrum) - 1)) * gw
                cy = pad_t + gh - ((val) / max_y) * gh
                pts.append((cx, max(pad_t, min(H - pad_b, cy))))
            for i in range(len(pts) - 1):
                canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill="#00FFFF", width=2)

    def draw_frozen_snapshot_chart(self):
        if self.frozen_spectrum is None: return
        canvas = self.canvas_frozen_snapshot
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        
        pad_l, pad_r, pad_t, pad_b = 65, 20, 15, 25
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        try: center_w = float(self.wave_entry.get())
        except: center_w = 532.0
        min_x, max_x = center_w - 50, center_w + 50
        
        max_y = max(np.max(self.frozen_spectrum) * 1.15, 10.0)
        self.draw_axis_grid_lines(canvas, W, H, pad_l, pad_r, pad_t, pad_b, min_x, max_x, 0, max_y)

        pts = []
        for i, val in enumerate(self.frozen_spectrum):
            cx = pad_l + (i / (len(self.frozen_spectrum) - 1)) * gw
            cy = pad_t + gh - ((val) / max_y) * gh
            pts.append((cx, max(pad_t, min(H - pad_b, cy))))
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill="#FF5252", width=1.5)

    def draw_stacked_spectra_chart(self):
        if not self.saved_spectra_list: return
        canvas = self.canvas_power
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        
        pad_l, pad_r, pad_t, pad_b = 65, 20, 15, 25
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        try: center_w = float(self.wave_entry.get())
        except: center_w = 532.0
        min_x, max_x = center_w - 50, center_w + 50
        
        global_max = max([np.max(s["spectrum"]) for s in self.saved_spectra_list])
        max_y = max(global_max * 1.15, 10.0)

        self.draw_axis_grid_lines(canvas, W, H, pad_l, pad_r, pad_t, pad_b, min_x, max_x, 0, max_y)

        for s_idx, item in enumerate(self.saved_spectra_list):
            spec = item["spectrum"]
            color = self.overlay_colors[s_idx % len(self.overlay_colors)]
            pts = []
            for i, val in enumerate(spec):
                cx = pad_l + (i / (len(spec) - 1)) * gw
                cy = pad_t + gh - ((val) / max_y) * gh
                pts.append((cx, max(pad_t, min(H - pad_b, cy))))
            for i in range(len(pts) - 1):
                canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.2)

    def draw_empty_canvas(self, canvas, label_name):
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        canvas.create_text(W//2, H//2, text=f"[{label_name}]", fill="#546E7A", font=("Consolas", 10, "bold"))

    def update_legend_tables(self):
        self.stack_listbox.delete(0, tk.END)
        for idx, item in enumerate(self.saved_spectra_list):
            legend_text = f"[{idx+1}] {item['pulse_energy']}"
            color = self.overlay_colors[idx % len(self.overlay_colors)]
            self.stack_listbox.insert(tk.END, legend_text)
            # 💡 [버그 방지] itemconfig에 font 딕셔너리를 빼고 색상만 넣어야 강제종료 되지 않습니다.
            self.stack_listbox.itemconfig(tk.END, {'fg': color})

    # --------------------------------------------------------
    # 💾 파일 시스템 출력 데이터 보존 모듈
    # --------------------------------------------------------
    def clear_frozen_snapshot(self):
        self.frozen_spectrum = None
        self.lbl_frozen_annotation.config(text="Energy At Stop: ---- μJ")
        self.btn_save_snapshot.config(state=tk.DISABLED)
        self.draw_empty_canvas(self.canvas_frozen_snapshot, "FROZEN SINGLE DATA")

    def clear_accumulated_stacks(self):
        self.saved_spectra_list.clear()
        self.stack_listbox.delete(0, tk.END)
        self.btn_save_all_stacks.config(state=tk.DISABLED)
        self.draw_stacked_spectra_chart()
        self.draw_empty_canvas(self.canvas_power, "ACCUMULATED OVERLAY PLOT")

    def save_individual_dataset(self):
        if self.frozen_spectrum is None: return
        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        file_path = filedialog.asksaveasfilename(initialdir=desktop_path, initialfile="Snapshot_Spectrum.csv", defaultextension=".csv", filetypes=[("CSV Files", "*.csv")])
        if file_path:
            try:
                center_w = float(self.wave_entry.get())
                x = np.linspace(center_w - 50, center_w + 50, self.num_channels)
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("# OMDL REALTIME SPECTRA REPORT\n")
                    f.write("Wavelength(nm),Intensity(Count)\n")
                    for i in range(self.num_channels):
                        f.write(f"{x[i]:.4f},{self.frozen_spectrum[i]:.2f}\n")
                messagebox.showinfo("저장 완료", "스냅샷 스펙트럼 데이터가 백업되었습니다.")
            except Exception as e: messagebox.showerror("오류", f"저장 실패: {e}")

    def save_all_accumulated_stacks(self):
        if not self.saved_spectra_list: return
        desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
        file_path = filedialog.asksaveasfilename(initialdir=desktop_path, initialfile="Accumulated_Stacks.csv", defaultextension=".csv", filetypes=[("CSV Files", "*.csv")])
        if file_path:
            try:
                center_w = float(self.wave_entry.get())
                x = np.linspace(center_w - 50, center_w + 50, self.num_channels)
                with open(file_path, "w", encoding="utf-8") as f:
                    header = "Wavelength(nm)"
                    for idx, item in enumerate(self.saved_spectra_list):
                        # 스택 저장시에도 맥락에 맞게 펄스 에너지 헤더를 넣습니다.
                        header += f",Stack{idx+1}({item['pulse_energy']})"
                    f.write(header + "\n")
                    for i in range(self.num_channels):
                        line = f"{x[i]:.4f}"
                        for item in self.saved_spectra_list:
                            line += f",{item['spectrum'][i]:.2f}"
                        f.write(line + "\n")
                messagebox.showinfo("저장 완료", "멀티 스택 데이터가 백업되었습니다.")
            except Exception as e: messagebox.showerror("오류", f"저장 실패: {e}")

    def on_closing(self):
        self.is_live = False
        self.scan_stop_event.set()
        self.scan_running = False
        if self.motor is not None:
            try:
                self.motor.stop(immediate=True)
            except Exception:
                pass
        if self.andor and self.camera_initialized:
            try: self.andor.ShutDown()
            except: pass
        if self.shamrock and self.spec_initialized:
            try:
                close_func = None
                for name in ["ATSpectrographClose", "ATSpectrograph_Close", "ShamrockClose"]:
                    if hasattr(self.shamrock, name):
                        close_func = getattr(self.shamrock, name)
                        break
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
        if self.motor:
            try:
                self.motor.close()
            except: pass
            self.motor = None
            self.motor_initialized = False
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = ThorlabsSerialASEFinderVI(root)
    root.mainloop()

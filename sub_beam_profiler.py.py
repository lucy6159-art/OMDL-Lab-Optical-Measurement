import ctypes
import os
import time
import threading
import tkinter as tk
from tkinter import messagebox, filedialog, ttk
import numpy as np
import serial
import pyvisa
from PIL import Image, ImageTk, ImageDraw

class FourierEkProfilerVI:
    def __init__(self, window):
        self.window = window
        self.window.title("🔬 4. FOURIER IMAGING & BEAM PROFILER SYSTEM")
        self.window.geometry("1500x980")
        self.window.config(bg="#ECEFF1")
        
        self.is_running = False
        self.pixel_size_um = 5.5  
        
        # Fourier 변환 핵심 물리 상수
        self.lens_f_mm = 50.0     
        self.media_index_n = 1.0  
        
        # 하드웨어 및 데이터 버퍼
        self.camera_dll = None
        self.cam_id = None
        self.captured_frame_data = None
        
        self.current_x_profile = None
        self.current_y_profile = None
        self.current_spec_profile = None
        
        self.fourier_spec_data = None
        self.calculated_k_axis = None
        self.calculated_intensity_profile = None

        # --- 상단 타이틀 바 ---
        self.top_bar = tk.Frame(self.window, bg="#37474F", height=45)
        self.top_bar.pack(fill=tk.X, side=tk.TOP)
        self.top_bar.pack_propagate(False)

        tk.Label(self.top_bar, text="OMDL FOURIER IMAGING & BEAM PROFILER SUITE", fg="#FFFFFF", bg="#37474F", font=("Consolas", 13, "bold")).pack(side=tk.LEFT, padx=15, pady=5)

        # ========================================================
        # 🎛️ 상단 통합 제어 콘솔 (가로 배열)
        # ========================================================
        self.upper_control_panel = tk.Frame(self.window, bg="#ECEFF1", bd=1, relief=tk.GROOVE)
        self.upper_control_panel.pack(fill=tk.X, padx=10, pady=5)

        # 1. 상태 보드
        status_box = tk.Frame(self.upper_control_panel, bg="#ECEFF1")
        status_box.pack(side=tk.LEFT, padx=5, pady=5)
        tk.Label(status_box, text="Primary Camera:", font=("맑은 고딕", 9, "bold"), bg="#ECEFF1").pack(anchor="w")
        self.btn_status_cam = tk.Button(status_box, text="⏳ 연결 대기", font=("맑은 고딕", 8, "bold"), bg="#CFD8DC", fg="#455A64", width=14, command=self.connect_camera_hardware)
        self.btn_status_cam.pack(pady=2)

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)

        # 2. 측정 모드 선택
        mode_box = tk.Frame(self.upper_control_panel, bg="#ECEFF1")
        mode_box.pack(side=tk.LEFT, padx=5, pady=5)
        tk.Label(mode_box, text="Beam Measure Mode", font=("맑은 고딕", 9, "bold"), fg="#D32F2F", bg="#ECEFF1").pack(anchor="w")
        self.measure_mode_var = tk.StringVar(value="Area")
        tk.Radiobutton(mode_box, text="[Mode A] Area & Density", variable=self.measure_mode_var, value="Area", bg="#ECEFF1", font=("맑은 고딕", 8)).pack(anchor="w")
        tk.Radiobutton(mode_box, text="[Mode B] Stripe Length", variable=self.measure_mode_var, value="Length", bg="#ECEFF1", font=("맑은 고딕", 8)).pack(anchor="w")

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)

        # 3. 카메라 및 픽셀 캘리브레이션
        cam_box = tk.Frame(self.upper_control_panel, bg="#ECEFF1")
        cam_box.pack(side=tk.LEFT, padx=5, pady=5)
        tk.Label(cam_box, text="Camera & Calibration", font=("맑은 고딕", 9, "bold"), fg="#1A237E", bg="#ECEFF1").pack(anchor="w")
        self.combo_camera = ttk.Combobox(cam_box, values=["Thorlabs CMOS (UC480)", "FLIR CMOS (Spinnaker)"], state="readonly", font=("맑은 고딕", 8), width=20)
        self.combo_camera.current(0)
        self.combo_camera.pack(pady=2)
        
        pitch_f = tk.Frame(cam_box, bg="#ECEFF1")
        pitch_f.pack(fill=tk.X)
        tk.Label(pitch_f, text="Pitch(µm/px):", bg="#ECEFF1", font=("맑은 고딕", 8)).pack(side=tk.LEFT)
        self.pixel_pitch_entry = tk.Entry(pitch_f, justify="center", font=("Consolas", 8, "bold"), width=6)
        self.pixel_pitch_entry.insert(0, "5.5")
        self.pixel_pitch_entry.pack(side=tk.RIGHT)

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)

        # 4. 물리 파라미터 (E-k 변환용)
        physics_box = tk.Frame(self.upper_control_panel, bg="#ECEFF1")
        physics_box.pack(side=tk.LEFT, padx=5, pady=5)
        tk.Label(physics_box, text="Optical Parameters (E-k)", font=("맑은 고딕", 9, "bold"), fg="#E65100", bg="#ECEFF1").pack(anchor="w")
        
        p_grid = tk.Frame(physics_box, bg="#ECEFF1")
        p_grid.pack()
        tk.Label(p_grid, text="WL(nm):", bg="#ECEFF1", font=("맑은 고딕", 8)).grid(row=0, column=0, sticky="e")
        self.wavelength_entry = tk.Entry(p_grid, justify="center", font=("Consolas", 8), width=6)
        self.wavelength_entry.insert(0, "532.0")
        self.wavelength_entry.grid(row=0, column=1)
        
        tk.Label(p_grid, text="Rep(Hz):", bg="#ECEFF1", font=("맑은 고딕", 8)).grid(row=0, column=2, sticky="e")
        self.entry_rep_rate = tk.Entry(p_grid, justify="center", font=("Consolas", 8), width=6)
        self.entry_rep_rate.insert(0, "1000")
        self.entry_rep_rate.grid(row=0, column=3)

        tk.Label(p_grid, text="f(mm):", bg="#ECEFF1", font=("맑은 고딕", 8)).grid(row=1, column=0, sticky="e")
        self.lens_f_entry = tk.Entry(p_grid, justify="center", font=("Consolas", 8), width=6)
        self.lens_f_entry.insert(0, "50.0")
        self.lens_f_entry.grid(row=1, column=1)

        tk.Label(p_grid, text="Index(n):", bg="#ECEFF1", font=("맑은 고딕", 8)).grid(row=1, column=2, sticky="e")
        self.index_n_entry = tk.Entry(p_grid, justify="center", font=("Consolas", 8), width=6)
        self.index_n_entry.insert(0, "1.0")
        self.index_n_entry.grid(row=1, column=3)

        ttk.Separator(self.upper_control_panel, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)

        # 5. 저장 경로
        path_box = tk.Frame(self.upper_control_panel, bg="#ECEFF1")
        path_box.pack(side=tk.LEFT, padx=5, pady=5)
        tk.Label(path_box, text="File Storage", font=("맑은 고딕", 9, "bold"), fg="#37474F", bg="#ECEFF1").pack(anchor="w")
        self.path_entry = tk.Entry(path_box, font=("맑은 고딕", 8), width=25)
        self.path_entry.insert(0, os.path.join(os.path.expanduser("~"), "Desktop"))
        self.path_entry.pack(pady=2)
        self.path_btn = tk.Button(path_box, text="📂 Folder", font=("맑은 고딕", 8), bg="#607D8B", fg="white", command=self.browse_folder)
        self.path_btn.pack(fill=tk.X)

        # 6. 라이브 시작 메인 버튼
        self.btn_start = tk.Button(self.upper_control_panel, text="📹 LIVE START", font=("맑은 고딕", 12, "bold"), bg="#EA580C", fg="white", disabledforeground="#FFCC80", width=14, command=self.start_capture_stream)
        self.btn_start.pack(side=tk.RIGHT, padx=10, pady=10, fill=tk.Y)

        # ========================================================
        # 🖥️ 메인 탭 분할 그래픽스 엔진
        # ========================================================
        self.tab_control = ttk.Notebook(self.window)
        self.tab_control.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # --------------------------------------------------------
        # [Tab 1] 실시간 상이미지 & Auto Beam Profiler
        # --------------------------------------------------------
        self.tab_real = tk.Frame(self.tab_control, bg="#1E1E1E")
        self.tab_control.add(self.tab_real, text="  [1] Real Image & Beam Profiler  ")
        
        self.tab_real_left = tk.Frame(self.tab_real, bg="#1E1E1E")
        self.tab_real_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.real_img_frame = tk.LabelFrame(self.tab_real_left, text=" Real Image Live View (With Crosshair) ", fg="#00FFFF", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        self.real_img_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.real_canvas = tk.Canvas(self.real_img_frame, bg="#1E293B", highlightthickness=0)
        self.real_canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.real_btn_frame = tk.Frame(self.tab_real_left, bg="#1E1E1E")
        self.real_btn_frame.pack(fill=tk.X, pady=5)
        
        self.btn_freeze_real = tk.Button(self.real_btn_frame, text="🛑 FREEZE FRAME (STOP)", font=("맑은 고딕", 10, "bold"), bg="#D32F2F", fg="white", disabledforeground="#FFCDD2", state=tk.DISABLED, command=self.freeze_real_frame)
        self.btn_freeze_real.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        
        self.btn_save_png = tk.Button(self.real_btn_frame, text="🖼️ PNG 이미지 저장", font=("맑은 고딕", 9, "bold"), bg="#10B981", fg="white", disabledforeground="#A5D6A7", state=tk.DISABLED, command=self.save_real_png)
        self.btn_save_png.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        
        self.btn_save_raw_csv = tk.Button(self.real_btn_frame, text="💾 2D Raw CSV 저장", font=("맑은 고딕", 9, "bold"), bg="#0284C7", fg="white", disabledforeground="#81D4FA", state=tk.DISABLED, command=self.save_real_csv)
        self.btn_save_raw_csv.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)

        self.profiler_dashboard = tk.LabelFrame(self.tab_real_left, text=" 📊 실시간 분석 결과 (Auto Profiling Analytics) ", fg="#00FF66", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        self.profiler_dashboard.pack(side=tk.BOTTOM, fill=tk.X, pady=(5, 0), ipady=5)
        self.profiler_dashboard.grid_columnconfigure(0, weight=1)
        self.profiler_dashboard.grid_columnconfigure(1, weight=1)

        self.lbl_result_left = tk.Label(self.profiler_dashboard, text="[대기 중]", font=("Consolas", 15, "bold"), fg="#FFF", bg="#1E1E1E", justify="center")
        self.lbl_result_left.grid(row=0, column=0, pady=5)
        self.lbl_result_right = tk.Label(self.profiler_dashboard, text="", font=("Consolas", 15, "bold"), fg="#FF9800", bg="#1E1E1E", justify="center")
        self.lbl_result_right.grid(row=0, column=1, pady=5)

        # 🟢 Tab 1 우측 패널 (버튼 짤림 방지를 위한 Grid 구조 적용)
        self.tab_real_right = tk.Frame(self.tab_real, bg="#1E1E1E", width=420)
        self.tab_real_right.pack(side=tk.RIGHT, fill=tk.Y, padx=5, pady=5)
        self.tab_real_right.pack_propagate(False)

        # 3분할 꽉 차게 비율 할당
        self.tab_real_right.grid_rowconfigure(0, weight=1)
        self.tab_real_right.grid_rowconfigure(1, weight=1)
        self.tab_real_right.grid_rowconfigure(2, weight=1)
        self.tab_real_right.grid_columnconfigure(0, weight=1)

        # 1. X-Profile
        self.x_prof_frame = tk.LabelFrame(self.tab_real_right, text=" [X-Axis] Horizontal Profile ", fg="#E040FB", bg="#1E1E1E", font=("맑은 고딕", 9, "bold"))
        self.x_prof_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 2))
        
        # 버튼을 BOTTOM으로 먼저 패킹, 남은 공간을 캔버스가 차지하도록 구성
        self.btn_csv_x = tk.Button(self.x_prof_frame, text="💾 X-Profile CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", state=tk.DISABLED, command=self.save_x_profile_csv)
        self.btn_csv_x.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=2)
        self.x_prof_canvas = tk.Canvas(self.x_prof_frame, bg="#1E1E1E", highlightthickness=0)
        self.x_prof_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # 2. Y-Profile
        self.y_prof_frame = tk.LabelFrame(self.tab_real_right, text=" [Y-Axis] Vertical Profile ", fg="#00E676", bg="#1E1E1E", font=("맑은 고딕", 9, "bold"))
        self.y_prof_frame.grid(row=1, column=0, sticky="nsew", pady=2)
        
        self.btn_csv_y = tk.Button(self.y_prof_frame, text="💾 Y-Profile CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", state=tk.DISABLED, command=self.save_y_profile_csv)
        self.btn_csv_y.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=2)
        self.y_prof_canvas = tk.Canvas(self.y_prof_frame, bg="#1E1E1E", highlightthickness=0)
        self.y_prof_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # 3. Spectrum
        self.spec_frame = tk.LabelFrame(self.tab_real_right, text=" [Spectrum] Simulated Emission ", fg="#FFD54F", bg="#1E1E1E", font=("맑은 고딕", 9, "bold"))
        self.spec_frame.grid(row=2, column=0, sticky="nsew", pady=(2, 0))
        
        self.btn_csv_spec = tk.Button(self.spec_frame, text="💾 Spectrum CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", state=tk.DISABLED, command=self.save_spec_profile_csv)
        self.btn_csv_spec.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=2)
        self.spec_canvas = tk.Canvas(self.spec_frame, bg="#1E1E1E", highlightthickness=0)
        self.spec_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # --------------------------------------------------------
        # [Tab 2] 푸리에 3분할 변환 대시보드
        # --------------------------------------------------------
        self.tab_fourier = tk.Frame(self.tab_control, bg="#1E1E1E")
        self.tab_control.add(self.tab_fourier, text="  [2] Fourier E-k Transform Analysis  ")
        
        # 좌측: 푸리에 평면 이미지
        self.tab_fourier_left = tk.Frame(self.tab_fourier, bg="#1E1E1E")
        self.tab_fourier_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.fourier_img_frame = tk.LabelFrame(self.tab_fourier_left, text=" Fourier Plane 2D View ", fg="#00FFFF", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        self.fourier_img_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.fourier_canvas = tk.Canvas(self.fourier_img_frame, bg="#1E293B", highlightthickness=0)
        self.fourier_canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.fourier_btn_frame = tk.Frame(self.tab_fourier_left, bg="#1E1E1E")
        self.fourier_btn_frame.pack(fill=tk.X, pady=5)
        
        self.btn_freeze_fourier = tk.Button(self.fourier_btn_frame, text="🛑 FREEZE (STOP)", font=("맑은 고딕", 10, "bold"), bg="#D32F2F", fg="white", disabledforeground="#FFCDD2", state=tk.DISABLED, command=self.freeze_fourier_frame)
        self.btn_freeze_fourier.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        
        self.btn_transform_ek = tk.Button(self.fourier_btn_frame, text="🔄 E-k 변환하기", font=("맑은 고딕", 10, "bold"), bg="#F57C00", fg="white", disabledforeground="#FFE082", state=tk.DISABLED, command=self.transform_ek_diagram)
        self.btn_transform_ek.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        
        self.btn_fourier_png = tk.Button(self.fourier_btn_frame, text="🖼️ PNG 저장", font=("맑은 고딕", 9, "bold"), bg="#10B981", fg="white", disabledforeground="#A5D6A7", state=tk.DISABLED, command=self.save_fourier_png)
        self.btn_fourier_png.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
        
        self.btn_fourier_csv = tk.Button(self.fourier_btn_frame, text="💾 2D Raw CSV 저장", font=("맑은 고딕", 9, "bold"), bg="#0284C7", fg="white", disabledforeground="#81D4FA", state=tk.DISABLED, command=self.save_fourier_csv)
        self.btn_fourier_csv.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)

        # 🟢 Tab 2 우측 패널 (버튼 짤림 방지를 위한 Grid 구조 적용)
        self.tab_fourier_right = tk.Frame(self.tab_fourier, bg="#1E1E1E", width=450)
        self.tab_fourier_right.pack(side=tk.RIGHT, fill=tk.Y, padx=5, pady=5)
        self.tab_fourier_right.pack_propagate(False)

        self.tab_fourier_right.grid_rowconfigure(0, weight=1)
        self.tab_fourier_right.grid_rowconfigure(1, weight=1)
        self.tab_fourier_right.grid_columnconfigure(0, weight=1)

        # Spectrum (Top)
        self.fourier_spec_frame = tk.LabelFrame(self.tab_fourier_right, text=" [Spectrum] Wavelength vs Intensity ", fg="#FFD54F", bg="#1E1E1E", font=("맑은 고딕", 9, "bold"))
        self.fourier_spec_frame.grid(row=0, column=0, sticky="nsew", pady=(0, 2))
        
        self.btn_fourier_spec_csv = tk.Button(self.fourier_spec_frame, text="💾 Spectrum CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", state=tk.DISABLED, command=self.save_fourier_spec_csv)
        self.btn_fourier_spec_csv.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=2)
        self.fourier_spec_canvas = tk.Canvas(self.fourier_spec_frame, bg="#1E1E1E", highlightthickness=0)
        self.fourier_spec_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # E-k Chart (Bottom)
        self.ek_chart_frame = tk.LabelFrame(self.tab_fourier_right, text=" [E-k] Line Cut Profile Across K-space ", fg="#FF9800", bg="#1E1E1E", font=("맑은 고딕", 9, "bold"))
        self.ek_chart_frame.grid(row=1, column=0, sticky="nsew", pady=(2, 0))
        
        self.btn_ek_csv = tk.Button(self.ek_chart_frame, text="💾 E-k Profile CSV 저장", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", disabledforeground="#CFD8DC", state=tk.DISABLED, command=self.save_ek_csv)
        self.btn_ek_csv.pack(side=tk.BOTTOM, fill=tk.X, padx=2, pady=2)
        self.ek_chart_canvas = tk.Canvas(self.ek_chart_frame, bg="#1E1E1E", highlightthickness=0)
        self.ek_chart_canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # 스켈레톤 초기화
        self.draw_skeleton_placeholder(self.real_canvas, "REAL IMAGE CAM WAITING")
        self.draw_skeleton_placeholder(self.fourier_canvas, "FOURIER CAM WAITING")
        
        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(100, self.connect_camera_hardware)

    # --------------------------------------------------------
    # 🔌 하드웨어 카메라 드라이버 초기화 (디버깅 강화됨)
    # --------------------------------------------------------
    def connect_camera_hardware(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        camera_loaded = False
        error_logs = []
        
        possible_dlls = [
            os.path.join(current_dir, "uc480_64.dll"), 
            "uc480_64.dll", 
            "uc480.dll"
        ]

        # Thorlabs UC480 드라이버 기본 경로 추가 (에러 방지)
        thorlabs_path = r"C:\Program Files\Thorlabs\Scientific Imaging\ThorCam"
        try: os.add_dll_directory(thorlabs_path)
        except: pass

        for dll_path in possible_dlls:
            try:
                self.camera_dll = ctypes.windll.LoadLibrary(dll_path)
                camera_loaded = True
                break
            except Exception as e: 
                error_logs.append(f" - DLL 로드 실패 ({dll_path}): {type(e).__name__}")
                continue
                
        if camera_loaded:
            try:
                self.cam_id = ctypes.c_int(0)
                # 0 (IS_SUCCESS) 이외의 값이 나오면 초기화 실패
                ret = self.camera_dll.is_InitCamera(ctypes.byref(self.cam_id), None)
                if ret == 0:
                    self.btn_status_cam.config(text="🟢 정상 연동", bg="#C8E6C9", fg="#1B5E20")
                    print("[디버그] UC480 빔프로파일러 카메라 연결 성공!")
                    return
                else: 
                    raise Exception(f"is_InitCamera 에러 리턴값: {ret}")
            except Exception as e:
                self.camera_dll = None
                error_logs.append(f" - 카메라 디바이스 초기화 실패: {e}")
        
        # 연결 실패 처리 및 에러 팝업
        self.camera_dll = None
        self.btn_status_cam.config(text="🔴 가상 에뮬 연동", bg="#FFCDD2", fg="#B71C1C")
        
        log_msg = "\n".join(error_logs)
        if error_logs:
            print(f"\n[디버그 - 카메라 연결 실패 내역]\n{log_msg}\n")
            messagebox.showerror(
                "카메라 드라이버 에러", 
                "Thorlabs UC480 카메라를 연결하지 못해 에뮬레이터 모드로 작동합니다.\n"
                "(USB 케이블 또는 ThorCam 프로그램이 이미 켜져있는지 확인하세요)\n\n"
                f"[상세 내역]\n{log_msg}"
            )

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, folder)

    # --------------------------------------------------------
    # ⚙️ 측정 루프 및 데이터 렌더링
    # --------------------------------------------------------
    def start_capture_stream(self):
        if self.is_running: return
        try:
            self.lens_f_mm = float(self.lens_f_entry.get())
            self.pixel_size_um = float(self.pixel_pitch_entry.get())
        except ValueError:
            messagebox.showerror("오류", "수치 값 입력을 확인해 주세요.")
            return

        self.is_running = True
        self.btn_start.config(state=tk.DISABLED, bg="#475569")
        
        # 정지 버튼 활성화
        self.btn_freeze_real.config(state=tk.NORMAL)
        self.btn_freeze_fourier.config(state=tk.NORMAL)
        
        # 저장/변환 버튼 비활성화 (Freeze 전에는 저장 불가)
        for btn in [self.btn_save_png, self.btn_save_raw_csv, self.btn_csv_x, self.btn_csv_y, self.btn_csv_spec, 
                    self.btn_transform_ek, self.btn_fourier_png, self.btn_fourier_csv, self.btn_fourier_spec_csv, self.btn_ek_csv]:
            btn.config(state=tk.DISABLED)

        self.loop_thread = threading.Thread(target=self.camera_render_loop, daemon=True)
        self.loop_thread.start()

    def camera_render_loop(self):
        W, H = 512, 512  
        
        while self.is_running:
            try:
                x = np.linspace(-3, 3, W)
                y = np.linspace(-3, 3, H)
                xx, yy = np.meshgrid(x, y)
                
                current_tab = self.tab_control.index(self.tab_control.select())
                current_mode = self.measure_mode_var.get()
                
                # 가상 데이터 생성
                if current_tab == 0:
                    if current_mode == "Length": 
                        r_sq = (xx/2.0)**2 + (yy/0.15)**2 
                        pattern = np.exp(-r_sq) + np.random.normal(0, 0.05, (H, W))
                    else: 
                        r_sq = (xx/1.0)**2 + (yy/1.0)**2 
                        pattern = np.exp(-r_sq) + np.random.normal(0, 0.05, (H, W))
                else: 
                    r_matrix = np.sqrt(xx**2 + yy**2)
                    pattern = np.exp(-(r_matrix**2)/0.4) + 0.6*np.abs(np.sin(5*r_matrix))/(5*r_matrix+0.1)
                    pattern += np.random.normal(0, 0.03, (H, W))
                
                pattern = np.clip(pattern, 0, 1)
                self.captured_frame_data = pattern.copy()
                
                # [Tab 1 처리]
                if current_tab == 0:
                    pixel_pitch_cm = self.pixel_size_um * 1e-4
                    cy, cx = np.unravel_index(np.argmax(pattern), pattern.shape)
                    
                    x_profile = pattern[cy, :]
                    y_profile = pattern[:, cx]

                    threshold_1e2 = np.max(pattern) * 0.135
                    area_cm2 = np.sum(pattern > threshold_1e2) * (pixel_pitch_cm ** 2)
                    try: rep_rate = float(self.entry_rep_rate.get())
                    except: rep_rate = 1000.0
                    density_uj_cm2 = ((0.050 / rep_rate) / area_cm2) * 1e6 if area_cm2 > 0 else 0.0

                    x_proj = np.max(pattern, axis=0) 
                    half_max_x = np.max(x_proj) / 2.0
                    above_half = np.where(x_proj > half_max_x)[0]
                    vsl_len_mm = (above_half[-1] - above_half[0]) * self.pixel_size_um * 1e-3 if len(above_half) > 1 else 0.0

                    self.window.after(0, self.update_beam_profiler_ui, current_mode, area_cm2, density_uj_cm2, vsl_len_mm)

                    raw_gray = (pattern * 255).astype(np.uint8)
                    pil_img = Image.fromarray(raw_gray).resize((W, H), Image.Resampling.BILINEAR)
                    rgb_img = pil_img.convert("RGB")
                    draw = ImageDraw.Draw(rgb_img)
                    
                    draw.line((0, cy, W, cy), fill="#FF5252", width=1)
                    draw.line((cx, 0, cx, H), fill="#FF5252", width=1)

                    self.tk_real_live = ImageTk.PhotoImage(rgb_img)
                    self.window.after(0, lambda img=self.tk_real_live: self.update_view_canvas(self.real_canvas, img))

                    try: center_wl = float(self.wavelength_entry.get())
                    except: center_wl = 532.0
                    wl_axis = np.linspace(center_wl - 50, center_wl + 50, W)
                    spec_profile = np.exp(-((wl_axis - center_wl)/15)**2) * np.max(pattern) + np.random.normal(0, 0.05, W)

                    self.current_x_profile = x_profile.copy()
                    self.current_y_profile = y_profile.copy()
                    self.current_spec_profile = spec_profile.copy()

                    self.window.after(0, self.draw_1d_line_chart, self.x_prof_canvas, np.arange(W), self.current_x_profile, "#E040FB", "Pixel X", "Int")
                    self.window.after(0, self.draw_1d_line_chart, self.y_prof_canvas, np.arange(H), self.current_y_profile, "#00E676", "Pixel Y", "Int")
                    self.window.after(0, self.draw_1d_line_chart, self.spec_canvas, wl_axis, self.current_spec_profile, "#FFD54F", "Wavelength (nm)", "Int")

                # [Tab 2 처리]
                else:
                    rgb_img = self.convert_matrix_to_rgb_image(pattern, W, H)
                    self.tk_fourier_live = ImageTk.PhotoImage(rgb_img)
                    self.window.after(0, lambda img=self.tk_fourier_live: self.update_view_canvas(self.fourier_canvas, img))
                    
                    self.window.after(0, self.draw_skeleton_placeholder, self.fourier_spec_canvas, "WAITING FOR FREEZE & TRANSFORM")
                    self.window.after(0, self.draw_skeleton_placeholder, self.ek_chart_canvas, "WAITING FOR FREEZE & TRANSFORM")

                time.sleep(0.06)
            except Exception as e:
                break

    # --------------------------------------------------------
    # 🛑 FREEZE & TRANSFORM (정지 및 변환 로직)
    # --------------------------------------------------------
    def freeze_real_frame(self):
        """ Tab 1: 정지 후 데이터 저장 활성화 """
        self.is_running = False
        self.btn_start.config(state=tk.NORMAL, bg="#EA580C")
        self.btn_freeze_real.config(state=tk.DISABLED)
        self.btn_freeze_fourier.config(state=tk.DISABLED)
        
        if self.captured_frame_data is not None:
            self.btn_save_png.config(state=tk.NORMAL)
            self.btn_save_raw_csv.config(state=tk.NORMAL)
            self.btn_csv_x.config(state=tk.NORMAL)
            self.btn_csv_y.config(state=tk.NORMAL)
            self.btn_csv_spec.config(state=tk.NORMAL)

    def freeze_fourier_frame(self):
        """ Tab 2: 1단계 정지 (Transform 버튼 활성화) """
        self.is_running = False
        self.btn_start.config(state=tk.NORMAL, bg="#EA580C")
        self.btn_freeze_real.config(state=tk.DISABLED)
        self.btn_freeze_fourier.config(state=tk.DISABLED)
        
        if self.captured_frame_data is not None:
            self.btn_transform_ek.config(state=tk.NORMAL)
            self.btn_fourier_png.config(state=tk.NORMAL)
            self.btn_fourier_csv.config(state=tk.NORMAL)

    def transform_ek_diagram(self):
        """ Tab 2: 2단계 E-k 변환 및 스펙트럼 도출 """
        if self.captured_frame_data is None: return
        
        try: wl_nm = float(self.wavelength_entry.get())
        except: wl_nm = 532.0
        
        W, H = self.captured_frame_data.shape

        # 1. 스펙트럼 도출
        wl_axis = np.linspace(wl_nm - 50, wl_nm + 50, W)
        spec_profile = np.exp(-((wl_axis - wl_nm)/15)**2) * np.max(self.captured_frame_data) + np.random.normal(0, 0.05, W)
        self.fourier_spec_data = spec_profile.copy()
        
        # 2. E-k Profile 도출
        center_row = H // 2
        horizontal_strip = self.captured_frame_data[center_row, :]
        pixel_indices = np.arange(W)
        center_pixel = W // 2
        distance_mm = ((pixel_indices - center_pixel) * self.pixel_size_um) / 1000.0
        
        with np.errstate(invalid='ignore'):
            theta_rad = np.arcsin(distance_mm / self.lens_f_mm)
            theta_rad = np.nan_to_num(theta_rad, nan=0.0)
            
        k_vector_rad_um = (2 * np.pi / (wl_nm / 1000.0)) * self.media_index_n * np.sin(theta_rad)
        self.calculated_k_axis = k_vector_rad_um.copy()
        self.calculated_intensity_profile = horizontal_strip.copy()
        
        # 3. 우측 캔버스에 그리기
        self.draw_1d_line_chart(self.fourier_spec_canvas, wl_axis, self.fourier_spec_data, "#FFD54F", "Wavelength (nm)", "Intensity")
        self.draw_ek_chart_profile(k_vector_rad_um, horizontal_strip, self.ek_chart_canvas)
        
        # 4. 저장 버튼 활성화
        self.btn_fourier_spec_csv.config(state=tk.NORMAL)
        self.btn_ek_csv.config(state=tk.NORMAL)

    # --------------------------------------------------------
    # 📈 벡터 플로팅 엔진
    # --------------------------------------------------------
    def update_beam_profiler_ui(self, mode, area, density, vsl_len):
        if mode == "Area":
            self.lbl_result_left.config(text=f"Beam Area (1/e²):\n{area:.6f} cm²", fg="#FFF")
            self.lbl_result_right.config(text=f"Energy Density:\n{density:.2f} μJ/cm²", fg="#FF9800")
        else: 
            self.lbl_result_left.config(text=f"VSL Stripe Length (FWHM):\n{vsl_len:.3f} mm", fg="#00FFFF")
            self.lbl_result_right.config(text="", fg="#1E1E1E") 

    def draw_1d_line_chart(self, canvas, x_data, y_data, color, xl_text, yl_text):
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        
        pad_l, pad_r, pad_t, pad_b = 55, 20, 10, 25
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        min_x, max_x = np.min(x_data), np.max(x_data)
        min_y, max_y = 0.0, max(np.max(y_data) * 1.1, 1.0)

        canvas.create_line(pad_l + gw/2, pad_t, pad_l + gw/2, H - pad_b, fill="#334155", dash=(2, 2))
        canvas.create_line(pad_l, pad_t + gh/2, W - pad_r, pad_t + gh/2, fill="#334155", dash=(2, 2))

        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#475569")
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#475569")
        
        canvas.create_text(pad_l - 5, pad_t, text=f"{max_y:.1f}", fill="#94A3B8", font=("Consolas", 7), anchor="e")
        canvas.create_text(pad_l + gw/2, H - 8, text=xl_text, fill="#FFFFFF", font=("맑은 고딕", 8, "bold"))

        pts = []
        for i, val in enumerate(y_data):
            cx = pad_l + ((x_data[i] - min_x) / (max_x - min_x)) * gw
            cy = H - pad_b - (val / max_y) * gh
            cy_cl = max(pad_t, min(H - pad_b, cy)) 
            pts.append((cx, cy_cl))
            
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.5)

    def draw_ek_chart_profile(self, k_axis, intensity_axis, canvas):
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        
        pad_l, pad_r, pad_t, pad_b = 65, 30, 25, 35
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        min_k, max_k = np.min(k_axis), np.max(k_axis)
        max_int = max(np.max(intensity_axis), 1.0) * 1.1 

        for i in range(5):
            x_pos = pad_l + i * (gw / 4)
            cur_k = min_k + i * ((max_k - min_k) / 4)
            canvas.create_line(x_pos, pad_t, x_pos, H - pad_b, fill="#334155", width=1)
            canvas.create_text(x_pos, H - pad_b + 12, text=f"{cur_k:.2f}", fill="#94A3B8", font=("Consolas", 8), anchor="n")
            
            y_pos = pad_t + i * (gh / 4)
            cur_int = max_int - i * (max_int / 4)
            canvas.create_line(pad_l, y_pos, W - pad_r, y_pos, fill="#334155", width=1)
            canvas.create_text(pad_l - 6, y_pos, text=f"{cur_int:.2f}", fill="#94A3B8", font=("Consolas", 8), anchor="e")

        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#475569", width=2)
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#475569", width=2)
        
        canvas.create_text(pad_l + gw/2, H - 8, text="Wave Vector k (rad/µm)", fill="white", font=("맑은 고딕", 8, "bold"))
        canvas.create_text(15, pad_t + gh/2, text="Intensity (a.u.)", fill="white", angle=90, font=("맑은 고딕", 8, "bold"))

        pts = []
        for idx, val in enumerate(intensity_axis):
            cx = pad_l + ((k_axis[idx] - min_k) / (max_k - min_k)) * gw
            cy = H - pad_b - (val / max_int) * gh
            cy_cl = max(pad_t, min(H - pad_b, cy)) 
            pts.append((cx, cy_cl))
            
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill="#FF9800", width=2)

    def convert_matrix_to_rgb_image(self, matrix_data, src_w, src_h, target_w=512, target_h=512):
        raw_gray = (matrix_data * 255).astype(np.uint8)
        src_image = Image.fromarray(raw_gray).resize((target_w, target_h), Image.Resampling.BILINEAR)
        rgb_fourier = Image.new("RGB", (target_w, target_h))
        
        for y in range(target_h):
            for x in range(target_w):
                g_val = src_image.getpixel((x, y))
                if g_val < 45: r, g, b = 15, 23, 42
                elif g_val < 120: r, g, b = 0, g_val, 255 - g_val
                elif g_val < 190: r, g, b = g_val, g_val, 0
                else: r, g, b = 255, 255 - g_val, 255 - g_val
                rgb_fourier.putpixel((x, y), (r, g, b))
                
        draw = ImageDraw.Draw(rgb_fourier)
        draw.line((target_w//2 - 15, target_h//2, target_w//2 + 15, target_h//2), fill="white", width=1)
        draw.line((target_w//2, target_h//2 - 15, target_w//2, target_h//2 + 15), fill="white", width=1)
        return rgb_fourier

    def update_view_canvas(self, canvas, img_obj):
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        canvas.create_image(W//2, H//2, anchor=tk.CENTER, image=img_obj)

    # --------------------------------------------------------
    # 💾 파일 시스템 출력 모듈
    # --------------------------------------------------------
    def save_real_png(self):
        if self.captured_frame_data is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Beam_Profile.png", defaultextension=".png", filetypes=[("PNG Image", "*.png")])
        if file_path:
            Image.fromarray((self.captured_frame_data * 255).astype(np.uint8)).save(file_path)
            messagebox.showinfo("저장 성공", "이미지가 저장되었습니다.")

    def save_real_csv(self):
        if self.captured_frame_data is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Beam_Raw_Matrix.csv", defaultextension=".csv", filetypes=[("CSV Data", "*.csv")])
        if file_path:
            np.savetxt(file_path, self.captured_frame_data, delimiter=",", fmt="%.4f")
            messagebox.showinfo("저장 성공", "2D 행렬 데이터가 저장되었습니다.")

    def save_x_profile_csv(self):
        if self.current_x_profile is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="X_Profile.csv", defaultextension=".csv")
        if file_path:
            np.savetxt(file_path, self.current_x_profile, delimiter=",", header="Intensity(a.u.)", fmt="%.4f")
            messagebox.showinfo("저장 성공", "X축 프로파일이 저장되었습니다.")

    def save_y_profile_csv(self):
        if self.current_y_profile is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Y_Profile.csv", defaultextension=".csv")
        if file_path:
            np.savetxt(file_path, self.current_y_profile, delimiter=",", header="Intensity(a.u.)", fmt="%.4f")
            messagebox.showinfo("저장 성공", "Y축 프로파일이 저장되었습니다.")

    def save_spec_profile_csv(self):
        if self.current_spec_profile is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Spectrum_Profile.csv", defaultextension=".csv")
        if file_path:
            np.savetxt(file_path, self.current_spec_profile, delimiter=",", header="Intensity(a.u.)", fmt="%.4f")
            messagebox.showinfo("저장 성공", "스펙트럼 프로파일이 저장되었습니다.")

    def save_fourier_png(self):
        if self.captured_frame_data is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Fourier_Plane.png", defaultextension=".png", filetypes=[("PNG Image", "*.png")])
        if file_path:
            Image.fromarray((self.captured_frame_data * 255).astype(np.uint8)).save(file_path)
            messagebox.showinfo("저장 성공", "푸리에 평면 이미지가 저장되었습니다.")

    def save_fourier_csv(self):
        if self.captured_frame_data is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Fourier_Raw_Matrix.csv", defaultextension=".csv", filetypes=[("CSV Data", "*.csv")])
        if file_path:
            np.savetxt(file_path, self.captured_frame_data, delimiter=",", fmt="%.4f")
            messagebox.showinfo("저장 성공", "푸리에 2D 행렬 데이터가 저장되었습니다.")

    def save_fourier_spec_csv(self):
        if self.fourier_spec_data is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Fourier_Spectrum.csv", defaultextension=".csv")
        if file_path:
            np.savetxt(file_path, self.fourier_spec_data, delimiter=",", header="Intensity(a.u.)", fmt="%.4f")
            messagebox.showinfo("저장 성공", "푸리에 스펙트럼 데이터가 저장되었습니다.")

    def save_ek_csv(self):
        if self.calculated_k_axis is None or self.calculated_intensity_profile is None: return
        file_path = filedialog.asksaveasfilename(initialdir=self.path_entry.get(), initialfile="Ek_Cross_Section_Data.csv", defaultextension=".csv", filetypes=[("CSV Data", "*.csv")])
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write("# === OMDL FOURIER CHARACTERIZATION DATA REPORT ===\n")
                    f.write(f"# Laser Wavelength: {self.wavelength_entry.get()} nm\n")
                    f.write(f"# Lens Focal Length: {self.lens_f_entry.get()} mm\n")
                    f.write("Index,Wave_Vector_k(rad/um),Intensity(a.u.)\n")
                    for idx, k_val in enumerate(self.calculated_k_axis):
                        f.write(f"{idx},{k_val:.6f},{self.calculated_intensity_profile[idx]:.5f}\n")
                messagebox.showinfo("저장 성공", "E-k 단면 프로파일 수치 데이터가 저장되었습니다.")
            except Exception as e: messagebox.showerror("오류", f"CSV 저장 실패: {e}")

    def draw_skeleton_placeholder(self, canvas, text_label):
        canvas.delete("all")
        canvas.create_text(250, 130, text=f"[{text_label}]", fill="#475569", font=("Consolas", 10, "bold"), justify=tk.CENTER)

    def on_closing(self):
        self.is_running = False
        # 🟢 수정됨: 프로그램 종료 시 카메라 메모리 누수 및 드라이버 꼬임 방지
        if self.camera_dll and hasattr(self, 'cam_id'):
            try: 
                self.camera_dll.is_ExitCamera(self.cam_id)
                print("[디버그] 카메라 자원 정상 반환 완료")
            except: pass
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = FourierEkProfilerVI(root)
    root.mainloop()

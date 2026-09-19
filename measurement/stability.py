import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import ctypes
import os
import time
import tkinter as tk
from tkinter import messagebox, filedialog, ttk
import numpy as np
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata
import serial
import threading

class StabilityMeasurementVI:
    def __init__(self, window):
        self.window = window
        self.window.title("⏳ 5. PHOTOSTABILITY & DEGRADATION MONITORING SYSTEM")
        self.window.geometry("1450x980")
        self.window.config(bg="#ECEFF1")  

        # 하드웨어 객체 연결 변수
        self.andor = None
        self.shamrock = None
        self.shutter = None
        
        self.num_channels = 1024
        self.camera_initialized = False
        self.spec_initialized = False

        # 제어 플래그 및 데이터 저장소
        self.is_measuring = False
        self.stop_requested = False
        self.stability_results = []  

        # 플롯 스케일 제어 플래그
        self.auto_scale_enabled = True
        self.initial_peak = None

        # --- 레이아웃 분할 ---
        self.left_frame = tk.Frame(self.window, width=360, padx=12, pady=12, bg="#ECEFF1")
        self.left_frame.pack(side=tk.LEFT, fill=tk.Y)
        self.left_frame.pack_propagate(False)
        
        self.right_frame = tk.Frame(self.window, bg="#1E1E1E", padx=10, pady=10)
        self.right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.right_frame.grid_rowconfigure(0, weight=5)  
        self.right_frame.grid_rowconfigure(1, weight=5)  
        self.right_frame.grid_columnconfigure(0, weight=1)

        # --------------------------------------------------------
        # 🔌 [1] 하드웨어 연결 상태 패널 (좌측 정렬)
        # --------------------------------------------------------
        status_box = tk.LabelFrame(self.left_frame, text=" 🔍 하드웨어 연결 상태 확인 ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1", fg="#1A237E", padx=5, pady=5)
        status_box.pack(fill=tk.X, pady=4)

        tk.Label(status_box, text="1. Andor CCD:", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=0, column=0, sticky="w", pady=2)
        self.btn_status_ccd = tk.Button(status_box, text="⏳ 대기 중", font=("맑은 고딕", 8, "bold"), width=18, bg="#CFD8DC", command=self.connect_only_ccd)
        self.btn_status_ccd.grid(row=0, column=1, padx=5, pady=2)

        tk.Label(status_box, text="2. Spectrometer:", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=1, column=0, sticky="w", pady=2)
        self.btn_status_sham = tk.Button(status_box, text="⏳ 대기 중", font=("맑은 고딕", 8, "bold"), width=18, bg="#CFD8DC", command=self.connect_only_spectrometer)
        self.btn_status_sham.grid(row=1, column=1, padx=5, pady=2)

        tk.Label(status_box, text="3. SC10 Shutter:", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=2, column=0, sticky="w", pady=2)
        self.btn_status_shutter = tk.Button(status_box, text="⏳ 대기 중", font=("맑은 고딕", 8, "bold"), width=18, bg="#CFD8DC", command=self.connect_shutter)
        self.btn_status_shutter.grid(row=2, column=1, padx=5, pady=2)

        # --------------------------------------------------------
        # ⚙️ [2] 측정 모드 및 시간 설정 패널
        # --------------------------------------------------------
        config_box = tk.LabelFrame(self.left_frame, text=" ⚙️ Stability Configuration ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1", fg="#E65100", padx=5, pady=5)
        config_box.pack(fill=tk.X, pady=4)

        # Continuous illumination scheme.
        tk.Label(
            config_box,
            text="▶ Illumination Scheme:",
            bg="#ECEFF1",
            font=("맑은 고딕", 9, "bold")
        ).pack(anchor="w", pady=2)

        tk.Label(
            config_box,
            text="Continuous laser ON during the entire measurement",
            bg="#ECEFF1",
            fg="#C62828",
            font=("맑은 고딕", 9, "bold")
        ).pack(anchor="w", padx=10, pady=(0, 6))

        tk.Label(
            config_box,
            text="▶ Total Duration (Minutes):",
            bg="#ECEFF1",
            font=("맑은 고딕", 9, "bold")
        ).pack(anchor="w", pady=(4, 2))

        self.duration_entry = tk.Entry(
            config_box,
            justify="center",
            font=("Consolas", 10),
            bd=2
        )
        self.duration_entry.insert(0, "5.0")
        self.duration_entry.pack(fill=tk.X, pady=2)

        tk.Label(
            config_box,
            text="▶ Measurement Interval (Seconds):",
            bg="#ECEFF1",
            font=("맑은 고딕", 9, "bold")
        ).pack(anchor="w", pady=(6, 2))

        self.interval_entry = tk.Entry(
            config_box,
            justify="center",
            font=("Consolas", 10),
            bd=2
        )
        self.interval_entry.insert(0, "10")
        self.interval_entry.pack(fill=tk.X, pady=2)

        tk.Label(
            config_box,
            text="* 각 스펙트럼 측정 시작 시점을 기준으로 반복 측정",
            font=("맑은 고딕", 8, "italic"),
            fg="#546E7A",
            bg="#ECEFF1"
        ).pack(anchor="w")

        tk.Label(
            config_box,
            text="▶ Shutter COM Port:",
            bg="#ECEFF1",
            font=("맑은 고딕", 9, "bold")
        ).pack(anchor="w", pady=(6, 2))

        self.shutter_com_entry = tk.Entry(
            config_box,
            justify="center",
            font=("Consolas", 10),
            bd=2
        )
        self.shutter_com_entry.insert(0, "COM5")
        self.shutter_com_entry.pack(fill=tk.X, pady=2)

        # --------------------------------------------------------
        # ⏱️ [3] 진행률 배너 & 측정 시작/정지 제어 패널
        # --------------------------------------------------------
        progress_box = tk.LabelFrame(self.left_frame, text=" ⏱️ 측정 진행 상태 및 제어 ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1", fg="#004D40", padx=5, pady=5)
        progress_box.pack(fill=tk.X, pady=4)

        self.lbl_timer_banner = tk.Label(progress_box, text="00:00:00 / 00:00:00", font=("Consolas", 18, "bold"), fg="#1565C0", bg="#ECEFF1")
        self.lbl_timer_banner.pack(pady=(4, 2))

        # 진행률 바 (Progressbar) 추가
        style = ttk.Style()
        style.theme_use('default')
        style.configure("TProgressbar", thickness=12, background='#4CAF50')
        self.progress_bar = ttk.Progressbar(progress_box, style="TProgressbar", orient="horizontal", length=300, mode="determinate")
        self.progress_bar.pack(fill=tk.X, padx=5, pady=(0, 8))

        self.status_banner_lbl = tk.Label(progress_box, text="🟢 대기 중 (시작 버튼을 누르세요)", font=("맑은 고딕", 9, "bold"), fg="#455A64", bg="#ECEFF1")
        self.status_banner_lbl.pack(pady=2)

        self.btn_measure = tk.Button(progress_box, text="▶ 측정 시작 (START)", bg="#2E7D32", fg="white", font=("맑은 고딕", 11, "bold"), height=2, command=self.start_measurement)
        self.btn_measure.pack(fill=tk.X, pady=(4, 2))

        self.btn_stop = tk.Button(progress_box, text="🛑 강제 멈춤 (STOP)", bg="#C62828", fg="white", font=("맑은 고딕", 10, "bold"), state=tk.DISABLED, command=self.stop_measurement)
        self.btn_stop.pack(fill=tk.X, pady=2)

        # 그래픽 리셋 및 스케일 제어 버튼 프레임
        self.btn_grid_frame = tk.Frame(progress_box, bg="#ECEFF1")
        self.btn_grid_frame.pack(fill=tk.X, pady=4)
        self.btn_grid_frame.grid_columnconfigure(0, weight=1)
        self.btn_grid_frame.grid_columnconfigure(1, weight=1)
        
        self.btn_reset_graph = tk.Button(self.btn_grid_frame, text="🔄 그래프 리셋", font=("맑은 고딕", 8, "bold"), bg="#546E7A", fg="white", command=self.reset_graph_data)
        self.btn_reset_graph.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=1, pady=2)

        self.btn_scale_auto = tk.Button(self.btn_grid_frame, text="🎯 AUTO SCALE", font=("맑은 고딕", 8, "bold"), bg="#E65100", fg="white", command=self.enable_auto_scale)
        self.btn_scale_auto.grid(row=1, column=0, sticky="nsew", padx=1, pady=2)
        
        self.btn_scale_fix = tk.Button(self.btn_grid_frame, text="🔒 FIX SCALE", font=("맑은 고딕", 8, "bold"), bg="#78909C", fg="white", command=self.enable_fix_scale)
        self.btn_scale_fix.grid(row=1, column=1, sticky="nsew", padx=1, pady=2)

        # --------------------------------------------------------
        # 📁 [4] 실험 정보 및 결과 데이터 저장 (측정 완료 후 활성화)
        # --------------------------------------------------------
        self.info_box = tk.LabelFrame(self.left_frame, text=" 📁 실험 완료 및 데이터 저장 ", font=("맑은 고딕", 10, "bold"), bg="#CFD8DC", fg="#37474F", padx=5, pady=5)
        self.info_box.pack(fill=tk.X, pady=4)

        tk.Label(self.info_box, text="Sample Name:", bg="#CFD8DC", font=("맑은 고딕", 9, "bold")).pack(anchor="w")
        self.sample_entry = tk.Entry(self.info_box, font=("맑은 고딕", 9), state=tk.DISABLED)
        self.sample_entry.insert(0, "Stability_Test_Sample")
        self.sample_entry.pack(fill=tk.X, pady=2)

        tk.Label(self.info_box, text="Save Folder Path:", bg="#CFD8DC", font=("맑은 고딕", 9, "bold")).pack(anchor="w", pady=(4,0))
        self.path_frame = tk.Frame(self.info_box, bg="#CFD8DC")
        self.path_frame.pack(fill=tk.X, pady=2)
        
        self.path_entry = tk.Entry(self.path_frame, font=("맑은 고딕", 8), state=tk.DISABLED)
        self.path_entry.insert(0, os.path.join(os.path.expanduser("~"), "Desktop"))
        self.path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        
        self.path_btn = tk.Button(self.path_frame, text="📂", font=("맑은 고딕", 8), state=tk.DISABLED, command=self.browse_folder)
        self.path_btn.pack(side=tk.RIGHT, padx=2)

        self.btn_save = tk.Button(self.info_box, text="💾 측정 데이터 최종 저장 (CSV)", bg="#78909C", fg="white", font=("맑은 고딕", 10, "bold"), state=tk.DISABLED, command=self.save_stability_data)
        self.btn_save.pack(fill=tk.X, pady=(6, 2))

        # --------------------------------------------------------
        # 🖥️ 오른쪽 시각화 그래프 영역
        # --------------------------------------------------------
        self.top_indicator_frame = tk.Frame(self.right_frame, bg="#1E1E1E")
        self.top_indicator_frame.pack(side=tk.TOP, fill=tk.X, pady=3)

        self.indicator_label = tk.Label(self.top_indicator_frame, text="🔴 STANDBY", font=("Consolas", 13, "bold"), fg="#94A3B8", bg="#334155", padx=15, pady=6, width=28)
        self.indicator_label.pack(side=tk.RIGHT, padx=10)

        self.overlap_frame = tk.LabelFrame(self.right_frame, text=" [1] SPECTRUM DEGRADATION OVERLAP PLOT (Wavelength vs Intensity) ", fg="#00FFFF", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        self.overlap_frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=2, pady=3)
        self.overlap_canvas = tk.Canvas(self.overlap_frame, bg="#1E1E1E", highlightthickness=0)
        self.overlap_canvas.pack(fill=tk.BOTH, expand=True)

        self.decay_frame = tk.LabelFrame(self.right_frame, text=" [2] PEAK INTENSITY DECAY vs ELAPSED TIME ", fg="#FF9800", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        self.decay_frame.pack(side=tk.BOTTOM, fill=tk.BOTH, expand=True, padx=2, pady=3)
        self.decay_canvas = tk.Canvas(self.decay_frame, bg="#1E1E1E", highlightthickness=0)
        self.decay_canvas.pack(fill=tk.BOTH, expand=True)

        self.window.bind("<Configure>", self.on_window_resize)
        self.clear_all_canvases_to_empty()

        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(100, self.init_hardwares)

    def on_window_resize(self, event=None):
        if self.stability_results:
            self.draw_all_stability_plots()
        else:
            self.clear_all_canvases_to_empty()

    def enable_auto_scale(self):
        self.auto_scale_enabled = True
        self.btn_scale_auto.config(bg="#E65100")
        self.btn_scale_fix.config(bg="#78909C")
        if self.stability_results: self.draw_all_stability_plots()

    def enable_fix_scale(self):
        self.auto_scale_enabled = False
        self.btn_scale_auto.config(bg="#78909C")
        self.btn_scale_fix.config(bg="#2E7D32")
        if self.stability_results: self.draw_all_stability_plots()

    def browse_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.path_entry.config(state=tk.NORMAL)
            self.path_entry.delete(0, tk.END)
            self.path_entry.insert(0, folder)

    # --------------------------------------------------------
    # 🔌 하드웨어 연결 모듈 (ATSpectrograph 엔진 확립)
    # --------------------------------------------------------
    def init_hardwares(self):
        self.connect_only_ccd()
        self.connect_only_spectrometer()
        self.connect_shutter()

    def connect_only_ccd(self):
        current_dir = str(_PROJECT_ROOT)
        andor_driver_path = r"C:\Program Files\Andor SOLIS"
        
        try:
            os.add_dll_directory(current_dir)
            os.add_dll_directory(andor_driver_path)
        except AttributeError: pass
        os.environ['PATH'] = current_dir + os.pathsep + andor_driver_path + os.pathsep + os.environ['PATH']

        try:
            self.andor = ctypes.windll.LoadLibrary("atmcd64d")
            ret = self.andor.Initialize(current_dir.encode('utf-8'))
            if ret not in [20002, 20003]:
                ret = self.andor.Initialize(andor_driver_path.encode('utf-8'))
            
            if ret in [20002, 20003]:
                self.andor.SetAcquisitionMode(1)  
                # 🟢 수정됨: FVB 스펙트럼 모드 (0)로 변경
                self.andor.SetReadMode(0)         
                x_pix, y_pix = ctypes.c_int(), ctypes.c_int()
                self.andor.GetDetector(ctypes.byref(x_pix), ctypes.byref(y_pix))
                self.num_channels = x_pix.value if x_pix.value > 0 else 1024
                
                self.btn_status_ccd.config(text="🟢 정상 연동", bg="#C8E6C9", fg="#1B5E20")
                self.camera_initialized = True
            else: raise Exception()
        except:
            self.andor = None
            self.btn_status_ccd.config(text="🔴 가상 에뮬 연동", bg="#FFCDD2", fg="#B71C1C")
            self.camera_initialized = False

    def connect_only_spectrometer(self):
        try:
            self.shamrock = None
            dll_names = ["ATSpectrograph", "ATSpectrograph64", "Shamrock64"]
            for name in dll_names:
                try:
                    self.shamrock = ctypes.windll.LoadLibrary(name)
                    break
                except: continue
                
            if self.shamrock is None: raise Exception()

            init_func = None
            for func_name in ["ATSpectrographInitialize", "ATSpectrograph_Initialize", "ShamrockInitialize"]:
                if hasattr(self.shamrock, func_name):
                    init_func = getattr(self.shamrock, func_name)
                    break
            
            if init_func is not None and init_func(b"") == 20202:
                get_num = None
                for num_name in ["ATSpectrographGetNumberDevices", "ShamrockGetNumberDevices"]:
                    if hasattr(self.shamrock, num_name):
                        get_num = getattr(self.shamrock, num_name)
                        break
                
                dev_count = ctypes.c_int(0)
                if get_num: get_num(ctypes.byref(dev_count))
                
                if dev_count.value > 0:
                    self.btn_status_sham.config(text="🟢 정상 연동", bg="#C8E6C9", fg="#1B5E20")
                    self.spec_initialized = True
                    return
            raise Exception()
        except:
            self.shamrock = None
            self.btn_status_sham.config(text="🔴 가상 에뮬 연동", bg="#FFCDD2", fg="#B71C1C")
            self.spec_initialized = False

    # 🟢 수정됨: 셔터 통신 속도 다중 스캔 및 에러 디버깅 로직 이식
    def connect_shutter(self):
        com_port = self.shutter_com_entry.get().strip()
        ports_to_try = [com_port, "COM5", "COM6", "COM8"]
        baudrates = [9600, 115200]
        error_logs = []

        for p in ports_to_try:
            if not p: continue
            for baud in baudrates:
                try:
                    self.shutter = serial.Serial(p, baud, timeout=0.5)
                    self.btn_status_shutter.config(text="🟢 정상 연동", bg="#C8E6C9", fg="#1B5E20")
                    print(f"[디버그] SC10 셔터 연결 성공! 포트: {p}, 속도: {baud} bps")
                    return
                except Exception as e:
                    error_logs.append(f" - {p} ({baud}bps): {type(e).__name__} ({str(e).split(':', 1)[-1].strip()})")

        self.shutter = None
        self.btn_status_shutter.config(text="🔴 가상 에뮬 연동", bg="#FFCDD2", fg="#B71C1C")
        log_msg = "\n".join(error_logs)
        print(f"\n[디버그 - 셔터 연결 실패 내역]\n{log_msg}\n")
        messagebox.showerror("셔터 연결 에러", f"지정된 포트에 셔터를 연결하지 못했습니다.\n\n[상세 내역]\n{log_msg}")

    def send_shutter_cmd(self, cmd):
        if self.shutter and self.shutter.is_open:
            try:
                self.shutter.write((cmd + "\r").encode())
                self.shutter.flush()
            except: pass

    # --------------------------------------------------------
    # ⏳ STABILITY MEASUREMENT CORE ENGINE
    # --------------------------------------------------------
    def set_save_panel_state(self, state, bg_color):
        """ 측정 완료 후 파일 경로 입력 및 저장 활성화 헬퍼 """
        self.info_box.config(bg=bg_color)
        for widget in [self.sample_entry, self.path_entry, self.path_btn, self.btn_save]:
            widget.config(state=state)
        # 라벨 배경색 동기화
        for child in self.info_box.winfo_children():
            if isinstance(child, tk.Label): child.config(bg=bg_color)
            if isinstance(child, tk.Frame): child.config(bg=bg_color)
            
    def start_measurement(self):
        if self.is_measuring:
            return

        try:
            self.total_duration_sec = (
                float(self.duration_entry.get()) * 60.0
            )
            self.interval_sec = float(
                self.interval_entry.get()
            )

            if (
                self.total_duration_sec <= 0
                or self.interval_sec <= 0
            ):
                messagebox.showerror(
                    "입력 오류",
                    "측정 시간과 주기는 0보다 커야 합니다."
                )
                return

        except ValueError:
            messagebox.showerror(
                "입력 오류",
                "측정 조건 값에 유효한 숫자를 입력해 주세요."
            )
            return

        if not self.shutter:
            messagebox.showerror(
                "셔터 미연결",
                "Continuous stability 측정은 SC10 셔터가 필요합니다."
            )
            return

        if not self.andor or not self.camera_initialized:
            messagebox.showerror(
                "CCD 미연결",
                "Andor CCD가 연결되어 있어야 안정성 측정을 시작할 수 있습니다."
            )
            return

        self.is_measuring = True
        self.stop_requested = False
        self.stability_results.clear()
        self.initial_peak = None

        self.btn_measure.config(
            state=tk.DISABLED,
            bg="#546E7A"
        )
        self.btn_stop.config(
            state=tk.NORMAL,
            bg="#C62828"
        )

        self.set_save_panel_state(
            tk.DISABLED,
            "#CFD8DC"
        )

        self.status_banner_lbl.config(
            text="🟡 안정성 측정 진행 중 — 레이저 연속 조사",
            fg="#E65100"
        )

        self.indicator_label.config(
            text="🟡 LASER ON / MEASURING",
            bg="#E65100",
            fg="white"
        )

        self.overlap_canvas.delete("all")
        self.decay_canvas.delete("all")
        self.progress_bar["value"] = 0

        # Open the shutter once and keep it open throughout the run.
        self.send_shutter_cmd("ens")

        self.measure_thread = threading.Thread(
            target=self.measurement_loop,
            daemon=True
        )
        self.measure_thread.start()

    def measurement_loop(self):
        start_time = time.time()
        next_measurement_time = start_time

        while self.is_measuring:
            now = time.time()
            elapsed = now - start_time

            if elapsed >= self.total_duration_sec or self.stop_requested:
                break

            wait_time = next_measurement_time - now
            if wait_time > 0:
                time.sleep(wait_time)

            if not self.is_measuring or self.stop_requested:
                break

            measurement_start = time.time()

            spectrum = self.get_spectrum_data()

            if spectrum is None:
                self.stop_requested = True
                self.window.after(
                    0,
                    lambda: messagebox.showerror(
                        "측정 오류",
                        "스펙트럼 데이터를 획득하지 못했습니다. 실제 CCD 상태를 확인하세요."
                    )
                )
                break

            current_elapsed = measurement_start - start_time

            peak_val = float(np.max(spectrum))
            integrated_val = float(np.sum(spectrum))

            if self.initial_peak is None:
                self.initial_peak = peak_val

            peak_percent = (
                (peak_val / self.initial_peak) * 100.0
                if self.initial_peak > 0
                else np.nan
            )

            self.stability_results.append({
                "time_sec": current_elapsed,
                "spectrum": np.asarray(
                    spectrum, dtype=np.float32
                ).copy(),
                "peak": peak_val,
                "integrated": integrated_val,
                "peak_percent": peak_percent
            })

            self.window.after(
                0,
                self.draw_all_stability_plots
            )

            next_measurement_time = (
                measurement_start + self.interval_sec
            )

            self.window.after(
                0,
                self.update_digital_clock,
                min(
                    current_elapsed,
                    self.total_duration_sec
                )
            )

        self.window.after(
            0,
            self.finish_measurement_sequence
        )

    def get_spectrum_data(self):
        if not (
            self.andor
            and self.camera_initialized
        ):
            return None

        try:
            self.andor.StartAcquisition()

            status = ctypes.c_int()
            timeout_deadline = time.time() + 60.0

            while True:
                self.andor.GetStatus(
                    ctypes.byref(status)
                )

                if status.value != 20073:
                    break

                if time.time() > timeout_deadline:
                    raise TimeoutError(
                        "Andor acquisition timeout"
                    )

                time.sleep(0.005)

            data_buf = (
                ctypes.c_long * self.num_channels
            )()

            ret = self.andor.GetAcquiredData(
                data_buf,
                ctypes.c_ulong(
                    self.num_channels
                )
            )

            if ret != 20002:
                raise RuntimeError(
                    f"Andor GetAcquiredData failed: {ret}"
                )

            return np.asarray(
                data_buf[:],
                dtype=np.float32
            )

        except Exception as e:
            print("[Stability CCD]", e)
            return None

    def update_digital_clock(self, elapsed):
        elapsed_str = time.strftime('%H:%M:%S', time.gmtime(elapsed))
        total_str = time.strftime('%H:%M:%S', time.gmtime(self.total_duration_sec))
        self.lbl_timer_banner.config(text=f"{elapsed_str} / {total_str}")
        
        # 진행률 바 업데이트
        progress_pct = (elapsed / self.total_duration_sec) * 100
        self.progress_bar['value'] = min(progress_pct, 100)

    def stop_measurement(self):
        self.stop_requested = True
        self.is_measuring = False

        # Turn off the laser immediately on manual STOP.
        try:
            self.send_shutter_cmd("dis")
        except Exception:
            pass

    def reset_graph_data(self):
        self.stability_results.clear()
        self.initial_peak = None
        self.clear_all_canvases_to_empty()
        self.set_save_panel_state(tk.DISABLED, "#CFD8DC")
        self.lbl_timer_banner.config(text="00:00:00 / 00:00:00")
        self.progress_bar['value'] = 0
        self.status_banner_lbl.config(text="🔄 그래프 누적 데이터 초기화 완료", fg="#1565C0")

    def finish_measurement_sequence(self):
        self.is_measuring = False

        # Always close the shutter when the run ends.
        self.send_shutter_cmd("dis")

        self.btn_measure.config(
            state=tk.NORMAL,
            bg="#2E7D32"
        )
        self.btn_stop.config(
            state=tk.DISABLED,
            bg="#546E7A"
        )

        if self.stop_requested:
            self.status_banner_lbl.config(
                text="🛑 측정 중지됨. 현재까지의 데이터 저장 가능",
                fg="#C62828"
            )
            self.indicator_label.config(
                text="🔴 STOPPED",
                bg="#334155",
                fg="#EF4444"
            )
        else:
            self.status_banner_lbl.config(
                text="✅ 연속 조사 안정성 측정 완료!",
                fg="#2E7D32"
            )
            self.indicator_label.config(
                text="🟢 COMPLETE",
                bg="#2E7D32",
                fg="white"
            )
            self.update_digital_clock(
                self.total_duration_sec
            )

        if self.stability_results:
            self.set_save_panel_state(
                tk.NORMAL,
                "#ECEFF1"
            )
            self.btn_save.config(
                bg="#1565C0"
            )

    # --------------------------------------------------------
    # 📈 연회색 격자 모눈 배경 가동 벡터 드로잉 엔진
    # --------------------------------------------------------
    def draw_axis_skeleton_with_gray_grid(self, canvas, W, H, pl, pr, pt, pb, min_x, max_x, min_y, max_y):
        gw, gh = W - pl - pr, H - pt - pb
        for i in range(4):
            cx = pl + i * (gw / 3)
            canvas.create_line(cx, pt, cx, H - pb, fill="#334155", width=1)
            val_x = min_x + i * ((max_x - min_x) / 3)
            canvas.create_text(cx, H - pb + 12, text=f"{val_x:.1f}", fill="#94A3B8", anchor="n", font=("Consolas", 8))
            
            cy = pt + i * (gh / 3)
            canvas.create_line(pl, cy, W - pr, cy, fill="#334155", width=1)
            val_y = max_y - i * ((max_y - min_y) / 3)
            text_y = f"{val_y:.1e}" if val_y >= 10000 else f"{int(val_y)}"
            canvas.create_text(pl - 8, cy, text=text_y, fill="#94A3B8", anchor="e", font=("Consolas", 8))

        canvas.create_line(pl, pt, pl, H - pb, fill="#475569", width=2)
        canvas.create_line(pl, H - pb, W - pr, H - pb, fill="#475569", width=2)

    def draw_all_stability_plots(self):
        if not self.stability_results: return

        # --- [1] Overlap 스펙트럼 플롯 ---
        canvas1 = self.overlap_canvas; canvas1.delete("all")
        W, H = canvas1.winfo_width(), canvas1.winfo_height()
        if W < 10: W, H = 850, 400
        pad_l, pad_r, pad_t, pad_b = 85, 40, 30, 40
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        if self.auto_scale_enabled:
            max_y1 = max([np.max(item["spectrum"]) for item in self.stability_results] + [10.0]) * 1.1
        else:
            max_y1 = 6000.0

        self.draw_axis_skeleton_with_gray_grid(canvas1, W, H, pad_l, pad_r, pad_t, pad_b, 700.0, 850.0, 0, max_y1)

        total_traces = len(self.stability_results)
        for idx, item in enumerate(self.stability_results):
            spec = item["spectrum"]
            pts = []
            for ch, val in enumerate(spec):
                x = pad_l + ch * (gw / self.num_channels)
                y = H - pad_b - (val / max_y1) * gh
                y_cl = max(pad_t, min(H - pad_b, y))
                pts.append((x, y_cl))

            color = "#00FFFF" if idx == total_traces - 1 else "#555555"
            width = 2.0 if idx == total_traces - 1 else 1.0
            for i in range(len(pts) - 1):
                canvas1.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=width)

        # --- [2] Peak Decay 추이 플롯 ---
        canvas2 = self.decay_canvas; canvas2.delete("all")
        DW, DH = canvas2.winfo_width(), canvas2.winfo_height()
        if DW < 10: DW, DH = 850, 400
        dgw, dgh = DW - pad_l - pad_r, DH - pad_t - pad_b

        times = np.array([
            item["time_sec"]
            for item in self.stability_results
        ])
        peaks = np.array([
            item["peak"]
            for item in self.stability_results
        ])
        peak_percent = np.array([
            item.get("peak_percent", np.nan)
            for item in self.stability_results
        ])

        max_x_time = max(times[-1], self.total_duration_sec) if len(times) > 0 else self.total_duration_sec
        
        if self.auto_scale_enabled:
            finite_pct = peak_percent[
                np.isfinite(peak_percent)
            ]
            max_y2 = (
                max(
                    np.max(finite_pct)
                    if len(finite_pct) > 0
                    else 100.0,
                    100.0
                ) * 1.10
            )
        else:
            max_y2 = 110.0

        self.draw_axis_skeleton_with_gray_grid(
            canvas2,
            DW,
            DH,
            pad_l,
            pad_r,
            pad_t,
            pad_b,
            0,
            max_x_time,
            0,
            max_y2
        )

        decay_pts = []

        for tx, pct in zip(
            times,
            peak_percent
        ):
            if not np.isfinite(pct):
                continue

            cx = (
                pad_l
                + (tx / max_x_time) * dgw
            )
            cy = (
                DH - pad_b
                - (pct / max_y2) * dgh
            )
            cy_cl = max(
                pad_t,
                min(DH - pad_b, cy)
            )

            decay_pts.append(
                (cx, cy_cl)
            )

            canvas2.create_oval(
                cx - 3.5,
                cy_cl - 3.5,
                cx + 3.5,
                cy_cl + 3.5,
                fill="#FF9800",
                outline="#1E1E1E",
                width=1
            )

        for i in range(
            len(decay_pts) - 1
        ):
            canvas2.create_line(
                decay_pts[i][0],
                decay_pts[i][1],
                decay_pts[i + 1][0],
                decay_pts[i + 1][1],
                fill="#FF9800",
                width=1.8
            )

        canvas2.create_text(
            DW / 2,
            18,
            text="Relative Peak Intensity (%)",
            fill="#FF9800",
            font=("맑은 고딕", 10, "bold")
        )

    def draw_empty_axis(self, canvas):
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: W, H = 850, 400
        self.draw_axis_skeleton_with_gray_grid(canvas, W, H, 85, 40, 30, 40, 0.0, 10.0, 0.0, 10.0)

    def clear_all_canvases_to_empty(self):
        self.draw_empty_axis(self.overlap_canvas)
        self.draw_empty_axis(self.decay_canvas)

    # --------------------------------------------------------
    # 💾 시계열 데이터 백업 저장 모듈
    # --------------------------------------------------------
    def save_stability_data(self):
        if not self.stability_results:
            return

        sample_name = self.sample_entry.get().strip()

        metadata = prompt_metadata(
            self.window,
            "Stability",
            defaults={
                "SampleID": sample_name or "S01",
                "Geometry": "Surface",
                "Condition": "ContinuousLaser",
            },
            geometry_options=["Surface", "Edge"],
        )

        if metadata is None:
            return

        metadata["Condition"] = (
            metadata.get("Condition")
            or "ContinuousLaser"
        )

        file_path = filedialog.asksaveasfilename(
            initialdir=self.path_entry.get().strip() or str(Path.home() / "Desktop"),
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV 데이터", "*.csv")]
        )

        if not file_path:
            return

        try:
            with open(
                file_path,
                "w",
                encoding="utf-8-sig",
                newline=""
            ) as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": "StabilityTimeSeries",
                        "IlluminationScheme": "ContinuousLaserOn",
                        "TotalDuration_min": self.duration_entry.get(),
                        "MeasurementInterval_s": self.interval_entry.get(),
                        "InitialPeak": self.initial_peak,
                        "PointCount": len(self.stability_results),
                    }
                )

                header = [
                    "Time_s",
                    "Peak_Intensity_a.u.",
                    "Relative_Peak_percent",
                    "Integrated_Intensity_a.u.",
                ]

                # Keep the full spectrum in the same CSV for reproducibility.
                first_spec = self.stability_results[0]["spectrum"]
                header.extend(
                    f"Spectrum_{i:04d}"
                    for i in range(len(first_spec))
                )

                f.write(
                    ",".join(header) + os.linesep
                )

                for item in self.stability_results:
                    row = [
                        f"{item['time_sec']:.6f}",
                        f"{item['peak']:.8f}",
                        f"{item['peak_percent']:.8f}",
                        f"{item['integrated']:.8f}",
                    ]

                    row.extend(
                        f"{float(v):.8f}"
                        for v in item["spectrum"]
                    )

                    f.write(
                        ",".join(row) + os.linesep
                    )

            messagebox.showinfo(
                "저장 완료",
                f"표준 Stability CSV 저장 완료: {file_path}"
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                f"저장 중 에러가 발생했습니다: {e}"
            )


    def on_closing(self):
        self.is_measuring = False
        
        # 1. 카메라 해제
        self.is_measuring = False

        if self.andor and self.camera_initialized:
            try:
                self.andor.AbortAcquisition()
            except:
                pass
            try:
                self.andor.ShutDown()
            except:
                pass
                
        # 2. 분광기 리소스 반환 매핑 해제
        if self.shamrock and self.spec_initialized:
            try:
                close_func = None
                for name in ["ATSpectrographClose", "ATSpectrograph_Close", "ShamrockClose"]:
                    if hasattr(self.shamrock, name):
                        close_func = getattr(self.shamrock, name)
                        break
                if close_func: close_func()
            except: pass

        # 3. 셔터 통신 해제
        if self.shutter:
            try:
                self.send_shutter_cmd("dis") 
                self.shutter.close()
            except: pass
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = StabilityMeasurementVI(root)
    root.mainloop()

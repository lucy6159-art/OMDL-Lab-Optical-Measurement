import os
import csv
import time
import ctypes
import tkinter as tk
from tkinter import messagebox, filedialog
import numpy as np


class AbsorptionMeasurementVI:
    def __init__(self, window):
        self.window = window
        self.window.title("OMDL Absorption Measurement Suite (Spectrometer Only)")
        self.window.geometry("1450x980") 
        self.window.config(bg="#ECEFF1")

        # 하드웨어 변수 (셔터 제거, 오직 CCD만)
        self.andor = None
        self.camera_initialized = False
        
        # 데이터 저장소 (200nm ~ 1100nm 고정 대역)
        self.num_channels = 1024
        self.x_axis_nm = np.linspace(200.0, 1100.0, self.num_channels) 
        self.dark_spectrum = None
        self.ref_spectrum = None
        self.sample_spectrum = None
        self.absorbance = None

        self.setup_ui()
        
        # UI 로드 후 하드웨어 초기화 
        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(200, self.init_all_hardwares)

    def setup_ui(self):
        # 최상단 정보 (광원 고정)
        top_frame = tk.Frame(self.window, bg="#37474F", height=50)
        top_frame.pack(fill=tk.X, side=tk.TOP)
        top_frame.pack_propagate(False)
        tk.Label(top_frame, text=" 💡 Light Source: Deuterium + Halogen (200nm - 1100nm Fixed)", 
                 font=("맑은 고딕", 12, "bold"), fg="#FFF", bg="#37474F").pack(side=tk.LEFT, padx=10, pady=10)

        # 메인 레이아웃 (좌우 분할)
        main_frame = tk.Frame(self.window, bg="#ECEFF1")
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # ---------------------------------------------------------
        # 좌측: 컨트롤 패널 (수정된 디자인 반영)
        # ---------------------------------------------------------
        left_panel = tk.Frame(main_frame, bg="#ECEFF1", width=420)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left_panel.pack_propagate(False)

        # 0. 하드웨어 셋업 프레임 (셔터 제외, 오직 CCD 및 Exposure만)
        hw_frame = tk.LabelFrame(left_panel, text=" Hardware Connection & Setup ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1", fg="#1565C0")
        hw_frame.pack(fill=tk.X, pady=(0, 5))

        self.lbl_ccd_status = tk.Label(hw_frame, text="Spectrometer: Wait", font=("Consolas", 10, "bold"), bg="#FFCDD2", fg="#B71C1C", width=20, relief=tk.SOLID, bd=1)
        self.lbl_ccd_status.grid(row=0, column=0, padx=10, pady=10)

        tk.Label(hw_frame, text="Exposure (s):", font=("Consolas", 10, "bold"), fg="#D32F2F", bg="#ECEFF1").grid(row=0, column=1, padx=(10, 2), pady=10, sticky="e")
        self.entry_exp = tk.Entry(hw_frame, width=8, justify="center", font=("Consolas", 10, "bold"))
        self.entry_exp.insert(0, "0.1")
        self.entry_exp.grid(row=0, column=2, padx=(0, 10), pady=10)

        # 1. 측정 스텝 버튼 (가독성 향상 및 셔터 미사용 안내)
        step_frame = tk.LabelFrame(left_panel, text=" Measurement Steps ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1")
        step_frame.pack(fill=tk.X, pady=5)

        self.btn_dark = tk.Button(step_frame, text="[Step 1] 🌑 다크 레퍼런스 측정\n(※ 중수소 + 할로겐 광원 OFF)", 
                                  font=("맑은 고딕", 11, "bold"), bg="#546E7A", fg="white", height=2, command=self.measure_dark)
        self.btn_dark.pack(fill=tk.X, padx=10, pady=6)

        self.btn_ref = tk.Button(step_frame, text="[Step 2] 💡 유리기판 레퍼런스\n(※ 광원 키고 기판의 흡수율 레퍼런스 측정)", 
                                 font=("맑은 고딕", 11, "bold"), bg="#1E88E5", fg="white", height=2, state=tk.DISABLED, command=self.measure_ref)
        self.btn_ref.pack(fill=tk.X, padx=10, pady=6)

        self.btn_sample = tk.Button(step_frame, text="[Step 3] 🧪 샘플 흡수율 스캔\n(※ 샘플 배치 후 측정)", 
                                    font=("맑은 고딕", 11, "bold"), bg="#43A047", fg="white", height=2, state=tk.DISABLED, command=self.measure_sample)
        self.btn_sample.pack(fill=tk.X, padx=10, pady=6)

        self.btn_reset = tk.Button(
            step_frame,
            text="🔄 데이터 전체 초기화",
            font=("맑은 고딕", 10, "bold"),
            bg="#E53935",
            fg="white",
            command=self.reset_data
        )
        self.btn_reset.pack(
            fill=tk.X,
            padx=10,
            pady=(8, 4)
        )

        self.btn_save_all = tk.Button(
            step_frame,
            text="💾 측정 데이터 전체 CSV 저장",
            font=("맑은 고딕", 10, "bold"),
            bg="#00897B",
            fg="white",
            command=self.save_all_csv
        )
        self.btn_save_all.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 8)
        )

        # 2. 수식 패널 (캔버스 렌더링 유지)
        formula_frame = tk.LabelFrame(left_panel, text=" Absorbance Calculation Formula ", font=("맑은 고딕", 10, "bold"), bg="#FFF8E1", fg="#E65100")
        formula_frame.pack(fill=tk.X, pady=5)
        
        f_cvs = tk.Canvas(formula_frame, bg="#FFF8E1", height=75, highlightthickness=0)
        f_cvs.pack(fill=tk.X, pady=5)
        f_cvs.create_text(25, 37, text="A  =", font=("Cambria", 14, "italic bold"), fill="#D84315", anchor="w")
        f_cvs.create_text(75, 37, text="− log", font=("Cambria", 14, "bold"), fill="#D84315", anchor="w")
        f_cvs.create_text(125, 45, text="10", font=("Cambria", 10, "bold"), fill="#D84315", anchor="w") 
        f_cvs.create_text(150, 36, text="[", font=("Arial", 28), fill="#D84315", anchor="w")
        f_cvs.create_text(355, 36, text="]", font=("Arial", 28), fill="#D84315", anchor="w")
        f_cvs.create_text(255, 20, text="I_sample − I_dark", font=("Cambria", 11, "italic bold"), fill="#D84315")
        f_cvs.create_line(165, 37, 345, 37, fill="#D84315", width=2) 
        f_cvs.create_text(255, 55, text="I_ref − I_dark", font=("Cambria", 11, "italic bold"), fill="#D84315")

        # 3. 미니 뷰어 (Dark & Glass Reference) + 개별 저장 및 클리어
        viewer_frame = tk.LabelFrame(left_panel, text=" Reference Monitors ", font=("맑은 고딕", 10, "bold"), bg="#ECEFF1")
        viewer_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        # Dark 모니터
        tk.Label(viewer_frame, text="[🌑 Dark Reference]", font=("맑은 고딕", 9, "bold"), bg="#ECEFF1").pack(anchor="w", padx=5)
        self.canvas_dark = tk.Canvas(viewer_frame, bg="#263238", height=120, highlightthickness=1, highlightbackground="#CFD8DC")
        self.canvas_dark.pack(fill=tk.X, padx=5)
        self.create_save_toolbar(viewer_frame, "Dark_Ref", lambda: self.dark_spectrum, self.clear_dark)

        # Ref 모니터
        tk.Label(viewer_frame, text="[💡 Glass Reference]", font=("맑은 고딕", 9, "bold"), bg="#ECEFF1").pack(anchor="w", padx=5, pady=(5,0))
        self.canvas_ref = tk.Canvas(viewer_frame, bg="#1A237E", height=120, highlightthickness=1, highlightbackground="#CFD8DC")
        self.canvas_ref.pack(fill=tk.X, padx=5)
        self.create_save_toolbar(viewer_frame, "Glass_Ref", lambda: self.ref_spectrum, self.clear_ref)


        # ---------------------------------------------------------
        # 우측: 메인 그래프 영역 + 개별 저장 및 클리어
        # ---------------------------------------------------------
        right_panel = tk.Frame(main_frame, bg="#ECEFF1")
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # Sample Raw 프레임
        self.frame_raw = tk.LabelFrame(right_panel, text=" Final Sample Raw Intensity (I_sample) ", font=("맑은 고딕", 10, "bold"), bg="#1E1E1E", fg="#90CAF9")
        self.frame_raw.pack(fill=tk.BOTH, expand=True, pady=(0, 5))
        self.canvas_raw = tk.Canvas(self.frame_raw, bg="#1E1E1E", highlightthickness=0)
        self.canvas_raw.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.create_save_toolbar(self.frame_raw, "Sample_Raw", lambda: self.sample_spectrum, self.clear_sample, is_dark_bg=True)

        # Absorbance 프레임
        self.frame_abs = tk.LabelFrame(right_panel, text=" Calculated Absorbance Spectrum (A) ", font=("맑은 고딕", 10, "bold"), bg="#1E1E1E", fg="#A5D6A7")
        self.frame_abs.pack(fill=tk.BOTH, expand=True, pady=(5, 0))
        self.canvas_abs = tk.Canvas(self.frame_abs, bg="#1E1E1E", highlightthickness=0)
        self.canvas_abs.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.create_save_toolbar(self.frame_abs, "Absorbance", lambda: self.absorbance, self.clear_sample, is_dark_bg=True)

    # ---------------------------------------------------------
    # 🔌 하드웨어 초기화 모듈 (오직 스펙트로미터만)
    # ---------------------------------------------------------
    def init_all_hardwares(self):
        self.connect_spectrometer()

    def connect_spectrometer(self):
        print("\n[Andor CCD 스펙트로미터 연결 시도]")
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
                    if ret not in [20002, 20003]: 
                        ret = self.andor.Initialize(andor_driver_path.encode('utf-8'))
                    
                    if ret in [20002, 20003]:
                        self.andor.SetAcquisitionMode(1) # Single Scan
                        self.andor.SetReadMode(0)        # 💡 [필수] 분광용 1D FVB 모드 
                        self.camera_initialized = True
                        self.lbl_ccd_status.config(text="Spectrometer: Ready", bg="#C8E6C9", fg="#1B5E20")
                        print(" 🟢 [성공] Andor CCD 초기화 완료.")
                        break
                except Exception as e: pass
        except Exception as e:
            print(f" 🔴 [실패] CCD 초기화 실패: {e}")
            self.andor = None
            self.lbl_ccd_status.config(text="Spectrometer: Error", bg="#FFCDD2", fg="#B71C1C")


    # ---------------------------------------------------------
    # 💾 공통 CSV 저장 툴바 생성 모듈
    # ---------------------------------------------------------
    def create_save_toolbar(
        self,
        parent,
        prefix,
        data_getter,
        clear_cmd,
        is_dark_bg=False
    ):
        bg_color = "#1E1E1E" if is_dark_bg else "#ECEFF1"

        toolbar = tk.Frame(
            parent,
            bg=bg_color
        )
        toolbar.pack(
            fill=tk.X,
            padx=5,
            pady=(2, 10) if not is_dark_bg else 2
        )

        tk.Button(
            toolbar,
            text="💾 CSV 저장",
            font=("맑은 고딕", 8, "bold"),
            bg="#00897B",
            fg="white",
            command=lambda: self.save_csv_generic(
                data_getter(),
                prefix
            )
        ).pack(
            side=tk.RIGHT,
            padx=2
        )

        tk.Button(
            toolbar,
            text="🗑️ 클리어",
            font=("맑은 고딕", 8, "bold"),
            bg="#546E7A",
            fg="white",
            command=clear_cmd
        ).pack(
            side=tk.RIGHT,
            padx=2
        )

    # ---------------------------------------------------------
    # 🗑️ 연쇄 클리어(Cascading Clear) 로직
    # ---------------------------------------------------------
    def clear_dark(self):
        self.dark_spectrum = None
        self.canvas_dark.delete("all")
        self.clear_ref()
        self.btn_ref.config(state=tk.DISABLED)

    def clear_ref(self):
        self.ref_spectrum = None
        self.canvas_ref.delete("all")
        self.clear_sample()
        self.btn_sample.config(state=tk.DISABLED)

    def clear_sample(self):
        self.sample_spectrum = None
        self.absorbance = None
        self.canvas_raw.delete("all")
        self.canvas_abs.delete("all")

    def reset_data(self):
        self.clear_dark()

    # ---------------------------------------------------------
    # 💡 실제 스펙트럼 계측 엔진 (셔터 독립)
    # ---------------------------------------------------------
    def acquire_spectrum(self):
        if not self.andor or not self.camera_initialized:
            messagebox.showerror("장치 에러", "스펙트로미터(CCD)가 정상적으로 연결되지 않았습니다.")
            return None
            
        try: exp_time = float(self.entry_exp.get())
        except: exp_time = 0.1

        spec_data = None
        try:
            self.andor.SetExposureTime(ctypes.c_float(exp_time))
            self.andor.StartAcquisition()
            
            status = ctypes.c_int()
            timeout_counter = 0
            while True:
                self.andor.GetStatus(ctypes.byref(status))
                if status.value == 20073: # DRV_IDLE (촬영 완료)
                    break
                # 응답 없음 방지 무한 루프 탈출
                if timeout_counter > 400: 
                    print("⚠️ 카메라 수집 타임아웃 발생!")
                    messagebox.showerror("에러", "카메라 응답 지연 (Timeout)")
                    return None
                time.sleep(0.005)
                timeout_counter += 1

            raw_data = (ctypes.c_long * self.num_channels)()
            ret_get = self.andor.GetAcquiredData(raw_data, ctypes.c_ulong(self.num_channels))
            
            if ret_get == 20002: # DRV_SUCCESS
                spec_data = np.array(raw_data[:], dtype=np.float32)
            else:
                print(f"데이터 획득 실패 코드: {ret_get}")
                
        except Exception as e:
            print(f"카메라 촬영 오류: {e}")
            messagebox.showerror("에러", f"카메라 계측 중 오류가 발생했습니다.\n{e}")

        return spec_data

    # ---------------------------------------------------------
    # 측정 스텝 버튼 제어
    # ---------------------------------------------------------
    def measure_dark(self):
        self.dark_spectrum = self.acquire_spectrum()
        if self.dark_spectrum is not None:
            self.draw_mini_chart(self.canvas_dark, self.dark_spectrum, "#9E9E9E")
            self.btn_ref.config(state=tk.NORMAL)

    def measure_ref(self):
        self.ref_spectrum = self.acquire_spectrum()
        if self.ref_spectrum is not None:
            self.draw_mini_chart(self.canvas_ref, self.ref_spectrum, "#64B5F6")
            self.btn_sample.config(state=tk.NORMAL)

    def measure_sample(self):
        self.sample_spectrum = self.acquire_spectrum()
        if self.sample_spectrum is not None:
            self.draw_main_chart(self.canvas_raw, self.sample_spectrum, "#81C784", is_absorbance=False)
            self.calculate_absorbance()
            self.draw_main_chart(self.canvas_abs, self.absorbance, "#FFCA28", is_absorbance=True)

    def calculate_absorbance(self):
        # 분모(Denom): 유리기판 레퍼 - 다크
        denom = self.ref_spectrum - self.dark_spectrum
        # 분자(Num): 샘플 - 다크
        num = self.sample_spectrum - self.dark_spectrum
        
        # Log Math Error 방지 (분모나 분자가 0 이하가 되지 않도록 안전장치)
        denom = np.where(denom <= 0, 1e-5, denom)
        num = np.where(num <= 0, 1e-5, num)

        transmittance = np.clip(num / denom, 1e-4, 1.0)
        self.absorbance = -np.log10(transmittance)

    # ---------------------------------------------------------
    # 📈 그리기 모듈 (Autoscaling)
    # ---------------------------------------------------------
    def draw_mini_chart(self, canvas, data, color):
        self.window.update_idletasks() # 캔버스 크기 강제 업데이트
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        pad_l, pad_r, pad_t, pad_b = 10, 10, 10, 10
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b
        
        max_y = max(np.max(data) * 1.1, 10.0) 
        
        pts = []
        for i, val in enumerate(data):
            cx = pad_l + (i / (len(data) - 1)) * gw
            cy = pad_t + gh - (val / max_y) * gh
            pts.append((cx, max(pad_t, min(H - pad_b, cy))))
            
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.5)

    def draw_main_chart(self, canvas, data, color, is_absorbance):
        self.window.update_idletasks()
        canvas.delete("all")
        W, H = canvas.winfo_width(), canvas.winfo_height()
        if W < 10: return
        pad_l, pad_r, pad_t, pad_b = 60, 20, 20, 30
        gw, gh = W - pad_l - pad_r, H - pad_t - pad_b

        max_y = max(np.max(data) * 1.1, 0.1)
        min_y = min(np.min(data) * 0.9, 0.0) if is_absorbance else 0

        canvas.create_line(pad_l, pad_t, pad_l, H - pad_b, fill="#78909C", width=1)
        canvas.create_line(pad_l, H - pad_b, W - pad_r, H - pad_b, fill="#78909C", width=1)

        num_xticks = 6
        for i in range(num_xticks):
            x_val = 200.0 + (900.0 * i / (num_xticks - 1))
            cx = pad_l + (i / (num_xticks - 1)) * gw
            canvas.create_text(cx, H - pad_b + 10, text=f"{int(x_val)}", fill="#B0BEC5", font=("Consolas", 9))

        canvas.create_text(pad_l - 10, pad_t, text=f"{max_y:.2f}", fill="#B0BEC5", font=("Consolas", 9), anchor=tk.E)
        canvas.create_text(pad_l - 10, H - pad_b, text=f"{min_y:.2f}", fill="#B0BEC5", font=("Consolas", 9), anchor=tk.E)

        pts = []
        for i, val in enumerate(data):
            cx = pad_l + (i / (len(data) - 1)) * gw
            cy = pad_t + gh - ((val - min_y) / (max_y - min_y)) * gh
            pts.append((cx, max(pad_t, min(H - pad_b, cy))))
            
        for i in range(len(pts) - 1):
            canvas.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1], fill=color, width=1.5)

    # ---------------------------------------------------------
    # 💾 공용 저장 함수
    # ---------------------------------------------------------
    def save_csv_generic(self, data, prefix):
        if data is None:
            messagebox.showwarning("경고", f"{prefix} 측정 데이터가 없습니다.\n먼저 측정을 진행해주세요.")
            return
            
        file_path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile=f"{prefix}_Data.csv", filetypes=[("CSV Files", "*.csv")])
        if not file_path: return
        
        try:
            with open(file_path, mode='w', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(["Wavelength(nm)", "Value"])
                for i in range(self.num_channels):
                    writer.writerow([f"{self.x_axis_nm[i]:.2f}", f"{data[i]:.4f}"])
            messagebox.showinfo("저장 완료", f"데이터 저장 완료!\n{file_path}")
        except Exception as e:
            messagebox.showerror("에러", f"저장 중 문제 발생: {e}")

    def save_all_csv(self):
        """Save all currently available spectra as separate CSV files."""
        datasets = [
            ("Dark_Ref", self.dark_spectrum),
            ("Glass_Ref", self.ref_spectrum),
            ("Sample_Raw", self.sample_spectrum),
            ("Absorbance", self.absorbance),
        ]

        available = [
            (prefix, data)
            for prefix, data in datasets
            if data is not None
        ]

        if not available:
            messagebox.showwarning(
                "데이터 없음",
                "저장할 측정 데이터가 없습니다."
            )
            return

        folder = filedialog.askdirectory(
            title="CSV 저장 폴더 선택"
        )

        if not folder:
            return

        try:
            saved_files = []

            for prefix, data in available:
                file_path = os.path.join(
                    folder,
                    f"{prefix}_Data.csv"
                )

                with open(
                    file_path,
                    "w",
                    encoding="utf-8-sig",
                    newline=""
                ) as f:
                    writer = csv.writer(f)

                    writer.writerow(
                        ["Wavelength(nm)", "Value"]
                    )

                    n = min(
                        self.num_channels,
                        len(data)
                    )

                    for i in range(n):
                        writer.writerow(
                            [
                                f"{self.x_axis_nm[i]:.4f}",
                                f"{float(data[i]):.6f}"
                            ]
                        )

                saved_files.append(file_path)

            messagebox.showinfo(
                "저장 완료",
                f"{len(saved_files)}개 CSV 파일 저장 완료.\n"
                + "\n".join(saved_files)
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                f"CSV 저장 중 문제가 발생했습니다.\n{e}"
            )

    def on_closing(self):
        # 셔터가 없으므로 CCD 셧다운만 안전하게 진행
        if self.andor and self.camera_initialized:
            try: self.andor.ShutDown()
            except: pass
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = AbsorptionMeasurementVI(root)
    root.update_idletasks()
    root.mainloop()

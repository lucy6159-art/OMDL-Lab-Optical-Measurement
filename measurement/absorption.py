import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import os
import csv
import time
import ctypes
import threading
import tkinter as tk
from tkinter import messagebox, filedialog
import numpy as np
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata


class AbsorptionMeasurementVI:
    """
    OMDL Absorption Measurement Suite
    Kymera 328i + 300 l/mm grating

    Important:
    - Kymera 328i / 300 l/mm has an approximately 268 nm bandpass according
      to the Andor specification.
    - Therefore 200–1100 nm cannot be captured in one CCD exposure.
    - This program automatically measures 4 wavelength windows and stitches them.
    """

    # =========================================================
    # Spectrometer configuration
    # =========================================================
    SPECTROMETER_MODEL = "Andor Kymera 328i"
    GRATING_LINES_MM = 300
    APPROX_BANDPASS_NM = 268.0

    MEASUREMENT_MIN_NM = 200.0
    MEASUREMENT_MAX_NM = 1100.0

    # 20 nm overlap gives room for stitching while keeping the number
    # of wavelength positions to four.
    WINDOW_OVERLAP_NM = 20.0

    # For a ~268 nm single-shot window:
    # W1: 200–468 nm  (center ≈ 334 nm)
    # W2: 446–714 nm  (center ≈ 580 nm)
    # W3: 692–960 nm  (center ≈ 826 nm)
    # W4: 936–1204 nm (center ≈ 1070 nm, clipped at 1100 nm)
    CENTER_WAVELENGTHS = [334.0, 580.0, 826.0, 1070.0]

    def __init__(self, window):
        self.window = window
        self.window.title(
            "OMDL Absorption Measurement | Kymera 328i | 300 l/mm"
        )
        self.window.geometry("1500x1000")
        self.window.minsize(1200, 800)
        self.window.config(bg="#ECEFF1")

        # ---------------------------------------------------------
        # Hardware
        # ---------------------------------------------------------
        self.andor = None
        self.shamrock = None

        self.camera_initialized = False
        self.spec_initialized = False

        self.num_channels = 1024

        # ---------------------------------------------------------
        # Multi-window measurement storage
        # ---------------------------------------------------------
        self.dark_windows = {}
        self.ref_windows = {}
        self.sample_windows = {}

        # Stitched datasets
        self.dark_wavelength = None
        self.dark_spectrum = None

        self.ref_wavelength = None
        self.ref_spectrum = None

        self.sample_wavelength = None
        self.sample_spectrum = None

        self.absorbance_wavelength = None
        self.absorbance = None

        self.measurement_running = False

        self.setup_ui()

        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.after(250, self.init_all_hardwares)

    # =========================================================
    # Window geometry helpers
    # =========================================================
    def window_edges(self, center_nm):
        half = self.APPROX_BANDPASS_NM / 2.0
        left = center_nm - half
        right = center_nm + half
        return left, right

    def display_window_text(self, idx):
        center = self.CENTER_WAVELENGTHS[idx]
        left, right = self.window_edges(center)
        left = max(left, self.MEASUREMENT_MIN_NM)
        right = min(right, self.MEASUREMENT_MAX_NM)
        return (
            f"Window {idx + 1}/4  |  "
            f"Center {center:.0f} nm  |  "
            f"Coverage ≈ {left:.0f}–{right:.0f} nm"
        )

    def stitching_boundaries(self):
        centers = np.asarray(self.CENTER_WAVELENGTHS, dtype=float)
        return (centers[:-1] + centers[1:]) / 2.0

    # =========================================================
    # UI
    # =========================================================
    def setup_ui(self):
        top_frame = tk.Frame(
            self.window,
            bg="#263238",
            height=68
        )
        top_frame.pack(fill=tk.X)
        top_frame.pack_propagate(False)

        tk.Label(
            top_frame,
            text="🔬 OMDL ABSORPTION SPECTROSCOPY",
            font=("Consolas", 16, "bold"),
            fg="white",
            bg="#263238"
        ).pack(side=tk.LEFT, padx=18, pady=(8, 0))

        tk.Label(
            top_frame,
            text=(
                "Kymera 328i  •  300 l/mm  •  "
                "Deuterium + Halogen  •  200–1100 nm / 4 windows"
            ),
            font=("맑은 고딕", 9),
            fg="#B0BEC5",
            bg="#263238"
        ).pack(side=tk.LEFT, padx=18, pady=(30, 0))

        main_frame = tk.Frame(self.window, bg="#ECEFF1")
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # ---------------------------------------------------------
        # LEFT
        # ---------------------------------------------------------
        left_panel = tk.Frame(
            main_frame,
            bg="#ECEFF1",
            width=440
        )
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left_panel.pack_propagate(False)

        # Hardware
        hw_frame = tk.LabelFrame(
            left_panel,
            text=" Hardware Connection ",
            font=("맑은 고딕", 10, "bold"),
            bg="#ECEFF1",
            fg="#1565C0"
        )
        hw_frame.pack(fill=tk.X, pady=(0, 6))

        self.lbl_ccd_status = tk.Label(
            hw_frame,
            text="CCD: WAIT",
            font=("Consolas", 9, "bold"),
            bg="#FFCDD2",
            fg="#B71C1C",
            width=20,
            relief=tk.SOLID,
            bd=1
        )
        self.lbl_ccd_status.grid(
            row=0,
            column=0,
            padx=8,
            pady=8
        )

        self.lbl_spec_status = tk.Label(
            hw_frame,
            text="Kymera: WAIT",
            font=("Consolas", 9, "bold"),
            bg="#FFCDD2",
            fg="#B71C1C",
            width=20,
            relief=tk.SOLID,
            bd=1
        )
        self.lbl_spec_status.grid(
            row=0,
            column=1,
            padx=8,
            pady=8
        )

        tk.Label(
            hw_frame,
            text="Exposure (s)",
            font=("Consolas", 9, "bold"),
            bg="#ECEFF1"
        ).grid(row=1, column=0, padx=8, pady=6, sticky="e")

        self.entry_exp = tk.Entry(
            hw_frame,
            width=9,
            justify="center",
            font=("Consolas", 10, "bold")
        )
        self.entry_exp.insert(0, "0.1")
        self.entry_exp.grid(
            row=1,
            column=1,
            padx=8,
            pady=6,
            sticky="w"
        )

        # Spectral window information
        window_frame = tk.LabelFrame(
            left_panel,
            text=" Spectral Window Plan ",
            font=("맑은 고딕", 10, "bold"),
            bg="#F7F8F9",
            fg="#00695C"
        )
        window_frame.pack(fill=tk.X, pady=6)

        tk.Label(
            window_frame,
            text=(
                "300 l/mm bandpass ≈ 268 nm\n"
                "따라서 200–1100 nm 전체는 1회 측정 불가\n"
                "→ 4개 중심 파장 자동 측정 + stitching"
            ),
            font=("맑은 고딕", 9),
            bg="#F7F8F9",
            fg="#37474F",
            justify=tk.LEFT,
            anchor="w"
        ).pack(
            fill=tk.X,
            padx=10,
            pady=(6, 4)
        )

        self.window_labels = []
        for i in range(4):
            label = tk.Label(
                window_frame,
                text=self.display_window_text(i),
                font=("Consolas", 8, "bold"),
                bg="#F7F8F9",
                fg="#546E7A",
                anchor="w"
            )
            label.pack(
                fill=tk.X,
                padx=10,
                pady=1
            )
            self.window_labels.append(label)

        # Measurement steps
        step_frame = tk.LabelFrame(
            left_panel,
            text=" Measurement Sequence ",
            font=("맑은 고딕", 10, "bold"),
            bg="#ECEFF1",
            fg="#1565C0"
        )
        step_frame.pack(fill=tk.X, pady=6)

        self.btn_dark = tk.Button(
            step_frame,
            text=(
                "[Step 1] 🌑 DARK — 4 WINDOWS\n"
                "(중수소 + 할로겐 OFF)"
            ),
            font=("맑은 고딕", 10, "bold"),
            bg="#546E7A",
            fg="white",
            height=2,
            command=lambda: self.start_sequence("dark")
        )
        self.btn_dark.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.btn_ref = tk.Button(
            step_frame,
            text=(
                "[Step 2] 💡 REFERENCE — 4 WINDOWS\n"
                "(광원 ON + 유리기판)"
            ),
            font=("맑은 고딕", 10, "bold"),
            bg="#1E88E5",
            fg="white",
            height=2,
            state=tk.DISABLED,
            command=lambda: self.start_sequence("ref")
        )
        self.btn_ref.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.btn_sample = tk.Button(
            step_frame,
            text=(
                "[Step 3] 🧪 SAMPLE — 4 WINDOWS\n"
                "(샘플 배치 + 광원 ON)"
            ),
            font=("맑은 고딕", 10, "bold"),
            bg="#43A047",
            fg="white",
            height=2,
            state=tk.DISABLED,
            command=lambda: self.start_sequence("sample")
        )
        self.btn_sample.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.progress_label = tk.Label(
            step_frame,
            text="Measurement status: STANDBY",
            font=("Consolas", 8, "bold"),
            bg="#ECEFF1",
            fg="#455A64"
        )
        self.progress_label.pack(
            fill=tk.X,
            padx=10,
            pady=(2, 6)
        )

        self.btn_reset = tk.Button(
            step_frame,
            text="🔄 데이터 전체 초기화",
            font=("맑은 고딕", 9, "bold"),
            bg="#E53935",
            fg="white",
            command=self.reset_data
        )
        self.btn_reset.pack(
            fill=tk.X,
            padx=10,
            pady=(3, 4)
        )

        self.btn_save_all = tk.Button(
            step_frame,
            text="💾 전체 데이터 CSV 저장",
            font=("맑은 고딕", 9, "bold"),
            bg="#00897B",
            fg="white",
            command=self.save_all_csv
        )
        self.btn_save_all.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 8)
        )

        # Formula
        formula_frame = tk.LabelFrame(
            left_panel,
            text=" Absorbance Calculation ",
            font=("맑은 고딕", 10, "bold"),
            bg="#FFF8E1",
            fg="#E65100"
        )
        formula_frame.pack(
            fill=tk.X,
            pady=6
        )

        tk.Label(
            formula_frame,
            text=(
                "A(λ) = −log₁₀[(I_sample − I_dark) /\n"
                "                    (I_ref − I_dark)]"
            ),
            font=("Cambria", 12, "italic"),
            fg="#D84315",
            bg="#FFF8E1",
            justify=tk.CENTER
        ).pack(
            fill=tk.X,
            pady=10
        )

        # Window status table
        status_frame = tk.LabelFrame(
            left_panel,
            text=" Window Status ",
            font=("맑은 고딕", 10, "bold"),
            bg="#F7F8F9",
            fg="#37474F"
        )
        status_frame.pack(
            fill=tk.BOTH,
            expand=True,
            pady=6
        )

        self.window_status_labels = []
        for i in range(4):
            row = tk.Frame(
                status_frame,
                bg="#F7F8F9"
            )
            row.pack(
                fill=tk.X,
                padx=8,
                pady=3
            )

            tk.Label(
                row,
                text=f"Window {i + 1}",
                width=12,
                anchor="w",
                font=("Consolas", 8, "bold"),
                bg="#F7F8F9",
                fg="#455A64"
            ).pack(side=tk.LEFT)

            lbl = tk.Label(
                row,
                text="DARK | REF | SAMPLE = ----",
                font=("Consolas", 8),
                bg="#F7F8F9",
                fg="#78909C",
                anchor="w"
            )
            lbl.pack(
                side=tk.LEFT,
                fill=tk.X,
                expand=True
            )
            self.window_status_labels.append(lbl)

        self.status_label = tk.Label(
            left_panel,
            text="상태: 장비 연결 중...",
            bg="#F7F8F9",
            fg="#1565C0",
            font=("맑은 고딕", 8, "bold"),
            wraplength=330,
            justify="left"
        )
        self.status_label.pack(
            side=tk.BOTTOM,
            fill=tk.X,
            padx=10,
            pady=8
        )

        # ---------------------------------------------------------
        # RIGHT
        # ---------------------------------------------------------
        right_panel = tk.Frame(
            main_frame,
            bg="#ECEFF1"
        )
        right_panel.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True
        )

        self.frame_raw = tk.LabelFrame(
            right_panel,
            text=" Stitched Sample Raw Intensity ",
            font=("맑은 고딕", 10, "bold"),
            bg="#1E1E1E",
            fg="#90CAF9"
        )
        self.frame_raw.pack(
            fill=tk.BOTH,
            expand=True,
            pady=(0, 5)
        )

        self.canvas_raw = tk.Canvas(
            self.frame_raw,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.canvas_raw.pack(
            fill=tk.BOTH,
            expand=True,
            padx=5,
            pady=5
        )

        raw_toolbar = tk.Frame(
            self.frame_raw,
            bg="#1E1E1E"
        )
        raw_toolbar.pack(
            fill=tk.X,
            padx=5,
            pady=(0, 3)
        )
        tk.Button(
            raw_toolbar,
            text="💾 Sample CSV",
            font=("맑은 고딕", 8, "bold"),
            bg="#00897B",
            fg="white",
            command=lambda: self.save_dataset_csv(
                self.sample_wavelength,
                self.sample_spectrum,
                "Sample_Raw_Stitched"
            )
        ).pack(side=tk.RIGHT, padx=2)

        self.frame_abs = tk.LabelFrame(
            right_panel,
            text=" Stitched Absorbance Spectrum ",
            font=("맑은 고딕", 10, "bold"),
            bg="#1E1E1E",
            fg="#A5D6A7"
        )
        self.frame_abs.pack(
            fill=tk.BOTH,
            expand=True,
            pady=(5, 0)
        )

        self.canvas_abs = tk.Canvas(
            self.frame_abs,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.canvas_abs.pack(
            fill=tk.BOTH,
            expand=True,
            padx=5,
            pady=5
        )

        abs_toolbar = tk.Frame(
            self.frame_abs,
            bg="#1E1E1E"
        )
        abs_toolbar.pack(
            fill=tk.X,
            padx=5,
            pady=(0, 3)
        )
        tk.Button(
            abs_toolbar,
            text="💾 Absorbance CSV",
            font=("맑은 고딕", 8, "bold"),
            bg="#00897B",
            fg="white",
            command=lambda: self.save_dataset_csv(
                self.absorbance_wavelength,
                self.absorbance,
                "Absorbance_Stitched"
            )
        ).pack(side=tk.RIGHT, padx=2)

        self.draw_empty_chart(
            self.canvas_raw,
            "WAITING FOR SAMPLE MEASUREMENT"
        )
        self.draw_empty_chart(
            self.canvas_abs,
            "WAITING FOR ABSORBANCE"
        )

    # =========================================================
    # Hardware
    # =========================================================
    def init_all_hardwares(self):
        self.connect_spectrometer()

    def connect_spectrometer(self):
        self.set_status("Andor CCD + Kymera 연결 중...", "#1565C0")

        current_dir = str(_PROJECT_ROOT)

        candidate_dirs = [
            r"C:\Program Files\Andor SOLIS",
            r"C:\Program Files\Andor Solis"
        ]

        try:
            os.add_dll_directory(current_dir)
        except Exception:
            pass

        for d in candidate_dirs:
            if os.path.isdir(d):
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass

        # -------------------------
        # Andor CCD
        # -------------------------
        try:
            dll_candidates = [
                os.path.join(current_dir, "atmcd64d.dll")
            ]

            for d in candidate_dirs:
                dll_candidates.append(
                    os.path.join(d, "atmcd64d.dll")
                )

            dll_candidates.append("atmcd64d.dll")

            self.andor = None

            for p in dll_candidates:
                try:
                    self.andor = ctypes.windll.LoadLibrary(p)
                    break
                except Exception:
                    pass

            if self.andor is None:
                raise RuntimeError(
                    "atmcd64d.dll을 찾을 수 없습니다."
                )

            initialized = False

            for init_path in [current_dir] + [
                d for d in candidate_dirs if os.path.isdir(d)
            ]:
                try:
                    ret = self.andor.Initialize(
                        init_path.encode("utf-8")
                    )
                    if ret in (20002, 20003):
                        initialized = True
                        break
                except Exception:
                    pass

            if not initialized:
                raise RuntimeError(
                    "Andor CCD Initialize 실패"
                )

            # Spectroscopy / FVB mode
            self.andor.SetAcquisitionMode(1)
            self.andor.SetReadMode(0)

            try:
                x_det = ctypes.c_int()
                y_det = ctypes.c_int()
                self.andor.GetDetector(
                    ctypes.byref(x_det),
                    ctypes.byref(y_det)
                )
                if x_det.value > 0:
                    self.num_channels = min(
                        int(x_det.value),
                        1024
                    )
            except Exception:
                self.num_channels = 1024

            self.camera_initialized = True

            self.lbl_ccd_status.config(
                text=f"CCD: READY ({self.num_channels}px)",
                bg="#C8E6C9",
                fg="#1B5E20"
            )

        except Exception as e:
            self.andor = None
            self.camera_initialized = False

            self.lbl_ccd_status.config(
                text="CCD: ERROR",
                bg="#FFCDD2",
                fg="#B71C1C"
            )

            print("[CCD]", e)

        # -------------------------
        # Kymera / Shamrock
        # -------------------------
        try:
            self.shamrock = None

            shamrock_candidates = []

            for d in candidate_dirs:
                shamrock_candidates.extend([
                    os.path.join(d, "ShamrockCIF.dll"),
                    os.path.join(d, "Shamrock64.dll"),
                    os.path.join(d, "ATSpectrograph64.dll")
                ])

            shamrock_candidates.extend([
                os.path.join(current_dir, "ShamrockCIF.dll"),
                os.path.join(current_dir, "Shamrock64.dll"),
                os.path.join(current_dir, "ATSpectrograph64.dll"),
                "ShamrockCIF.dll",
                "Shamrock64.dll",
                "ATSpectrograph64.dll"
            ])

            for p in shamrock_candidates:
                try:
                    self.shamrock = ctypes.windll.LoadLibrary(p)
                    break
                except Exception:
                    pass

            if self.shamrock is None:
                raise RuntimeError(
                    "Shamrock/Kymera DLL을 찾을 수 없습니다."
                )

            init_func = getattr(
                self.shamrock,
                "ShamrockInitialize",
                None
            )

            if init_func is None:
                init_func = getattr(
                    self.shamrock,
                    "ATSpectrographInitialize",
                    None
                )

            if init_func is None:
                raise RuntimeError(
                    "ShamrockInitialize / ATSpectrographInitialize 없음"
                )

            initialized = False

            for init_path in [b""] + [
                d.encode("utf-8")
                for d in candidate_dirs
                if os.path.isdir(d)
            ]:
                try:
                    ret = init_func(init_path)
                    if ret == 20202:
                        initialized = True
                        break
                except Exception:
                    pass

            if not initialized:
                raise RuntimeError(
                    "Kymera/Shamrock Initialize 실패"
                )

            # Confirm current center wavelength
            try:
                current_wl = ctypes.c_float()
                get_wl = getattr(
                    self.shamrock,
                    "ShamrockGetWavelength",
                    None
                )
                if get_wl:
                    get_wl(
                        0,
                        ctypes.byref(current_wl)
                    )
                    print(
                        f"[Kymera] Current center wavelength = "
                        f"{current_wl.value:.2f} nm"
                    )
            except Exception:
                pass

            self.spec_initialized = True

            self.lbl_spec_status.config(
                text="Kymera: READY",
                bg="#C8E6C9",
                fg="#1B5E20"
            )

            self.set_status(
                "Andor CCD + Kymera 328i 연결 완료",
                "#2E7D32"
            )

        except Exception as e:
            self.shamrock = None
            self.spec_initialized = False

            self.lbl_spec_status.config(
                text="Kymera: ERROR",
                bg="#FFCDD2",
                fg="#B71C1C"
            )

            self.set_status(
                f"Kymera 연결 실패: {e}",
                "#C62828"
            )

            print("[Kymera]", e)

    # =========================================================
    # Center wavelength control
    # =========================================================
    def set_center_wavelength(self, center_nm):
        if not self.shamrock or not self.spec_initialized:
            raise RuntimeError(
                "Kymera 328i가 연결되어 있지 않습니다."
            )

        fn_set = getattr(
            self.shamrock,
            "ShamrockSetWavelength",
            None
        )

        if fn_set is None:
            raise RuntimeError(
                "ShamrockSetWavelength API가 없습니다."
            )

        fn_set(
            0,
            ctypes.c_float(float(center_nm))
        )

        time.sleep(0.35)

        actual = float(center_nm)

        fn_get = getattr(
            self.shamrock,
            "ShamrockGetWavelength",
            None
        )

        if fn_get:
            current = ctypes.c_float()
            fn_get(
                0,
                ctypes.byref(current)
            )
            actual = float(current.value)

        return actual

    # =========================================================
    # Wavelength calibration
    # =========================================================
    def get_wavelength_axis(self):
        n = int(self.num_channels)

        if self.shamrock:
            try:
                fn = getattr(
                    self.shamrock,
                    "ShamrockGetCalibration",
                    None
                )

                if fn:
                    arr = (
                        ctypes.c_float * n
                    )()

                    ret = fn(
                        0,
                        n,
                        arr
                    )

                    wl = np.asarray(
                        arr[:],
                        dtype=float
                    )

                    if (
                        np.all(np.isfinite(wl))
                        and np.ptp(wl) > 0
                        and np.count_nonzero(wl) == len(wl)
                    ):
                        return wl

            except Exception as e:
                print("[Calibration]", e)

        raise RuntimeError(
            "Kymera wavelength calibration을 가져오지 못했습니다."
        )

    # =========================================================
    # CCD acquisition
    # =========================================================
    def acquire_spectrum(self):
        if not self.andor or not self.camera_initialized:
            raise RuntimeError(
                "Andor CCD가 연결되어 있지 않습니다."
            )

        try:
            exp_time = float(
                self.entry_exp.get()
            )
            if exp_time <= 0:
                raise ValueError

        except Exception:
            exp_time = 0.1

        self.andor.SetExposureTime(
            ctypes.c_float(exp_time)
        )

        self.andor.StartAcquisition()

        status = ctypes.c_int()
        timeout_sec = max(
            3.0,
            exp_time * 5.0 + 2.0
        )
        start = time.time()

        while True:
            self.andor.GetStatus(
                ctypes.byref(status)
            )

            if status.value == 20073:
                break

            if time.time() - start > timeout_sec:
                raise TimeoutError(
                    "CCD acquisition timeout"
                )

            time.sleep(0.005)

        raw_data = (
            ctypes.c_long * self.num_channels
        )()

        ret = self.andor.GetAcquiredData(
            raw_data,
            ctypes.c_ulong(self.num_channels)
        )

        if ret != 20002:
            raise RuntimeError(
                f"GetAcquiredData 실패 코드: {ret}"
            )

        return np.asarray(
            raw_data[:],
            dtype=float
        )

    # =========================================================
    # Multi-window measurement
    # =========================================================
    def start_sequence(self, kind):
        if self.measurement_running:
            return

        if not self.camera_initialized:
            messagebox.showerror(
                "장비 오류",
                "Andor CCD가 연결되어 있지 않습니다."
            )
            return

        if not self.spec_initialized:
            messagebox.showerror(
                "장비 오류",
                "Kymera 328i가 연결되어 있지 않습니다."
            )
            return

        if kind == "dark":
            self.progress_label.config(
                text="DARK sequence 시작..."
            )
        elif kind == "ref":
            self.progress_label.config(
                text="REFERENCE sequence 시작..."
            )
        else:
            self.progress_label.config(
                text="SAMPLE sequence 시작..."
            )

        self.measurement_running = True
        self.set_measurement_buttons(
            tk.DISABLED
        )

        worker = threading.Thread(
            target=self._run_sequence,
            args=(kind,),
            daemon=True
        )
        worker.start()

    def _run_sequence(self, kind):
        storage = {
            "dark": self.dark_windows,
            "ref": self.ref_windows,
            "sample": self.sample_windows
        }[kind]

        storage.clear()

        try:
            for idx, center in enumerate(
                self.CENTER_WAVELENGTHS
            ):
                self.window.after(
                    0,
                    lambda i=idx, c=center, k=kind:
                    self.progress_label.config(
                        text=(
                            f"{k.upper()}  |  "
                            f"Window {i + 1}/4  |  "
                            f"Center {c:.0f} nm"
                        )
                    )
                )

                actual_center = self.set_center_wavelength(
                    center
                )

                wl = self.get_wavelength_axis()
                spectrum = self.acquire_spectrum()

                storage[idx] = {
                    "center": actual_center,
                    "wavelength": np.asarray(
                        wl,
                        dtype=float
                    ).copy(),
                    "spectrum": np.asarray(
                        spectrum,
                        dtype=float
                    ).copy()
                }

                self.window.after(
                    0,
                    lambda i=idx, k=kind:
                    self.update_window_status(i, k)
                )

            self.window.after(
                0,
                lambda k=kind:
                self.sequence_finished(k, None)
            )

        except Exception as e:
            self.window.after(
                0,
                lambda err=str(e), k=kind:
                self.sequence_finished(k, err)
            )

    def sequence_finished(self, kind, error):
        self.measurement_running = False

        if error:
            self.set_status(
                f"{kind.upper()} 측정 실패: {error}",
                "#C62828"
            )
            self.progress_label.config(
                text=f"{kind.upper()} ERROR: {error}"
            )
            self.set_measurement_buttons(
                tk.NORMAL
            )
            return

        if kind == "dark":
            self.stitch_dataset(
                self.dark_windows,
                "dark"
            )
            self.btn_ref.config(
                state=tk.NORMAL
            )

            self.progress_label.config(
                text="DARK 완료 → REFERENCE 가능"
            )
            self.set_status(
                "4개 DARK window 측정 완료",
                "#2E7D32"
            )

        elif kind == "ref":
            self.stitch_dataset(
                self.ref_windows,
                "ref"
            )
            self.btn_sample.config(
                state=tk.NORMAL
            )

            self.progress_label.config(
                text="REFERENCE 완료 → SAMPLE 가능"
            )
            self.set_status(
                "4개 REFERENCE window 측정 완료",
                "#2E7D32"
            )

        elif kind == "sample":
            self.stitch_dataset(
                self.sample_windows,
                "sample"
            )
            self.calculate_absorbance()

            self.progress_label.config(
                text="SAMPLE 완료 → Absorbance 계산 완료"
            )
            self.set_status(
                "4개 SAMPLE window 측정 + stitching 완료",
                "#2E7D32"
            )

            self.draw_main_chart(
                self.canvas_raw,
                self.sample_wavelength,
                self.sample_spectrum,
                "#81C784",
                "Sample Raw Intensity"
            )

            self.draw_main_chart(
                self.canvas_abs,
                self.absorbance_wavelength,
                self.absorbance,
                "#FFCA28",
                "Absorbance"
            )

        self.set_measurement_buttons(
            tk.NORMAL
        )

    # =========================================================
    # Stitching
    # =========================================================
    def stitch_dataset(self, storage, kind):
        if len(storage) != 4:
            raise RuntimeError(
                f"{kind} window 데이터가 4개가 아닙니다."
            )

        boundaries = self.stitching_boundaries()

        pieces_wl = []
        pieces_data = []

        for idx in range(4):
            wl = storage[idx]["wavelength"]
            data = storage[idx]["spectrum"]

            # Ensure ascending wavelength
            if wl[0] > wl[-1]:
                order = np.argsort(wl)
                wl = wl[order]
                data = data[order]

            if idx == 0:
                mask = wl <= boundaries[0]

            elif idx == 3:
                mask = wl > boundaries[2]

            else:
                mask = (
                    (wl > boundaries[idx - 1])
                    & (wl <= boundaries[idx])
                )

            mask &= (
                wl >= self.MEASUREMENT_MIN_NM
            ) & (
                wl <= self.MEASUREMENT_MAX_NM
            )

            if np.any(mask):
                pieces_wl.append(
                    wl[mask]
                )
                pieces_data.append(
                    data[mask]
                )

        if not pieces_wl:
            raise RuntimeError(
                f"{kind} stitching 실패"
            )

        wl_stitched = np.concatenate(
            pieces_wl
        )
        data_stitched = np.concatenate(
            pieces_data
        )

        order = np.argsort(
            wl_stitched
        )

        wl_stitched = wl_stitched[order]
        data_stitched = data_stitched[order]

        if kind == "dark":
            self.dark_wavelength = wl_stitched
            self.dark_spectrum = data_stitched

            self.draw_main_chart(
                self.canvas_raw,
                self.dark_wavelength,
                self.dark_spectrum,
                "#90A4AE",
                "Dark"
            )

        elif kind == "ref":
            self.ref_wavelength = wl_stitched
            self.ref_spectrum = data_stitched

        elif kind == "sample":
            self.sample_wavelength = wl_stitched
            self.sample_spectrum = data_stitched

    # =========================================================
    # Absorbance calculation
    # =========================================================
    def interpolate_to_sample_axis(
        self,
        source_wl,
        source_data,
        target_wl
    ):
        return np.interp(
            target_wl,
            source_wl,
            source_data
        )

    def calculate_absorbance(self):
        if (
            self.dark_wavelength is None
            or self.ref_wavelength is None
            or self.sample_wavelength is None
        ):
            return

        # Use sample wavelength axis as the final axis.
        wl = self.sample_wavelength

        dark = self.interpolate_to_sample_axis(
            self.dark_wavelength,
            self.dark_spectrum,
            wl
        )

        ref = self.interpolate_to_sample_axis(
            self.ref_wavelength,
            self.ref_spectrum,
            wl
        )

        sample = self.sample_spectrum

        denom = ref - dark
        num = sample - dark

        # Avoid negative / zero values causing log problems.
        denom = np.where(
            denom <= 0,
            np.nan,
            denom
        )

        num = np.where(
            num <= 0,
            np.nan,
            num
        )

        transmittance = num / denom

        transmittance = np.clip(
            transmittance,
            1e-6,
            1.0
        )

        self.absorbance = -np.log10(
            transmittance
        )

        self.absorbance_wavelength = wl

        self.draw_main_chart(
            self.canvas_abs,
            self.absorbance_wavelength,
            self.absorbance,
            "#FFCA28",
            "Absorbance"
        )

    # =========================================================
    # Plotting
    # =========================================================
    def draw_empty_chart(self, canvas, text):
        self.window.update_idletasks()
        canvas.delete("all")

        W = canvas.winfo_width()
        H = canvas.winfo_height()

        if W < 10:
            W = 800

        if H < 10:
            H = 350

        canvas.create_text(
            W / 2,
            H / 2,
            text=text,
            fill="#90A4AE",
            font=("Consolas", 13, "bold")
        )

    def draw_main_chart(
        self,
        canvas,
        wavelength,
        data,
        color,
        title
    ):
        self.window.update_idletasks()
        canvas.delete("all")

        if wavelength is None or data is None:
            self.draw_empty_chart(
                canvas,
                f"WAITING FOR {title.upper()}"
            )
            return

        W = canvas.winfo_width()
        H = canvas.winfo_height()

        if W < 20:
            W = 800

        if H < 20:
            H = 350

        wl = np.asarray(
            wavelength,
            dtype=float
        )

        y = np.asarray(
            data,
            dtype=float
        )

        finite = (
            np.isfinite(wl)
            & np.isfinite(y)
        )

        wl = wl[finite]
        y = y[finite]

        if len(wl) < 2:
            self.draw_empty_chart(
                canvas,
                "INSUFFICIENT DATA"
            )
            return

        pl = 65
        pr = 20
        pt = 25
        pb = 45

        gw = W - pl - pr
        gh = H - pt - pb

        xmin = max(
            self.MEASUREMENT_MIN_NM,
            float(np.min(wl))
        )
        xmax = min(
            self.MEASUREMENT_MAX_NM,
            float(np.max(wl))
        )

        yrange = float(
            np.max(y) - np.min(y)
        )

        if yrange <= 0:
            yrange = 1.0

        ymin = float(
            np.min(y)
        )

        if title.lower().startswith("absorbance"):
            ymin = min(
                0.0,
                ymin
            )

        ymax = float(
            np.max(y)
        )

        margin = max(
            0.05 * yrange,
            0.05
        )

        ymin -= margin
        ymax += margin

        canvas.create_line(
            pl,
            pt,
            pl,
            H - pb,
            fill="#607D8B",
            width=1
        )

        canvas.create_line(
            pl,
            H - pb,
            W - pr,
            H - pb,
            fill="#607D8B",
            width=1
        )

        # Grid
        for i in range(6):
            f = i / 5.0

            x = pl + f * gw
            ygrid = pt + f * gh

            canvas.create_line(
                x,
                pt,
                x,
                H - pb,
                fill="#263238",
                width=1
            )

            canvas.create_line(
                pl,
                ygrid,
                W - pr,
                ygrid,
                fill="#263238",
                width=1
            )

            xval = xmin + f * (
                xmax - xmin
            )

            yval = ymax - f * (
                ymax - ymin
            )

            canvas.create_text(
                x,
                H - pb + 15,
                text=f"{xval:.0f}",
                fill="#B0BEC5",
                font=("Consolas", 8),
                anchor="n"
            )

            canvas.create_text(
                pl - 8,
                ygrid,
                text=f"{yval:.3g}",
                fill="#B0BEC5",
                font=("Consolas", 8),
                anchor="e"
            )

        pts = []

        for xi, yi in zip(
            wl,
            y
        ):
            if xmax <= xmin:
                cx = pl
            else:
                cx = pl + (
                    (xi - xmin)
                    / (xmax - xmin)
                ) * gw

            cy = (
                H - pb
                - (
                    (yi - ymin)
                    / (ymax - ymin)
                ) * gh
            )

            cy = max(
                pt,
                min(
                    H - pb,
                    cy
                )
            )

            pts.append(
                (cx, cy)
            )

        for a, b in zip(
            pts[:-1],
            pts[1:]
        ):
            canvas.create_line(
                a[0],
                a[1],
                b[0],
                b[1],
                fill=color,
                width=1.5
            )

        canvas.create_text(
            W / 2,
            10,
            text=title,
            fill="#FFFFFF",
            font=("맑은 고딕", 10, "bold")
        )

        canvas.create_text(
            W / 2,
            H - 15,
            text="Wavelength (nm)",
            fill="#FFFFFF",
            font=("맑은 고딕", 9, "bold")
        )

        canvas.create_text(
            17,
            H / 2,
            text=(
                "Absorbance"
                if title.lower().startswith("absorbance")
                else "Intensity (a.u.)"
            ),
            fill="#FFFFFF",
            font=("맑은 고딕", 9, "bold"),
            angle=90
        )

    # =========================================================
    # Status
    # =========================================================
    def update_window_status(
        self,
        idx,
        kind
    ):
        lbl = self.window_status_labels[idx]

        labels = {
            "dark": "DARK ✓",
            "ref": "REF ✓",
            "sample": "SAMPLE ✓"
        }

        current = labels[kind]
        old = lbl.cget(
            "text"
        )

        for token in [
            "DARK ✓",
            "REF ✓",
            "SAMPLE ✓"
        ]:
            if token in old:
                old = old.replace(
                    token,
                    "----"
                )

        # Build status directly from stored state.
        parts = []

        if idx in self.dark_windows:
            parts.append("DARK ✓")
        else:
            parts.append("DARK -")

        if idx in self.ref_windows:
            parts.append("REF ✓")
        else:
            parts.append("REF -")

        if idx in self.sample_windows:
            parts.append("SAMPLE ✓")
        else:
            parts.append("SAMPLE -")

        lbl.config(
            text=" | ".join(parts),
            fg="#2E7D32" if kind == "sample"
            else "#1565C0"
        )

    def set_measurement_buttons(
        self,
        state
    ):
        if self.measurement_running:
            state = tk.DISABLED

        self.btn_dark.config(
            state=state
        )

        # Keep sequential logic.
        self.btn_ref.config(
            state=(
                tk.DISABLED
                if len(self.dark_windows) < 4
                else state
            )
        )

        self.btn_sample.config(
            state=(
                tk.DISABLED
                if len(self.ref_windows) < 4
                else state
            )
        )

    def set_status(
        self,
        text,
        color="#1565C0"
    ):
        self.status_label.config(
            text=f"상태: {text}",
            fg=color
        )

    # =========================================================
    # Clear / Reset
    # =========================================================
    def reset_data(self):
        if self.measurement_running:
            messagebox.showwarning(
                "측정 중",
                "현재 측정이 진행 중입니다."
            )
            return

        self.dark_windows.clear()
        self.ref_windows.clear()
        self.sample_windows.clear()

        self.dark_wavelength = None
        self.dark_spectrum = None

        self.ref_wavelength = None
        self.ref_spectrum = None

        self.sample_wavelength = None
        self.sample_spectrum = None

        self.absorbance_wavelength = None
        self.absorbance = None

        for lbl in self.window_status_labels:
            lbl.config(
                text="DARK - | REF - | SAMPLE -",
                fg="#78909C"
            )

        self.progress_label.config(
            text="Measurement status: STANDBY"
        )

        self.btn_ref.config(
            state=tk.DISABLED
        )

        self.btn_sample.config(
            state=tk.DISABLED
        )

        self.draw_empty_chart(
            self.canvas_raw,
            "WAITING FOR SAMPLE MEASUREMENT"
        )

        self.draw_empty_chart(
            self.canvas_abs,
            "WAITING FOR ABSORBANCE"
        )

        self.set_status(
            "데이터 전체 초기화 완료",
            "#607D8B"
        )

    # =========================================================
    # CSV
    # =========================================================
    def save_dataset_csv(
        self,
        wavelength,
        data,
        prefix
    ):
        if wavelength is None or data is None:
            messagebox.showwarning(
                "데이터 없음",
                "저장할 데이터가 없습니다."
            )
            return

        role = "Absorbance" if "Absorbance" in prefix else "AbsorptionRaw"
        condition = prefix.replace("Absorbance_", "").replace("Sample_Raw_", "Sample").replace("_Stitched", "")

        metadata = prompt_metadata(
            self.window,
            "Absorption",
            defaults={
                "Geometry": "Surface",
                "Condition": condition or "Sample",
            },
            geometry_options=["Surface", "Edge"],
        )
        if metadata is None:
            return

        metadata["Condition"] = metadata.get("Condition") or condition or "Sample"

        path = filedialog.asksaveasfilename(
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")]
        )
        if not path:
            return

        try:
            with open(
                path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": role,
                        "Spectrometer": self.SPECTROMETER_MODEL,
                        "Grating_lmm": self.GRATING_LINES_MM,
                        "NominalBandpass_nm": self.APPROX_BANDPASS_NM,
                        "MeasurementRange_nm": (
                            f"{self.MEASUREMENT_MIN_NM:.1f}-"
                            f"{self.MEASUREMENT_MAX_NM:.1f}"
                        ),
                    }
                )
                header = (
                    "Wavelength_nm,Absorbance"
                    if role == "Absorbance"
                    else "Wavelength_nm,Intensity"
                )
                f.write(header + os.linesep)

                for wl, value in zip(
                    wavelength,
                    data
                ):
                    f.write(
                        f"{float(wl):.6f},{float(value):.8f}"
                        + os.linesep
                    )

            messagebox.showinfo(
                "저장 완료",
                f"표준 Absorption CSV 저장 완료: {path}"
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                str(e)
            )


    def save_window_csvs(
        self,
        folder,
        label,
        storage,
        base_metadata
    ):
        for idx in range(4):
            if idx not in storage:
                continue

            center = storage[idx]["center"]
            wl = storage[idx]["wavelength"]
            data = storage[idx]["spectrum"]

            metadata = dict(base_metadata)
            metadata["Condition"] = f"{label}_W{idx + 1}_{center:.0f}nm"

            path = os.path.join(
                folder,
                build_filename(metadata)
            )

            with open(
                path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": label,
                        "Window": idx + 1,
                        "CenterWavelength_nm": center,
                        "Spectrometer": self.SPECTROMETER_MODEL,
                        "Grating_lmm": self.GRATING_LINES_MM,
                        "NominalBandpass_nm": self.APPROX_BANDPASS_NM,
                    }
                )

                f.write(
                    "Wavelength_nm,Intensity" + os.linesep
                )

                for x, y in zip(
                    wl,
                    data
                ):
                    f.write(
                        f"{float(x):.6f},{float(y):.8f}"
                        + os.linesep
                    )


    def save_all_csv(self):
        if (
            self.dark_spectrum is None
            and self.ref_spectrum is None
            and self.sample_spectrum is None
            and self.absorbance is None
        ):
            messagebox.showwarning(
                "데이터 없음",
                "저장할 데이터가 없습니다."
            )
            return

        metadata = prompt_metadata(
            self.window,
            "Absorption",
            defaults={
                "Geometry": "Surface",
                "Condition": "Measurement",
            },
            geometry_options=["Surface", "Edge"],
        )
        if metadata is None:
            return

        folder = filedialog.askdirectory(
            title="표준 CSV 저장 폴더 선택"
        )
        if not folder:
            return

        try:
            def save_dataset(
                wavelength,
                data,
                condition,
                role,
                header
            ):
                if wavelength is None or data is None:
                    return

                m = dict(metadata)
                m["Condition"] = condition

                path = os.path.join(
                    folder,
                    build_filename(m)
                )

                with open(
                    path,
                    "w",
                    newline="",
                    encoding="utf-8-sig"
                ) as f:
                    write_metadata(
                        f,
                        m,
                        {
                            "DataRole": role,
                            "Spectrometer": self.SPECTROMETER_MODEL,
                            "Grating_lmm": self.GRATING_LINES_MM,
                            "NominalBandpass_nm": self.APPROX_BANDPASS_NM,
                            "MeasurementRange_nm": (
                                f"{self.MEASUREMENT_MIN_NM:.1f}-"
                                f"{self.MEASUREMENT_MAX_NM:.1f}"
                            ),
                        }
                    )
                    f.write(header + os.linesep)

                    for wl, value in zip(
                        wavelength,
                        data
                    ):
                        f.write(
                            f"{float(wl):.6f},{float(value):.8f}"
                            + os.linesep
                        )

            save_dataset(
                self.dark_wavelength,
                self.dark_spectrum,
                "Dark",
                "Dark",
                "Wavelength_nm,Intensity"
            )

            save_dataset(
                self.ref_wavelength,
                self.ref_spectrum,
                "Reference",
                "Reference",
                "Wavelength_nm,Intensity"
            )

            save_dataset(
                self.sample_wavelength,
                self.sample_spectrum,
                "Sample",
                "Sample",
                "Wavelength_nm,Intensity"
            )

            save_dataset(
                self.absorbance_wavelength,
                self.absorbance,
                "Absorbance",
                "Absorbance",
                "Wavelength_nm,Absorbance"
            )

            self.save_window_csvs(
                folder,
                "Dark",
                self.dark_windows,
                metadata
            )

            self.save_window_csvs(
                folder,
                "Reference",
                self.ref_windows,
                metadata
            )

            self.save_window_csvs(
                folder,
                "Sample",
                self.sample_windows,
                metadata
            )

            messagebox.showinfo(
                "저장 완료",
                f"표준 Absorption CSV 저장 완료: {folder}"
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                str(e)
            )


    def write_csv(
        self,
        path,
        wavelength,
        data
    ):
        with open(
            path,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as f:
            f.write(
                "Wavelength_nm,Value"
                + os.linesep
            )

            for wl, value in zip(
                wavelength,
                data
            ):
                f.write(
                    f"{float(wl):.6f},{float(value):.8f}"
                    + os.linesep
                )


    def on_closing(self):
        if self.measurement_running:
            messagebox.showwarning(
                "측정 중",
                "현재 측정이 진행 중입니다."
            )
            return

        try:
            if self.andor and self.camera_initialized:
                self.andor.ShutDown()
        except Exception:
            pass

        try:
            if self.shamrock and self.spec_initialized:
                close_func = getattr(
                    self.shamrock,
                    "ShamrockClose",
                    None
                )

                if close_func is None:
                    close_func = getattr(
                        self.shamrock,
                        "ATSpectrographClose",
                        None
                    )

                if close_func:
                    close_func()
        except Exception:
            pass

        self.window.destroy()


if __name__ == "__main__":
    root = tk.Tk()

    app = AbsorptionMeasurementVI(
        root
    )

    root.update_idletasks()
    root.mainloop()

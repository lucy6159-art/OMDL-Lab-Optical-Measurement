import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import os
import json
import time
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata
from PIL import Image, ImageTk, ImageDraw

try:
    import PySpin
except ImportError:
    PySpin = None


CAMERA_MODEL = "BFS-U3-122S6C-C"
CAMERA_SERIAL = "25322395"
SENSOR_PIXEL_UM = 3.45
SENSOR_WIDTH = 4096
SENSOR_HEIGHT = 3000
CAL_FILE = Path.home() / "Documents" / "BeamProfiler" / "beam_profiler_calibration.json"
LIVE_STATE_FILE = Path.home() / "Documents" / "OMDL" / "beam_profiler_live.json"


class BeamProfilerFLIR:
    """FLIR Blackfly S beam profiler.

    The program deliberately does not generate synthetic camera data. If PySpin or
    the specified FLIR camera is unavailable, the UI remains usable for calibration
    setup but no fake image is shown.
    """

    def __init__(self, root):
        self.root = root
        self.root.title("🔬 FLIR Beam Profiler")
        self.root.geometry("1500x950")
        self.root.minsize(1200, 760)
        self.root.configure(bg="#ECEFF1")

        self.running = False
        self.freeze = False
        self.camera = None
        self.system = None
        self.cam_list = None
        self.processor = None
        self.camera_ready = False
        self.camera_thread = None
        self.frame_lock = threading.Lock()
        self.raw_frame = None
        self.analysis_frame = None
        self.display_frame = None
        self.last_pixel_format = ""
        self.bayer_pattern = ""
        self.tk_image = None

        self.roi = None  # x0, y0, x1, y1 in displayed corrected-image coordinates
        self.drag_start = None
        self.cal_line = None
        self.cal_drag_start = None
        self.cal_mode = False
        self.display_transform = None  # display x/y scale and image offset
        self.selected_point = None  # x, y in analysis-image pixel coordinates
        self.point_drag_threshold = 4.0

        self.wavelength_var = tk.StringVar(value="532 nm")
        self.tube_lens_var = tk.StringVar(value="50 mm")
        self.channel_var = tk.StringVar(value="Green")
        self.rotation_var = tk.DoubleVar(value=0.0)
        self.auto_rotation_var = tk.BooleanVar(value=False)
        self.exposure_var = tk.StringVar(value="1000")
        self.gain_var = tk.StringVar(value="0")
        self.scale_x_var = tk.StringVar(value="")
        self.scale_y_var = tk.StringVar(value="")
        self.status_var = tk.StringVar(value="Camera disconnected")

        self.metrics = {}
        self.x_profile = None
        self.y_profile = None
        self.profile_x_um = None
        self.profile_y_um = None

        self.calibrations = self.load_calibrations()

        self.build_ui()
        self.apply_calibration_to_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(200, self.connect_camera)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def build_ui(self):
        title = tk.Frame(self.root, bg="#263238", height=50)
        title.pack(fill=tk.X)
        title.pack_propagate(False)
        tk.Label(title, text="🔬 FLIR BEAM PROFILER", fg="white", bg="#263238",
                 font=("Consolas", 16, "bold")).pack(side=tk.LEFT, padx=18, pady=9)
        tk.Label(title, text=f"{CAMERA_MODEL}  |  S/N {CAMERA_SERIAL}", fg="#B0BEC5", bg="#263238",
                 font=("Consolas", 10)).pack(side=tk.RIGHT, padx=18)

        controls = tk.Frame(self.root, bg="#ECEFF1", bd=1, relief=tk.GROOVE)
        controls.pack(fill=tk.X, padx=10, pady=7)

        self.add_combo(controls, "Wavelength", self.wavelength_var, ["355 nm", "532 nm"], 0, self.on_config_change)
        self.add_combo(controls, "Tube lens", self.tube_lens_var, ["50 mm", "100 mm", "200 mm"], 2, self.on_config_change)
        self.add_combo(controls, "Analysis channel", self.channel_var,
                       ["Green", "Red", "Blue", "Raw / mono"], 4, self.on_config_change)

        tk.Label(controls, text="Rotation (°)", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=0, column=6, padx=(10, 2), pady=5)
        tk.Entry(controls, textvariable=self.rotation_var, width=7, justify="center").grid(row=0, column=7, padx=2)
        tk.Checkbutton(controls, text="Auto rotation", variable=self.auto_rotation_var,
                       bg="#ECEFF1", command=self.update_analysis).grid(row=0, column=8, padx=4)

        tk.Label(controls, text="Exposure µs", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=0, column=9, padx=(10, 2))
        tk.Entry(controls, textvariable=self.exposure_var, width=8, justify="center").grid(row=0, column=10, padx=2)
        tk.Label(controls, text="Gain dB", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=0, column=11, padx=(8, 2))
        tk.Entry(controls, textvariable=self.gain_var, width=6, justify="center").grid(row=0, column=12, padx=2)

        self.connect_btn = tk.Button(controls, text="🔌 CONNECT", command=self.connect_camera,
                                     bg="#546E7A", fg="white", font=("맑은 고딕", 9, "bold"))
        self.connect_btn.grid(row=0, column=13, padx=5, pady=5)
        self.live_btn = tk.Button(controls, text="▶ LIVE", command=self.start_live,
                                  bg="#2E7D32", fg="white", font=("맑은 고딕", 9, "bold"))
        self.live_btn.grid(row=0, column=14, padx=3, pady=5)
        self.freeze_btn = tk.Button(controls, text="⏸ FREEZE", command=self.freeze_frame,
                                    bg="#C62828", fg="white", font=("맑은 고딕", 9, "bold"))
        self.freeze_btn.grid(row=0, column=15, padx=3, pady=5)

        row2 = tk.Frame(self.root, bg="#ECEFF1")
        row2.pack(fill=tk.X, padx=10, pady=(0, 6))
        tk.Label(row2, text="Calibration:", bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).pack(side=tk.LEFT, padx=(4, 5))
        tk.Label(row2, text="X µm/px", bg="#ECEFF1").pack(side=tk.LEFT)
        tk.Entry(row2, textvariable=self.scale_x_var, width=10, justify="center").pack(side=tk.LEFT, padx=2)
        tk.Label(row2, text="Y µm/px", bg="#ECEFF1").pack(side=tk.LEFT, padx=(8, 0))
        tk.Entry(row2, textvariable=self.scale_y_var, width=10, justify="center").pack(side=tk.LEFT, padx=2)
        tk.Button(row2, text="💾 Save calibration", command=self.save_current_calibration).pack(side=tk.LEFT, padx=5)
        tk.Button(row2, text="📏 Line calibration", command=self.start_line_calibration).pack(side=tk.LEFT, padx=2)
        tk.Button(row2, text="🎯 Auto center", command=self.auto_center).pack(side=tk.LEFT, padx=2)
        tk.Button(row2, text="✕ Clear ROI", command=self.clear_roi).pack(side=tk.LEFT, padx=2)
        tk.Button(row2, text="⊙ Clear Point", command=self.clear_point).pack(side=tk.LEFT, padx=2)
        tk.Label(row2, textvariable=self.status_var, bg="#ECEFF1", fg="#37474F",
                 font=("Consolas", 9, "bold")).pack(side=tk.RIGHT, padx=8)

        main = tk.Frame(self.root, bg="#1E1E1E")
        main.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        main.grid_columnconfigure(0, weight=3)
        main.grid_columnconfigure(1, weight=1)
        main.grid_rowconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)

        image_frame = tk.LabelFrame(main, text=" CAMERA IMAGE — drag a rectangle for ROI ",
                                    fg="#00E5FF", bg="#1E1E1E", font=("맑은 고딕", 10, "bold"))
        image_frame.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 5))
        self.canvas = tk.Canvas(image_frame, bg="#0F172A", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.canvas.bind("<ButtonPress-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        self.canvas.bind("<Motion>", self.on_mouse_move)

        metrics = tk.LabelFrame(main, text=" BEAM PARAMETERS ", fg="#69F0AE", bg="#1E1E1E",
                                font=("맑은 고딕", 10, "bold"))
        metrics.grid(row=0, column=1, sticky="nsew", pady=(0, 5))
        self.metric_labels = {}
        names = [
            "Centroid X", "Centroid Y", "Width", "Height",
            "FWHM X", "FWHM Y", "FWHM Area",
            "1/e² X", "1/e² Y", "1/e² Area",
            "Effective Area", "Peak", "Mean", "Integrated",
            "Aspect ratio", "Rotation", "Selected X", "Selected Y", "Selected Intensity"
        ]
        for i, name in enumerate(names):
            tk.Label(metrics, text=name, fg="#B0BEC5", bg="#1E1E1E", anchor="w",
                     font=("Consolas", 9)).grid(row=i, column=0, sticky="w", padx=10, pady=2)
            lbl = tk.Label(metrics, text="—", fg="white", bg="#1E1E1E", anchor="e",
                           font=("Consolas", 9, "bold"))
            lbl.grid(row=i, column=1, sticky="e", padx=10, pady=2)
            self.metric_labels[name] = lbl
        metrics.grid_columnconfigure(1, weight=1)
        tk.Label(metrics, text="Areas: 1/e² ellipse • FWHM ellipse • Effective area",
                 fg="#94A3B8", bg="#1E1E1E", font=("Consolas", 7),
                 justify="left").grid(row=len(names), column=0, columnspan=2, sticky="w", padx=10, pady=(6, 4))

        profile_frame = tk.Frame(main, bg="#1E1E1E")
        profile_frame.grid(row=1, column=1, sticky="nsew")
        profile_frame.grid_rowconfigure(0, weight=1)
        profile_frame.grid_rowconfigure(1, weight=1)
        profile_frame.grid_columnconfigure(0, weight=1)

        self.x_canvas = tk.Canvas(tk.LabelFrame(profile_frame, text=" POINT X PROFILE — Pixel vs Intensity", fg="#CE93D8", bg="#1E1E1E"),
                                  bg="#1E1E1E", highlightthickness=0)
        self.x_canvas.master.grid(row=0, column=0, sticky="nsew", pady=(0, 2))
        self.x_canvas.pack(fill=tk.BOTH, expand=True)
        self.y_canvas = tk.Canvas(tk.LabelFrame(profile_frame, text=" POINT Y PROFILE — Pixel vs Intensity", fg="#80CBC4", bg="#1E1E1E"),
                                  bg="#1E1E1E", highlightthickness=0)
        self.y_canvas.master.grid(row=1, column=0, sticky="nsew", pady=(2, 0))
        self.y_canvas.pack(fill=tk.BOTH, expand=True)

        bottom = tk.Frame(self.root, bg="#ECEFF1")
        bottom.pack(fill=tk.X, padx=10, pady=(0, 8))
        tk.Button(bottom, text="💾 Save Dark CSV",
          command=lambda: self.save_roi_csv("Dark")).pack(side=tk.LEFT, padx=2)
        tk.Button(bottom, text="💾 Save Beam CSV",
          command=lambda: self.save_roi_csv("Laser")).pack(side=tk.LEFT, padx=2)
        tk.Button(bottom, text="🖼 Save image", command=self.save_image).pack(side=tk.LEFT, padx=2)
        tk.Button(bottom, text="📊 Save report CSV", command=self.save_report).pack(side=tk.LEFT, padx=2)
        tk.Button(bottom, text="⚙ Camera settings", command=self.show_camera_info).pack(side=tk.RIGHT, padx=2)

    def add_combo(self, parent, label, var, values, col, command):
        tk.Label(parent, text=label, bg="#ECEFF1", font=("맑은 고딕", 9, "bold")).grid(row=0, column=col, padx=(7, 2), pady=5)
        box = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=11)
        box.grid(row=0, column=col + 1, padx=2, pady=5)
        box.bind("<<ComboboxSelected>>", lambda e: command())

    # ------------------------------------------------------------------
    # Camera
    # ------------------------------------------------------------------
    def connect_camera(self):
        if PySpin is None:
            self.status_var.set("PySpin not installed")
            messagebox.showerror(
                "PySpin not found",
                "FLIR Spinnaker SDK / PySpin이 설치되어 있지 않습니다.\n\n"
                "설치 후 프로그램을 다시 실행하세요.\n"
                "PySpin wheel은 설치된 Spinnaker SDK 버전과 맞아야 합니다."
            )
            return

        self.disconnect_camera(silent=True)
        try:
            self.system = PySpin.System.GetInstance()
            self.cam_list = self.system.GetCameras()
            selected = None
            for i in range(self.cam_list.GetSize()):
                cam = self.cam_list.GetByIndex(i)
                try:
                    cam.Init()
                    serial = str(cam.DeviceSerialNumber.GetValue())
                    model = str(cam.DeviceModelName.GetValue())
                    if serial == CAMERA_SERIAL:
                        selected = cam
                        self.camera = cam
                        self.camera_ready = True
                        self.camera_model = model
                        self.configure_camera()
                        break
                    cam.DeInit()
                except Exception:
                    try:
                        cam.DeInit()
                    except Exception:
                        pass

            if not selected:
                raise RuntimeError(f"S/N {CAMERA_SERIAL} 카메라를 찾지 못했습니다.")

            self.status_var.set(f"🟢 Connected | {self.camera_model} | {CAMERA_SERIAL}")
            self.connect_btn.config(bg="#2E7D32")
        except Exception as e:
            self.camera_ready = False
            self.status_var.set(f"🔴 Camera error: {e}")
            messagebox.showerror("FLIR connection error", str(e))

    def configure_camera(self):
        cam = self.camera
        self.processor = PySpin.ImageProcessor()
        self.processor.SetColorProcessing(PySpin.HQ_LINEAR)

        # Continuous acquisition.
        if hasattr(cam, "AcquisitionMode"):
            cam.AcquisitionMode.SetValue(PySpin.AcquisitionMode_Continuous)

        # Quantitative profiling: disable automatic exposure/gain/gamma/white balance when available.
        self.safe_set_enum(cam, "ExposureAuto", "Off")
        self.safe_set_enum(cam, "GainAuto", "Off")
        self.safe_set_enum(cam, "BalanceWhiteAuto", "Off")
        self.safe_set_bool(cam, "GammaEnable", False)
        self.safe_set_bool(cam, "SharpeningEnable", False)

        # Prefer an unpacked Bayer format for quantitative raw data.
        self.try_set_pixel_format(cam, ["BayerRG8", "BayerGR8", "BayerGB8", "BayerBG8"])
        self.set_exposure_gain()

        try:
            self.bayer_pattern = str(cam.PixelColorFilter.GetCurrentEntry().GetSymbolic())
        except Exception:
            self.bayer_pattern = ""

    def safe_set_enum(self, cam, node_name, value_name):
        try:
            node = getattr(cam, node_name)
            node.SetValue(getattr(PySpin, f"{node_name}_{value_name}"))
        except Exception:
            pass

    def safe_set_bool(self, cam, node_name, value):
        try:
            getattr(cam, node_name).SetValue(value)
        except Exception:
            pass

    def try_set_pixel_format(self, cam, names):
        try:
            node = cam.PixelFormat
            available = []
            for name in names:
                try:
                    entry = node.GetEntryByName(name)
                    if PySpin.IsAvailable(entry) and PySpin.IsReadable(entry):
                        available.append((name, entry.GetValue()))
                except Exception:
                    pass
            if available and PySpin.IsWritable(node):
                node.SetIntValue(available[0][1])
        except Exception:
            pass

    def set_exposure_gain(self):
        if not self.camera_ready:
            return
        try:
            exp = max(10.0, float(self.exposure_var.get()))
            node = self.camera.ExposureTime
            exp = min(exp, float(node.GetMax()))
            node.SetValue(exp)
        except Exception:
            pass
        try:
            gain = max(0.0, float(self.gain_var.get()))
            node = self.camera.Gain
            gain = min(gain, float(node.GetMax()))
            node.SetValue(gain)
        except Exception:
            pass

    def start_live(self):
        if not self.camera_ready:
            self.connect_camera()
        if not self.camera_ready or self.running:
            return
        self.set_exposure_gain()
        self.running = True
        self.freeze = False
        self.live_btn.config(state=tk.DISABLED)
        self.camera_thread = threading.Thread(target=self.acquisition_loop, daemon=True)
        self.camera_thread.start()

    def acquisition_loop(self):
        try:
            self.camera.BeginAcquisition()
            while self.running:
                image = self.camera.GetNextImage(1000)
                try:
                    if image.IsIncomplete():
                        continue
                    arr = np.array(image.GetNDArray(), copy=True)
                    pixel_name = str(image.GetPixelFormatName())
                    with self.frame_lock:
                        self.raw_frame = arr
                        self.last_pixel_format = pixel_name
                        self.bayer_pattern = self.get_bayer_pattern()
                    self.root.after(0, self.refresh_view)
                finally:
                    image.Release()
        except Exception as e:
            self.root.after(0, lambda: self.status_var.set(f"🔴 Acquisition error: {e}"))
        finally:
            try:
                self.camera.EndAcquisition()
            except Exception:
                pass
            self.root.after(0, self.enable_live_button)

    def enable_live_button(self):
        self.live_btn.config(state=tk.NORMAL)

    def freeze_frame(self):
        self.running = False
        self.freeze = True
        self.live_btn.config(state=tk.NORMAL)
        self.update_analysis()

    def get_bayer_pattern(self):
        try:
            return str(self.camera.PixelColorFilter.GetCurrentEntry().GetSymbolic())
        except Exception:
            return ""

    def disconnect_camera(self, silent=False):
        self.running = False
        if self.camera is not None:
            try:
                if self.camera.IsStreaming():
                    self.camera.EndAcquisition()
            except Exception:
                pass
            try:
                self.camera.DeInit()
            except Exception:
                pass
        self.camera = None
        self.camera_ready = False
        if self.cam_list is not None:
            try:
                self.cam_list.Clear()
            except Exception:
                pass
        self.cam_list = None
        if self.system is not None:
            try:
                self.system.ReleaseInstance()
            except Exception:
                pass
        self.system = None
        if not silent:
            self.status_var.set("Camera disconnected")

    # ------------------------------------------------------------------
    # Frame processing
    # ------------------------------------------------------------------
    def on_config_change(self):
        self.apply_calibration_to_ui()
        self.update_analysis()

    def apply_calibration_to_ui(self):
        key = self.cal_key()
        data = self.calibrations.get(key, {})
        self.scale_x_var.set("" if data.get("scale_x") is None else f"{data['scale_x']:.8g}")
        self.scale_y_var.set("" if data.get("scale_y") is None else f"{data['scale_y']:.8g}")
        if data.get("rotation") is not None:
            self.rotation_var.set(float(data["rotation"]))

    def cal_key(self):
        return f"{self.wavelength_var.get()} | {self.tube_lens_var.get()}"

    def extract_analysis_channel(self, arr):
        if arr.ndim == 3:
            # PySpin RGB/BGR arrays.
            ch = self.channel_var.get()
            if ch == "Green":
                return arr[..., 1].astype(np.float32)
            if ch == "Red":
                return arr[..., 0].astype(np.float32)
            if ch == "Blue":
                return arr[..., 2].astype(np.float32)
            return np.mean(arr.astype(np.float32), axis=2)

        arr = arr.astype(np.float32)
        ch = self.channel_var.get()
        pattern = self.bayer_pattern.upper().replace("BAYER", "")
        if ch == "Raw / mono" or not pattern:
            return arr
        if len(pattern) < 4:
            return arr

        # For a Bayer mosaic, use same-color samples and 2x2 averaging.
        masks = {
            "Red": np.zeros((2, 2), dtype=bool),
            "Green": np.zeros((2, 2), dtype=bool),
            "Blue": np.zeros((2, 2), dtype=bool),
        }
        tile = pattern[:4]
        for idx, color in enumerate(tile):
            masks["Red" if color == "R" else "Green" if color == "G" else "Blue"][idx // 2, idx % 2] = True
        mask = masks.get(ch, masks["Green"])
        sub = arr.copy()
        # Keep only the selected CFA positions, then nearest/average reconstruction.
        out = np.zeros_like(arr, dtype=np.float32)
        for dy in range(2):
            for dx in range(2):
                if mask[dy, dx]:
                    out[dy::2, dx::2] = arr[dy::2, dx::2]
        # 2x2 block averaging gives one value per sensor block.
        if ch == "Green":
            g1 = arr[0::2, 0::2] if mask[0, 0] else None
            # Generic interpolation through four shifted arrays.
        return self.bayer_to_channel(arr, tile, ch)

    def bayer_to_channel(self, arr, tile, channel):
        h, w = arr.shape
        out = np.zeros_like(arr, dtype=np.float32)
        count = np.zeros_like(arr, dtype=np.float32)
        for y in range(2):
            for x in range(2):
                c = tile[y * 2 + x]
                if (channel == "Green" and c == "G") or (channel == c == "R") or (channel == c == "B"):
                    out[y::2, x::2] = arr[y::2, x::2]
                    count[y::2, x::2] = 1.0
        # Fill missing pixels using simple nearest-neighbor expansion from same-color samples.
        # This is intentionally conservative; no synthetic intensity is introduced beyond nearest samples.
        ys, xs = np.where(count > 0)
        if len(xs) == 0:
            return arr
        # For speed, use 2x2 nearest repeat for each sample grid.
        sampled = np.zeros_like(out)
        for y in range(2):
            for x in range(2):
                c = tile[y * 2 + x]
                if (channel == "Green" and c == "G") or (channel == c == "R") or (channel == c == "B"):
                    block = arr[y::2, x::2]
                    sampled[y::2, x::2] += block
        if channel == "Green":
            # Two green sites exist in standard Bayer tiles; average where both are mapped.
            green_sites = sum(1 for c in tile if c == "G")
            if green_sites == 2:
                a = arr[0::2, 0::2]
                b = arr[1::2, 1::2]
                # This assignment is only valid for RGGB/BGGR; handle all patterns by coordinate loop below.
                sampled = np.zeros_like(arr)
                cnt = np.zeros_like(arr)
                for y in range(2):
                    for x in range(2):
                        if tile[y * 2 + x] == "G":
                            sampled[y::2, x::2] += arr[y::2, x::2]
                            cnt[y::2, x::2] += 1
                # Downsample to a 2x2-cell representation then resize via nearest for a stable profile.
                return self.fill_cfa_nearest(sampled, cnt)
        return self.fill_cfa_nearest(sampled, (sampled != 0).astype(np.float32))

    @staticmethod
    def fill_cfa_nearest(values, counts):
        # Fill zero pixels from the nearest nonzero CFA sample using row/column nearest interpolation.
        # np.interp is fast and deterministic.
        out = values.copy()
        h, w = out.shape
        for y in range(h):
            valid = counts[y] > 0
            if np.any(valid):
                x = np.arange(w)
                out[y] = np.interp(x, x[valid], out[y, valid])
        for x in range(w):
            valid = counts[:, x] > 0
            if np.any(valid):
                y = np.arange(h)
                out[:, x] = np.interp(y, y[valid], out[valid, x])
        return out

    def rotate_array(self, arr, angle):
        if abs(angle) < 1e-6:
            return arr
        # PIL's F mode preserves floating-point values and avoids a scipy dependency.
        img = Image.fromarray(arr.astype(np.float32), mode="F")
        rot = img.rotate(float(angle), resample=Image.Resampling.BILINEAR, expand=False)
        return np.asarray(rot, dtype=np.float32)

    def prepare_analysis_frame(self):
        with self.frame_lock:
            if self.raw_frame is None:
                return None
            arr = self.raw_frame.copy()
        data = self.extract_analysis_channel(arr)
        angle = float(self.rotation_var.get())
        if self.auto_rotation_var.get():
            angle = self.estimate_beam_rotation(data)
            self.rotation_var.set(round(angle, 3))
        return self.rotate_array(data, angle)

    def estimate_beam_rotation(self, data):
        # Principal-axis estimate from intensity-weighted second moments.
        bg = np.percentile(data, 10)
        w = np.clip(data - bg, 0, None)
        if np.sum(w) <= 0:
            return 0.0
        yy, xx = np.indices(data.shape)
        sx = np.sum(w * xx)
        sy = np.sum(w * yy)
        cx = sx / np.sum(w)
        cy = sy / np.sum(w)
        dx = xx - cx
        dy = yy - cy
        cxx = np.sum(w * dx * dx) / np.sum(w)
        cyy = np.sum(w * dy * dy) / np.sum(w)
        cxy = np.sum(w * dx * dy) / np.sum(w)
        theta = 0.5 * np.degrees(np.arctan2(2 * cxy, cxx - cyy))
        # Rotating the image by -theta aligns the major axis to X.
        return -float(theta)

    def refresh_view(self):
        if self.raw_frame is None:
            return
        try:
            data = self.prepare_analysis_frame()
            if data is None:
                return
            self.analysis_frame = data
            self.render_camera(data)
            self.update_metrics(data)
        except Exception as e:
            self.status_var.set(f"Frame processing error: {e}")

    def render_camera(self, data):
        h, w = data.shape
        # Downsample only for GUI display. Analysis remains full resolution.
        max_w = max(300, self.canvas.winfo_width() - 10)
        max_h = max(250, self.canvas.winfo_height() - 10)
        scale = min(max_w / w, max_h / h, 1.0)
        disp_w = max(1, int(w * scale))
        disp_h = max(1, int(h * scale))
        norm = self.normalize_for_display(data)
        img = Image.fromarray(norm, mode="L").resize((disp_w, disp_h), Image.Resampling.BILINEAR).convert("RGB")
        draw = ImageDraw.Draw(img)
        if self.roi:
            x0, y0, x1, y1 = self.roi
            draw.rectangle((x0 * scale, y0 * scale, x1 * scale, y1 * scale), outline=(0, 255, 255), width=2)
        if self.cal_line:
            x0, y0, x1, y1 = self.cal_line
            draw.line((x0 * scale, y0 * scale, x1 * scale, y1 * scale), fill=(255, 220, 0), width=2)
        if self.selected_point:
            px, py = self.selected_point
            sxp, syp = px * scale, py * scale
            r = 6
            draw.line((sxp, 0, sxp, disp_h), fill=(255, 80, 80), width=1)
            draw.line((0, syp, disp_w, syp), fill=(255, 80, 80), width=1)
            draw.ellipse((sxp-r, syp-r, sxp+r, syp+r), outline=(255, 255, 0), width=2)
        self.tk_image = ImageTk.PhotoImage(img)
        self.canvas.delete("all")
        self.canvas.create_image(max_w // 2, max_h // 2, image=self.tk_image, anchor=tk.CENTER)
        self.display_transform = {"scale": scale, "w": disp_w, "h": disp_h,
                                  "offset_x": max_w // 2 - disp_w / 2,
                                  "offset_y": max_h // 2 - disp_h / 2}

    @staticmethod
    def normalize_for_display(data):
        lo = np.percentile(data, 1)
        hi = np.percentile(data, 99.8)
        if hi <= lo:
            hi = lo + 1.0
        x = np.clip((data - lo) / (hi - lo), 0, 1)
        return (x * 255).astype(np.uint8)

    # ------------------------------------------------------------------
    # ROI and calibration mouse interaction
    # ------------------------------------------------------------------
    def canvas_to_image(self, event):
        if not self.display_transform or self.analysis_frame is None:
            return None
        t = self.display_transform
        x = (event.x - t["offset_x"]) / t["scale"]
        y = (event.y - t["offset_y"]) / t["scale"]
        h, w = self.analysis_frame.shape
        if x < 0 or y < 0 or x >= w or y >= h:
            return None
        return float(x), float(y)

    def on_mouse_down(self, event):
        p = self.canvas_to_image(event)
        if p is None:
            return
        if self.cal_mode:
            self.cal_drag_start = p
            self.cal_line = (p[0], p[1], p[0], p[1])
        else:
            # A simple click selects one pixel/point; dragging creates an ROI.
            self.drag_start = p
        self.render_camera(self.analysis_frame)

    def on_mouse_drag(self, event):
        p = self.canvas_to_image(event)
        if p is None:
            return
        if self.cal_mode and self.cal_drag_start:
            x0, y0 = self.cal_drag_start
            self.cal_line = (x0, y0, p[0], p[1])
        elif self.drag_start:
            x0, y0 = self.drag_start
            dx = abs(p[0] - x0)
            dy = abs(p[1] - y0)
            if dx >= self.point_drag_threshold or dy >= self.point_drag_threshold:
                self.roi = (min(x0, p[0]), min(y0, p[1]), max(x0, p[0]), max(y0, p[1]))
        self.render_camera(self.analysis_frame)

    def on_mouse_up(self, event):
        p = self.canvas_to_image(event)
        if p is None:
            return
        if self.cal_mode and self.cal_drag_start:
            x0, y0 = self.cal_drag_start
            self.cal_line = (x0, y0, p[0], p[1])
            self.cal_mode = False
            self.cal_drag_start = None
            self.finish_line_calibration()
            return

        if not self.drag_start:
            return

        x0, y0 = self.drag_start
        dx = abs(p[0] - x0)
        dy = abs(p[1] - y0)
        self.drag_start = None

        if dx < self.point_drag_threshold and dy < self.point_drag_threshold:
            # Single-click point selection. Crosshair follows this point.
            self.selected_point = p
            self.update_analysis()
            return

        self.roi = (min(x0, p[0]), min(y0, p[1]), max(x0, p[0]), max(y0, p[1]))
        self.update_analysis()

    def on_mouse_move(self, event):
        p = self.canvas_to_image(event)
        if p is not None and self.scale_x_var.get():
            try:
                sx = float(self.scale_x_var.get())
                sy = float(self.scale_y_var.get())
                selected = ""
                if self.selected_point:
                    selected = f" | Selected=({self.selected_point[0]:.0f}, {self.selected_point[1]:.0f}) px"
                self.status_var.set(f"Cursor: X={p[0]*sx:.1f} µm, Y={p[1]*sy:.1f} µm{selected}")
            except Exception:
                pass

    def clear_roi(self):
        self.roi = None
        self.update_analysis()

    def clear_point(self):
        self.selected_point = None
        self.update_analysis()

    def auto_center(self):
        if self.analysis_frame is None:
            return
        data = self.analysis_frame
        bg = np.percentile(data, 10)
        w = np.clip(data - bg, 0, None)
        if np.sum(w) <= 0:
            return
        yy, xx = np.indices(data.shape)
        cx = np.sum(w * xx) / np.sum(w)
        cy = np.sum(w * yy) / np.sum(w)
        h, wid = data.shape
        rw, rh = wid * 0.5, h * 0.5
        self.roi = (max(0, cx-rw/2), max(0, cy-rh/2), min(wid, cx+rw/2), min(h, cy+rh/2))
        self.update_analysis()

    def start_line_calibration(self):
        if self.analysis_frame is None:
            messagebox.showinfo("Calibration", "먼저 LIVE로 카메라 영상을 받은 뒤 Freeze하세요.")
            return
        self.cal_mode = True
        self.cal_line = None
        self.status_var.set("📏 이미지에서 알려진 길이를 드래그하세요")

    def finish_line_calibration(self):
        if not self.cal_line:
            return
        x0, y0, x1, y1 = self.cal_line
        px = float(np.hypot(x1-x0, y1-y0))
        if px < 1:
            return
        known = tk.simpledialog.askfloat("Line calibration", "드래그한 선의 실제 길이 (µm):", minvalue=0.0001)
        if known is None:
            self.cal_line = None
            return
        scale = known / px
        self.scale_x_var.set(f"{scale:.8g}")
        self.scale_y_var.set(f"{scale:.8g}")
        self.save_current_calibration(show_message=True)
        self.update_analysis()

    # ------------------------------------------------------------------
    # Beam analysis
    # ------------------------------------------------------------------
    def update_analysis(self):
        if self.analysis_frame is None and self.raw_frame is not None:
            self.analysis_frame = self.prepare_analysis_frame()
        data = self.analysis_frame
        if data is None:
            return

        if self.roi:
            x0, y0, x1, y1 = [int(round(v)) for v in self.roi]
            x0 = max(0, min(data.shape[1]-1, x0))
            x1 = max(x0+1, min(data.shape[1], x1))
            y0 = max(0, min(data.shape[0]-1, y0))
            y1 = max(y0+1, min(data.shape[0], y1))
            roi = data[y0:y1, x0:x1]
            ox, oy = x0, y0
        else:
            roi = data
            ox, oy = 0, 0

        if roi.size == 0:
            return

        # Background-subtracted intensity for beam-shape metrics.
        bg = float(np.percentile(roi, 10))
        signal = np.clip(roi - bg, 0, None)
        total = float(np.sum(signal))
        sum_sq = float(np.sum(signal ** 2))
        if total <= 0 or sum_sq <= 0:
            return

        yy, xx = np.indices(roi.shape)
        cx_local = float(np.sum(signal * xx) / total)
        cy_local = float(np.sum(signal * yy) / total)
        cx = cx_local + ox
        cy = cy_local + oy

        peak = float(np.max(roi))
        mean = float(np.mean(roi))

        sx = self.get_scale(self.scale_x_var)
        sy = self.get_scale(self.scale_y_var)
        fov_x = roi.shape[1] * sx if sx else None
        fov_y = roi.shape[0] * sy if sy else None

        # Beam-width profiles are taken through the intensity centroid.
        beam_row = int(np.clip(round(cy_local), 0, roi.shape[0]-1))
        beam_col = int(np.clip(round(cx_local), 0, roi.shape[1]-1))
        beam_xp = signal[beam_row, :].copy()
        beam_yp = signal[:, beam_col].copy()

        fwhm_x_px = self.fwhm(beam_xp)
        fwhm_y_px = self.fwhm(beam_yp)
        e2_x_px = self.threshold_width(beam_xp, np.max(beam_xp) * np.exp(-2))
        e2_y_px = self.threshold_width(beam_yp, np.max(beam_yp) * np.exp(-2))

        # Point profiles: a user click selects the exact row/column to inspect.
        if self.selected_point:
            point_x, point_y = self.selected_point
            point_x_local = int(round(point_x - ox))
            point_y_local = int(round(point_y - oy))
            point_x_local = max(0, min(roi.shape[1]-1, point_x_local))
            point_y_local = max(0, min(roi.shape[0]-1, point_y_local))
            point_xp = signal[point_y_local, :].copy()
            point_yp = signal[:, point_x_local].copy()
            selected_intensity = float(roi[point_y_local, point_x_local])
            profile_center_x = point_x - ox
            profile_center_y = point_y - oy
        else:
            point_x, point_y = cx, cy
            point_xp = beam_xp
            point_yp = beam_yp
            point_ix = int(np.clip(round(cx_local), 0, roi.shape[1]-1))
            point_iy = int(np.clip(round(cy_local), 0, roi.shape[0]-1))
            selected_intensity = float(roi[point_iy, point_ix])
            profile_center_x = cx_local
            profile_center_y = cy_local

        self.x_profile = point_xp
        self.y_profile = point_yp
        self.profile_x_um = (np.arange(len(point_xp)) - profile_center_x) * sx if sx else np.arange(len(point_xp))
        self.profile_y_um = (np.arange(len(point_yp)) - profile_center_y) * sy if sy else np.arange(len(point_yp))

        fwhm_x = fwhm_x_px * sx if sx else fwhm_x_px
        fwhm_y = fwhm_y_px * sy if sy else fwhm_y_px
        e2x = e2_x_px * sx if sx else e2_x_px
        e2y = e2_y_px * sy if sy else e2_y_px

        fwhm_area_um2 = None
        e2_area_um2 = None
        effective_area_um2 = None

        if fwhm_x is not None and fwhm_y is not None and fwhm_x > 0 and fwhm_y > 0:
            fwhm_area_um2 = (np.pi / 4.0) * fwhm_x * fwhm_y
        if e2x is not None and e2y is not None and e2x > 0 and e2y > 0:
            e2_area_um2 = (np.pi / 4.0) * e2x * e2y
        if sx and sy and sx > 0 and sy > 0:
            pixel_area_um2 = sx * sy
            effective_area_um2 = (total ** 2 / sum_sq) * pixel_area_um2

        aspect = (e2_x_px / e2_y_px) if e2_y_px > 0 else None

        self.metrics = {
            "Centroid X": cx * sx if sx else cx,
            "Centroid Y": cy * sy if sy else cy,
            "Width": fov_x,
            "Height": fov_y,
            "FWHM X": fwhm_x,
            "FWHM Y": fwhm_y,
            "FWHM Area": fwhm_area_um2,
            "1/e² X": e2x,
            "1/e² Y": e2y,
            "1/e² Area": e2_area_um2,
            "Effective Area": effective_area_um2,
            "Peak": peak,
            "Mean": mean,
            "Integrated": total,
            "Aspect ratio": aspect,
            "Rotation": float(self.rotation_var.get()),
            "Selected X": point_x * sx if sx else point_x,
            "Selected Y": point_y * sy if sy else point_y,
            "Selected Intensity": selected_intensity,
        }

        self.update_metric_labels()
        self.publish_live_state(e2_area_um2, fwhm_area_um2, effective_area_um2)

        # The requested point graphs are explicitly Pixel vs Intensity.
        self.draw_profile(self.x_canvas, np.arange(len(point_xp)), point_xp, "Pixel X")
        self.draw_profile(self.y_canvas, np.arange(len(point_yp)), point_yp, "Pixel Y")
        self.render_camera(data)

    def publish_live_state(self, area_1e2_um2, fwhm_area_um2, effective_area_um2):
        """Publish calibrated beam areas for the PL/ASE program.

        PL/ASE can later choose the area definition appropriate for the experiment.
        All three are published instead of silently selecting one.
        """
        try:
            LIVE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "timestamp": time.time(),
                "wavelength_nm": self.wavelength_var.get(),
                "tube_lens": self.tube_lens_var.get(),
                "scale_x_um_px": self.get_scale(self.scale_x_var),
                "scale_y_um_px": self.get_scale(self.scale_y_var),
                "e2_x_um": self.metrics.get("1/e² X"),
                "e2_y_um": self.metrics.get("1/e² Y"),
                "area_1e2_um2": area_1e2_um2,
                "fwhm_x_um": self.metrics.get("FWHM X"),
                "fwhm_y_um": self.metrics.get("FWHM Y"),
                "area_fwhm_um2": fwhm_area_um2,
                "area_effective_um2": effective_area_um2,
            }
            tmp = LIVE_STATE_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
            tmp.replace(LIVE_STATE_FILE)
        except Exception:
            pass

    @staticmethod
    def get_scale(var):
        try:
            v = float(var.get())
            return v if v > 0 else None
        except Exception:
            return None

    @staticmethod
    def fwhm(profile):
        if len(profile) < 2 or np.max(profile) <= 0:
            return 0.0
        half = np.max(profile) * 0.5
        idx = np.where(profile >= half)[0]
        if len(idx) < 2:
            return 0.0
        return float(idx[-1] - idx[0])

    @staticmethod
    def threshold_width(profile, threshold):
        idx = np.where(profile >= threshold)[0]
        if len(idx) < 2:
            return 0.0
        return float(idx[-1] - idx[0])

    def update_metric_labels(self):
        units_xy = " µm" if self.get_scale(self.scale_x_var) else " px"
        for k, lbl in self.metric_labels.items():
            v = self.metrics.get(k)
            if v is None:
                txt = "—"
            elif k in ["Centroid X", "FWHM X", "1/e² X", "Width"]:
                txt = f"{v:.3f}{units_xy}"
            elif k in ["Centroid Y", "FWHM Y", "1/e² Y", "Height"]:
                txt = f"{v:.3f}{(' µm' if self.get_scale(self.scale_y_var) else ' px')}"
            elif k in ["1/e² Area", "FWHM Area", "Effective Area"]:
                txt = f"{v:.4g} µm²"
            elif k == "Rotation":
                txt = f"{v:.3f}°"
            elif k == "Aspect ratio":
                txt = f"{v:.3f}"
            elif k in ["Selected X", "Selected Y"]:
                txt = f"{v:.3f}{units_xy}"
            else:
                txt = f"{v:.4g}"
            lbl.config(text=txt)

    def draw_profile(self, canvas, x, y, xlabel):
        canvas.delete("all")
        W = canvas.winfo_width(); H = canvas.winfo_height()
        if W < 50 or H < 50 or y is None or len(y) < 2:
            return
        pad_l, pad_r, pad_t, pad_b = 45, 10, 10, 28
        gw, gh = W-pad_l-pad_r, H-pad_t-pad_b
        ymin, ymax = 0, max(float(np.max(y))*1.08, 1)
        xmin, xmax = float(x[0]), float(x[-1])
        if xmax == xmin: xmax = xmin + 1
        pts = []
        for i, val in enumerate(y):
            px = pad_l + (float(x[i])-xmin)/(xmax-xmin)*gw
            py = H-pad_b - float(val)/ymax*gh
            pts.append((px, py))
        for a, b in zip(pts[:-1], pts[1:]):
            canvas.create_line(a[0], a[1], b[0], b[1], fill="#80CBC4", width=1.4)
        canvas.create_text(pad_l + 4, pad_t + 4, text="selected-point line", fill="#CBD5E1", anchor="nw", font=("Consolas", 7))
        canvas.create_line(pad_l, H-pad_b, W-pad_r, H-pad_b, fill="#64748B")
        canvas.create_line(pad_l, pad_t, pad_l, H-pad_b, fill="#64748B")
        canvas.create_text(W//2, H-10, text=xlabel, fill="white", font=("맑은 고딕", 8, "bold"))
        canvas.create_text(8, pad_t+5, text=f"{ymax:.3g}", fill="#94A3B8", anchor="w", font=("Consolas", 7))

    # ------------------------------------------------------------------
    # Calibration persistence
    # ------------------------------------------------------------------
    def load_calibrations(self):
        try:
            if CAL_FILE.exists():
                return json.loads(CAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
        return {}

    def save_current_calibration(self, show_message=False):
        try:
            sx = float(self.scale_x_var.get()); sy = float(self.scale_y_var.get())
        except ValueError:
            messagebox.showerror("Calibration", "X/Y scale을 숫자로 입력하세요.")
            return
        key = self.cal_key()
        self.calibrations[key] = {"scale_x": sx, "scale_y": sy, "rotation": float(self.rotation_var.get())}
        try:
            CAL_FILE.parent.mkdir(parents=True, exist_ok=True)
            CAL_FILE.write_text(json.dumps(self.calibrations, indent=2, ensure_ascii=False), encoding="utf-8")
            if show_message:
                messagebox.showinfo("Calibration", f"저장됨: {key}\nX={sx:.6g} µm/px\nY={sy:.6g} µm/px")
        except Exception as e:
            messagebox.showerror("Calibration", f"저장 실패: {e}")

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def save_roi_csv(self, image_type="Laser"):
        if self.analysis_frame is None:
            return

        metadata = prompt_metadata(
            self.root,
            "Beam",
            defaults={
                "Geometry": "Surface",
                "Condition": self.wavelength_var.get(),
            },
            geometry_options=["Surface", "Edge"],
        )

        if metadata is None:
            return

        metadata["Condition"] = metadata.get("Condition") or self.wavelength_var.get()

        path = filedialog.asksaveasfilename(
            initialdir=str(Path.home() / "Desktop"),
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")]
        )

        if not path:
            return

        data = self.analysis_frame

        if self.roi:
            x0, y0, x1, y1 = [
                int(round(v))
                for v in self.roi
            ]
            roi = data[
                max(0, y0):min(data.shape[0], y1),
                max(0, x0):min(data.shape[1], x1)
            ]
            ox, oy = max(0, x0), max(0, y0)
        else:
            roi = data
            ox, oy = 0, 0

        sx = self.get_scale(self.scale_x_var)
        sy = self.get_scale(self.scale_y_var)

        xs = (
            (np.arange(roi.shape[1]) + ox) * sx
            if sx
            else np.arange(roi.shape[1]) + ox
        )
        ys = (
            (np.arange(roi.shape[0]) + oy) * sy
            if sy
            else np.arange(roi.shape[0]) + oy
        )

        try:
            with open(
                path,
                "w",
                encoding="utf-8-sig",
                newline=""
            ) as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": "Beam2D",
                        "ImageType": image_type,
                        "Camera": CAMERA_MODEL,
                        "CameraSerial": CAMERA_SERIAL,
                        "PixelFormat": self.last_pixel_format,
                        "BayerPattern": self.bayer_pattern,
                        "ScaleX_um_per_px": self.scale_x_var.get(),
                        "ScaleY_um_per_px": self.scale_y_var.get(),
                        "Rotation_deg": self.rotation_var.get(),
                        "Rotation": self.rotation_var.get(),
                        "Wavelength": self.wavelength_var.get(),
                        "TubeLens": self.tube_lens_var.get(),
                    }
                )

                f.write(
                    "Y_um,X_um,Intensity"
                    + os.linesep
                )

                for j, y in enumerate(ys):
                    for i, x in enumerate(xs):
                        f.write(
                            f"{y:.8g},{x:.8g},{roi[j, i]:.8g}"
                            + os.linesep
                        )

            messagebox.showinfo(
                "Saved",
                f"표준 Beam CSV 저장 완료: {path}"
            )

        except Exception as e:
            messagebox.showerror(
                "Beam CSV 저장 오류",
                str(e)
            )


    def save_image(self):
        if self.analysis_frame is None:
            return
        path = filedialog.asksaveasfilename(initialdir=str(Path.home()/"Desktop"),
                                            initialfile="Beam_Profile.png", defaultextension=".png",
                                            filetypes=[("PNG", "*.png"), ("TIFF", "*.tif")])
        if not path:
            return
        arr = self.normalize_for_display(self.analysis_frame)
        Image.fromarray(arr).save(path)
        messagebox.showinfo("Saved", "현재 보정된 beam image를 저장했습니다.")

    def save_report(self):
        if not self.metrics:
            return

        metadata = prompt_metadata(
            self.root,
            "Beam",
            defaults={
                "Geometry": "Surface",
                "Condition": self.wavelength_var.get() + "_Report",
            },
            geometry_options=["Surface", "Edge"],
        )

        if metadata is None:
            return

        metadata["Condition"] = (
            metadata.get("Condition")
            or self.wavelength_var.get() + "_Report"
        )

        path = filedialog.asksaveasfilename(
            initialdir=str(Path.home() / "Desktop"),
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")]
        )

        if not path:
            return

        try:
            with open(
                path,
                "w",
                encoding="utf-8-sig"
            ) as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": "Report",
                        "Camera": CAMERA_MODEL,
                        "CameraSerial": CAMERA_SERIAL,
                        "PixelFormat": self.last_pixel_format,
                        "BayerPattern": self.bayer_pattern,
                        "ScaleX_um_per_px": self.scale_x_var.get(),
                        "ScaleY_um_per_px": self.scale_y_var.get(),
                        "Rotation_deg": self.rotation_var.get(),
                        "Rotation": self.rotation_var.get(),
                        "Wavelength": self.wavelength_var.get(),
                        "TubeLens": self.tube_lens_var.get(),
                    }
                )

                f.write(
                    "Parameter,Value"
                    + os.linesep
                )

                for key, value in self.metrics.items():
                    f.write(
                        f"{key},{value}"
                        + os.linesep
                    )

            messagebox.showinfo(
                "Saved",
                f"표준 Beam Report CSV 저장 완료: {path}"
            )

        except Exception as e:
            messagebox.showerror(
                "Beam Report 저장 오류",
                str(e)
            )


    def show_camera_info(self):
        if not self.camera_ready:
            messagebox.showinfo("Camera", "카메라가 연결되어 있지 않습니다.")
            return
        try:
            model = str(self.camera.DeviceModelName.GetValue())
            serial = str(self.camera.DeviceSerialNumber.GetValue())
            pix = str(self.camera.PixelFormat.GetCurrentEntry().GetSymbolic())
            text = (f"Model: {model}\nSerial: {serial}\n"
                    f"Pixel format: {pix}\nBayer: {self.bayer_pattern}\n"
                    f"Sensor pixel pitch: {SENSOR_PIXEL_UM} µm\n"
                    f"Nominal sensor: {SENSOR_WIDTH} × {SENSOR_HEIGHT}\n\n"
                    "Auto exposure/gain/gamma/white balance are disabled where supported.")
            messagebox.showinfo("Camera information", text)
        except Exception as e:
            messagebox.showerror("Camera information", str(e))

    def on_close(self):
        self.disconnect_camera(silent=True)
        self.root.destroy()


if __name__ == "__main__":
    # simpledialog is imported lazily because it is only needed for calibration.
    import tkinter.simpledialog
    root = tk.Tk()
    app = BeamProfilerFLIR(root)
    root.mainloop()

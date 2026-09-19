import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import ctypes, os, time, json, tkinter as tk, threading
from tkinter import messagebox, filedialog, ttk
from pathlib import Path
import numpy as np
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata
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
        self.open_motor_tab_on_start = "--motor" in sys.argv
        self.build_ui(); self.draw_empty_chart(); self.window.protocol('WM_DELETE_WINDOW',self.on_closing)
        if self.open_motor_tab_on_start:
            self.window.after_idle(lambda: self.main_notebook.select(self.motor_tab))
        self.window.after(150,self.initialize_all_hardware)

    def build_ui(self):
        top = tk.Frame(
            self.window,
            bg="#37474F",
            height=48
        )
        top.pack(fill=tk.X)
        top.pack_propagate(False)

        tk.Label(
            top,
            text="🔬 OMDL  PL / ASE ACQUISITION",
            fg="white",
            bg="#37474F",
            font=("Consolas", 15, "bold")
        ).pack(
            side=tk.LEFT,
            padx=16,
            pady=10
        )

        tk.Label(
            top,
            text="Andor CCD  •  Shamrock  •  SC10  •  Power Meter  •  Motor Scan",
            fg="#CFD8DC",
            bg="#37474F",
            font=("맑은 고딕", 9)
        ).pack(
            side=tk.RIGHT,
            padx=16
        )

        main = tk.Frame(
            self.window,
            bg="#ECEFF1"
        )
        main.pack(
            fill=tk.BOTH,
            expand=True,
            padx=8,
            pady=8
        )

        # ------------------------------------
        # Left: common hardware / acquisition
        # ------------------------------------
        self.left = tk.Frame(
            main,
            width=325,
            bg="white",
            bd=1,
            relief=tk.RIDGE
        )
        self.left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=(0, 8)
        )
        self.left.pack_propagate(False)

        hw = tk.LabelFrame(
            self.left,
            text=" 1. HARDWARE CONNECTION ",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        hw.pack(
            fill=tk.X,
            padx=10,
            pady=(10, 5)
        )

        self.hw_buttons = {}

        for i, (label, key, cmd) in enumerate([
            ("Andor CCD", "ccd", self.connect_ccd),
            ("Shamrock", "spec", self.connect_shamrock),
            ("SC10 Shutter", "shutter", self.connect_shutter),
            ("Power Meter", "pm", self.connect_powermeter),
        ]):
            tk.Label(
                hw,
                text=label,
                bg="white",
                font=("Consolas", 9, "bold")
            ).grid(
                row=i,
                column=0,
                sticky="w",
                padx=8,
                pady=4
            )

            button = tk.Button(
                hw,
                text="WAIT",
                width=12,
                font=("맑은 고딕", 8, "bold"),
                command=cmd
            )
            button.grid(
                row=i,
                column=1,
                padx=5,
                pady=4
            )

            self.hw_buttons[key] = button

        tk.Button(
            hw,
            text="🔄 CONNECT ALL",
            bg="#607D8B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.initialize_all_hardware
        ).grid(
            row=4,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=8,
            pady=(5, 8)
        )

        meas = tk.LabelFrame(
            self.left,
            text=" 2. MEASUREMENT ",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        meas.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        tk.Label(
            meas,
            text="Exposure (sec)",
            bg="white",
            font=("Consolas", 9, "bold")
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=8,
            pady=4
        )

        self.exp_entry = tk.Entry(
            meas,
            width=10,
            justify="center"
        )
        self.exp_entry.insert(0, "0.02")
        self.exp_entry.grid(
            row=0,
            column=1,
            padx=4,
            pady=4
        )

        tk.Button(
            meas,
            text="APPLY",
            bg="#607D8B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.apply_ccd_exposure
        ).grid(
            row=0,
            column=2,
            padx=4,
            pady=4
        )

        self.exp_status = tk.Label(
            meas,
            text="Applied: --",
            bg="white",
            fg="#7F8C8D",
            font=("Consolas", 8)
        )
        self.exp_status.grid(
            row=1,
            column=0,
            columnspan=3,
            pady=(0, 5)
        )

        tk.Label(
            meas,
            text="Center wavelength (nm)",
            bg="white",
            font=("Consolas", 9, "bold")
        ).grid(
            row=2,
            column=0,
            sticky="w",
            padx=8,
            pady=4
        )

        self.wave_entry = tk.Entry(
            meas,
            width=10,
            justify="center"
        )
        self.wave_entry.insert(0, "520.0")
        self.wave_entry.grid(
            row=2,
            column=1,
            padx=4,
            pady=4
        )

        tk.Button(
            meas,
            text="SET",
            bg="#607D8B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.set_wavelength
        ).grid(
            row=2,
            column=2,
            padx=4,
            pady=4
        )

        self.wave_status = tk.Label(
            meas,
            text="Spectrometer: --",
            bg="white",
            fg="#7F8C8D",
            font=("Consolas", 8)
        )
        self.wave_status.grid(
            row=3,
            column=0,
            columnspan=3,
            pady=(0, 5)
        )

        tk.Label(
            meas,
            text="Laser rep. rate (Hz)",
            bg="white",
            font=("맑은 고딕", 9, "bold")
        ).grid(
            row=4,
            column=0,
            sticky="w",
            padx=8,
            pady=4
        )

        self.rep_entry = tk.Entry(
            meas,
            width=10,
            justify="center"
        )
        self.rep_entry.insert(0, "1000")
        self.rep_entry.grid(
            row=4,
            column=1,
            padx=4,
            pady=4
        )

        tk.Label(
            meas,
            text="Energy density = P / f / A",
            bg="white",
            fg="#546E7A",
            font=("맑은 고딕", 8)
        ).grid(
            row=5,
            column=0,
            columnspan=3,
            pady=(0, 5)
        )

        sh = tk.LabelFrame(
            self.left,
            text=" 3. SC10 + LIVE MEASUREMENT ",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        sh.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        tk.Label(
            sh,
            text="COM Port",
            bg="white",
            font=("Consolas", 9, "bold")
        ).grid(
            row=0,
            column=0,
            padx=8,
            pady=5,
            sticky="w"
        )

        self.com_var = tk.StringVar(value="COM6")
        self.com_combo = ttk.Combobox(
            sh,
            textvariable=self.com_var,
            width=11,
            state="normal"
        )
        self.com_combo.grid(
            row=0,
            column=1,
            padx=3,
            pady=5
        )

        tk.Button(
            sh,
            text="↻",
            width=3,
            bg="#607D8B",
            fg="white",
            command=self.refresh_com_ports
        ).grid(
            row=0,
            column=2,
            padx=3,
            pady=5
        )

        self.on_btn = tk.Button(
            sh,
            text="🟢 SHUTTER OPEN",
            width=14,
            height=2,
            font=("맑은 고딕", 9, "bold"),
            command=self.shutter_on
        )
        self.on_btn.grid(
            row=1,
            column=0,
            columnspan=2,
            padx=6,
            pady=5
        )

        self.off_btn = tk.Button(
            sh,
            text="🔴 SHUTTER CLOSE",
            width=14,
            height=2,
            font=("맑은 고딕", 9, "bold"),
            command=self.shutter_off
        )
        self.off_btn.grid(
            row=1,
            column=2,
            padx=6,
            pady=5
        )

        scale = tk.LabelFrame(
            self.left,
            text=" 4. GRAPH SCALE ",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        scale.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.auto_scale_var = tk.BooleanVar(value=True)

        tk.Checkbutton(
            scale,
            text="Auto Scale",
            variable=self.auto_scale_var,
            bg="white",
            command=self.redraw_current
        ).grid(
            row=0,
            column=0,
            padx=8,
            pady=4,
            sticky="w"
        )

        tk.Label(
            scale,
            text="Y Max",
            bg="white",
            font=("Consolas", 8)
        ).grid(
            row=0,
            column=1,
            padx=2
        )

        self.ymax_entry = tk.Entry(
            scale,
            width=9,
            justify="center"
        )
        self.ymax_entry.insert(0, "5000")
        self.ymax_entry.grid(
            row=0,
            column=2,
            padx=4
        )

        tk.Button(
            scale,
            text="APPLY",
            bg="#607D8B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.redraw_current
        ).grid(
            row=0,
            column=3,
            padx=3
        )

        cap = tk.LabelFrame(
            self.left,
            text=" 5. CAPTURE & SAVE ",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        cap.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        tk.Button(
            cap,
            text="🛑 CAPTURE CURRENT",
            bg="#E65100",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            command=self.capture_current
        ).pack(
            fill=tk.X,
            padx=8,
            pady=4
        )

        tk.Button(
            cap,
            text="💾 SAVE CAPTURE CSV",
            bg="#00897B",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            command=self.save_capture_csv
        ).pack(
            fill=tk.X,
            padx=8,
            pady=4
        )

        self.readout = tk.Label(
            self.left,
            text="POWER: ---- mW\nPEAK: ----\nINTEGRATED: ----",
            bg="#263238",
            fg="#00E5FF",
            font=("Consolas", 10, "bold"),
            justify="left",
            anchor="w",
            padx=10,
            pady=8
        )
        self.readout.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.density_readout = tk.Label(
            self.left,
            text="ENERGY DENSITY\n---- J/cm²\n\nBEAM AREA  ---- mm²\nPULSE ENERGY ---- µJ\nSOURCE: FLIR PROFILER",
            bg="#102027",
            fg="#76FF03",
            font=("Consolas", 10, "bold"),
            justify="left",
            anchor="w",
            padx=10,
            pady=8
        )
        self.density_readout.pack(
            fill=tk.X,
            padx=10,
            pady=5
        )

        self.status_label = tk.Label(
            self.left,
            text="상태: 장비 연결 중...",
            bg="white",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold"),
            wraplength=295
        )
        self.status_label.pack(
            side=tk.BOTTOM,
            fill=tk.X,
            padx=10,
            pady=10
        )

        # ------------------------------------
        # Right: two functional tabs
        # ------------------------------------
        right = tk.Frame(
            main,
            bg="#1E1E1E",
            padx=8,
            pady=8
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True
        )

        dash = tk.Frame(
            right,
            bg="#1E1E1E"
        )
        dash.pack(
            fill=tk.X,
            pady=(0, 6)
        )

        self.power_label = tk.Label(
            dash,
            text="POWER: ---- mW",
            bg="#1E1E1E",
            fg="#00FFFF",
            font=("Consolas", 17, "bold")
        )
        self.power_label.pack(
            side=tk.LEFT,
            padx=10
        )

        self.density_label = tk.Label(
            dash,
            text="ENERGY DENSITY: ---- J/cm²",
            bg="#1E1E1E",
            fg="#76FF03",
            font=("Consolas", 17, "bold")
        )
        self.density_label.pack(
            side=tk.RIGHT,
            padx=10
        )

        self.main_notebook = ttk.Notebook(right)
        self.main_notebook.pack(
            fill=tk.BOTH,
            expand=True
        )

        # ==============================
        # TAB 1: basic PL / ASE check
        # ==============================
        self.basic_tab = tk.Frame(
            self.main_notebook,
            bg="#1E1E1E"
        )
        self.main_notebook.add(
            self.basic_tab,
            text="  PL / ASE Check  "
        )

        basic_graphs = tk.Frame(
            self.basic_tab,
            bg="#1E1E1E"
        )
        basic_graphs.pack(
            fill=tk.BOTH,
            expand=True
        )

        livef = tk.LabelFrame(
            basic_graphs,
            text=" LIVE PL / ASE SPECTRUM ",
            fg="#00FF66",
            bg="#1E1E1E",
            font=("맑은 고딕", 10, "bold")
        )
        livef.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 5)
        )

        self.canvas = tk.Canvas(
            livef,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        capf = tk.LabelFrame(
            basic_graphs,
            text=" CAPTURED / REFERENCE ",
            fg="#FF9800",
            bg="#1E1E1E",
            font=("맑은 고딕", 10, "bold")
        )
        capf.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=False,
            padx=(5, 0)
        )
        capf.config(width=360)
        capf.pack_propagate(False)

        self.capture_canvas = tk.Canvas(
            capf,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.capture_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.capture_label = tk.Label(
            capf,
            text="Captured: --",
            bg="#1E1E1E",
            fg="#FF9800",
            font=("Consolas", 10, "bold"),
            justify="left",
            anchor="w"
        )
        self.capture_label.pack(
            fill=tk.X,
            padx=10,
            pady=6
        )

        # ==============================
        # TAB 2: motor scan
        # ==============================
        self.motor_tab = tk.Frame(
            self.main_notebook,
            bg="#ECEFF1"
        )
        self.main_notebook.add(
            self.motor_tab,
            text="  Motor Scan  "
        )

        motor_top = tk.LabelFrame(
            self.motor_tab,
            text=" Thorlabs Motor Controller ",
            bg="#ECEFF1",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        motor_top.pack(
            fill=tk.X,
            padx=8,
            pady=8
        )

        tk.Label(
            motor_top,
            text="Controller",
            bg="#ECEFF1",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=0, padx=(8, 3), pady=5, sticky="w")

        tk.Label(
            motor_top,
            text="BSC201",
            bg="#ECEFF1",
            fg="#1A237E",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=1, padx=3, pady=5, sticky="w")

        tk.Label(
            motor_top,
            text="Stage",
            bg="#ECEFF1",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=2, padx=(15, 3), pady=5)

        tk.Label(
            motor_top,
            text="DRV250",
            bg="#ECEFF1",
            fg="#1A237E",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=3, padx=3, pady=5)

        tk.Label(
            motor_top,
            text="S/N",
            bg="#ECEFF1",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=4, padx=(15, 3), pady=5)

        tk.Label(
            motor_top,
            text="40368774",
            bg="#ECEFF1",
            fg="#1A237E",
            font=("Consolas", 9, "bold")
        ).grid(row=0, column=5, padx=3, pady=5)

        tk.Button(
            motor_top,
            text="CONNECT KINESIS",
            bg="#546E7A",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.connect_motor
        ).grid(row=0, column=6, padx=8, pady=5)

        self.motor_status_label = tk.Label(
            motor_top,
            text="Motor: Not connected",
            bg="#ECEFF1",
            fg="#C62828",
            font=("Consolas", 8, "bold")
        )
        self.motor_status_label.grid(
            row=0, column=7, padx=5, pady=5, sticky="w"
        )

        tk.Label(
            motor_top,
            text="Channel 1 | 409600 microsteps/mm | open-loop",
            bg="#ECEFF1",
            fg="#546E7A",
            font=("Consolas", 8)
        ).grid(row=1, column=0, columnspan=8, padx=8, pady=(0, 6), sticky="w")

        # Scan settings
        scan = tk.LabelFrame(
            self.motor_tab,
            text=" Scan Settings ",
            bg="#ECEFF1",
            fg="#1565C0",
            font=("맑은 고딕", 9, "bold")
        )
        scan.pack(
            fill=tk.X,
            padx=8,
            pady=(0, 8)
        )

        settings = [
            ("Start (mm)", "motor_start_entry", "0.0"),
            ("End (mm)", "motor_end_entry", "10.0"),
            ("Step (mm)", "motor_step_entry", "1.0"),
            ("Settle (s)", "motor_settle_entry", "0.5"),
            ("Speed (mm/s)", "motor_speed_entry", "0.5"),
            ("Accel (mm/s²)", "motor_accel_entry", "0.5"),
        ]

        for col, (label_text, attr, default) in enumerate(settings):
            tk.Label(
                scan,
                text=label_text,
                bg="#ECEFF1",
                font=("Consolas", 8, "bold")
            ).grid(
                row=0,
                column=col * 2,
                padx=(8, 2),
                pady=5
            )

            entry = tk.Entry(
                scan,
                width=9,
                justify="center"
            )
            entry.insert(0, default)
            entry.grid(
                row=0,
                column=col * 2 + 1,
                padx=(2, 6),
                pady=5
            )
            setattr(
                self,
                attr,
                entry
            )

        tk.Label(
            scan,
            text="Manual position",
            bg="#ECEFF1",
            font=("Consolas", 8, "bold")
        ).grid(
            row=1,
            column=0,
            padx=(8, 2),
            pady=5
        )

        self.motor_manual_entry = tk.Entry(
            scan,
            width=9,
            justify="center"
        )
        self.motor_manual_entry.insert(0, "0.0")
        self.motor_manual_entry.grid(
            row=1,
            column=1,
            padx=(2, 4),
            pady=5
        )

        tk.Button(
            scan,
            text="MOVE",
            bg="#607D8B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            command=self.manual_motor_move
        ).grid(
            row=1,
            column=2,
            padx=4,
            pady=5
        )

        tk.Button(
            scan,
            text="▶ START SCAN",
            bg="#2E7D32",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            command=self.start_motor_scan
        ).grid(
            row=1,
            column=5,
            padx=5,
            pady=5
        )

        self.motor_stop_button = tk.Button(
            scan,
            text="🛑 STOP",
            bg="#C62828",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            state=tk.DISABLED,
            command=self.stop_motor_scan
        )
        self.motor_stop_button.grid(
            row=1,
            column=6,
            padx=5,
            pady=5
        )

        self.motor_save_button = tk.Button(
            scan,
            text="💾 SAVE CSV",
            bg="#00897B",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            state=tk.DISABLED,
            command=self.save_motor_scan_csv
        )
        self.motor_save_button.grid(
            row=1,
            column=7,
            padx=5,
            pady=5
        )

        self.motor_scan_status = tk.Label(
            scan,
            text="Scan: idle",
            bg="#ECEFF1",
            fg="#455A64",
            font=("Consolas", 8, "bold")
        )
        self.motor_scan_status.grid(
            row=2,
            column=0,
            columnspan=8,
            sticky="w",
            padx=8,
            pady=(0, 5)
        )

        # Motor scan chart
        scan_graph = tk.LabelFrame(
            self.motor_tab,
            text=" Peak Intensity vs Motor Position ",
            bg="#1E1E1E",
            fg="#00E5FF",
            font=("맑은 고딕", 10, "bold")
        )
        scan_graph.pack(
            fill=tk.BOTH,
            expand=True,
            padx=8,
            pady=(0, 8)
        )

        self.motor_canvas = tk.Canvas(
            scan_graph,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.motor_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.refresh_com_ports()
        self.refresh_motor_ports()

    def set_hw_status(self,key,ok,text=None): self.hw_buttons[key].config(text=text or ('CONNECTED' if ok else 'NOT CONNECTED'),bg='#43A047' if ok else '#E53935',fg='white')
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
                fg="#2E7D32"
            )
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

        W = max(canvas.winfo_width(), 700)
        H = max(canvas.winfo_height(), 400)

        if not self.motor_results:
            canvas.create_text(
                W / 2,
                H / 2,
                text="MOTOR SCAN RESULTS",
                fill="#475569",
                font=("Consolas", 12, "bold")
            )
            return

        pl, pr, pt, pb = 70, 25, 35, 55
        gw = W - pl - pr
        gh = H - pt - pb

        x = np.array(
            [r["position_mm"] for r in self.motor_results],
            dtype=float
        )
        y = np.array(
            [r["peak"] for r in self.motor_results],
            dtype=float
        )

        xmin = float(np.min(x))
        xmax = float(np.max(x))
        ymin = 0.0
        ymax = float(np.max(y))

        if xmax <= xmin:
            xmax = xmin + 1.0

        if ymax <= ymin:
            ymax = ymin + 1.0

        ymax *= 1.1

        for i in range(6):
            f = i / 5.0

            xx = pl + f * gw
            yy = pt + f * gh

            canvas.create_line(
                xx,
                pt,
                xx,
                H - pb,
                fill="#252525"
            )
            canvas.create_line(
                pl,
                yy,
                W - pr,
                yy,
                fill="#252525"
            )

            xval = xmin + f * (xmax - xmin)
            yval = ymax - f * (ymax - ymin)

            canvas.create_text(
                xx,
                H - pb + 16,
                text=f"{xval:.3g}",
                fill="#888",
                font=("Consolas", 8),
                anchor="n"
            )
            canvas.create_text(
                pl - 8,
                yy,
                text=f"{yval:.3g}",
                fill="#888",
                font=("Consolas", 8),
                anchor="e"
            )

        points = []

        for xi, yi in zip(x, y):
            px = pl + (
                (xi - xmin) / (xmax - xmin)
            ) * gw

            py = H - pb - (
                (yi - ymin) / (ymax - ymin)
            ) * gh

            points.append(
                (px, py)
            )

        for a, b in zip(
            points[:-1],
            points[1:]
        ):
            canvas.create_line(
                a[0],
                a[1],
                b[0],
                b[1],
                fill="#00E5FF",
                width=2
            )

        for p in points:
            canvas.create_oval(
                p[0] - 3,
                p[1] - 3,
                p[0] + 3,
                p[1] + 3,
                fill="#00E5FF",
                outline=""
            )

        canvas.create_text(
            pl + gw / 2,
            H - 18,
            text="Motor Position (mm)",
            fill="white",
            font=("맑은 고딕", 10, "bold")
        )

        canvas.create_text(
            23,
            pt + gh / 2,
            text="Peak Intensity (a.u.)",
            fill="white",
            angle=90,
            font=("맑은 고딕", 10, "bold")
        )

    def save_motor_scan_csv(self):
        if not self.motor_results:
            messagebox.showwarning("데이터 없음", "저장할 Motor Scan 데이터가 없습니다.")
            return

        metadata = prompt_metadata(
            self.window,
            "MotorScan",
            defaults={"Geometry": "Surface", "Condition": "MotorScan"},
            geometry_options=["Surface", "Edge"],
        )
        if metadata is None:
            return

        metadata["Condition"] = metadata.get("Condition") or "MotorScan"

        p = filedialog.asksaveasfilename(
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )
        if not p:
            return

        try:
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": "MotorScan",
                        "MotorController": self.MOTOR_CONTROLLER_MODEL,
                        "MotorSerial": self.MOTOR_SERIAL_EXPECTED,
                        "MotorChannel": self.MOTOR_CHANNEL,
                        "StepsPerMM": self.MOTOR_STEPS_PER_MM,
                        "PointCount": len(self.motor_results),
                    }
                )

                f.write(
                    "Position_mm,Time_sec,Power_mW,Peak_Intensity_a.u.,Integrated_Intensity,Wavelength_nm,Intensity_Count"
                    + os.linesep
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
                            f"{intensity:.6f}"
                            + os.linesep
                        )

            messagebox.showinfo(
                "저장 완료",
                f"Motor Scan CSV 저장 완료: {p}"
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
        self.andor=None; here=str(_PROJECT_ROOT); solis=r'C:\Program Files\Andor Solis'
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
        self.set_hw_status('spec',False,'CONNECTING...'); self.shamrock=None; here=str(_PROJECT_ROOT); solis=r'C:\Program Files\Andor Solis'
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
        if self.latest_spectrum is None:messagebox.showwarning('데이터 없음','먼저 SHUTTER OPEN으로 실제 스펙트럼을 받아 주세요.'); return
        self.captured_spectrum=self.latest_spectrum.copy(); self.captured_wavelength=self.latest_wavelength.copy(); self.captured_power_mw=self.latest_power_mw; self.captured_density=self.energy_density_j_cm2
        self.capture_label.config(text=f'Captured\nPower = {self.captured_power_mw:.4g} mW\nPeak = {np.max(self.captured_spectrum):.1f}\nIntegrated = {np.sum(self.captured_spectrum):.1f}\nEnergy density = {self.captured_density:.5g} J/cm²' if np.isfinite(self.captured_power_mw) and np.isfinite(self.captured_density) else f'Captured\nPower = {self.captured_power_mw:.4g} mW\nPeak = {np.max(self.captured_spectrum):.1f}\nIntegrated = {np.sum(self.captured_spectrum):.1f}\nEnergy density = ----')
        self.draw_captured_spectrum()
        self.set_status('현재 스펙트럼 CAPTURE 완료','#2E7D32')

    def draw_captured_spectrum(self):
        c=self.capture_canvas; c.delete('all')
        if self.captured_spectrum is None:return
        W=max(c.winfo_width(),320); H=max(c.winfo_height(),350); pl,pr,pt,pb=45,15,20,40; gw,gh=W-pl-pr,H-pt-pb
        y=np.nan_to_num(self.captured_spectrum,nan=0.0); x=np.asarray(self.captured_wavelength,float); xmin,xmax=float(np.min(x)),float(np.max(x)); xmax=xmax if xmax>xmin else xmin+1
        ymin=0.0; ymax=float(np.max(y)); ymax=ymax if ymax>0 else 1.0; ymax*=1.08
        for i in range(5):
            f=i/4; xx=pl+f*gw; yy=pt+f*gh; c.create_line(xx,pt,xx,H-pb,fill='#252525'); c.create_line(pl,yy,W-pr,yy,fill='#252525')
            c.create_text(xx,H-pb+12,text=f'{xmin+f*(xmax-xmin):.0f}',fill='#777',font=('Consolas',7),anchor='n')
            c.create_text(pl-5,yy,text=f'{ymax-f*ymax:.0f}',fill='#777',font=('Consolas',7),anchor='e')
        pts=[(pl+(xi-xmin)/(xmax-xmin)*gw,H-pb-(yi/ymax)*gh) for xi,yi in zip(x,y)]
        for a,b in zip(pts[:-1],pts[1:]):c.create_line(a[0],a[1],b[0],b[1],fill='#FF9800',width=2)
        c.create_text(W/2,H-12,text='Wavelength (nm)',fill='white',font=('맑은 고딕',8,'bold'))

    def redraw_current(self):
        if self.latest_spectrum is not None:
            self.update_energy_density(self.latest_power_mw)
            self.redraw_spectrum(self.latest_spectrum,self.latest_wavelength,self.latest_power_mw)
            self.draw_captured_spectrum()
        else:self.draw_empty_chart()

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
        if self.captured_spectrum is None:
            messagebox.showwarning("데이터 없음", "먼저 CAPTURE CURRENT를 눌러 주세요.")
            return

        peak_wl = ""
        if self.captured_wavelength is not None and len(self.captured_wavelength):
            peak_wl = f"{float(self.captured_wavelength[np.argmax(self.captured_spectrum)]):.0f}nm"

        metadata = prompt_metadata(
            self.window,
            "PL_ASE",
            defaults={"Geometry": "Surface", "Condition": peak_wl or "Spectrum"},
            geometry_options=["Surface", "Edge"],
        )
        if metadata is None:
            return

        metadata["Condition"] = metadata.get("Condition") or peak_wl or "Spectrum"

        p = filedialog.asksaveasfilename(
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )
        if not p:
            return

        try:
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                write_metadata(
                    f,
                    metadata,
                    {
                        "DataRole": "Spectrum",
                        "Power_mW": self.captured_power_mw,
                        "PulseEnergy_uJ": self.pulse_energy_uj,
                        "BeamArea_mm2": self.beam_area_mm2,
                        "EnergyDensity_J_cm2": self.captured_density,
                        "RepRate_Hz": self.rep_entry.get(),
                        "PeakIntensity": float(np.max(self.captured_spectrum)),
                        "IntegratedIntensity": float(np.sum(self.captured_spectrum)),
                        "WavelengthMin_nm": float(np.min(self.captured_wavelength)),
                        "WavelengthMax_nm": float(np.max(self.captured_wavelength)),
                    }
                )

                f.write("Wavelength_nm,Intensity_Count" + os.linesep)

                for x, y in zip(self.captured_wavelength, self.captured_spectrum):
                    f.write(f"{x:.8f},{y:.6f}" + os.linesep)

            messagebox.showinfo(
                "저장 완료",
                f"표준 PL/ASE CSV 저장 완료: {p}"
            )

        except Exception as e:
            messagebox.showerror(
                "저장 오류",
                str(e)
            )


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

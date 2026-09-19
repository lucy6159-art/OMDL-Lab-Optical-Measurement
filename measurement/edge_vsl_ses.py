import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


import csv
import math
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata

try:
    from scipy.optimize import curve_fit
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False


# ============================================================
# OMDL Edge Emission Gain / Loss Suite
#
# VSL : Variable Stripe Length
# SES : Shifting Excitation Spot
#
# VSL returns NET GAIN:
#     G = Γ*g_material - α
#
# SES returns optical loss:
#     α  [cm^-1]
#
# Optional material gain:
#     g_material = (G + α) / Γ
#
# The hardware section is deliberately kept modular.
# Later, the blade/slit can be attached to BSC201 + DRV250.
# ============================================================


class EdgeEmissionMotorController:
    """
    Future motor backend.

    Intended hardware:
        Controller : Thorlabs BSC201
        Actuator   : Thorlabs DRV250

    The actual connection/motion code is intentionally not started
    from the GUI yet. This prevents accidentally moving the blade/slit
    while developing the analysis workflow.
    """

    CONTROLLER_MODEL = "BSC201"
    ACTUATOR_MODEL = "DRV250"

    STEPS_PER_MM = 409600.0
    VELOCITY_UNITS_PER_MM_S = 21987328.0
    ACCEL_UNITS_PER_MM_S2 = 4506.0

    def __init__(self):
        self.motor = None
        self.connected = False
        self.position_mm = 0.0

    def connect(self):
        # TODO:
        # Connect using pylablib.devices.Thorlabs.KinesisMotor
        # with the laboratory motor serial number.
        raise NotImplementedError(
            "Motor backend is reserved for the next version."
        )

    def move_to(self, position_mm):
        if not self.connected:
            raise RuntimeError("Motor is not connected.")
        # TODO: actual motor movement
        self.position_mm = float(position_mm)

    def stop(self):
        # TODO: actual immediate stop
        pass

    def home(self):
        if not self.connected:
            raise RuntimeError("Motor is not connected.")
        # TODO: actual homing procedure
        self.position_mm = 0.0


class EdgeEmissionSuite:
    def __init__(self, root):
        self.root = root
        self.root.title("OMDL Edge Emission Gain / Loss Suite")
        self.root.geometry("1450x930")
        self.root.minsize(1180, 760)
        self.root.configure(bg="#ECEFF1")

        # --------------------------------------------------------
        # Data
        # --------------------------------------------------------
        self.vsl_data = []
        self.ses_data = []

        self.vsl_fit = None
        self.ses_fit = None

        self.motor = EdgeEmissionMotorController()

        # --------------------------------------------------------
        # Variables
        # --------------------------------------------------------
        self.vsl_wavelength_var = tk.StringVar(value="ASE peak / selected wavelength")
        self.vsl_bandwidth_var = tk.StringVar(value="5")
        self.vsl_fit_model_var = tk.StringVar(
            value="Standard VSL: A(exp(G·L)-1)/G + B"
        )

        self.ses_wavelength_var = tk.StringVar(value="ASE peak / selected wavelength")
        self.ses_bandwidth_var = tk.StringVar(value="5")

        self.gamma_var = tk.StringVar(value="1.00")

        self.vsl_status_var = tk.StringVar(value="VSL: STANDBY")
        self.ses_status_var = tk.StringVar(value="SES: STANDBY")
        self.motor_status_var = tk.StringVar(
            value="Motor: NOT CONNECTED — analysis-only skeleton"
        )

        self.result_gain_var = tk.StringVar(value="---- cm⁻¹")
        self.result_loss_var = tk.StringVar(value="---- cm⁻¹")
        self.result_material_gain_var = tk.StringVar(value="---- cm⁻¹")
        self.result_gamma_var = tk.StringVar(value="1.00")

        self.build_ui()

    # ============================================================
    # Main UI
    # ============================================================
    def build_ui(self):
        header = tk.Frame(
            self.root,
            bg="#263238",
            height=74
        )
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header,
            text="🔬 OMDL EDGE EMISSION",
            font=("Consolas", 18, "bold"),
            fg="white",
            bg="#263238"
        ).pack(
            side=tk.LEFT,
            padx=20,
            pady=10
        )

        tk.Label(
            header,
            text=(
                "VSL Gain  •  SES Loss  •  "
                "Future Blade / Slit Motor Control"
            ),
            font=("맑은 고딕", 9),
            fg="#B0BEC5",
            bg="#263238"
        ).pack(
            side=tk.LEFT,
            padx=15,
            pady=(28, 0)
        )

        # --------------------------------------------------------
        # Top hardware / experiment information
        # --------------------------------------------------------
        info = tk.Frame(
            self.root,
            bg="#F5F7F8",
            bd=1,
            relief=tk.GROOVE
        )
        info.pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        labels = [
            ("Measurement", "Edge-emission VSL / SES"),
            ("Detection", "Spectrometer / CCD"),
            ("Future motion", "BSC201 + DRV250"),
            ("Motor state", "Analysis-only"),
        ]

        for i, (name, value) in enumerate(labels):
            box = tk.Frame(
                info,
                bg="#F5F7F8"
            )
            box.pack(
                side=tk.LEFT,
                fill=tk.X,
                expand=True,
                padx=8,
                pady=7
            )

            tk.Label(
                box,
                text=name,
                font=("맑은 고딕", 8, "bold"),
                fg="#78909C",
                bg="#F5F7F8"
            ).pack(anchor="w")

            tk.Label(
                box,
                text=value,
                font=("Consolas", 9, "bold"),
                fg="#37474F",
                bg="#F5F7F8"
            ).pack(anchor="w")

        # --------------------------------------------------------
        # Notebook
        # --------------------------------------------------------
        notebook = ttk.Notebook(self.root)
        notebook.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        self.vsl_tab = tk.Frame(
            notebook,
            bg="#ECEFF1"
        )
        self.ses_tab = tk.Frame(
            notebook,
            bg="#ECEFF1"
        )
        self.result_tab = tk.Frame(
            notebook,
            bg="#ECEFF1"
        )
        self.motor_tab = tk.Frame(
            notebook,
            bg="#ECEFF1"
        )

        notebook.add(
            self.vsl_tab,
            text="  VSL · Gain  "
        )
        notebook.add(
            self.ses_tab,
            text="  SES · Loss  "
        )
        notebook.add(
            self.result_tab,
            text="  RESULT  "
        )
        notebook.add(
            self.motor_tab,
            text="  MOTOR · FUTURE  "
        )

        self.build_vsl_tab()
        self.build_ses_tab()
        self.build_result_tab()
        self.build_motor_tab()

        self.status_bar = tk.Label(
            self.root,
            text="Ready — add VSL / SES data manually or import CSV.",
            font=("맑은 고딕", 8, "bold"),
            fg="#455A64",
            bg="#CFD8DC",
            anchor="w",
            padx=10,
            pady=5
        )
        self.status_bar.pack(
            fill=tk.X,
            side=tk.BOTTOM
        )

    # ============================================================
    # VSL TAB
    # ============================================================
    def build_vsl_tab(self):
        left = tk.Frame(
            self.vsl_tab,
            bg="#F7F8F9",
            width=390,
            bd=1,
            relief=tk.RIDGE
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=(0, 8),
            pady=8
        )
        left.pack_propagate(False)

        right = tk.Frame(
            self.vsl_tab,
            bg="#1E1E1E",
            bd=1,
            relief=tk.RIDGE
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 0),
            pady=8
        )

        # ---------- VSL settings ----------
        settings = tk.LabelFrame(
            left,
            text=" VSL Measurement ",
            font=("맑은 고딕", 10, "bold"),
            fg="#1565C0",
            bg="#F7F8F9"
        )
        settings.pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        self.add_entry_row(
            settings,
            0,
            "Selected WL (nm)",
            self.vsl_wavelength_var
        )
        self.add_entry_row(
            settings,
            1,
            "Band width (nm)",
            self.vsl_bandwidth_var
        )

        tk.Label(
            settings,
            text="Fit model",
            font=("맑은 고딕", 8, "bold"),
            fg="#455A64",
            bg="#F7F8F9"
        ).grid(
            row=2,
            column=0,
            sticky="w",
            padx=8,
            pady=5
        )

        self.vsl_model_combo = ttk.Combobox(
            settings,
            textvariable=self.vsl_fit_model_var,
            state="readonly",
            values=[
                "Standard VSL: A(exp(G·L)-1)/G + B",
                "VSL + linear background: A(exp(G·L)-1)/G + C·L + B"
            ],
            width=36
        )
        self.vsl_model_combo.grid(
            row=2,
            column=1,
            padx=5,
            pady=5
        )

        tk.Label(
            settings,
            text=(
                "VSL에서는 stripe length L을 바꾸면서\n"
                "sample edge에서 방출되는 ASE intensity를 기록합니다."
            ),
            font=("맑은 고딕", 8),
            fg="#607D8B",
            bg="#F7F8F9",
            justify=tk.LEFT
        ).grid(
            row=3,
            column=0,
            columnspan=2,
            sticky="w",
            padx=8,
            pady=(4, 8)
        )

        # ---------- Data table ----------
        table_frame = tk.LabelFrame(
            left,
            text=" VSL Data ",
            font=("맑은 고딕", 10, "bold"),
            fg="#1565C0",
            bg="#F7F8F9"
        )
        table_frame.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=5
        )

        self.vsl_tree = self.create_data_tree(
            table_frame,
            ("Length_mm", "Intensity")
        )

        # ---------- buttons ----------
        btn_frame = tk.Frame(
            left,
            bg="#F7F8F9"
        )
        btn_frame.pack(
            fill=tk.X,
            padx=10,
            pady=6
        )

        tk.Button(
            btn_frame,
            text="＋ ADD POINT",
            bg="#1565C0",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.add_vsl_point
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="📂 IMPORT CSV",
            bg="#546E7A",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=lambda: self.import_vsl_csv()
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="📈 FIT VSL GAIN",
            bg="#2E7D32",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=self.fit_vsl
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="🧹 CLEAR",
            bg="#78909C",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.clear_vsl
        ).pack(
            fill=tk.X,
            pady=2
        )
        
        tk.Button(
            btn_frame,
            text="💾 SAVE VSL CSV",
            bg="#455A64",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.save_vsl_csv
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Label(
            left,
            textvariable=self.vsl_status_var,
            bg="#F7F8F9",
            fg="#1565C0",
            font=("Consolas", 8, "bold"),
            anchor="w"
        ).pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        # ---------- plot ----------
        self.vsl_canvas = tk.Canvas(
            right,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.vsl_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.vsl_canvas.bind(
            "<Configure>",
            lambda e: self.redraw_vsl()
        )

        self.draw_empty_plot(
            self.vsl_canvas,
            "VSL: add Length / Edge Emission Intensity"
        )

    # ============================================================
    # SES TAB
    # ============================================================
    def build_ses_tab(self):
        left = tk.Frame(
            self.ses_tab,
            bg="#F7F8F9",
            width=390,
            bd=1,
            relief=tk.RIDGE
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            pady=8
        )
        left.pack_propagate(False)

        right = tk.Frame(
            self.ses_tab,
            bg="#1E1E1E",
            bd=1,
            relief=tk.RIDGE
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=8,
            pady=8
        )

        settings = tk.LabelFrame(
            left,
            text=" SES Measurement ",
            font=("맑은 고딕", 10, "bold"),
            fg="#00695C",
            bg="#F7F8F9"
        )
        settings.pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        self.add_entry_row(
            settings,
            0,
            "Selected WL (nm)",
            self.ses_wavelength_var
        )
        self.add_entry_row(
            settings,
            1,
            "Band width (nm)",
            self.ses_bandwidth_var
        )

        tk.Label(
            settings,
            text=(
                "SES에서는 작은 excitation spot을 sample edge에서\n"
                "점점 멀리 이동시키고 edge emission 감쇠를 측정합니다."
            ),
            font=("맑은 고딕", 8),
            fg="#607D8B",
            bg="#F7F8F9",
            justify=tk.LEFT
        ).grid(
            row=2,
            column=0,
            columnspan=2,
            sticky="w",
            padx=8,
            pady=8
        )

        table_frame = tk.LabelFrame(
            left,
            text=" SES Data ",
            font=("맑은 고딕", 10, "bold"),
            fg="#00695C",
            bg="#F7F8F9"
        )
        table_frame.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=5
        )

        self.ses_tree = self.create_data_tree(
            table_frame,
            ("Distance_mm", "Intensity")
        )

        btn_frame = tk.Frame(
            left,
            bg="#F7F8F9"
        )
        btn_frame.pack(
            fill=tk.X,
            padx=10,
            pady=6
        )

        tk.Button(
            btn_frame,
            text="＋ ADD POINT",
            bg="#00796B",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.add_ses_point
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="📂 IMPORT CSV",
            bg="#546E7A",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.import_ses_csv
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="📉 FIT SES LOSS",
            bg="#00897B",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=self.fit_ses
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Button(
            btn_frame,
            text="🧹 CLEAR",
            bg="#78909C",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.clear_ses
        ).pack(
            fill=tk.X,
            pady=2
        )
        
        tk.Button(
            btn_frame,
            text="💾 SAVE SES CSV",
            bg="#455A64",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.save_ses_csv
        ).pack(
            fill=tk.X,
            pady=2
        )

        tk.Label(
            left,
            textvariable=self.ses_status_var,
            bg="#F7F8F9",
            fg="#00695C",
            font=("Consolas", 8, "bold"),
            anchor="w"
        ).pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        self.ses_canvas = tk.Canvas(
            right,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.ses_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.ses_canvas.bind(
            "<Configure>",
            lambda e: self.redraw_ses()
        )

        self.draw_empty_plot(
            self.ses_canvas,
            "SES: add Distance / Edge Emission Intensity"
        )

    # ============================================================
    # RESULT TAB
    # ============================================================
    def build_result_tab(self):
        left = tk.Frame(
            self.result_tab,
            bg="#F7F8F9",
            width=430
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=8,
            pady=8
        )
        left.pack_propagate(False)

        right = tk.Frame(
            self.result_tab,
            bg="#1E1E1E"
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 8),
            pady=8
        )

        # ---------- Result cards ----------
        result_box = tk.LabelFrame(
            left,
            text=" Optical Gain / Loss Result ",
            font=("맑은 고딕", 11, "bold"),
            fg="#1565C0",
            bg="#F7F8F9"
        )
        result_box.pack(
            fill=tk.X,
            padx=5,
            pady=10
        )

        self.create_result_card(
            result_box,
            0,
            "VSL NET GAIN G",
            self.result_gain_var,
            "#1565C0"
        )

        self.create_result_card(
            result_box,
            1,
            "SES OPTICAL LOSS α",
            self.result_loss_var,
            "#00796B"
        )

        self.create_result_card(
            result_box,
            2,
            "MATERIAL GAIN g",
            self.result_material_gain_var,
            "#7B1FA2"
        )

        # ---------- Gamma ----------
        gamma_box = tk.LabelFrame(
            left,
            text=" Material Gain Conversion ",
            font=("맑은 고딕", 10, "bold"),
            fg="#7B1FA2",
            bg="#F7F8F9"
        )
        gamma_box.pack(
            fill=tk.X,
            padx=5,
            pady=5
        )

        tk.Label(
            gamma_box,
            text="Confinement Γ",
            font=("맑은 고딕", 8, "bold"),
            fg="#455A64",
            bg="#F7F8F9"
        ).grid(
            row=0,
            column=0,
            sticky="w",
            padx=8,
            pady=7
        )

        tk.Entry(
            gamma_box,
            textvariable=self.gamma_var,
            width=12,
            justify="center"
        ).grid(
            row=0,
            column=1,
            padx=5,
            pady=7
        )

        tk.Button(
            gamma_box,
            text="CALCULATE",
            bg="#7B1FA2",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.calculate_material_gain
        ).grid(
            row=0,
            column=2,
            padx=5,
            pady=7
        )

        tk.Label(
            gamma_box,
            text=(
                "g_material = (G + α) / Γ\n"
                "Γ = 1이면 VSL의 G+α를 그대로 표시"
            ),
            font=("맑은 고딕", 8),
            fg="#607D8B",
            bg="#F7F8F9",
            justify=tk.LEFT
        ).grid(
            row=1,
            column=0,
            columnspan=3,
            sticky="w",
            padx=8,
            pady=(0, 8)
        )

        # ---------- Interpretation ----------
        note = tk.LabelFrame(
            left,
            text=" Workflow ",
            font=("맑은 고딕", 10, "bold"),
            fg="#455A64",
            bg="#F7F8F9"
        )
        note.pack(
            fill=tk.BOTH,
            expand=True,
            padx=5,
            pady=5
        )

        tk.Label(
            note,
            text=(
                "1. SES 먼저 측정\n"
                "   → α(loss) 확인\n\n"
                "2. VSL 측정\n"
                "   → G(net gain) fitting\n\n"
                "3. 필요할 때 Γ 입력\n"
                "   → material gain 계산\n\n"
                "4. VSL/SES curve와 fit 상태를 함께 보관\n"
                "   → 최종 보고서/논문용 데이터로 사용\n\n"
                "주의: VSL은 edge coupling, pump uniformity,\n"
                "gain saturation 등의 영향에 민감합니다."
            ),
            font=("맑은 고딕", 9),
            fg="#455A64",
            bg="#F7F8F9",
            justify=tk.LEFT,
            anchor="nw"
        ).pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=10
        )

        # ---------- Combined plot ----------
        self.result_canvas = tk.Canvas(
            right,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.result_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.result_canvas.bind(
            "<Configure>",
            lambda e: self.redraw_result()
        )

        self.draw_empty_plot(
            self.result_canvas,
            "RESULT: VSL / SES fits will appear here"
        )

    # ============================================================
    # MOTOR TAB
    # ============================================================
    def build_motor_tab(self):
        left = tk.Frame(
            self.motor_tab,
            bg="#F7F8F9",
            width=430
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=8,
            pady=8
        )
        left.pack_propagate(False)

        right = tk.Frame(
            self.motor_tab,
            bg="#1E1E1E"
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 8),
            pady=8
        )

        hw = tk.LabelFrame(
            left,
            text=" Future Motor Hardware ",
            font=("맑은 고딕", 10, "bold"),
            fg="#E65100",
            bg="#F7F8F9"
        )
        hw.pack(
            fill=tk.X,
            padx=8,
            pady=10
        )

        rows = [
            ("Controller", "BSC201"),
            ("Actuator", "DRV250"),
            ("Scale", "409600 steps/mm"),
            ("Role", "Blade / Slit translation"),
        ]

        for r, (name, value) in enumerate(rows):
            tk.Label(
                hw,
                text=name,
                font=("맑은 고딕", 8, "bold"),
                fg="#607D8B",
                bg="#F7F8F9"
            ).grid(
                row=r,
                column=0,
                sticky="w",
                padx=8,
                pady=4
            )

            tk.Label(
                hw,
                text=value,
                font=("Consolas", 9, "bold"),
                fg="#37474F",
                bg="#F7F8F9"
            ).grid(
                row=r,
                column=1,
                sticky="w",
                padx=8,
                pady=4
            )

        tk.Button(
            hw,
            text="🔌 CONNECT MOTOR (NEXT VERSION)",
            bg="#E65100",
            fg="white",
            font=("맑은 고딕", 8, "bold"),
            relief=tk.FLAT,
            command=self.motor_connect_placeholder
        ).grid(
            row=4,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=8,
            pady=8
        )

        # ---------- Motion design ----------
        plan = tk.LabelFrame(
            left,
            text=" Motion Plan ",
            font=("맑은 고딕", 10, "bold"),
            fg="#1565C0",
            bg="#F7F8F9"
        )
        plan.pack(
            fill=tk.X,
            padx=8,
            pady=5
        )

        motion_rows = [
            ("VSL start (mm)", "0.00"),
            ("VSL stop (mm)", "5.00"),
            ("VSL step (mm)", "0.10"),
            ("SES start (mm)", "0.00"),
            ("SES stop (mm)", "5.00"),
            ("SES step (mm)", "0.10"),
            ("Settling (s)", "0.20"),
        ]

        self.motion_vars = {}

        for r, (name, default) in enumerate(motion_rows):
            var = tk.StringVar(
                value=default
            )
            self.motion_vars[name] = var

            tk.Label(
                plan,
                text=name,
                font=("Consolas", 8, "bold"),
                fg="#455A64",
                bg="#F7F8F9"
            ).grid(
                row=r,
                column=0,
                sticky="w",
                padx=8,
                pady=3
            )

            tk.Entry(
                plan,
                textvariable=var,
                width=12,
                justify="center"
            ).grid(
                row=r,
                column=1,
                padx=5,
                pady=3
            )

        # ---------- Sequence buttons ----------
        seq = tk.LabelFrame(
            left,
            text=" Future Automated Sequence ",
            font=("맑은 고딕", 10, "bold"),
            fg="#00796B",
            bg="#F7F8F9"
        )
        seq.pack(
            fill=tk.X,
            padx=8,
            pady=5
        )

        tk.Button(
            seq,
            text="1. HOME",
            bg="#607D8B",
            fg="white",
            relief=tk.FLAT,
            command=self.motor_home_placeholder
        ).pack(
            fill=tk.X,
            padx=8,
            pady=3
        )

        tk.Button(
            seq,
            text="2. AUTO VSL SCAN",
            bg="#1565C0",
            fg="white",
            relief=tk.FLAT,
            command=self.motor_vsl_placeholder
        ).pack(
            fill=tk.X,
            padx=8,
            pady=3
        )

        tk.Button(
            seq,
            text="3. AUTO SES SCAN",
            bg="#00897B",
            fg="white",
            relief=tk.FLAT,
            command=self.motor_ses_placeholder
        ).pack(
            fill=tk.X,
            padx=8,
            pady=3
        )

        tk.Button(
            seq,
            text="🛑 EMERGENCY STOP",
            bg="#C62828",
            fg="white",
            relief=tk.FLAT,
            command=self.motor_stop_placeholder
        ).pack(
            fill=tk.X,
            padx=8,
            pady=3
        )

        tk.Label(
            left,
            textvariable=self.motor_status_var,
            font=("Consolas", 8, "bold"),
            fg="#E65100",
            bg="#F7F8F9",
            wraplength=360,
            justify=tk.LEFT,
            anchor="w"
        ).pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        # ---------- diagram ----------
        self.motor_canvas = tk.Canvas(
            right,
            bg="#1E1E1E",
            highlightthickness=0
        )
        self.motor_canvas.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.draw_motor_diagram()

    # ============================================================
    # UI HELPERS
    # ============================================================
    def add_entry_row(
        self,
        parent,
        row,
        label,
        variable
    ):
        tk.Label(
            parent,
            text=label,
            font=("맑은 고딕", 8, "bold"),
            fg="#455A64",
            bg="#F7F8F9"
        ).grid(
            row=row,
            column=0,
            sticky="w",
            padx=8,
            pady=5
        )

        tk.Entry(
            parent,
            textvariable=variable,
            width=22,
            justify="center"
        ).grid(
            row=row,
            column=1,
            padx=5,
            pady=5
        )

    def create_data_tree(
        self,
        parent,
        columns
    ):
        tree = ttk.Treeview(
            parent,
            columns=columns,
            show="headings",
            height=12
        )

        for c in columns:
            tree.heading(
                c,
                text=c
            )
            tree.column(
                c,
                width=105,
                anchor="center"
            )

        tree.pack(
            fill=tk.BOTH,
            expand=True,
            padx=6,
            pady=6
        )

        scrollbar = ttk.Scrollbar(
            parent,
            orient=tk.VERTICAL,
            command=tree.yview
        )
        scrollbar.pack(
            side=tk.RIGHT,
            fill=tk.Y
        )
        tree.configure(
            yscrollcommand=scrollbar.set
        )

        return tree

    def create_result_card(
        self,
        parent,
        row,
        title,
        variable,
        fg
    ):
        card = tk.Frame(
            parent,
            bg="#263238",
            bd=1,
            relief=tk.RIDGE
        )
        card.grid(
            row=row,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=8,
            pady=5
        )

        tk.Label(
            card,
            text=title,
            font=("Consolas", 9, "bold"),
            fg="#B0BEC5",
            bg="#263238"
        ).pack(
            anchor="w",
            padx=12,
            pady=(8, 2)
        )

        tk.Label(
            card,
            textvariable=variable,
            font=("Consolas", 20, "bold"),
            fg=fg,
            bg="#263238"
        ).pack(
            anchor="w",
            padx=12,
            pady=(0, 10)
        )

    # ============================================================
    # VSL DATA INPUT
    # ============================================================
    def add_vsl_point(self):
        dialog = tk.Toplevel(
            self.root
        )
        dialog.title("Add VSL Point")
        dialog.geometry("320x180")
        dialog.transient(
            self.root
        )
        dialog.grab_set()

        length_var = tk.StringVar()
        intensity_var = tk.StringVar()

        tk.Label(
            dialog,
            text="Stripe Length (mm)"
        ).pack(
            pady=(15, 4)
        )

        tk.Entry(
            dialog,
            textvariable=length_var,
            justify="center"
        ).pack()

        tk.Label(
            dialog,
            text="Edge Emission Intensity"
        ).pack(
            pady=(8, 4)
        )

        tk.Entry(
            dialog,
            textvariable=intensity_var,
            justify="center"
        ).pack()

        def submit():
            try:
                L = float(
                    length_var.get()
                )
                I = float(
                    intensity_var.get()
                )

                if L < 0 or I <= 0:
                    raise ValueError

            except Exception:
                messagebox.showerror(
                    "Invalid data",
                    "Length ≥ 0 and intensity > 0 required."
                )
                return

            self.vsl_data.append(
                (L, I)
            )

            self.vsl_data.sort(
                key=lambda x: x[0]
            )

            self.refresh_tree(
                self.vsl_tree,
                self.vsl_data
            )

            self.redraw_vsl()

            dialog.destroy()

        tk.Button(
            dialog,
            text="ADD",
            bg="#1565C0",
            fg="white",
            command=submit
        ).pack(
            pady=15
        )

    def add_ses_point(self):
        dialog = tk.Toplevel(
            self.root
        )
        dialog.title("Add SES Point")
        dialog.geometry("320x180")
        dialog.transient(
            self.root
        )
        dialog.grab_set()

        x_var = tk.StringVar()
        intensity_var = tk.StringVar()

        tk.Label(
            dialog,
            text="Distance from Edge (mm)"
        ).pack(
            pady=(15, 4)
        )

        tk.Entry(
            dialog,
            textvariable=x_var,
            justify="center"
        ).pack()

        tk.Label(
            dialog,
            text="Edge Emission Intensity"
        ).pack(
            pady=(8, 4)
        )

        tk.Entry(
            dialog,
            textvariable=intensity_var,
            justify="center"
        ).pack()

        def submit():
            try:
                x = float(
                    x_var.get()
                )
                I = float(
                    intensity_var.get()
                )

                if x < 0 or I <= 0:
                    raise ValueError

            except Exception:
                messagebox.showerror(
                    "Invalid data",
                    "Distance ≥ 0 and intensity > 0 required."
                )
                return

            self.ses_data.append(
                (x, I)
            )

            self.ses_data.sort(
                key=lambda x: x[0]
            )

            self.refresh_tree(
                self.ses_tree,
                self.ses_data
            )

            self.redraw_ses()

            dialog.destroy()

        tk.Button(
            dialog,
            text="ADD",
            bg="#00897B",
            fg="white",
            command=submit
        ).pack(
            pady=15
        )

    def refresh_tree(
        self,
        tree,
        data
    ):
        for item in tree.get_children():
            tree.delete(
                item
            )

        for x, y in data:
            tree.insert(
                "",
                tk.END,
                values=(
                    f"{x:.6f}",
                    f"{y:.6f}"
                )
            )

    # ============================================================
    # CSV
    # ============================================================
    def import_vsl_csv(self):
        path = filedialog.askopenfilename(
            title="Import VSL CSV",
            filetypes=[
                ("CSV files", "*.csv"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        try:
            data = self.read_two_column_csv(
                path
            )
            self.vsl_data = data
            self.refresh_tree(
                self.vsl_tree,
                self.vsl_data
            )
            self.redraw_vsl()
            self.set_status(
                f"VSL CSV loaded: {os.path.basename(path)}"
            )

        except Exception as e:
            messagebox.showerror(
                "CSV error",
                str(e)
            )

    def import_ses_csv(self):
        path = filedialog.askopenfilename(
            title="Import SES CSV",
            filetypes=[
                ("CSV files", "*.csv"),
                ("All files", "*.*")
            ]
        )

        if not path:
            return

        try:
            data = self.read_two_column_csv(
                path
            )
            self.ses_data = data
            self.refresh_tree(
                self.ses_tree,
                self.ses_data
            )
            self.redraw_ses()
            self.set_status(
                f"SES CSV loaded: {os.path.basename(path)}"
            )

        except Exception as e:
            messagebox.showerror(
                "CSV error",
                str(e)
            )

    def read_two_column_csv(
        self,
        path
    ):
        rows = []

        with open(
            path,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as f:
            reader = csv.reader(
                f
            )

            for row in reader:
                if not row:
                    continue

                if row[0].strip().startswith(
                    "#"
                ):
                    continue

                if len(row) < 2:
                    continue

                try:
                    x = float(
                        row[0].strip()
                    )
                    y = float(
                        row[1].strip()
                    )
                except Exception:
                    # Header row
                    continue

                if x >= 0 and y > 0:
                    rows.append(
                        (x, y)
                    )

        if len(rows) < 3:
            raise ValueError(
                "CSV must contain at least 3 numeric data points."
            )

        rows.sort(
            key=lambda p: p[0]
        )

        return rows

    # ============================================================
    # VSL FIT
    # ============================================================
    @staticmethod
    def vsl_standard(
        L_cm,
        A,
        G,
        B
    ):
        # Numerically stable version near G = 0
        G = float(G)

        if abs(G) < 1e-10:
            return A * L_cm + B

        return (
            A
            * np.expm1(
                G * L_cm
            )
            / G
            + B
        )

    @staticmethod
    def vsl_linear_background(
        L_cm,
        A,
        G,
        C,
        B
    ):
        G = float(G)

        if abs(G) < 1e-10:
            return (
                A * L_cm
                + C * L_cm
                + B
            )

        return (
            A
            * np.expm1(
                G * L_cm
            )
            / G
            + C * L_cm
            + B
        )

    def fit_vsl(self):
        if len(self.vsl_data) < 4:
            messagebox.showwarning(
                "VSL data",
                "At least 4 VSL points are recommended."
            )
            return

        if not HAS_SCIPY:
            messagebox.showerror(
                "SciPy required",
                "VSL fitting requires scipy.optimize.curve_fit."
            )
            return

        L_mm = np.asarray(
            [p[0] for p in self.vsl_data],
            dtype=float
        )

        I = np.asarray(
            [p[1] for p in self.vsl_data],
            dtype=float
        )

        L_cm = L_mm / 10.0

        try:
            max_I = float(
                np.max(I)
            )

            if (
                "linear background"
                in self.vsl_fit_model_var.get()
            ):
                model = self.vsl_linear_background

                p0 = [
                    max_I / max(
                        np.max(L_cm),
                        1e-6
                    ),
                    10.0,
                    0.0,
                    max(
                        np.min(I) * 0.05,
                        0.0
                    )
                ]

                bounds = (
                    [
                        0.0,
                        -1000.0,
                        -np.inf,
                        -np.inf
                    ],
                    [
                        np.inf,
                        1000.0,
                        np.inf,
                        np.inf
                    ]
                )

            else:
                model = self.vsl_standard

                p0 = [
                    max_I / max(
                        np.max(L_cm),
                        1e-6
                    ),
                    10.0,
                    max(
                        np.min(I) * 0.05,
                        0.0
                    )
                ]

                bounds = (
                    [
                        0.0,
                        -1000.0,
                        -np.inf
                    ],
                    [
                        np.inf,
                        1000.0,
                        np.inf
                    ]
                )

            popt, pcov = curve_fit(
                model,
                L_cm,
                I,
                p0=p0,
                bounds=bounds,
                maxfev=100000
            )

            pred = model(
                L_cm,
                *popt
            )

            r2 = self.r_squared(
                I,
                pred
            )

            G = float(
                popt[1]
            )

            stderr = np.nan

            try:
                errors = np.sqrt(
                    np.diag(pcov)
                )
                stderr = float(
                    errors[1]
                )
            except Exception:
                pass

            self.vsl_fit = {
                "G_cm^-1": G,
                "G_stderr_cm^-1": stderr,
                "r2": r2,
                "params": popt,
                "model": model,
                "L_cm": L_cm,
                "I": I,
                "pred": pred
            }

            self.result_gain_var.set(
                f"{G:.4f} cm⁻¹"
            )

            self.vsl_status_var.set(
                f"VSL: FIT OK   G = {G:.4f} cm⁻¹   R² = {r2:.5f}"
            )

            self.set_status(
                f"VSL fit complete: G = {G:.4f} cm⁻¹"
            )

            self.redraw_vsl()
            self.redraw_result()

        except Exception as e:
            messagebox.showerror(
                "VSL fitting error",
                f"VSL fit failed:\n{e}"
            )

    # ============================================================
    # SES FIT
    # ============================================================
    @staticmethod
    def ses_exponential(
        x_cm,
        I0,
        alpha,
        B
    ):
        return (
            I0
            * np.exp(
                -alpha * x_cm
            )
            + B
        )

    def fit_ses(self):
        if len(self.ses_data) < 4:
            messagebox.showwarning(
                "SES data",
                "At least 4 SES points are recommended."
            )
            return

        if not HAS_SCIPY:
            messagebox.showerror(
                "SciPy required",
                "SES fitting requires scipy.optimize.curve_fit."
            )
            return

        x_mm = np.asarray(
            [p[0] for p in self.ses_data],
            dtype=float
        )

        I = np.asarray(
            [p[1] for p in self.ses_data],
            dtype=float
        )

        x_cm = x_mm / 10.0

        try:
            Imax = max(
                float(np.max(I)),
                1.0
            )

            p0 = [
                Imax,
                10.0,
                max(
                    float(np.min(I)) * 0.05,
                    0.0
                )
            ]

            bounds = (
                [
                    0.0,
                    0.0,
                    -np.inf
                ],
                [
                    np.inf,
                    10000.0,
                    np.inf
                ]
            )

            popt, pcov = curve_fit(
                self.ses_exponential,
                x_cm,
                I,
                p0=p0,
                bounds=bounds,
                maxfev=100000
            )

            pred = self.ses_exponential(
                x_cm,
                *popt
            )

            r2 = self.r_squared(
                I,
                pred
            )

            I0 = float(
                popt[0]
            )

            alpha = float(
                popt[1]
            )

            stderr = np.nan

            try:
                errors = np.sqrt(
                    np.diag(pcov)
                )
                stderr = float(
                    errors[1]
                )
            except Exception:
                pass

            self.ses_fit = {
                "I0": I0,
                "alpha_cm^-1": alpha,
                "alpha_stderr_cm^-1": stderr,
                "B": float(popt[2]),
                "r2": r2,
                "params": popt,
                "x_cm": x_cm,
                "I": I,
                "pred": pred
            }

            self.result_loss_var.set(
                f"{alpha:.4f} cm⁻¹"
            )

            self.ses_status_var.set(
                f"SES: FIT OK   α = {alpha:.4f} cm⁻¹   R² = {r2:.5f}"
            )

            self.set_status(
                f"SES fit complete: alpha = {alpha:.4f} cm⁻¹"
            )

            self.redraw_ses()
            self.redraw_result()

            self.calculate_material_gain(
                silent=True
            )

        except Exception as e:
            messagebox.showerror(
                "SES fitting error",
                f"SES fit failed:\n{e}"
            )

    # ============================================================
    # Material gain
    # ============================================================
    def calculate_material_gain(
        self,
        silent=False
    ):
        if self.vsl_fit is None:
            if not silent:
                messagebox.showwarning(
                    "VSL result",
                    "Fit VSL first."
                )
            return

        if self.ses_fit is None:
            if not silent:
                messagebox.showwarning(
                    "SES result",
                    "Fit SES first."
                )
            return

        try:
            gamma = float(
                self.gamma_var.get()
            )

            if not (
                0.0 < gamma <= 1.0
            ):
                raise ValueError

        except Exception:
            if not silent:
                messagebox.showerror(
                    "Invalid Γ",
                    "Confinement factor Γ must be > 0 and ≤ 1."
                )
            return

        G = self.vsl_fit[
            "G_cm^-1"
        ]

        alpha = self.ses_fit[
            "alpha_cm^-1"
        ]

        material_gain = (
            G + alpha
        ) / gamma

        self.result_material_gain_var.set(
            f"{material_gain:.4f} cm⁻¹"
        )

        self.result_gamma_var.set(
            f"{gamma:.4f}"
        )

    # ============================================================
    # Plotting
    # ============================================================
    def draw_empty_plot(
        self,
        canvas,
        text
    ):
        canvas.delete(
            "all"
        )

        W = max(
            canvas.winfo_width(),
            800
        )

        H = max(
            canvas.winfo_height(),
            450
        )

        canvas.create_text(
            W / 2,
            H / 2,
            text=text,
            fill="#607D8B",
            font=("Consolas", 12, "bold")
        )

    def draw_axes(
        self,
        canvas,
        xmin,
        xmax,
        ymin,
        ymax,
        xlabel,
        ylabel,
        title
    ):
        W = max(
            canvas.winfo_width(),
            800
        )

        H = max(
            canvas.winfo_height(),
            450
        )

        pl = 75
        pr = 30
        pt = 45
        pb = 65

        gw = W - pl - pr
        gh = H - pt - pb

        canvas.create_text(
            W / 2,
            18,
            text=title,
            fill="#FFFFFF",
            font=("맑은 고딕", 11, "bold")
        )

        for i in range(6):
            f = i / 5.0

            xx = pl + f * gw
            yy = pt + f * gh

            canvas.create_line(
                xx,
                pt,
                xx,
                H - pb,
                fill="#263238"
            )

            canvas.create_line(
                pl,
                yy,
                W - pr,
                yy,
                fill="#263238"
            )

            xv = xmin + f * (
                xmax - xmin
            )

            yv = ymax - f * (
                ymax - ymin
            )

            canvas.create_text(
                xx,
                H - pb + 16,
                text=f"{xv:.3g}",
                fill="#B0BEC5",
                font=("Consolas", 8),
                anchor="n"
            )

            canvas.create_text(
                pl - 8,
                yy,
                text=f"{yv:.3g}",
                fill="#B0BEC5",
                font=("Consolas", 8),
                anchor="e"
            )

        canvas.create_line(
            pl,
            pt,
            pl,
            H - pb,
            fill="#78909C"
        )

        canvas.create_line(
            pl,
            H - pb,
            W - pr,
            H - pb,
            fill="#78909C"
        )

        canvas.create_text(
            W / 2,
            H - 18,
            text=xlabel,
            fill="#FFFFFF",
            font=("맑은 고딕", 9, "bold")
        )

        canvas.create_text(
            20,
            H / 2,
            text=ylabel,
            fill="#FFFFFF",
            font=("맑은 고딕", 9, "bold"),
            angle=90
        )

        return pl, pr, pt, pb, gw, gh

    def plot_xy(
        self,
        canvas,
        x,
        y,
        pred=None,
        xlabel="x",
        ylabel="Intensity",
        title="",
        fit_label=""
    ):
        canvas.delete(
            "all"
        )

        x = np.asarray(
            x,
            dtype=float
        )

        y = np.asarray(
            y,
            dtype=float
        )

        if len(x) == 0:
            self.draw_empty_plot(
                canvas,
                "NO DATA"
            )
            return

        xmin = float(
            np.min(x)
        )
        xmax = float(
            np.max(x)
        )

        ymin_data = min(
            float(np.min(y)),
            0.0
        )

        ymax_data = float(
            np.max(y)
        )

        yrange = max(
            ymax_data - ymin_data,
            1.0
        )

        ymin = ymin_data - 0.08 * yrange
        ymax = ymax_data + 0.12 * yrange

        if xmax <= xmin:
            xmax = xmin + 1.0

        pl, pr, pt, pb, gw, gh = self.draw_axes(
            canvas,
            xmin,
            xmax,
            ymin,
            ymax,
            xlabel,
            ylabel,
            title
        )

        def px(v):
            return (
                pl
                + (v - xmin)
                / (xmax - xmin)
                * gw
            )

        def py(v):
            return (
                H_proxy(canvas)
                - pb
                - (v - ymin)
                / (ymax - ymin)
                * gh
            )

        # points
        for xi, yi in zip(
            x,
            y
        ):
            cx = px(xi)
            cy = py(yi)

            canvas.create_oval(
                cx - 4,
                cy - 4,
                cx + 4,
                cy + 4,
                fill="#FFFFFF",
                outline=""
            )

        if pred is not None:
            xx = np.linspace(
                xmin,
                xmax,
                300
            )

            if self.vsl_fit is not None and title.startswith("VSL"):
                p = self.vsl_fit[
                    "params"
                ]
                model = self.vsl_fit[
                    "model"
                ]

                yy = model(
                    xx / 10.0,
                    *p
                )
            elif self.ses_fit is not None and title.startswith("SES"):
                p = self.ses_fit[
                    "params"
                ]
                yy = self.ses_exponential(
                    xx / 10.0,
                    *p
                )
            else:
                yy = np.interp(
                    xx,
                    x,
                    pred
                )

            last = None

            for xi, yi in zip(
                xx,
                yy
            ):
                point = (
                    px(xi),
                    py(yi)
                )

                if last is not None:
                    canvas.create_line(
                        last[0],
                        last[1],
                        point[0],
                        point[1],
                        fill="#00E5FF",
                        width=2
                    )

                last = point

        if fit_label:
            canvas.create_text(
                W_proxy(canvas) - 20,
                pt + 10,
                text=fit_label,
                fill="#00E5FF",
                font=("Consolas", 9, "bold"),
                anchor="ne"
            )

    def redraw_vsl(self):
        if not self.vsl_data:
            self.draw_empty_plot(
                self.vsl_canvas,
                "VSL: add Length / Edge Emission Intensity"
            )
            return

        x = np.asarray(
            [p[0] for p in self.vsl_data]
        )

        y = np.asarray(
            [p[1] for p in self.vsl_data]
        )

        label = ""

        if self.vsl_fit:
            label = (
                f"G = {self.vsl_fit['G_cm^-1']:.3f} cm⁻¹   "
                f"R² = {self.vsl_fit['r2']:.5f}"
            )

        self.plot_xy(
            self.vsl_canvas,
            x,
            y,
            pred=(
                self.vsl_fit["pred"]
                if self.vsl_fit
                else None
            ),
            xlabel="Stripe Length (mm)",
            ylabel="Edge ASE / PL Intensity",
            title="VSL — Variable Stripe Length",
            fit_label=label
        )

    def redraw_ses(self):
        if not self.ses_data:
            self.draw_empty_plot(
                self.ses_canvas,
                "SES: add Distance / Edge Emission Intensity"
            )
            return

        x = np.asarray(
            [p[0] for p in self.ses_data]
        )

        y = np.asarray(
            [p[1] for p in self.ses_data]
        )

        label = ""

        if self.ses_fit:
            label = (
                f"α = {self.ses_fit['alpha_cm^-1']:.3f} cm⁻¹   "
                f"R² = {self.ses_fit['r2']:.5f}"
            )

        self.plot_xy(
            self.ses_canvas,
            x,
            y,
            pred=(
                self.ses_fit["pred"]
                if self.ses_fit
                else None
            ),
            xlabel="Distance from Edge (mm)",
            ylabel="Edge Emission Intensity",
            title="SES — Shifting Excitation Spot",
            fit_label=label
        )

    def redraw_result(self):
        self.result_canvas.delete(
            "all"
        )

        W = max(
            self.result_canvas.winfo_width(),
            850
        )

        H = max(
            self.result_canvas.winfo_height(),
            500
        )

        # ---------- Header ----------
        self.result_canvas.create_text(
            W / 2,
            30,
            text="EDGE EMISSION GAIN / LOSS SUMMARY",
            fill="#FFFFFF",
            font=("Consolas", 14, "bold")
        )

        # ---------- VSL box ----------
        self.result_canvas.create_rectangle(
            50,
            80,
            W / 2 - 20,
            210,
            fill="#263238",
            outline="#455A64"
        )

        self.result_canvas.create_text(
            75,
            105,
            text="VSL NET GAIN",
            fill="#90CAF9",
            font=("Consolas", 11, "bold"),
            anchor="w"
        )

        Gtext = (
            self.result_gain_var.get()
            if self.vsl_fit
            else "---- cm⁻¹"
        )

        self.result_canvas.create_text(
            75,
            155,
            text=Gtext,
            fill="#42A5F5",
            font=("Consolas", 27, "bold"),
            anchor="w"
        )

        if self.vsl_fit:
            self.result_canvas.create_text(
                75,
                190,
                text=f"R² = {self.vsl_fit['r2']:.5f}",
                fill="#B0BEC5",
                font=("Consolas", 9),
                anchor="w"
            )

        # ---------- SES box ----------
        self.result_canvas.create_rectangle(
            W / 2 + 20,
            80,
            W - 50,
            210,
            fill="#263238",
            outline="#455A64"
        )

        self.result_canvas.create_text(
            W / 2 + 45,
            105,
            text="SES OPTICAL LOSS",
            fill="#80CBC4",
            font=("Consolas", 11, "bold"),
            anchor="w"
        )

        Atext = (
            self.result_loss_var.get()
            if self.ses_fit
            else "---- cm⁻¹"
        )

        self.result_canvas.create_text(
            W / 2 + 45,
            155,
            text=Atext,
            fill="#26A69A",
            font=("Consolas", 27, "bold"),
            anchor="w"
        )

        if self.ses_fit:
            self.result_canvas.create_text(
                W / 2 + 45,
                190,
                text=f"R² = {self.ses_fit['r2']:.5f}",
                fill="#B0BEC5",
                font=("Consolas", 9),
                anchor="w"
            )

        # ---------- Material gain ----------
        self.result_canvas.create_rectangle(
            50,
            240,
            W - 50,
            370,
            fill="#263238",
            outline="#455A64"
        )

        self.result_canvas.create_text(
            75,
            265,
            text="OPTIONAL MATERIAL GAIN",
            fill="#CE93D8",
            font=("Consolas", 11, "bold"),
            anchor="w"
        )

        self.result_canvas.create_text(
            75,
            318,
            text=self.result_material_gain_var.get(),
            fill="#AB47BC",
            font=("Consolas", 27, "bold"),
            anchor="w"
        )

        self.result_canvas.create_text(
            W - 75,
            318,
            text=f"Γ = {self.result_gamma_var.get()}",
            fill="#B0BEC5",
            font=("Consolas", 10),
            anchor="e"
        )

        # ---------- Workflow diagram ----------
        self.result_canvas.create_text(
            W / 2,
            420,
            text="VSL → NET GAIN G      +      SES → LOSS α      →      (G + α) / Γ = MATERIAL GAIN",
            fill="#ECEFF1",
            font=("Consolas", 10, "bold")
        )

    def draw_motor_diagram(self):
        canvas = self.motor_canvas
        canvas.delete(
            "all"
        )

        W = max(
            canvas.winfo_width(),
            850
        )
        H = max(
            canvas.winfo_height(),
            500
        )

        canvas.create_text(
            W / 2,
            35,
            text="FUTURE BLADE / SLIT MOTOR ARCHITECTURE",
            fill="#FFFFFF",
            font=("Consolas", 13, "bold")
        )

        # sample
        canvas.create_rectangle(
            180,
            H / 2 - 45,
            W - 180,
            H / 2 + 45,
            fill="#37474F",
            outline="#78909C",
            width=2
        )

        canvas.create_text(
            W / 2,
            H / 2,
            text="SAMPLE / THIN FILM",
            fill="#FFFFFF",
            font=("Consolas", 12, "bold")
        )

        # laser stripe
        canvas.create_rectangle(
            210,
            H / 2 - 15,
            W / 2,
            H / 2 + 15,
            fill="#1565C0",
            outline=""
        )

        canvas.create_text(
            355,
            H / 2 - 28,
            text="EXCITATION STRIPE",
            fill="#90CAF9",
            font=("Consolas", 9, "bold")
        )

        # blade
        blade_x = 430

        canvas.create_rectangle(
            blade_x - 4,
            H / 2 - 100,
            blade_x + 4,
            H / 2 + 100,
            fill="#ECEFF1",
            outline="#FFFFFF"
        )

        canvas.create_text(
            blade_x,
            H / 2 + 125,
            text="MOVING BLADE / SLIT",
            fill="#FFCC80",
            font=("Consolas", 10, "bold")
        )

        # motor
        canvas.create_rectangle(
            blade_x - 80,
            H / 2 + 160,
            blade_x + 80,
            H / 2 + 210,
            fill="#455A64",
            outline="#90A4AE"
        )

        canvas.create_text(
            blade_x,
            H / 2 + 185,
            text="BSC201 + DRV250",
            fill="#FFFFFF",
            font=("Consolas", 10, "bold")
        )

        # arrows
        canvas.create_line(
            250,
            H / 2 - 100,
            W - 220,
            H / 2 - 100,
            fill="#FF9800",
            width=2,
            arrow=tk.LAST
        )

        canvas.create_text(
            W / 2,
            H / 2 - 120,
            text="VSL: blade position → stripe length L",
            fill="#FFCC80",
            font=("Consolas", 9)
        )

        canvas.create_line(
            220,
            H / 2 + 260,
            650,
            H / 2 + 260,
            fill="#26A69A",
            width=2,
            arrow=tk.LAST
        )

        canvas.create_text(
            435,
            H / 2 + 280,
            text="SES: spot position → unpumped distance x",
            fill="#80CBC4",
            font=("Consolas", 9)
        )

        if not self.motor.connected:
            canvas.create_text(
                W / 2,
                70,
                text="ANALYSIS-ONLY SKELETON — MOTOR MOTION DISABLED",
                fill="#FF9800",
                font=("Consolas", 9, "bold")
            )

    # ============================================================
    # Utility
    # ============================================================
    @staticmethod
    def r_squared(
        y,
        y_pred
    ):
        y = np.asarray(
            y,
            dtype=float
        )

        y_pred = np.asarray(
            y_pred,
            dtype=float
        )

        ss_res = np.sum(
            (y - y_pred) ** 2
        )

        ss_tot = np.sum(
            (y - np.mean(y)) ** 2
        )

        if ss_tot <= 0:
            return float("nan")

        return (
            1.0
            - ss_res / ss_tot
        )

    def clear_vsl(self):
        self.vsl_data = []
        self.vsl_fit = None
        self.result_gain_var.set(
            "---- cm⁻¹"
        )
        self.vsl_status_var.set(
            "VSL: STANDBY"
        )
        self.refresh_tree(
            self.vsl_tree,
            self.vsl_data
        )
        self.redraw_vsl()
        self.redraw_result()

    def clear_ses(self):
        self.ses_data = []
        self.ses_fit = None
        self.result_loss_var.set(
            "---- cm⁻¹"
        )
        self.result_material_gain_var.set(
            "---- cm⁻¹"
        )
        self.ses_status_var.set(
            "SES: STANDBY"
        )
        self.refresh_tree(
            self.ses_tree,
            self.ses_data
        )
        self.redraw_ses()
        self.redraw_result()

    def set_status(
        self,
        text
    ):
        self.status_bar.config(
            text=text
        )

    # ============================================================
    # Standardized CSV export
    # ============================================================
    def save_vsl_csv(self):
        if len(self.vsl_data) < 1:
            messagebox.showwarning(
                "VSL data",
                "저장할 VSL 데이터가 없습니다."
            )
            return

        metadata = prompt_metadata(
            self.root,
            "VSL",
            defaults={
                "Geometry": "Edge",
                "Condition": self.vsl_wavelength_var.get() or "ASE",
            },
            geometry_options=["Edge"],
        )

        if metadata is None:
            return

        metadata["Condition"] = (
            metadata.get("Condition")
            or self.vsl_wavelength_var.get()
            or "ASE"
        )

        path = filedialog.asksaveasfilename(
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )

        if not path:
            return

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
                        "DataRole": "VSL",
                        "FitModel": self.vsl_fit_model_var.get(),
                        "FitGain_cm^-1": (
                            self.vsl_fit["G_cm^-1"]
                            if self.vsl_fit else ""
                        ),
                        "FitR2": (
                            self.vsl_fit["r2"]
                            if self.vsl_fit else ""
                        ),
                        "SelectedWavelength": self.vsl_wavelength_var.get(),
                    }
                )

                f.write(
                    "Length_mm,Edge_Emission_Intensity"
                    + os.linesep
                )

                for length, intensity in self.vsl_data:
                    f.write(
                        f"{float(length):.8f},{float(intensity):.8f}"
                        + os.linesep
                    )

            messagebox.showinfo(
                "저장 완료",
                f"표준 VSL CSV 저장 완료: {path}"
            )

        except Exception as e:
            messagebox.showerror(
                "VSL CSV 저장 오류",
                str(e)
            )

    def save_ses_csv(self):
        if len(self.ses_data) < 1:
            messagebox.showwarning(
                "SES data",
                "저장할 SES 데이터가 없습니다."
            )
            return

        metadata = prompt_metadata(
            self.root,
            "SES",
            defaults={
                "Geometry": "Edge",
                "Condition": self.ses_wavelength_var.get() or "ASE",
            },
            geometry_options=["Edge"],
        )

        if metadata is None:
            return

        metadata["Condition"] = (
            metadata.get("Condition")
            or self.ses_wavelength_var.get()
            or "ASE"
        )

        path = filedialog.asksaveasfilename(
            initialfile=build_filename(metadata),
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")]
        )

        if not path:
            return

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
                        "DataRole": "SES",
                        "FitEquation": "I(x)=I0*exp(-alpha*x)+B",
                        "FitLoss_cm^-1": (
                            self.ses_fit["alpha_cm^-1"]
                            if self.ses_fit else ""
                        ),
                        "FitR2": (
                            self.ses_fit["r2"]
                            if self.ses_fit else ""
                        ),
                        "SelectedWavelength": self.ses_wavelength_var.get(),
                    }
                )

                f.write(
                    "Distance_mm,Edge_Emission_Intensity"
                    + os.linesep
                )

                for distance, intensity in self.ses_data:
                    f.write(
                        f"{float(distance):.8f},{float(intensity):.8f}"
                        + os.linesep
                    )

            messagebox.showinfo(
                "저장 완료",
                f"표준 SES CSV 저장 완료: {path}"
            )

        except Exception as e:
            messagebox.showerror(
                "SES CSV 저장 오류",
                str(e)
            )


    # ============================================================
    # Motor placeholders
    # ============================================================
    def motor_connect_placeholder(self):
        messagebox.showinfo(
            "Motor skeleton",
            "현재 버전에서는 모터 이동을 비활성화했습니다.\n\n"
            "다음 단계에서 BSC201 + DRV250 실제 연결과\n"
            "blade/slit position control을 연결할 수 있습니다."
        )

    def motor_home_placeholder(self):
        messagebox.showinfo(
            "Motor skeleton",
            "HOME sequence는 다음 단계에서 연결합니다."
        )

    def motor_vsl_placeholder(self):
        messagebox.showinfo(
            "Motor skeleton",
            "AUTO VSL SCAN은 다음 단계에서\n"
            "blade position → stripe length → CCD/PM acquisition\n"
            "순서로 연결합니다."
        )

    def motor_ses_placeholder(self):
        messagebox.showinfo(
            "Motor skeleton",
            "AUTO SES SCAN은 다음 단계에서\n"
            "spot position → edge emission → acquisition\n"
            "순서로 연결합니다."
        )

    def motor_stop_placeholder(self):
        self.motor.stop()
        self.motor_status_var.set(
            "Motor: STOP command registered (hardware currently disabled)"
        )

# ------------------------------------------------------------
# Canvas helper functions
# ------------------------------------------------------------
def W_proxy(canvas):
    return max(
        canvas.winfo_width(),
        800
    )


def H_proxy(canvas):
    return max(
        canvas.winfo_height(),
        450
    )


if __name__ == "__main__":
    root = tk.Tk()
    app = EdgeEmissionSuite(root)
    root.mainloop()

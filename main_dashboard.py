import os
import sys
import subprocess
import tkinter as tk
from tkinter import messagebox


class LabAutomationMainboard:
    """OMDL Optical Characterization - Main Dashboard."""

    def __init__(self, window):
        self.window = window
        self.window.title("OMDL Optical Characterization Dashboard")
        self.window.geometry("760x930")
        self.window.minsize(680, 820)
        self.window.config(bg="#0F172A")

        self.current_python = sys.executable
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)

        self.build_ui()

    def build_ui(self):
        header = tk.Frame(self.window, bg="#1E293B", height=92)
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header,
            text="🔬 OMDL",
            font=("맑은 고딕", 20, "bold"),
            fg="#F8FAFC",
            bg="#1E293B",
        ).pack(anchor="w", padx=30, pady=(16, 0))

        tk.Label(
            header,
            text="Optical Characterization & Measurement System",
            font=("맑은 고딕", 10),
            fg="#94A3B8",
            bg="#1E293B",
        ).pack(anchor="w", padx=32, pady=(2, 0))

        menu_frame = tk.Frame(self.window, bg="#0F172A", padx=28, pady=18)
        menu_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            menu_frame,
            text="MEASUREMENT & CHARACTERIZATION",
            font=("맑은 고딕", 9, "bold"),
            fg="#64748B",
            bg="#0F172A",
        ).pack(anchor="w", pady=(0, 7))

        self.programs = [
            {
                "title": "PL / ASE 측정",
                "subtitle": "실시간 스펙트럼 · Power · Peak / Integrated Intensity · CSV 저장",
                "file": os.path.join("measurement", "pl_ase.py"),
                "args": [],
                "color": "#2563EB",
            },
            {
                "title": "자동 모터 측정 / Scan",
                "subtitle": "BSC201 + DRV250 · PL/ASE 앱의 Motor Scan 탭 바로 실행",
                "file": os.path.join("measurement", "pl_ase.py"),
                "args": ["--motor"],
                "color": "#0891B2",
            },
            {
                "title": "Absorption 측정 · 300 l/mm",
                "subtitle": "Kymera 328i 300 l/mm · 4-window stitching · 200–1100 nm",
                "file": os.path.join("measurement", "absorption.py"),
                "args": [],
                "color": "#059669",
            },
            {
                "title": "Edge Emission · VSL / SES",
                "subtitle": "VSL Net Gain G · SES Optical Loss α · Blade / Slit 자동화 skeleton",
                "file": os.path.join("measurement", "edge_vsl_ses.py"),
                "args": [],
                "color": "#DC2626",
            },
            {
                "title": "Beam Profiler",
                "subtitle": "FLIR CMOS · Beam Size · FWHM · 1/e² · Beam Area",
                "file": os.path.join("measurement", "beam_profiler.py"),
                "args": [],
                "color": "#D97706",
            },
            {
                "title": "안정성 / Photostability 측정",
                "subtitle": "시간에 따른 PL / ASE 변화 · Degradation 분석",
                "file": os.path.join("measurement", "stability.py"),
                "args": [],
                "color": "#7C3AED",
            },
        ]

        for program in self.programs:
            self.create_program_button(menu_frame, program)

        tk.Label(
            menu_frame,
            text="DATA ANALYSIS",
            font=("맑은 고딕", 9, "bold"),
            fg="#64748B",
            bg="#0F172A",
        ).pack(anchor="w", pady=(16, 7))

        self.create_program_button(
            menu_frame,
            {
                "title": "CSV 그래프 / 데이터 분석",
                "subtitle": "PL · ASE · Absorption · Beam · VSL · SES · Stability · MotorScan · Filter / Overlay",
                "file": os.path.join("analysis", "csv_graph_analysis.py"),
                "args": [],
                "color": "#475569",
            },
        )

        tk.Label(
            menu_frame,
            text="HARDWARE / CALIBRATION",
            font=("맑은 고딕", 9, "bold"),
            fg="#64748B",
            bg="#0F172A",
        ).pack(anchor="w", pady=(16, 7))

        self.create_program_button(
            menu_frame,
            {
                "title": "Motor Calibration Test",
                "subtitle": "BSC201 / DRV250 · ND filter calibration scan",
                "file": os.path.join("hardware", "motor_test.py"),
                "args": [],
                "color": "#0F766E",
            },
        )

        notice = tk.LabelFrame(
            self.window,
            text="  SYSTEM NOTE  ",
            font=("맑은 고딕", 9, "bold"),
            fg="#F59E0B",
            bg="#1E293B",
            padx=12,
            pady=8,
        )
        notice.pack(fill=tk.X, padx=28, pady=(0, 10))

        tk.Label(
            notice,
            text=(
                "• 하드웨어를 사용하는 측정 프로그램은 동시에 실행하지 않는 것을 권장합니다.\n"
                "• 프로그램은 이 dashboard 파일을 기준으로 프로젝트 내부 경로의 .py 파일을 실행합니다.\n"
                "• CSV는 표준 metadata / filename 규칙을 사용하며, 공통 저장 로직은 common/omdl_csv_utils.py에 있습니다."
            ),
            font=("맑은 고딕", 8),
            fg="#CBD5E1",
            bg="#1E293B",
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X)

        self.lbl_status = tk.Label(
            self.window,
            text=self.get_environment_text(),
            font=("맑은 고딕", 8),
            fg="#10B981",
            bg="#1E293B",
            pady=5,
        )
        self.lbl_status.pack(fill=tk.X, side=tk.BOTTOM)

    def create_program_button(self, parent, program):
        card = tk.Frame(parent, bg="#1E293B", bd=1, relief=tk.RIDGE)
        card.pack(fill=tk.X, pady=4)

        button = tk.Button(
            card,
            text=program["title"],
            font=("맑은 고딕", 11, "bold"),
            bg=program["color"],
            fg="white",
            activebackground=program["color"],
            activeforeground="white",
            width=24,
            height=2,
            bd=0,
            cursor="hand2",
            command=lambda p=program: self.open_program(p),
        )
        button.pack(side=tk.LEFT, padx=8, pady=8)

        tk.Label(
            card,
            text=program["subtitle"],
            font=("맑은 고딕", 8),
            fg="#CBD5E1",
            bg="#1E293B",
            anchor="w",
            justify=tk.LEFT,
        ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 12))

    def open_program(self, program):
        target_path = os.path.join(self.base_dir, program["file"])
        if not os.path.isfile(target_path):
            messagebox.showerror(
                "파일을 찾을 수 없습니다",
                f"프로그램 파일을 찾지 못했습니다.\n\n{target_path}",
            )
            return

        try:
            subprocess.Popen(
                [self.current_python, target_path, *program.get("args", [])],
                cwd=self.base_dir,
            )
            self.lbl_status.config(
                text=f"실행됨: {program['file']}",
                fg="#10B981",
            )
        except Exception as e:
            messagebox.showerror(
                "실행 오류",
                f"{program['title']} 실행 중 오류가 발생했습니다.\n\n{e}",
            )
            self.lbl_status.config(
                text="프로그램 실행 실패",
                fg="#F43F5E",
            )

    def get_environment_text(self):
        env_name = os.path.basename(os.path.dirname(self.current_python))
        return f"Python 환경: {env_name}  |  Dashboard: {os.path.basename(__file__)}"


if __name__ == "__main__":
    root = tk.Tk()
    app = LabAutomationMainboard(root)
    root.mainloop()

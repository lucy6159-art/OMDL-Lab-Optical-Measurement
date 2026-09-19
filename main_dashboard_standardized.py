import tkinter as tk
from tkinter import messagebox
import os
import sys
import subprocess


class LabAutomationMainboard:
    """OMDL Optical Characterization - Main Dashboard"""

    def __init__(self, window):
        self.window = window
        self.window.title("OMDL Optical Characterization Dashboard")
        self.window.geometry("760x930")
        self.window.minsize(680, 820)
        self.window.config(bg="#0F172A")

        # 현재 대시보드를 실행한 Python 환경을 그대로 사용
        self.current_python = sys.executable

        # 대시보드 파일이 있는 폴더를 기준으로 모든 프로그램 실행
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)

        self.build_ui()

    def build_ui(self):
        # =========================================================
        # Header
        # =========================================================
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

        # =========================================================
        # Main menu
        # =========================================================
        menu_frame = tk.Frame(self.window, bg="#0F172A", padx=28, pady=18)
        menu_frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            menu_frame,
            text="MEASUREMENT & CHARACTERIZATION",
            font=("맑은 고딕", 9, "bold"),
            fg="#64748B",
            bg="#0F172A",
        ).pack(anchor="w", pady=(0, 7))

        # 명시적으로 실제 파일명을 지정한다.
        # 따라서 sub_xxx.py.py 같은 이중 확장자를 절대로 만들거나 찾지 않는다.
        self.programs = [
            {
                "title": "PL / ASE 측정",
                "subtitle": "실시간 스펙트럼 · Power · Peak / Integrated Intensity · CSV 저장",
                "file": "sub_ase_finder_PL_ASE_power_graphs_UI_clean(1).py",
                "fallbacks": [
                    "sub_ase_finder_PL_ASE_tabs_motor_scan_BSC201_DRV250(2).py",
                    "sub_ase_finder_PL_ASE_power_graphs_UI_clean(1).py",
                    "sub_ase_finder_PL_ASE_power_graphs_UI_clean.py",
                ],
                "color": "#2563EB",
            },
            {
                "title": "자동 모터 측정 / Scan",
                "subtitle": "BSC201 + DRV250 · 위치별 Power / PL / ASE 자동 측정",
                "file": "sub_ase_finder_PL_ASE_tabs_motor_scan_BSC201_DRV250_standardized.py",
                "fallbacks": [
                    "sub_ase_finder_BSC201_DRV250.py",
                ],
                "color": "#0891B2",
            },
            {
                "title": "Absorption 측정 · 300 l/mm",
                "subtitle": "Kymera 328i 300 l/mm · 4-window stitching · 200–1100 nm",
                "file": "sub_absorption_measurement_300lmm_standardized.py",
                "fallbacks": [
                    "sub_absorption_measurement_300lmm(1).py",
                    "sub_absorption_measurement_deuterium_halogen_csv(1).py",
                    "sub_absorption_measurement.py",
                    "sub_absorption_measurement_deuterium_halogen_csv.py",
                ],
                "color": "#059669",
            },
            {
                "title": "Edge Emission · VSL / SES",
                "subtitle": "VSL Net Gain G · SES Optical Loss α · 향후 Blade / Slit 모터 자동화",
                "file": "sub_edge_emission_VSL_SES_standardized.py",
                "fallbacks": [
                    "sub_edge_emission_VSL_SES(1).py",
                ],
                "color": "#DC2626",
            },
            {
                "title": "Beam Profiler",
                "subtitle": "FLIR CMOS · Beam Size · FWHM · 1/e² · Beam Area",
                "file": "sub_beam_profiler_FLIR_advanced_standardized.py",
                "fallbacks": [
                    "sub_beam_profiler_FLIR_advanced(2).py",
                    "sub_beam_profiler_FLIR_advanced.py",
                    "sub_beam_profiler.py",
                ],
                "color": "#D97706",
            },
            {
                "title": "안정성 / Photostability 측정",
                "subtitle": "시간에 따른 PL / ASE 변화 · Degradation 분석",
                "file": "sub_stability_continuous_laser_standardized.py",
                "fallbacks": [
                    "sub_stability_continuous_laser(2).py",
                    "sub_stability.py",
                ],
                "color": "#7C3AED",
            },
        ]

        for program in self.programs:
            self.create_program_button(menu_frame, program)

        # =========================================================
        # Analysis section
        # =========================================================
        tk.Label(
            menu_frame,
            text="DATA ANALYSIS",
            font=("맑은 고딕", 9, "bold"),
            fg="#64748B",
            bg="#0F172A",
        ).pack(anchor="w", pady=(16, 7))

        graph = {
            "title": "CSV 그래프 / 데이터 분석",
            "subtitle": "PL · ASE · Absorption 등 여러 CSV를 불러와 개별 / 중첩 그래프 비교",
            "file": "sub_csv_to_graph_analysis_standardized.py",
            "fallbacks": [
                "sub_csv to graph_analysis(1).py",
                "sub_csv to graph_analysis.py",
            ],
            "color": "#475569",
        }
        self.create_program_button(menu_frame, graph)

        # =========================================================
        # Bottom notice
        # =========================================================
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
                "• 프로그램은 현재 대시보드와 같은 폴더의 .py 파일을 직접 실행합니다.\n"
                "• 파일명이 바뀐 경우 해당 프로그램의 'file' 항목만 수정하면 됩니다."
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

    def find_program(self, program):
        candidates = [program["file"]] + program.get("fallbacks", [])
        for filename in candidates:
            path = os.path.join(self.base_dir, filename)
            if os.path.isfile(path):
                return path
        return None, candidates

    def open_program(self, program):
        result = self.find_program(program)

        if isinstance(result, tuple):
            _, candidates = result
            messagebox.showerror(
                "파일을 찾을 수 없습니다",
                "해당 프로그램 파일을 찾지 못했습니다.\n\n"
                + "\n".join(f"• {name}" for name in candidates)
                + f"\n\n현재 폴더:\n{self.base_dir}",
            )
            return

        target_path = result

        try:
            subprocess.Popen(
                [self.current_python, target_path],
                cwd=self.base_dir,
            )
            self.lbl_status.config(
                text=f"실행됨: {os.path.basename(target_path)}",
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

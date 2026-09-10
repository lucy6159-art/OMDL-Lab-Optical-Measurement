import tkinter as tk
from tkinter import messagebox
import os
import sys
import subprocess

class LabAutomationMainboard:
    def __init__(self, window):
        self.window = window
        self.window.title("🔬 OMDL Optical Characterization Integrated System")
        self.window.geometry("650x700") # 주의사항 배치 공간을 고려해 높이를 640에서 700으로 최적화
        self.window.config(bg="#0F172A") # 고급스러운 네이비 다크 톤
        
        # 현재 배치 파일이 열어준 아나콘다 가상환경(lab_env)의 파이썬 엔진 절대 경로
        self.current_python = sys.executable

        # --- 작업 경로 설정 (한글/공백 경로 완벽 대응) ---
        # 현재 실행 중인 main_dashboard.py 파일의 절대 폴더 경로를 구해서 작업 디렉토리로 고정합니다.
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        os.chdir(self.base_dir)

        # --- 상단 타이틀 ---
        title_label = tk.Label(
            self.window, 
            text="Optical Characterization Integrated System", 
            font=("맑은 고딕", 16, "bold"), 
            fg="#F8FAFC", bg="#1E293B", pady=15
        )
        title_label.pack(fill=tk.X)

        # --- 버튼 프레임 ---
        menu_frame = tk.Frame(self.window, bg="#0F172A", padx=40, pady=10)
        menu_frame.pack(fill=tk.BOTH, expand=True)

        # --- 🟢 [정밀 수정 완료] 대시보드 텍스트 설명과 실제 서브 프로그램 파일명 매칭 교정 🟢 ---
        self.systems = {
            "1. LIVE ACQUISITION\n(실시간 스펙트럼+스냅샷 스펙트럼 캡처 및 CSV 저장)": "ase_finder",     # sub_ase_finder.py 실행
            "2. AUTOMATED ENERGY SCAN\n(전동 모터 스텝 제어 + ASE 임계치 점 그래프 매핑)": "energy_scan", # sub_energy_scan.py 실행
            "3. ABSORPTION SPECTROSCOPY\n(Reference 보정 기반 실시간 흡수도 측정)": "absorption_measurement",
            "4. FOURIER IMAGING & E-K DIAGRAM TRANSFORM\n(BFP 푸리에 변환 인터페이스 + Wave Vector k공간 분산 매핑)": "beam_profiler",
            "5. PHOTOSTABILITY MEASUREMENT\n(레이저 어닐링 효과 및 Degradation 분석)": "stability"
        }

        # 버튼 색상 (각 시스템의 고유 컬러 테마 매칭)
        colors = ["#1E293B", "#0284C7", "#0D9488", "#EA580C", "#7C3AED"]

        # 1번부터 5번까지 버튼 생성 및 이벤트 바인딩
        for i, (menu_text, sys_name) in enumerate(self.systems.items()):
            btn = tk.Button(
                menu_frame,
                text=menu_text,
                font=("맑은 고딕", 10, "bold"),
                bg=colors[i],
                fg="white",
                height=2,
                bd=3,
                cursor="hand2",
                command=lambda s=sys_name: self.open_sub_vi(s)
            )
            btn.pack(fill=tk.X, pady=6)

        # 🟢 --- 하단 버튼 밑 남는 공간에 노티스(주의사항) 라벨 추가 ---
        notice_frame = tk.LabelFrame(
            self.window, 
            text=" ⚠️ SYSTEM OPERATING NOTICE (동시 실행 주의사항) ", 
            font=("맑은 고딕", 9, "bold"), 
            fg="#F43F5E", bg="#1E293B", padx=12, pady=10
        )
        notice_frame.pack(fill=tk.X, padx=40, pady=(10, 20))

        notice_text = (
            "• 하드웨어 리소스 점유 규칙에 따라 [1번]과 [4번] 창은 동시에 실행 가능합니다.\n"
            "• 그 외의 서브 VI들은 장치 포트(COM/VISA) 충돌 방지를 위해 단독 구동을 권장합니다.\n"
            "• 동시 구동 시 카메라 및 분광기 연결 에러가 발생하면 창을 닫고 재접속해 주세요."
        )
        lbl_notice = tk.Label(
            notice_frame, 
            text=notice_text, 
            font=("맑은 고딕", 9), 
            fg="#E2E8F0", bg="#1E293B", justify=tk.LEFT, anchor="w"
        )
        lbl_notice.pack(fill=tk.X)

        # --- 하단 상태 표시줄 ---
        self.lbl_status = tk.Label(
            self.window, 
            text=f"시스템 상태: 아나콘다 구동 중 ({os.path.basename(os.path.dirname(self.current_python))})", 
            font=("맑은 고딕", 9), 
            fg="#10B981", bg="#1E293B", pady=5
        )
        self.lbl_status.pack(fill=tk.X, side=tk.BOTTOM)

    def open_sub_vi(self, sys_name):
        """윈도우 CMD 경로 오류를 완벽히 차단하고 백그라운드로 서브 VI를 띄우는 함수"""
        # 현재 파일이 .py.py 인지 .py 인지 자동 검증
        target_file = f"sub_{sys_name}.py.py"
        target_path = os.path.join(self.base_dir, target_file)
        
        if not os.path.exists(target_path):
            target_file = f"sub_{sys_name}.py"
            target_path = os.path.join(self.base_dir, target_file)
        
        # 파일 존재 여부 검증
        if not os.path.exists(target_path):
            messagebox.showerror(
                "파일 누락", 
                f"폴더 내에 서브 프로그램 파일이 없습니다.\n\n"
                f"확인 대상: sub_{sys_name}.py.py 또는 sub_{sys_name}.py\n"
                f"현재 경로: {self.base_dir}"
            )
            return

        try:
            # 아나콘다 커널 가상환경 세션 그대로 유지하면서 독립 윈도우 프로세스 오픈 (절대 경로 적용)
            subprocess.Popen([self.current_python, target_path])
            print(f"🚀 [성공] {target_file} 서브 시스템이 독립 팝업으로 기동되었습니다.")
            
        except Exception as e:
            messagebox.showerror("실행 에러", f"서브 시스템 구동 중 오류 발생:\n{e}")

if __name__ == "__main__":
    root = tk.Tk()
    app = LabAutomationMainboard(root)
    root.mainloop()

import sys
from pathlib import Path as _Path
_PROJECT_ROOT = _Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import os
import sys
import time
import csv
import pyvisa
import tkinter as tk
from common.omdl_csv_utils import prompt_metadata, build_filename, write_metadata

try:
    from pylablib.devices import Thorlabs
except ImportError:
    print("❌ pylablib 라이브러리가 설치되어 있지 않습니다.")
    sys.exit()

def scan_continuous_200mm_roundtrip():
    print("=" * 80)
    print("  ND FILTER CALIBRATION: 100mm ONE-WAY (200mm ROUND TRIP) FAST SCAN")
    print("=" * 80)
    
    # ---------------------------------------------------------
    # STEP 1: 모터 연결 및 초고속 스피드 세팅 유지
    # ---------------------------------------------------------
    devices = Thorlabs.list_kinesis_devices()
    if not devices:
        print("❌ FAIL: 연결된 모터 컨트롤러를 찾을 수 없습니다.")
        return
        
    serial_no = devices[0][0]
    motor = None
    pm = None
    
    try:
        motor = Thorlabs.KinesisMotor(serial_no)
        
        # 🚀 만족하셨던 그 쾌속 스피드 (2천만) 완벽 고정
        TARGET_VELOCITY = 20000000  
        TARGET_ACCEL    = 5000000   
        motor.setup_velocity(max_velocity=TARGET_VELOCITY, acceleration=TARGET_ACCEL)
        print(f"🟢 SUCCESS: 모터 연결 완료 (S/N: {serial_no}). 초고속 스피드 장전 완료.")
        
        # ---------------------------------------------------------
        # STEP 2: 파워미터 연결
        # ---------------------------------------------------------
        rm = pyvisa.ResourceManager()
        available_resources = rm.list_resources()
        pm_address = next((res for res in available_resources if "0x1313" in res and "INSTR" in res), None)
        
        if pm_address is None:
            print("❌ FAIL: Thorlabs 파워미터가 없습니다. USB를 뺐다 꽂아주세요.")
            motor.close()
            return
            
        pm = rm.open_resource(pm_address)
        pm.timeout = 2000 
        print(f"🟢 SUCCESS: 파워미터 연결 성공!")

        # ---------------------------------------------------------
        # 🤖 STEP 3: 0점 연동 및 편도 100mm(왕복 200mm) 경로 매핑
        # ---------------------------------------------------------
        print("\n" + "=" * 65)
        print(" 🤖 [STEP 3] 시작점 연동 및 수치상 100mm(약 343만 스텝) 경로 매핑")
        print("=" * 65)
        
        zero_pos = motor.get_position() 
        print(f"    -> 현재 위치를 시작점(0점)으로 고정했습니다! (내부 스텝: {zero_pos})")
        
        STEPS_PER_MM = 34304  
        # 🔥 수치상 편도 1000mm 적용 (실제 기계에서는 필터 끝까지 도달하는 거리) 🔥
        TOTAL_MM = 1100.0  
        
        limit_max_pos = zero_pos + int(TOTAL_MM * STEPS_PER_MM) # 수치상 100mm 타겟
        center_pos = zero_pos + int((TOTAL_MM / 2) * STEPS_PER_MM) # 수치상 50mm 중앙 복귀
        
        print(f"\n 💡 편도 100mm (왕복 200mm) 경로 계산 완료!")
        print(f"   - 시작점 (0mm) : {zero_pos} Steps")
        print(f"   - 반환점 (1000mm): {limit_max_pos} Steps (여기까지 내려가야 진짜 끝입니다)")

        # ---------------------------------------------------------
        # 🚀 STEP 4: 딱 1회 왕복 궤적 (총 200mm 이동)
        # ---------------------------------------------------------
        scan_sequences = [
            ("CYCLE_UP (0->1000mm)", limit_max_pos),
            ("CYCLE_DOWN (1000->0mm)", zero_pos)
        ]

        # ---------------------------------------------------------
        # 🚀 STEP 5: 실시간 연속 스캔 진행 및 CSV 저장
        # ---------------------------------------------------------
        print("\n" + "=" * 65)
        print(f" 🚀 [STEP 5] 초고속 논스톱 스캔 시작 (왕복 200mm)")
        print("=" * 65)
        
        # Standardized OMDL filename / metadata.
        root = tk.Tk()
        root.withdraw()

        metadata = prompt_metadata(
            root,
            "MotorScan",
            defaults={
                "SampleID": "CAL",
                "Material": "Filter",
                "Amount": "NA",
                "Geometry": "Optics",
                "Condition": "FilterScan",
            },
            geometry_options=["Optics"],
        )

        root.destroy()

        if metadata is None:
            print("저장 metadata 입력이 취소되어 스캔을 중단합니다.")
            return

        metadata["Condition"] = metadata.get("Condition") or "FilterScan"

        csv_filename = build_filename(metadata)
        print(f"측정 결과는 [{csv_filename}] 파일에 저장됩니다.")

        with open(csv_filename, mode='w', newline='', encoding='utf-8-sig') as file:
            write_metadata(
                file,
                metadata,
                {
                    "DataRole": "MotorScan",
                    "CalibrationTarget": "ND Filter",
                    "ScanMode": "RoundTrip200mm",
                    "StepsPerMM": STEPS_PER_MM,
                }
            )
            writer = csv.writer(file)
            writer.writerow([
                "Cycle_Phase",
                "Absolute_Step",
                "Program_Position_mm",
                "Power_mW"
            ])

            for phase_name, target_pos in scan_sequences:
                print(f"\n 🔄 진행 시퀀스: {phase_name}")
                print("-" * 50)
                
                motor.move_to(target_pos)
                time.sleep(0.1) 
                
                while motor.is_moving():
                    current_pos = motor.get_position()
                    
                    try:
                        power = float(pm.query('MEAS:POW?')) * 1000.0
                    except:
                        power = 0.0
                    
                    # 파이썬 프로그램 상의 mm 위치 (실제 위치와 비례함)
                    current_mm = abs(current_pos - zero_pos) / STEPS_PER_MM
                    
                    print(f" 📍 프로그램 위치: {current_mm:>5.2f} mm | Power: {power:>8.4f} mW")
                    writer.writerow([phase_name, current_pos, round(current_mm, 3), round(power, 4)])
                    file.flush() 
                    
                    time.sleep(0.02) 
                
                motor.wait_for_stop()
                
        # ---------------------------------------------------------
        # 🎯 STEP 6: 스캔 종료 및 필터 중앙 복귀
        # ---------------------------------------------------------
        print("\n" + "=" * 65)
        print(" 🎯 [STEP 6] 스캔 완료 및 필터 중앙 복귀")
        print("=" * 65)
        
        print(f" -> 필터의 딱 중간 지점으로 복귀합니다...")
        motor.move_to(center_pos)
        motor.wait_for_stop()
        
        print(f"\n🎉 1회 왕복(총 200mm) 풀 스캔이 완벽하게 끝났습니다!")
        
    except KeyboardInterrupt:
        print("\n\n🛑 [비상 정지] 사용자가 강제 중단했습니다!")
        
    except Exception as e:
        print(f"\n❌ CRITICAL ERROR during execution: {e}")
        
    finally:
        print("\n[정리 작업] 장비 연결을 해제합니다...")
        if pm is not None:
            try: pm.close()
            except: pass
        if motor is not None:
            try: motor.close()
            except: pass

if __name__ == "__main__":
    scan_continuous_200mm_roundtrip()

import os
import sys
import ctypes
from ctypes import c_int, byref, create_string_buffer

# 1. 경로 설정
current_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
andor_driver_path = r"C:\Program Files\Andor SOLIS"

try:
    os.add_dll_directory(current_dir)
    os.add_dll_directory(andor_driver_path)
except AttributeError:
    pass
os.environ['PATH'] = current_dir + os.pathsep + andor_driver_path + os.pathsep + os.environ['PATH']

print("🚀 Andor C SDK Direct 통합 통신을 시작합니다...")

# ==========================================
# 1단계: Andor CCD 카메라 (atmcd64d.dll) 제어
# ==========================================
print("\n📷 --- 1단계: CCD 카메라 (iDus) 직접 연결 ---")
cam_lib = None
camera_success = False

try:
    cam_lib = ctypes.windll.LoadLibrary("atmcd64d")
    print("✅ 카메라 DLL (atmcd64d) 로드 성공!")
    
    path_bytes = current_dir.encode('utf-8')
    error_code = cam_lib.Initialize(path_bytes)
    print(f"📡 Initialize 응답 코드: {error_code}")
    
    if error_code == 20002:
        print("🎉 Andor CCD 카메라 하드웨어 연동 성공!")
        camera_success = True
        
        status = c_int(0)
        cam_lib.GetStatus(byref(status))
        print(f"📷 카메라 실시간 물리 상태 코드: {status.value}")
    else:
        print(f"❌ Initialize 실패 (에러 코드: {error_code}).")

except Exception as e:
    print(f"❌ 카메라 직접 제어 실패: {e}")


# ==========================================
# 2단계: Kymera 328i 분광기 (ATSpectrograph.dll) 제어
# ==========================================
print("\n📡 --- 2단계: Kymera 328i 분광기 직접 연결 ---")
spec_lib = None
spec_success = False

try:
    # 💡 순수 C DLL 로드 시도 (CS가 없는 파일)
    dll_names = ["ATSpectrograph", "ATSpectrograph64"]
    for dll_name in dll_names:
        try:
            spec_lib = ctypes.windll.LoadLibrary(dll_name)
            print(f"✅ 분광기 메인 DLL ({dll_name}) 로드 성공!")
            break
        except Exception:
            continue
            
    if spec_lib is None:
        raise FileNotFoundError("CS가 붙지 않은 순수 ATSpectrograph.dll 파일을 찾을 수 없습니다.")
    
    # 1. 분광기 라이브러리 초기화
    print("🔄 분광기 하드웨어 세션 초기화 중...")
    init_func = None
    
    # 64비트 SDK 메인 API 진입점 탐색
    for name in ["ATSpectrographInitialize", "ATSpectrograph_Initialize", "ShamrockInitialize"]:
        if hasattr(spec_lib, name):
            init_func = getattr(spec_lib, name)
            print(f"🎯 매칭된 초기화 함수: {name}")
            break

    if init_func is not None:
        init_err = init_func(b"")
        print(f"📡 분광기 초기화 응답 코드: {init_err}")
        
        # 20202 = SHAMROCK_SUCCESS / ATSPECTROGRAPH_SUCCESS
        if init_err == 20202:
            print("✅ 분광기 라이브러리 세션 활성화 완료!")
            
            # 2. 연결된 분광기 장치 수 파악
            get_num_func = None
            for name in ["ATSpectrographGetNumberDevices", "ATSpectrograph_GetNumberDevices", "ShamrockGetNumberDevices"]:
                if hasattr(spec_lib, name):
                    get_num_func = getattr(spec_lib, name)
                    break
                    
            if get_num_func is not None:
                spec_count = c_int(0)
                get_num_func(byref(spec_count))
                print(f"📡 드라이버가 인식한 분광기 장치 개수 = {spec_count.value}개")
                
                if spec_count.value > 0:
                    print("🎉 [최종 성공] Kymera 328i 분광기 하드웨어가 완벽히 인식되었습니다!!!")
                    spec_success = True
                    
                    # 장비 일련번호(S/N) 출력 테스트
                    try:
                        for sn_name in ["ATSpectrographGetSerialNumber", "ShamrockGetSerialNumber"]:
                            if hasattr(spec_lib, sn_name):
                                serial = create_string_buffer(64)
                                getattr(spec_lib, sn_name)(0, serial)
                                print(f"🆔 분광기 일련번호: {serial.value.decode('utf-8')}")
                                break
                    except Exception as e:
                        print(f"⚠️ 일련번호 가져오기 실패: {e}")
                else:
                    print("⚠️ 드라이버 초기화는 끝났으나 실제 연결된 물리 장치를 찾지 못했습니다.")
            else:
                print("❌ 에러: GetNumberDevices 함수를 DLL 내에서 식별하지 못했습니다.")
        else:
            print(f"❌ 분광기 초기화 동작 실패 (응답 코드: {init_err})")
    else:
        print("❌ 에러: DLL 내부에 초기화(Initialize) 함수가 존재하지 않습니다.")

except Exception as e:
    print(f"❌ 분광기 직접 제어 중 예외 발생: {e}")


# ==========================================
# 3단계: 안전하게 리소스 해제
# ==========================================
print("\n🔒 --- 3단계: 안전한 장비 해제 ---")
if camera_success and cam_lib is not None:
    try:
        cam_lib.ShutDown()
        print("🔒 CCD 카메라 장비 세션이 안전하게 종료되었습니다.")
    except Exception as e:
        print(f"⚠️ 카메라 해제 중 에러: {e}")

if spec_success and spec_lib is not None:
    try:
        close_func = None
        for name in ["ATSpectrographClose", "ATSpectrograph_Close", "ShamrockClose"]:
            if hasattr(spec_lib, name):
                close_func = getattr(spec_lib, name)
                break
        if close_func:
            close_func()
        print("🔒 분광기 장치 세션이 안전하게 종료되었습니다.")
    except Exception as e:
        print(f"⚠️ 분광기 해제 중 에러: {e}")

if camera_success and spec_success:
    print("\n🏁 [최종 성공] 드디어 카메라와 분광기 통신을 모두 완벽하게 뚫었습니다!!! 고생하셨습니다!")
else:
    print("\n🏁 [최종 결과] 분광기 파일 매칭을 마저 완료해 주세요.")

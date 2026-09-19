# device_manager.py
import os
import ctypes
from ctypes import c_int, byref

class AndorDeviceManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(AndorDeviceManager, cls).__new__(cls)
            cls._instance.is_initialized = False
            cls._instance.cam_lib = None
            cls._instance.spec_lib = None
            cls._instance.camera_connected = False
            cls._instance.spec_connected = False
        return cls._instance

    def initialize_devices(self):
        if self.is_initialized:
            print("📡 장치가 이미 초기화되어 활성화 상태입니다.")
            return True

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        current_dir = project_root
        andor_driver_path = r"C:\Program Files\Andor SOLIS"

        try:
            os.add_dll_directory(current_dir)
            os.add_dll_directory(andor_driver_path)
        except AttributeError:
            pass
        os.environ['PATH'] = current_dir + os.pathsep + andor_driver_path + os.pathsep + os.environ['PATH']

        # 1. 카메라 연결
        try:
            self.cam_lib = ctypes.windll.LoadLibrary("atmcd64d")
            path_bytes = current_dir.encode('utf-8')
            if self.cam_lib.Initialize(path_bytes) == 20002:
                self.camera_connected = True
                print("📷 Andor CCD 카메라 연결 완료!")
        except Exception as e:
            print(f"❌ 카메라 드라이버 로드 실패: {e}")

        # 2. 분광기 연결
        try:
            self.spec_lib = ctypes.windll.LoadLibrary("ATSpectrograph")
            init_func = None
            for name in ["ATSpectrographInitialize", "ATSpectrograph_Initialize", "ShamrockInitialize"]:
                if hasattr(self.spec_lib, name):
                    init_func = getattr(self.spec_lib, name)
                    break

            if init_func and init_func(b"") == 20202:
                self.spec_connected = True
                print("📡 Kymera 분광기 연결 완료!")
        except Exception as e:
            print(f"❌ 분광기 드라이버 로드 실패: {e}")

        self.is_initialized = self.camera_connected and self.spec_connected
        return self.is_initialized

    def close_devices(self):
        if self.camera_connected and self.cam_lib:
            self.cam_lib.ShutDown()
            self.camera_connected = False
            print("🔒 카메라 세션 해제 완료.")
        if self.spec_connected and self.spec_lib:
            close_func = None
            for name in ["ATSpectrographClose", "ATSpectrograph_Close", "ShamrockClose"]:
                if hasattr(self.spec_lib, name):
                    close_func = getattr(self.spec_lib, name)
                    break
            if close_func:
                close_func()
            self.spec_connected = False
            print("🔒 분광기 세션 해제 완료.")
        self.is_initialized = False

# 전역에서 단일하게 참조할 수 있는 객체 수출
andor_devices = AndorDeviceManager()

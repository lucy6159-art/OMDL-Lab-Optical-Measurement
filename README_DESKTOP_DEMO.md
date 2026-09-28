# Desktop development mode

연구실 장비를 사용할 수 없는 개인 PC에서도 통합 GUI 개발을 계속할 수 있도록 하드웨어 시뮬레이션 모드를 추가했습니다.

## 실행

Windows에서는 `main_dashboard_demo.bat`를 더블클릭하거나:

```powershell
python main_dashboard.py --demo
```

으로 실행합니다.

## 시뮬레이션되는 장비

- Andor CCD: 1024×255 CCD, PL/ASE 스펙트럼 생성, 2-D CCD frame 생성
- Shamrock/Kymera: wavelength 설정 및 가상 calibration
- SC10 Shutter: open / close 상태 전환
- Power Meter: 약 1.2 mW 부근의 변동 신호
- BSC201/DRV250: 실제 이동 없이 가상 위치 변화
- FLIR Blackfly S: 가상 beam frame을 acquisition thread로 지속 생성

## 중요한 점

`--demo`를 사용하지 않으면 기존 실제 하드웨어 adapter를 사용합니다. 따라서 연구실 PC에서 사용할 때 별도의 simulation 설정을 바꿀 필요가 없습니다.

Simulation mode에서는 실제 COM port, VISA resource, Andor DLL, Shamrock DLL, PySpin, Kinesis에 접근하지 않습니다.

## 테스트

```powershell
python tests/smoke_test.py
```

이 테스트는 simulation mode로 모든 탭 생성, 6개 장비 연결, 스펙트럼/CCD image/Power Meter/Motor/FLIR 흐름을 확인합니다.

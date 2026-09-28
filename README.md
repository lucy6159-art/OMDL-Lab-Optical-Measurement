# Lab Optical Measurement / OMDL

연구실 광학 측정 및 분석용 Python 프로그램입니다.

## Project structure

```text
Lab-Optical-Measurement/
│
├─ main_dashboard.py
│
├─ measurement/
│  ├─ pl_ase.py
│  ├─ absorption.py
│  ├─ beam_profiler.py
│  ├─ stability.py
│  └─ edge_vsl_ses.py
│
├─ analysis/
│  └─ csv_graph_analysis.py
│
├─ hardware/
│  ├─ motor_test.py
│  ├─ device_manager.py
│  └─ spectrometer_test.py
│
├─ common/
│  └─ omdl_csv_utils.py
│
├─ docs/
│  └─ measurement_format.md
│
├─ requirements.txt
└─ .gitignore
```

## Main Dashboard

`main_dashboard.py`가 프로젝트의 시작점입니다.

대시보드에서 다음 프로그램을 실행할 수 있습니다.

- PL / ASE
- 자동 Motor Scan
- Absorption 300 l/mm
- Edge Emission VSL / SES
- Beam Profiler
- Photostability
- CSV Graph / Data Analysis
- Motor Calibration Test

## CSV standard

모든 표준화된 측정 CSV는 다음 이름 규칙을 사용합니다.

```text
YYYYMMDD_SampleID_Material_Amount_Geometry_Measurement_Condition_Rxx.csv
```

예:

```text
20260919_S01_MAPbBr3_0p10umol_Edge_VSL_780nm_R01.csv
```

파일 내부에는 `#`로 시작하는 metadata가 먼저 기록됩니다. 주요 필드는 다음과 같습니다.

- Date
- SampleID
- Material
- Amount
- Geometry
- Measurement
- Condition
- Replicate

공통 저장 / metadata 처리는 `common/omdl_csv_utils.py`에서 담당합니다.

## Graph analysis

`analysis/csv_graph_analysis.py`는 표준 metadata를 우선 사용해 파일을 분류하고 다음 분석을 지원합니다.

- PL / ASE
- Absorption
- Beam Profile
- VSL
- SES
- Stability
- Motor Scan

CSV를 여러 개 선택한 뒤 `Individual / Overlay` 방식으로 비교할 수 있으며, SampleID / Material / Amount / Geometry / Measurement / Condition / Replicate 필터를 사용해 같은 실험 조건의 파일만 추릴 수 있습니다.

## Hardware

실제 장비 연결 프로그램은 제조사 SDK / Driver가 필요합니다.

주요 장비 예시:

- Andor iDus / Kymera 328i / Shamrock
- Thorlabs SC10 shutter
- Thorlabs BSC201 + DRV250
- Power meter
- FLIR Blackfly S

Andor DLL 및 FLIR PySpin SDK는 이 저장소에서 제공하지 않습니다.

## Important

하드웨어 측정 프로그램은 동일한 장비를 여러 프로세스에서 동시에 사용하는 것을 피하는 것이 좋습니다.

실험 데이터 자체는 Git 저장소에 계속 쌓기보다 별도의 데이터 저장 위치를 사용하고, Git에는 코드와 문서 및 필요하다면 작은 테스트 CSV만 두는 방식을 권장합니다.

## Desktop development / demo mode

장비를 사용할 수 없는 PC에서는 다음과 같이 실행하면 실제 하드웨어를 건드리지 않는 simulation mode로 전체 GUI를 계속 개발할 수 있습니다.

```powershell
python main_dashboard.py --demo
```

또는 Windows의 `main_dashboard_demo.bat`를 실행합니다. 자세한 내용은 `README_DESKTOP_DEMO.md`를 참고하세요.

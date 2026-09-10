# Lab Optical Measurement

연구실 광학 측정 및 분석용 Python 프로그램 모음입니다.

현재 프로젝트는 실험 목적에 따라 **PL/ASE 측정**, **Beam Profiling**, **Gradient/Motor Scan** 기능을 분리하여 관리합니다.

## 1. PL / ASE Acquisition

일반적인 PL/ASE 스펙트럼 측정용 프로그램입니다.

### 주요 장비
- Andor CCD
- Andor Shamrock Spectrometer
- Thorlabs SC10 Shutter
- Thorlabs Power Meter

### 주요 기능
- CCD Exposure 설정 및 적용값 확인
- Shamrock 중심 파장 설정 및 확인
- SC10 Shutter Open / Close
- 실시간 PL / ASE Spectrum
- Power 표시
- Peak Intensity / Integrated Intensity
- Spectrum Capture
- 여러 Spectrum을 한 그래프에 색상별 누적 표시
- Power vs Peak Intensity
- Power vs Integrated Intensity
- CSV / PNG 저장
- Beam Profiler와 연동하는 Energy Density 계산 구조

### 관련 파일
- `sub_ase_finder_PL_ASE.py`
- `sub_ase_finder_PL_ASE_accumulated.py`
- `sub_ase_finder_PL_ASE_power_graphs.py`
- `sub_ase_finder_PL_ASE_power_graphs_UI_clean.py`

## 2. FLIR Beam Profiler

FLIR CMOS 카메라를 이용하여 beam intensity distribution과 beam size를 분석합니다.

### Camera
- Model: `BFS-U3-122S6C-C`
- S/N: `25322395`
- Pixel size: `3.45 µm`
- Sensor: `4096 × 3000`

### Optical Configuration
- Objective: M Plan Apo 10× 계열
- Imaging / tube lens: Thorlabs Achromatic Doublet
- Configuration: 50 / 100 / 200 mm
- 현재 실험에서는 50 mm configuration을 주요 후보로 사용

### 주요 기능
- FLIR 실제 영상 acquisition
- 355 nm / 532 nm configuration
- 50 / 100 / 200 mm configuration 선택
- Rotation correction / Auto rotation
- Mouse ROI selection
- 특정 point 클릭 → crosshair
- 선택점의 horizontal / vertical intensity profile
- FWHM beam size
- 1/e² beam size
- 1/e² area
- FWHM area
- Effective area
- Beam analysis 결과 저장
- Energy Density 계산용 beam area 제공

### 관련 파일
- `sub_beam_profiler_FLIR.py.py`
- `sub_beam_profiler_FLIR_advanced.py`

## 3. Gradient / Motor Scan

평상시 PL/ASE 측정과 별도로 사용하는 자동 스캔 프로그램입니다.

### Motor
- Controller: Thorlabs BSC201
- Stage: DRV250
- S/N: `40368774`

### 목적
모터를 이동시키면서 각 위치에서 Power 및 PL/ASE 데이터를 기록하여 변화량을 분석합니다.

### 주요 기능
- Motor connection
- Motor movement test
- Scan Start / Stop
- Motor position 기록
- Power 기록
- PL/ASE spectrum 기록
- Peak intensity 기록
- Integrated intensity 기록
- Scan result CSV 저장

### 관련 파일
- `sub_ase_finder_BSC201_DRV250.py`

## 4. Energy Density Integration

최종적으로 PL/ASE 측정과 Beam Profiler를 동시에 사용하여 실시간 Energy Density를 확인하는 것을 목표로 합니다.

```text
FLIR Beam Profiler
        │
        ├── Beam size
        └── Beam area
                │
                ▼
Power Meter ── Pulse Energy
Rep. Rate ────┘
                │
                ▼
          Energy Density
                │
                ▼
          PL / ASE 분석
```

현재는 Beam Profiler의 beam area와 Power Meter / repetition rate를 연결하여 Energy Density를 업데이트하는 방향으로 개발 중입니다.

## 5. Project Structure

```text
Lab-Optical-Measurement/
│
├── sub_ase_finder_PL_ASE.py
├── sub_ase_finder_PL_ASE_accumulated.py
├── sub_ase_finder_PL_ASE_power_graphs.py
├── sub_ase_finder_PL_ASE_power_graphs_UI_clean.py
│
├── sub_beam_profiler_FLIR.py.py
├── sub_beam_profiler_FLIR_advanced.py
│
├── sub_ase_finder_BSC201_DRV250.py
│
├── device_manager.py
├── main_dashboard.py
├── spectrometer_test.py
└── ...
```

장비 SDK, DLL, 측정 결과 및 기타 생성 파일은 `.gitignore`를 통해 Git 관리 대상에서 제외합니다.

## 6. Software Environment

주요 Python 구성 요소:

- Python
- Tkinter
- NumPy
- PySerial
- PyVISA
- Pillow
- PySpin / Spinnaker SDK (FLIR)
- pylablib (Thorlabs motor)

실제 장비와 연결하여 사용하는 프로그램이므로 각 장비의 제조사 SDK / Driver가 함께 설치되어 있어야 합니다.

## 7. Git Workflow

기능을 수정하거나 추가한 뒤 의미 있는 단위로 Commit을 남깁니다.

```text
Code modification
      ↓
git add
      ↓
git commit
      ↓
git push
```

예시:

```text
Add FLIR beam profiler with ROI and beam area analysis
Add accumulated PL/ASE spectra
Add power relationship graphs
Fix SC10 shutter control
```

## 8. Development Notes

실제 광학 장비와 연결되는 코드이므로 장비 제어부를 수정할 때는 다음을 확인합니다.

- 장비 연결 상태를 먼저 확인
- Acquisition 중 중복 명령을 피함
- SC10 Open / Close 상태를 명확하게 관리
- 실제 측정 데이터와 테스트 데이터를 구분
- Beam size calibration은 optical configuration별로 관리
- Energy Density 계산에 사용하는 beam area 정의를 명확하게 기록

## 9. Current Development Goal

최종 목표:

```text
        FLIR Beam Profiler
               │
        Beam Size / Area
               │
               ▼
Power Meter ── Energy Density ── PL / ASE Spectrum
                                  │
                                  ├── Peak
                                  ├── Integrated
                                  └── Power dependence
```

즉,

**Beam Profile → Beam Area → Energy Density → PL/ASE**

가 실험 중 자연스럽게 연결되는 통합 광학 측정 시스템을 구축하는 것을 목표로 합니다.

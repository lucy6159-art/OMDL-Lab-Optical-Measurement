# OMDL Optical Measurement & Characterization System

Clean deployable GUI build. The measurement tabs share one HardwareManager.

## UI
- Main window starts maximized at 1920x1200 (minimum 1400x900).
- Every measurement tab has a vertical scrollbar and mouse-wheel scrolling.
- PL / ASE keeps the numbered 1–6 control stack in one column; item 6 (Measurement Control) remains reachable by scrolling.
- Hardware status remains a 6-row x 1-column vertical stack.

## Hardware
- Andor SDK2 CCD
- Andor Shamrock/Kymera spectrograph
- Thorlabs SC10 shutter (default COM8)
- Thorlabs PM100D via TLPM
- Thorlabs BSC201/DRV250 motor
- FLIR Blackfly S / PySpin

Manufacturer SDKs are external dependencies and are not redistributed here.

## Deploy
Extract the folder contents into `C:\LabAutomation` (or replace that project folder). Then run `APPLY_CLEAN_V16.bat`.
The cleanup script removes legacy Python GUI copies and versioned `main_dashboard(n).py` files before launching the canonical build.

Current tabs:
1. PL / ASE
2. Threshold + Motor Scan
3. Absorption
4. VSL / SES
5. Beam Profiler
6. Fourier Analysis
7. Photostability

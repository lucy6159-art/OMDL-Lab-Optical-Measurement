# OMDL Hardware-Integrated GUI

This release changes the architecture so that the main dashboard owns a single `HardwareManager` instance. Measurement tabs receive the same manager via `app.hw` instead of opening their own instrument sessions.

## Shared hardware

- Andor CCD: existing SDK2 `atmcd64d.dll` ctypes path
- Shamrock / Kymera: existing Shamrock DLL ctypes path
- SC10: persistent pyserial session, 9600 baud
- Power Meter: persistent PyVISA resource
- BSC201 + DRV250: PyLabLib Kinesis, configured by serial number
- FLIR Blackfly S: PySpin with a dedicated acquisition thread

## Connection policy

The main dashboard automatically starts the **core optical connections** (Andor, Shamrock, SC10, Power Meter) in a background thread. Motor and FLIR are intentionally user-started from the top `CONNECTION CONTROL` panel so the GUI does not move a stage or start a camera stream unexpectedly.

The top hardware status panel is updated from the manager's state callbacks. Power Meter polling runs independently at a low rate and updates the shared power display.

## Configuration

Edit `hardware/hardware_config.json` for persistent identifiers:

- `sc10.port`: e.g. `COM5`
- `power_meter.resource`: e.g. `USB0::...::INSTR`
- `motor.serial_number`: default `40368774`
- `flir.serial_number`: default `25322395`

Blank Power Meter resource triggers USB discovery. A blank SC10 port remains disconnected rather than guessing a COM port.

## Fourier CCD frame

`hardware/andor.py` includes `acquire_image(width, height)` for an explicit 2-D detector acquisition. This is separate from the 1-D spectrum helper. The GUI requests 1024 × 255 by default to match the laboratory detector description; the actual detector response is always used rather than synthetic data.

## Running

Use the existing `main_dashboard.bat`. It should continue to run `main_dashboard.py` from the project root.

## Verification performed in the development environment

- Python syntax compilation for all project Python files
- Import test for `main_dashboard` and `HardwareManager`
- GUI startup smoke test under Xvfb

Physical hardware was not available in this development environment, so no claim of live instrument communication is made here.

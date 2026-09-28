# OMDL GUI v7 – Common Front Panel Layout

Top common area was reorganized for direct visual use:

- LEFT: six hardware tiles. Each tile is the connect/disconnect control and changes red/green/yellow by state.
- CENTER: stacked shared information in this order:
  1. LASER SPEC
  2. POWER METER – LIVE MEASUREMENT
  3. BEAM AREA & DENSITY, including ND filter selection/calibration
- RIGHT: SAVE CSV panel with current filename and `SAVE CURRENT CSV`.
- BOTTOM: CSV / experiment metadata remains available across the full width.

The global Acquisition controls remain removed. Measurement start/stop is owned by each measurement tab.

For a personal PC without laboratory hardware, run `main_dashboard_demo.bat` or:

```powershell
python main_dashboard.py --demo
```

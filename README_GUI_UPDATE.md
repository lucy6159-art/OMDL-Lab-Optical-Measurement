# OMDL GUI update v3

Bright LabVIEW-style GUI package.

## Included
- `main_dashboard.py`: integrated front panel with persistent top hardware/acquisition panel.
- `measurement/pl_ase.py`: PL/ASE tab.
- `measurement/threshold_motor_scan.py`: unified Threshold + Motor Scan tab with four separate threshold plots and two motor plots.
- `measurement/absorption.py`: absorption tab with readable formula panels.
- `measurement/edge_vsl_ses.py`: VSL and SES side-by-side plots.
- `measurement/beam_profiler.py`: live/off placeholder camera, draggable ROI, automatic peak/normalized profiles.
- `measurement/fourier_analysis.py`: CMOS check view, full CCD frame view, k-space map and center cuts.
- `measurement/stability.py`: photostability settings and degradation plot.
- `analysis/csv_graph_analysis.py`: CSV plotting panel.
- `hardware/motor_test.py`: motor calibration panel.
- `common/omdl_gui.py`: shared theme and plotting helpers.

## Camera OFF behavior
No synthetic camera frame is shown. When PySpin or a FLIR camera is unavailable, the live image area explicitly displays `CAMERA OFF / NO LIVE FRAME`.

## Important
The GUI layer does not fabricate hardware connection states or measurements. Real instrument drivers/SDKs must be connected through the exposed module hooks.

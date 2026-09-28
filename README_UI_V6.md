# OMDL GUI v6 UI changes

## Main top panel
- Hardware status is now shown as six large red/green rectangular buttons.
- Clicking a device box connects it when OFF and disconnects it when CONNECTED.
- The separate `CONNECTION CONTROL` panel was removed.
- The global `ACQUISITION ON/OFF/CAPTURE` panel was removed because measurement start/stop belongs to each measurement tab.
- `SAVE CURRENT CSV` remains in the experiment metadata section.

## Beam density workflow
1. Open the `Beam Profiler` tab.
2. Drag an ROI around the beam.
3. Select `FWHM ellipse`, `1/e² ellipse`, or `D4σ ellipse`.
4. Click `USE SELECTED AREA` in the Beam Profiler tab.
5. Back on the main panel, `GET AREA FROM BEAM PROFILER` loads that area and the power/energy density values update automatically.

## ND filter panel
- The ND wheel display is now an explicit `ND FILTER` selector.
- The selected ND value immediately shows the ideal transmission.
- `CALIBRATION TABLE` opens the current ideal/measured transmission table.
- This UI is currently a calculation/bookkeeping control; it does not command physical ND-wheel movement.

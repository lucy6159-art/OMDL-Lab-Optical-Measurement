# OMDL GUI V10 — Top Front Panel Compact Layout

Updated from V9 based on the requested top-panel layout.

## UI changes
- Hardware panel narrowed to leave more horizontal room for measurement readouts.
- Hardware buttons reduced in size and arranged as a compact 3×2 matrix, centered vertically and horizontally inside the hardware panel.
- Top title/header height reduced.
- Laser Spec and Power Meter remain stacked in the center with clearer individual fields.
- Beam Area & Density uses separate large readout cells for:
  - Area
  - Power
  - Repetition rate
  - Power density
  - Energy density
- Power density and Energy density cells receive extra horizontal width so the values stay readable.
- CSV metadata and the generated filename/save button remain in the lower strip.

## Demo / test
Run the demo batch file or:

```powershell
python main_dashboard.py --demo
```

Smoke test:

```powershell
python tests/smoke_test.py
```

Validated in Simulation Mode: `SMOKE TEST PASSED`.

# OMDL GUI v9 — Top Front Panel Cleanup

Changes from v8:
- Reduced the hardware status buttons from large stretched panels to compact 2-row controls.
- Removed the large right-side Save CSV panel.
- Reworked Laser Spec into four readable metric blocks.
- Reworked Power Meter into separate Power / Average / Min / Max blocks.
- Reworked Beam Area & Density into a clear 1→2→3 workflow: get area, check ND filter, read density.
- Moved the generated filename into a dedicated editable-looking readonly field beside the Save button in the CSV metadata section.
- Kept Disconnect All as a small secondary control.
- PL/ASE tab controls remain unchanged from v8.

Demo / simulation mode is supported with `main_dashboard_demo.bat` or `python main_dashboard.py --demo`.

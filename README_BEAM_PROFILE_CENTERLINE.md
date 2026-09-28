# Beam Profiler UI update

- Drag a rectangular ROI on the live frame.
- The ROI center is marked with green horizontal/vertical crosshair lines.
- The horizontal plot uses the exact center row of the ROI.
- The vertical plot uses the exact center column of the ROI.
- Profile x-axis is physical distance from the ROI center in mm using the pixel pitch.
- Beam metrics (FWHM, 1/e², D4σ) are calculated from those center-line profiles.
- Peak metric still reports the brightest pixel inside the selected ROI.

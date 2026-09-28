# Fourier Analysis v14

UI workflow added:
- Explicit working convention: CCD X → kx, CCD Y → wavelength/energy.
- K mapping and E–K diagram are separate visible steps.
- Slit condition is shown as a spatial selection before the spectrometer; it is not treated as a CCD crop.
- E = hc/λ and kx = (2π/λ) sin θx are displayed with the workflow.
- Beam Profiler camera source selector: FLIR Blackfly S vs Thorlabs CMOS.
- FLIR uses the shared PySpin adapter; Thorlabs CMOS selection is presented as an SDK integration point until the exact Thorlabs camera model/SDK is supplied.

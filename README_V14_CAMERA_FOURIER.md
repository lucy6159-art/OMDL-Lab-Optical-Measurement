# OMDL GUI v14 — Camera selection + Fourier/E–K cleanup

## Beam Profiler camera source
- Select exactly one beam-imaging source in the Beam Profiler tab:
  - FLIR Blackfly S: uses the shared PySpin adapter.
  - Thorlabs CMOS: UI selection is present, but the exact Thorlabs camera model/SDK is not present in the current project, so the real acquisition adapter is intentionally not fabricated. `LOAD IMAGE / DEMO` remains available.
- ROI, center-line profile, beam metrics, and area calculation are shared regardless of camera source.

## Fourier Analysis concept flow
The tab now presents the working convention explicitly:

`CCD X pixel → emission angle θx → kx`

`CCD Y pixel → wavelength λ → photon energy E`

`2D intensity → I(E, kx) → E–K diagram`

Displayed formulas:
- `kx = (2π/λ) sin θx`
- `E = hc/λ`, numerically `E[eV] = 1239.84 / λ[nm]`

The UI separates:
1. Raw CCD frame in detector/pixel space
2. K mapping of detector X to kx
3. Final E–K diagram

The slit setting is described as a spatial selection condition before the spectrometer. A narrow slit selects a smaller real-space region and reduces spatial averaging; it is not treated as a crop of the CCD E–K axes.

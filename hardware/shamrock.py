from __future__ import annotations

import ctypes
import os
from typing import Optional

from .base import ConnectionState, LockedAdapter


class ShamrockSpectrograph(LockedAdapter):
    """Andor Shamrock/Kymera DLL wrapper."""

    def __init__(self, driver_dir: Optional[str] = None):
        super().__init__("Shamrock")
        self.driver_dir = driver_dir or r"C:\Program Files\Andor Solis"
        self.dll = None
        self.wavelength_nm: Optional[float] = None
        self._dll_handles: list[object] = []

    def _add_dll_dir(self, path: str) -> None:
        try:
            if os.path.isdir(path) and hasattr(os, "add_dll_directory"):
                self._dll_handles.append(os.add_dll_directory(path))
        except Exception:
            pass

    def _load_dll(self):
        candidates = [
            os.path.join(self.driver_dir, "ShamrockCIF.dll"),
            os.path.join(self.driver_dir, "Shamrock64.dll"),
            os.path.join(self.driver_dir, "ATSpectrograph64.dll"),
            "ShamrockCIF.dll",
            "Shamrock64.dll",
        ]
        last_error = None
        for name in candidates:
            try:
                return ctypes.WinDLL(name) if hasattr(ctypes, "WinDLL") else ctypes.windll.LoadLibrary(name)
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"Shamrock DLL load failed: {last_error}")

    def connect(self) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED:
                return True
            self._set_state(ConnectionState.CONNECTING, "Loading Shamrock DLL")
            try:
                self._add_dll_dir(self.driver_dir)
                self.dll = self._load_dll()
                init = getattr(self.dll, "ShamrockInitialize", None)
                if init is None:
                    raise RuntimeError("ShamrockInitialize not found in DLL")
                # Keep the existing lab call convention.
                ret = int(init(self.driver_dir.encode()))
                # Preserve compatibility with installed Andor builds which return
                # different non-error informational codes.
                if ret not in (0, 20202):
                    # Some builds still expose a functioning device despite another
                    # informational return. Probe wavelength before rejecting it.
                    probe = getattr(self.dll, "ShamrockGetWavelength", None)
                    if probe is None:
                        raise RuntimeError(f"ShamrockInitialize returned {ret}")
                self._update_wavelength_noexcept()
                self._set_state(ConnectionState.CONNECTED, f"Wavelength {self.wavelength_nm or '---'} nm")
                return True
            except Exception as exc:
                self.dll = None
                self._set_state(ConnectionState.ERROR, "Shamrock connection failed", str(exc))
                return False

    def _update_wavelength_noexcept(self) -> Optional[float]:
        try:
            fn = getattr(self.dll, "ShamrockGetWavelength")
            out = ctypes.c_float()
            ret = int(fn(0, ctypes.byref(out)))
            if ret == 0 or out.value > 0:
                self.wavelength_nm = float(out.value)
        except Exception:
            pass
        return self.wavelength_nm

    def get_wavelength(self) -> Optional[float]:
        with self.lock:
            self.require_connected()
            return self._update_wavelength_noexcept()

    def set_wavelength(self, wavelength_nm: float) -> float:
        with self.lock:
            self.require_connected()
            target = float(wavelength_nm)
            if target <= 0:
                raise ValueError("Wavelength must be positive.")
            fn = getattr(self.dll, "ShamrockSetWavelength", None)
            if fn is None:
                raise RuntimeError("ShamrockSetWavelength not found")
            ret = int(fn(0, ctypes.c_float(target)))
            if ret != 0:
                raise RuntimeError(f"ShamrockSetWavelength failed: {ret}")
            actual = self._update_wavelength_noexcept()
            self.wavelength_nm = float(actual if actual is not None else target)
            self._set_state(ConnectionState.CONNECTED, f"Wavelength {self.wavelength_nm:.2f} nm")
            return self.wavelength_nm

    def get_calibration(self, channels: int):
        with self.lock:
            self.require_connected()
            n = int(channels)
            if n < 2:
                raise ValueError("channels must be >= 2")
            fn = getattr(self.dll, "ShamrockGetCalibration", None)
            if fn is not None:
                arr = (ctypes.c_float * n)()
                ret = int(fn(0, n, arr))
                if ret == 0:
                    import numpy as np
                    wave = np.asarray(arr[:], dtype=float)
                    if np.all(np.isfinite(wave)) and np.ptp(wave) > 0:
                        return wave
            fn2 = getattr(self.dll, "ShamrockGetPixelCalibration", None)
            if fn2 is not None:
                import numpy as np
                a = ctypes.c_float()
                b = ctypes.c_float()
                fn2(0, 1, ctypes.byref(a))
                fn2(0, n, ctypes.byref(b))
                if b.value > a.value:
                    return np.linspace(a.value, b.value, n)
            raise RuntimeError("No valid wavelength calibration returned by Shamrock.")

    def close(self) -> None:
        with self.lock:
            if self.dll is not None:
                close = None
                for name in ("ShamrockClose", "ATSpectrographClose", "ATSpectrograph_Close"):
                    close = getattr(self.dll, name, None)
                    if close:
                        break
                if close:
                    try:
                        close()
                    except Exception:
                        pass
            self.dll = None
            self.wavelength_nm = None
            self._set_state(ConnectionState.OFF, "")
            self._dll_handles.clear()

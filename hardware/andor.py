from __future__ import annotations

import ctypes
import os
import threading
import time
from typing import Optional

import numpy as np

from .base import ConnectionState, LockedAdapter


ANDOR_SUCCESS = 20002
ANDOR_ACQUIRING = 20073


class AndorCCD(LockedAdapter):
    """Andor SDK2 camera wrapper using the lab's existing ctypes/DLL path.

    The wrapper intentionally keeps the currently working SDK2 route rather than
    silently switching to another backend. Only one AndorCCD instance should be
    owned by HardwareManager.
    """

    def __init__(
        self,
        driver_dir: Optional[str] = None,
        detector_width_fallback: int = 1024,
        initialize_path: Optional[str] = None,
    ):
        super().__init__("Andor CCD")
        self.driver_dir = driver_dir or r"C:\Program Files\Andor Solis"
        self.initialize_path = initialize_path or self.driver_dir
        self.detector_width = int(detector_width_fallback)
        self.detector_height = 1
        self.exposure_s = 0.02
        self.dll = None
        self._dll_handles: list[object] = []

    def _add_dll_dir(self, path: str) -> None:
        try:
            if os.path.isdir(path) and hasattr(os, "add_dll_directory"):
                self._dll_handles.append(os.add_dll_directory(path))
        except Exception:
            pass

    def _load_dll(self):
        candidates = [
            os.path.join(self.driver_dir, "atmcd64d.dll"),
            os.path.join(os.getcwd(), "atmcd64d.dll"),
            "atmcd64d.dll",
        ]
        last_error = None
        for path in candidates:
            try:
                return ctypes.WinDLL(path) if hasattr(ctypes, "WinDLL") else ctypes.windll.LoadLibrary(path)
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f"atmcd64d.dll load failed: {last_error}")

    def connect(self) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED:
                return True
            self._set_state(ConnectionState.CONNECTING, "Loading Andor SDK2")
            try:
                self._add_dll_dir(self.driver_dir)
                self.dll = self._load_dll()
                ret = int(self.dll.Initialize(str(self.initialize_path).encode()))
                if ret != ANDOR_SUCCESS:
                    alt = os.path.dirname(os.path.abspath(__file__))
                    ret2 = int(self.dll.Initialize(alt.encode()))
                    if ret2 != ANDOR_SUCCESS:
                        raise RuntimeError(f"Initialize failed: {ret}/{ret2}")

                # Preserve the lab's established acquisition/read modes.
                self.dll.SetAcquisitionMode(1)
                self.dll.SetReadMode(4)
                x = ctypes.c_int()
                y = ctypes.c_int()
                if hasattr(self.dll, "GetDetector"):
                    self.dll.GetDetector(ctypes.byref(x), ctypes.byref(y))
                    if x.value > 0:
                        self.detector_width = int(x.value)
                    if y.value > 0:
                        self.detector_height = int(y.value)

                self.set_exposure(self.exposure_s, require_connected=False)
                self._set_state(
                    ConnectionState.CONNECTED,
                    f"CCD {self.detector_width}×{self.detector_height}",
                )
                return True
            except Exception as exc:
                self.dll = None
                self._set_state(ConnectionState.ERROR, "Andor connection failed", str(exc))
                return False

    def set_exposure(self, seconds: float, require_connected: bool = True) -> float:
        with self.lock:
            if require_connected:
                self.require_connected()
            if self.dll is None:
                raise RuntimeError("Andor DLL is not loaded.")
            value = float(seconds)
            if value <= 0:
                raise ValueError("Exposure must be positive.")
            self.dll.SetExposureTime(ctypes.c_float(value))
            self.exposure_s = value
            # Return the camera's actual acquisition timing if available.
            try:
                a = ctypes.c_float()
                b = ctypes.c_float()
                c = ctypes.c_float()
                self.dll.GetAcquisitionTimings(ctypes.byref(a), ctypes.byref(b), ctypes.byref(c))
                if a.value > 0:
                    self.exposure_s = float(a.value)
            except Exception:
                pass
            return self.exposure_s

    def acquire_spectrum(self, timeout_s: float = 2.0) -> np.ndarray:
        with self.lock:
            self.require_connected()
            channels = self.detector_width
            self.dll.StartAcquisition()
            status = ctypes.c_int()
            deadline = time.monotonic() + max(0.1, timeout_s)
            while time.monotonic() < deadline:
                self.dll.GetStatus(ctypes.byref(status))
                if status.value != ANDOR_ACQUIRING:
                    break
                time.sleep(0.002)
            else:
                try:
                    self.dll.AbortAcquisition()
                except Exception:
                    pass
                raise TimeoutError("Andor acquisition timed out.")

            buf = (ctypes.c_long * channels)()
            ret = int(self.dll.GetAcquiredData(buf, ctypes.c_ulong(channels)))
            if ret != ANDOR_SUCCESS:
                raise RuntimeError(f"GetAcquiredData failed: {ret}")
            return np.asarray(buf[:], dtype=float)


    def acquire_image(self, width: Optional[int] = None, height: Optional[int] = None, timeout_s: float = 2.0) -> np.ndarray:
        """Acquire a 2-D CCD image using the full detector area when available.

        The existing project uses SDK2 image read mode. This helper explicitly
        selects the requested image region so Fourier Analysis can inspect the
        full detector instead of treating it as a 1-D spectrum.
        """
        with self.lock:
            self.require_connected()
            if self.dll is None:
                raise RuntimeError("Andor DLL is not loaded.")
            w = int(width or self.detector_width)
            h = int(height or self.detector_height)
            if w <= 0 or h <= 0:
                raise ValueError("Invalid detector dimensions.")

            set_image = getattr(self.dll, "SetImage", None)
            if set_image is not None:
                ret = int(set_image(1, 1, 1, w, 1, h))
                if ret != ANDOR_SUCCESS:
                    raise RuntimeError(f"SetImage failed: {ret}")
            self.dll.SetAcquisitionMode(1)
            self.dll.SetReadMode(4)
            self.dll.StartAcquisition()

            status = ctypes.c_int()
            deadline = time.monotonic() + max(0.1, timeout_s)
            while time.monotonic() < deadline:
                self.dll.GetStatus(ctypes.byref(status))
                if status.value != ANDOR_ACQUIRING:
                    break
                time.sleep(0.002)
            else:
                try:
                    self.dll.AbortAcquisition()
                except Exception:
                    pass
                raise TimeoutError("Andor image acquisition timed out.")

            count = w * h
            buf = (ctypes.c_long * count)()
            ret = int(self.dll.GetAcquiredData(buf, ctypes.c_ulong(count)))
            if ret != ANDOR_SUCCESS:
                raise RuntimeError(f"GetAcquiredData(image) failed: {ret}")
            return np.asarray(buf[:], dtype=float).reshape((h, w))

    def shutdown(self) -> None:
        with self.lock:
            if self.dll is not None:
                try:
                    self.dll.AbortAcquisition()
                except Exception:
                    pass
                try:
                    self.dll.ShutDown()
                except Exception:
                    pass
            self.dll = None
            self._set_state(ConnectionState.OFF, "")
            self._dll_handles.clear()

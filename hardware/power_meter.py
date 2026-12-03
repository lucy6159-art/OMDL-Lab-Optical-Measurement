from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Optional

from .base import ConnectionState, LockedAdapter


class PowerMeter(LockedAdapter):
    """Thorlabs PM100D power-meter adapter using the official TLPM driver."""

    TLPM_DLL_DIR = Path(r"C:\Program Files\IVI Foundation\VISA\Win64\Bin")
    TLPM_PY_DIR = Path(
        r"C:\Program Files (x86)\IVI Foundation\VISA\WinNT\TLPM\Examples\Python"
    )

    def __init__(self, resource_name: Optional[str] = None):
        super().__init__("Power Meter")
        self.resource_name = (resource_name or "").strip()
        self.tlpm = None
        self._tlpm_resource_index: Optional[int] = None
        self.model = ""
        self.last_power_w: Optional[float] = None
        self.last_avg_w: Optional[float] = None
        self.last_min_w: Optional[float] = None
        self.last_max_w: Optional[float] = None

    def _load_tlpm(self):
        if self.tlpm is not None:
            return self.tlpm

        dll_dir = str(self.TLPM_DLL_DIR)
        py_dir = str(self.TLPM_PY_DIR)

        if not self.TLPM_DLL_DIR.exists():
            raise FileNotFoundError(f"TLPM DLL directory not found: {dll_dir}")
        if not self.TLPM_PY_DIR.exists():
            raise FileNotFoundError(f"TLPM Python wrapper directory not found: {py_dir}")

        # Make TLPM_64.dll discoverable on Windows.
        os.environ["PATH"] = dll_dir + ";" + os.environ.get("PATH", "")
        if hasattr(os, "add_dll_directory"):
            os.add_dll_directory(dll_dir)

        if py_dir not in sys.path:
            sys.path.insert(0, py_dir)

        import TLPM  # Thorlabs supplied wrapper

        self.tlpm = TLPM.TLPM()
        return self.tlpm

    def _find_resource(self):
        """Find a TLPM resource and return (index, resource_name)."""
        tlpm = self._load_tlpm()

        count = ctypes.c_uint32()
        tlpm.findRsrc(ctypes.byref(count))

        matches = []
        for index in range(count.value):
            name_buf = ctypes.create_string_buffer(1024)
            tlpm.getRsrcName(index, name_buf)
            name = name_buf.value.decode(errors="ignore").strip()
            matches.append((index, name))

        if self.resource_name:
            wanted = self.resource_name.strip().upper()
            for index, name in matches:
                if name.upper() == wanted:
                    return index, name
            raise RuntimeError(
                f"Configured TLPM resource was not found: {self.resource_name}; "
                f"available={matches}"
            )

        if not matches:
            raise RuntimeError("TLPM did not find any Thorlabs power meter.")

        return matches[0]

    def _set_model_info(self, index: int):
        """Best-effort device information lookup for the dashboard label."""
        try:
            tlpm = self.tlpm
            model = ctypes.create_string_buffer(1024)
            serial = ctypes.create_string_buffer(1024)
            manufacturer = ctypes.create_string_buffer(1024)
            available = ctypes.c_int16()
            tlpm.getRsrcInfo(
                index,
                model,
                serial,
                manufacturer,
                ctypes.byref(available),
            )
            model_name = model.value.decode(errors="ignore").strip()
            serial_number = serial.value.decode(errors="ignore").strip()
            if model_name or serial_number:
                self.model = " ".join(x for x in (model_name, serial_number) if x)
        except Exception:
            self.model = "PM100D"

    def connect(self, resource_name: Optional[str] = None) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED and self.tlpm is not None:
                return True

            self.resource_name = (resource_name or self.resource_name).strip()
            self._set_state(
                ConnectionState.CONNECTING,
                self.resource_name or "TLPM resource search",
            )

            try:
                tlpm = self._load_tlpm()
                index, resource = self._find_resource()

                # TLPM_init(resourceName, IDQuery, resetDevice, &session)
                result = tlpm.dll.TLPM_init(
                    resource.encode(),
                    True,
                    True,
                    ctypes.byref(tlpm.devSession),
                )
                if result != 0:
                    raise RuntimeError(f"TLPM_init failed: {result}")

                self.resource_name = resource
                self._tlpm_resource_index = index

                # TLPM_POWER_UNIT_WATT = 0
                result = tlpm.setPowerUnit(ctypes.c_int16(0))
                if result != 0:
                    raise RuntimeError(f"TLPM_setPowerUnit failed: {result}")

                self._set_model_info(index)
                if not self.model:
                    self.model = "PM100D"

                self._set_state(
                    ConnectionState.CONNECTED,
                    f"{resource} | {self.model}",
                )
                return True

            except Exception as exc:
                self._close_noexcept()
                self._set_state(
                    ConnectionState.ERROR,
                    "Power meter connection failed",
                    str(exc),
                )
                return False

    def _close_noexcept(self):
        try:
            if self.tlpm is not None:
                session = getattr(self.tlpm, "devSession", None)
                if session is not None and getattr(session, "value", 0):
                    try:
                        self.tlpm.dll.TLPM_close(session)
                    except Exception:
                        pass
        finally:
            if self.tlpm is not None:
                try:
                    self.tlpm.devSession.value = 0
                except Exception:
                    pass
            self.tlpm = None
            self._tlpm_resource_index = None

    def read_power_w(self) -> float:
        with self.lock:
            self.require_connected()
            if self.tlpm is None:
                raise RuntimeError("Power meter TLPM session is not initialized.")

            power = ctypes.c_double()
            result = self.tlpm.measPower(ctypes.byref(power))
            if result != 0:
                raise RuntimeError(f"TLPM_measPower failed: {result}")

            value = float(power.value)
            self.last_power_w = value
            return value

    def read_stats(self):
        """Return instantaneous power and cached statistics."""
        p = self.read_power_w()
        with self.lock:
            self.last_avg_w = p
            self.last_min_w = p
            self.last_max_w = p
            return {
                "power_w": p,
                "average_w": self.last_avg_w,
                "min_w": self.last_min_w,
                "max_w": self.last_max_w,
            }

    def close(self):
        with self.lock:
            self._close_noexcept()
            self._set_state(ConnectionState.OFF, "")

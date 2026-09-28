from __future__ import annotations

import math
from typing import Optional

try:
    import pyvisa
except ImportError:
    pyvisa = None

from .base import ConnectionState, LockedAdapter


class PowerMeter(LockedAdapter):
    """PyVISA power meter adapter with stable resource caching."""

    def __init__(self, resource_name: Optional[str] = None):
        super().__init__("Power Meter")
        self.resource_name = resource_name or ""
        self.resource_manager = None
        self.instrument = None
        self.model = ""
        self.last_power_w: Optional[float] = None
        self.last_avg_w: Optional[float] = None
        self.last_min_w: Optional[float] = None
        self.last_max_w: Optional[float] = None

    def _open_resource(self, rm, resource: str):
        inst = rm.open_resource(resource)
        inst.timeout = 1500
        try:
            inst.write_termination = "\n"
            inst.read_termination = "\n"
        except Exception:
            pass
        return inst

    def connect(self, resource_name: Optional[str] = None) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED and self.instrument is not None:
                return True
            self.resource_name = (resource_name or self.resource_name).strip()
            if pyvisa is None:
                self._set_state(ConnectionState.ERROR, "PyVISA not installed", "Install pyvisa.")
                return False
            self._set_state(ConnectionState.CONNECTING, self.resource_name or "USB resource search")
            try:
                rm = pyvisa.ResourceManager()
                if self.resource_name:
                    candidates = [self.resource_name]
                else:
                    candidates = [r for r in rm.list_resources() if "USB" in r.upper()]
                last_error = None
                for resource in candidates:
                    inst = None
                    try:
                        inst = self._open_resource(rm, resource)
                        idn = inst.query("*IDN?").strip()
                        upper = idn.upper()
                        if ("THORLABS" in upper) or ("POWER" in upper) or ("SENSOR" in upper):
                            self.resource_name = resource
                            self.resource_manager = rm
                            self.instrument = inst
                            self.model = idn
                            self._set_state(ConnectionState.CONNECTED, f"{resource} | {idn}")
                            return True
                    except Exception as exc:
                        last_error = exc
                    finally:
                        if inst is not None and self.instrument is not inst:
                            try:
                                inst.close()
                            except Exception:
                                pass
                raise RuntimeError(f"No supported power meter responded. Last error: {last_error}")
            except Exception as exc:
                self._close_noexcept()
                self._set_state(ConnectionState.ERROR, "Power meter connection failed", str(exc))
                return False

    def _close_noexcept(self):
        try:
            if self.instrument is not None:
                self.instrument.close()
        except Exception:
            pass
        try:
            if self.resource_manager is not None:
                self.resource_manager.close()
        except Exception:
            pass
        self.instrument = None
        self.resource_manager = None

    @staticmethod
    def _to_watts(value: float) -> float:
        # Preserve the existing project convention: values below 100 are treated
        # as watts and converted to mW by the UI. For the adapter, return W.
        return float(value)

    def _query_float(self, commands: tuple[str, ...]) -> float:
        self.require_connected()
        last = None
        for command in commands:
            try:
                return float(self.instrument.query(command).strip())
            except Exception as exc:
                last = exc
        raise RuntimeError(f"Power meter query failed: {last}")

    def read_power_w(self) -> float:
        with self.lock:
            value = self._query_float(("MEASURE:SCALAR:POW?", "READ?"))
            # Existing code interprets values <100 as W and larger values as mW.
            if abs(value) >= 100.0:
                value *= 1e-3
            self.last_power_w = value
            return value

    def read_stats(self):
        """Return best-effort instantaneous power plus cached statistics."""
        with self.lock:
            p = self.read_power_w()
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

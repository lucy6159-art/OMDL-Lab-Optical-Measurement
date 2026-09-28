from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import numpy as np

from .base import ConnectionState, LockedAdapter


class SimulatedAndorCCD(LockedAdapter):
    """Deterministic, hardware-free Andor replacement for desktop GUI development."""

    def __init__(self, detector_width: int = 1024, detector_height: int = 255, **_):
        super().__init__("Andor CCD")
        self.detector_width = int(detector_width)
        self.detector_height = int(detector_height)
        self.exposure_s = 0.02
        self._phase = 0.0

    def connect(self) -> bool:
        with self.lock:
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.05)
            self._set_state(
                ConnectionState.CONNECTED,
                f"SIM CCD {self.detector_width}×{self.detector_height}",
            )
            return True

    def set_exposure(self, seconds: float, require_connected: bool = True) -> float:
        with self.lock:
            if require_connected:
                self.require_connected()
            value = float(seconds)
            if value <= 0:
                raise ValueError("Exposure must be positive.")
            self.exposure_s = value
            return value

    def acquire_spectrum(self, timeout_s: float = 2.0) -> np.ndarray:
        with self.lock:
            self.require_connected()
            time.sleep(min(max(self.exposure_s * 0.12, 0.002), max(timeout_s, 0.01) * 0.1))
            n = self.detector_width
            x = np.linspace(400.0, 800.0, n)
            self._phase += 0.08
            drift = 0.7 * np.sin(self._phase)
            baseline = 18.0 + 2.5 * np.sin(x / 42.0)
            pl = 520.0 * np.exp(-((x - (545 + drift)) / 38.0) ** 2)
            ase = 1850.0 * np.exp(-((x - (625 + 0.8 * drift)) / 15.0) ** 2)
            side = 250.0 * np.exp(-((x - 675) / 27.0) ** 2)
            modulation = 1.0 + 0.02 * np.sin(self._phase * 1.7)
            rng = np.random.default_rng(int(self._phase * 1000) & 0xFFFFFFFF)
            noise = rng.normal(0.0, 2.0, size=n)
            return np.clip((baseline + pl + modulation * ase + side) + noise, 0.0, None)

    def acquire_image(self, width: Optional[int] = None, height: Optional[int] = None, timeout_s: float = 2.0) -> np.ndarray:
        with self.lock:
            self.require_connected()
            w = int(width or self.detector_width)
            h = int(height or self.detector_height)
            if w <= 0 or h <= 0:
                raise ValueError("Invalid detector dimensions.")
            yy, xx = np.mgrid[0:h, 0:w]
            cx = 0.52 * w + 7.0 * np.sin(self._phase)
            cy = 0.48 * h
            sx = 0.11 * w
            sy = 0.13 * h
            beam = 3500.0 * np.exp(-(((xx - cx) / sx) ** 2 + ((yy - cy) / sy) ** 2) * 2.0)
            halo = 350.0 * np.exp(-(((xx - 0.65*w) / (0.035*w)) ** 2 + ((yy - 0.44*h) / (0.08*h)) ** 2))
            bg = 20.0 + 5.0 * np.sin(xx / max(w, 1) * 2 * np.pi)
            rng = np.random.default_rng(int(self._phase * 1000 + 19) & 0xFFFFFFFF)
            return np.clip(beam + halo + bg + rng.normal(0, 3, size=(h, w)), 0, None)

    def shutdown(self) -> None:
        with self.lock:
            self._set_state(ConnectionState.OFF, "")


class SimulatedShamrock(LockedAdapter):
    def __init__(self, **_):
        super().__init__("Shamrock")
        self.wavelength_nm = 620.0
        self.bandwidth_nm = 400.0

    def connect(self) -> bool:
        with self.lock:
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.05)
            self._set_state(ConnectionState.CONNECTED, f"SIM Kymera | {self.wavelength_nm:.1f} nm")
            return True

    def get_wavelength(self) -> float:
        with self.lock:
            self.require_connected()
            return float(self.wavelength_nm)

    def set_wavelength(self, wavelength_nm: float) -> float:
        with self.lock:
            self.require_connected()
            target = float(wavelength_nm)
            if target <= 0:
                raise ValueError("Wavelength must be positive.")
            self.wavelength_nm = target
            self._set_state(ConnectionState.CONNECTED, f"SIM Kymera | {target:.1f} nm")
            return target

    def get_calibration(self, channels: int):
        with self.lock:
            self.require_connected()
            n = int(channels)
            if n < 2:
                raise ValueError("channels must be >= 2")
            half = self.bandwidth_nm / 2.0
            return np.linspace(self.wavelength_nm - half, self.wavelength_nm + half, n)

    def close(self) -> None:
        with self.lock:
            self.wavelength_nm = None
            self._set_state(ConnectionState.OFF, "")


class SimulatedSC10(LockedAdapter):
    def __init__(self, port: Optional[str] = None, baudrate: int = 9600, **_):
        super().__init__("SC10 Shutter")
        self.port_name = port or "SIM" 
        self.baudrate = int(baudrate)
        self.is_open = False

    def connect(self, port: Optional[str] = None) -> bool:
        with self.lock:
            self.port_name = (port or self.port_name or "SIM").strip()
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.03)
            self._set_state(ConnectionState.CONNECTED, f"SIM {self.port_name} | CLOSED")
            return True

    def command(self, command: str, wait_response: bool = False) -> str:
        with self.lock:
            self.require_connected()
            cmd = str(command).strip().lower()
            if cmd in {"ens", "open", "on"}:
                self.is_open = True
                self._set_state(ConnectionState.CONNECTED, f"SIM {self.port_name} | OPEN")
            elif cmd in {"dis", "close", "off"}:
                self.is_open = False
                self._set_state(ConnectionState.CONNECTED, f"SIM {self.port_name} | CLOSED")
            if wait_response and cmd.endswith("?"):
                return "1" if self.is_open else "0"
            return ""

    def open(self) -> None:
        self.command("ens")

    def close_shutter(self) -> None:
        self.command("dis")

    def query_status(self) -> str:
        return self.command("ens?", wait_response=True)

    def disconnect(self) -> None:
        with self.lock:
            self.is_open = False
            self._set_state(ConnectionState.OFF, "")


class SimulatedPowerMeter(LockedAdapter):
    def __init__(self, resource_name: Optional[str] = None, **_):
        super().__init__("Power Meter")
        self.resource_name = resource_name or "SIM::POWER"
        self.last_power_w = None
        self.last_avg_w = None
        self.last_min_w = None
        self.last_max_w = None
        self._phase = 0.0

    def connect(self, resource_name: Optional[str] = None) -> bool:
        with self.lock:
            self.resource_name = (resource_name or self.resource_name or "SIM::POWER").strip()
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.03)
            self._set_state(ConnectionState.CONNECTED, f"SIM Power Meter | {self.resource_name}")
            return True

    def read_power_w(self) -> float:
        with self.lock:
            self.require_connected()
            self._phase += 0.12
            value = 1.20e-3 * (1.0 + 0.025 * np.sin(self._phase))
            self.last_power_w = float(value)
            return float(value)

    def read_stats(self):
        with self.lock:
            p = self.read_power_w()
            self.last_avg_w = p * 0.999
            self.last_min_w = p * 0.97
            self.last_max_w = p * 1.03
            return {
                "power_w": p,
                "average_w": self.last_avg_w,
                "min_w": self.last_min_w,
                "max_w": self.last_max_w,
            }

    def close(self):
        with self.lock:
            self._set_state(ConnectionState.OFF, "")


class SimulatedMotor(LockedAdapter):
    def __init__(self, serial_number: str = "40368774", channel: int = 1, **_):
        super().__init__("Motor")
        self.serial_number = str(serial_number)
        self.channel = int(channel)
        self.position = 0.0
        self.default_speed_mm_s = 0.5
        self.default_accel_mm_s2 = 0.5
        self._stop_requested = False

    def connect(self) -> bool:
        with self.lock:
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.04)
            self._set_state(ConnectionState.CONNECTED, f"SIM BSC201 | S/N {self.serial_number} | {self.position:.4f} mm")
            return True

    def position_mm(self) -> float:
        with self.lock:
            self.require_connected()
            return float(self.position)

    def setup_velocity(self, max_velocity: Optional[float] = None, acceleration: Optional[float] = None) -> None:
        self.require_connected()
        if max_velocity is not None:
            self.default_speed_mm_s = float(max_velocity)
        if acceleration is not None:
            self.default_accel_mm_s2 = float(acceleration)

    def move_to(self, position_mm: float, wait: bool = True) -> None:
        with self.lock:
            self.require_connected()
            target = float(position_mm)
            self._stop_requested = False
            if wait:
                distance = abs(target - self.position)
                time.sleep(min(0.25, max(0.01, distance / max(self.default_speed_mm_s, 0.05) * 0.02)))
            if not self._stop_requested:
                self.position = target
            self._set_state(ConnectionState.CONNECTED, f"SIM BSC201 | {self.position:.4f} mm")

    def move_by(self, distance_mm: float, wait: bool = True) -> None:
        self.move_to(self.position + float(distance_mm), wait=wait)

    def wait_move(self, timeout: Optional[float] = None) -> None:
        self.require_connected()

    def home(self, wait: bool = True) -> None:
        self.move_to(0.0, wait=wait)

    def stop(self) -> None:
        with self.lock:
            self._stop_requested = True

    def close(self) -> None:
        with self.lock:
            self.stop()
            self._set_state(ConnectionState.OFF, "")


class SimulatedFLIR(LockedAdapter):
    def __init__(self, serial_number: str = "25322395", **_):
        super().__init__("Beam Profiler")
        self.serial_number = str(serial_number)
        self.camera_model = "SIM Blackfly S"
        self._stream_thread: Optional[threading.Thread] = None
        self._stream_stop = threading.Event()
        self._frame_callback: Optional[Callable[[np.ndarray, float], None]] = None
        self._phase = 0.0

    def connect(self) -> bool:
        with self.lock:
            self._set_state(ConnectionState.CONNECTING, "SIMULATION")
            time.sleep(0.04)
            self._set_state(ConnectionState.CONNECTED, f"{self.camera_model} | S/N {self.serial_number}")
            return True

    def start_stream(self, callback: Callable[[np.ndarray, float], None]) -> None:
        with self.lock:
            self.require_connected()
            self._frame_callback = callback
            if self._stream_thread is not None and self._stream_thread.is_alive():
                return
            self._stream_stop.clear()
            self._stream_thread = threading.Thread(target=self._stream_loop, name="OMDL-SIM-FLIR", daemon=True)
            self._stream_thread.start()
            self._set_state(ConnectionState.CONNECTED, f"{self.camera_model} | stream ON")

    def _stream_loop(self):
        ny, nx = 500, 800
        yy, xx = np.mgrid[0:ny, 0:nx]
        while not self._stream_stop.is_set():
            self._phase += 0.08
            cx = 430 + 20 * np.sin(self._phase)
            cy = 250 + 8 * np.cos(self._phase * 0.8)
            sx = 82 + 4 * np.sin(self._phase * 0.6)
            sy = 28 + 2 * np.cos(self._phase * 0.7)
            img = 235.0 * np.exp(-(((xx - cx) / sx) ** 2 + ((yy - cy) / sy) ** 2) * 2.0)
            img += 35.0 * np.exp(-(((xx - 540) / 28) ** 2 + ((yy - 222) / 42) ** 2) * 2.0)
            frame = np.clip(img + 3.0, 0, 255).astype(np.uint8)
            cb = self._frame_callback
            if cb is not None:
                try:
                    cb(frame, time.time())
                except Exception:
                    pass
            self._stream_stop.wait(0.10)

    def stop_stream(self) -> None:
        with self.lock:
            self._stream_stop.set()
            t = self._stream_thread
            self._stream_thread = None
            if t is not None and t.is_alive():
                t.join(timeout=1.5)
            self._set_state(ConnectionState.CONNECTED, f"{self.camera_model} | stream OFF")

    def close(self) -> None:
        with self.lock:
            self._stream_stop.set()
            t = self._stream_thread
            self._stream_thread = None
            if t is not None and t.is_alive():
                t.join(timeout=1.5)
            self._set_state(ConnectionState.OFF, "")

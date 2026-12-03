from __future__ import annotations

from dataclasses import asdict
import json
import os
import threading
import time
from typing import Any, Callable, Optional

from .andor import AndorCCD
from .base import ConnectionState, HardwareSnapshot, HardwareState
from .bsc201 import BSC201DRV250
from .flir import FLIRBlackflyS
from .power_meter import PowerMeter
from .sc10 import SC10Shutter
from .shamrock import ShamrockSpectrograph
from .simulated import (
    SimulatedAndorCCD,
    SimulatedShamrock,
    SimulatedSC10,
    SimulatedPowerMeter,
    SimulatedMotor,
    SimulatedFLIR,
)


class HardwareManager:
    """Single owner of all physical instrument sessions.

    Design goals:
      * exactly one live adapter per physical device;
      * explicit connect/disconnect lifecycle;
      * thread-safe device I/O through per-adapter RLocks;
      * cached stable identifiers for reconnects;
      * no hardware connection during adapter construction;
      * UI callbacks are kept outside hardware operations.
    """

    CONFIG_NAME = "hardware_config.json"

    def __init__(self, project_dir: Optional[str] = None, config_path: Optional[str] = None, simulation: bool = False):
        self.project_dir = os.path.abspath(project_dir or os.getcwd())
        self.config_path = config_path or os.path.join(self.project_dir, "hardware", self.CONFIG_NAME)
        self.simulation = bool(simulation)
        self.lock = threading.RLock()
        self.adapters = {}
        self._listeners: list[Callable[[HardwareState], None]] = []
        self._poll_thread: Optional[threading.Thread] = None
        self._poll_stop = threading.Event()
        self._latest_values: dict[str, Any] = {}
        self.config = self._load_config()
        self._create_adapters()

    def _default_config(self) -> dict[str, Any]:
        return {
            "andor": {
                "driver_dir": r"C:\Program Files\Andor Solis",
                "initialize_path": r"C:\Program Files\Andor Solis",
            },
            "shamrock": {
                "driver_dir": r"C:\Program Files\Andor SDK\Shamrock64",
            },
            "sc10": {
                "port": "COM8",
                "baudrate": 9600,
            },
            "power_meter": {
                "resource": "",
            },
            "motor": {
                "serial_number": "40368774",
                "channel": 1,
                "steps_per_mm": 409600.0,
                "velocity_units_per_mm_s": 21987328.0,
                "accel_units_per_mm_s2": 4506.0,
                "default_speed_mm_s": 0.5,
                "default_accel_mm_s2": 0.5,
            },
            "flir": {
                "serial_number": "25322395",
            },
        }

    def _load_config(self) -> dict[str, Any]:
        cfg = self._default_config()
        try:
            if os.path.exists(self.config_path):
                with open(self.config_path, "r", encoding="utf-8") as f:
                    user_cfg = json.load(f)
                for section, values in user_cfg.items():
                    if isinstance(values, dict):
                        cfg.setdefault(section, {}).update(values)
        except Exception:
            # Bad config must never stop the GUI from starting.
            pass
        return cfg

    def save_config(self) -> None:
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        # Do not serialize runtime objects—only the public config identifiers.
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)

    def _create_adapters(self):
        a = self.config["andor"]
        s = self.config["shamrock"]
        q = self.config["sc10"]
        p = self.config["power_meter"]
        m = self.config["motor"]
        f = self.config["flir"]

        if self.simulation:
            self.andor = SimulatedAndorCCD(detector_width=1024, detector_height=255)
            self.shamrock = SimulatedShamrock()
            self.sc10 = SimulatedSC10(port=q.get("port", "SIM"), baudrate=q.get("baudrate", 9600))
            self.power_meter = SimulatedPowerMeter(resource_name=p.get("resource", "SIM::POWER"))
            self.motor = SimulatedMotor(**m)
            self.flir = SimulatedFLIR(serial_number=f.get("serial_number", "25322395"))
        else:
            self.andor = AndorCCD(**a)
            self.shamrock = ShamrockSpectrograph(**s)
            self.sc10 = SC10Shutter(port=q.get("port", ""), baudrate=q.get("baudrate", 9600))
            self.power_meter = PowerMeter(resource_name=p.get("resource", ""))
            self.motor = BSC201DRV250(**m)
            self.flir = FLIRBlackflyS(serial_number=f.get("serial_number", "25322395"))

        self.adapters = {
            "Andor CCD": self.andor,
            "Shamrock": self.shamrock,
            "SC10 Shutter": self.sc10,
            "Power Meter": self.power_meter,
            "Motor": self.motor,
            "Beam Profiler": self.flir,
        }
        for adapter in self.adapters.values():
            adapter.set_state_callback(self._emit_state)

    def add_listener(self, callback: Callable[[HardwareState], None]) -> None:
        with self.lock:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[HardwareState], None]) -> None:
        with self.lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def _emit_state(self, state: HardwareState) -> None:
        for callback in tuple(self._listeners):
            try:
                callback(state)
            except Exception:
                pass

    def connect_all(self, *, include_flir: bool = False, include_motor: bool = False) -> dict[str, HardwareState]:
        """Connect sequentially to avoid simultaneous DLL/USB initialization races."""
        with self.lock:
            results = {}
            ordered = [self.andor, self.shamrock, self.sc10, self.power_meter]
            if include_motor:
                ordered.append(self.motor)
            if include_flir:
                ordered.append(self.flir)
            for adapter in ordered:
                try:
                    adapter.connect()
                except Exception as exc:
                    adapter._set_state(ConnectionState.ERROR, "Unhandled connect error", str(exc))
                results[adapter.name] = adapter.state
            self._sync_config_identifiers()
            return results

    def connect(self, name: str, **kwargs) -> bool:
        with self.lock:
            adapter = self.adapters[name]
            ok = bool(adapter.connect(**kwargs))
            self._sync_config_identifiers()
            return ok

    def disconnect(self, name: str) -> None:
        """Disconnect one shared device without touching the other devices."""
        with self.lock:
            adapter = self.adapters[name]
            if hasattr(adapter, "disconnect"):
                adapter.disconnect()
            elif hasattr(adapter, "close"):
                adapter.close()
            elif hasattr(adapter, "shutdown"):
                adapter.shutdown()
            self._sync_config_identifiers()

    def disconnect_all(self) -> None:
        with self.lock:
            self.stop_polling()
            # Close in reverse dependency order.
            for adapter in [self.flir, self.motor, self.sc10, self.power_meter, self.shamrock, self.andor]:
                try:
                    if hasattr(adapter, "disconnect"):
                        adapter.disconnect()
                    elif hasattr(adapter, "close"):
                        adapter.close()
                    elif hasattr(adapter, "shutdown"):
                        adapter.shutdown()
                except Exception:
                    pass

    def _sync_config_identifiers(self) -> None:
        self.config["sc10"]["port"] = self.sc10.port_name
        self.config["power_meter"]["resource"] = self.power_meter.resource_name

    def snapshot(self) -> HardwareSnapshot:
        devices = {name: adapter.state for name, adapter in self.adapters.items()}
        return HardwareSnapshot(devices=devices, values=dict(self._latest_values))

    def status(self, name: str) -> HardwareState:
        return self.adapters[name].state

    def start_polling(self, interval_s: float = 0.25, include_power: bool = True) -> None:
        with self.lock:
            if self._poll_thread is not None and self._poll_thread.is_alive():
                return
            self._poll_stop.clear()
            self._poll_thread = threading.Thread(
                target=self._poll_loop,
                args=(max(0.05, float(interval_s)), bool(include_power)),
                name="OMDL-HW-POLL",
                daemon=True,
            )
            self._poll_thread.start()

    def stop_polling(self) -> None:
        self._poll_stop.set()
        t = self._poll_thread
        self._poll_thread = None
        if t is not None and t.is_alive():
            t.join(timeout=2.0)

    def _poll_loop(self, interval_s: float, include_power: bool) -> None:
        while not self._poll_stop.is_set():
            if include_power and self.power_meter.state.state == ConnectionState.CONNECTED:
                try:
                    stats = self.power_meter.read_stats()
                    self._latest_values.update({
                        "power_meter": stats,
                        "timestamp": time.time(),
                    })
                except Exception as exc:
                    self._latest_values["power_meter_error"] = str(exc)
            self._poll_stop.wait(interval_s)

    def update_sc10_port(self, port: str) -> None:
        with self.lock:
            self.sc10.port_name = str(port).strip()
            self.config["sc10"]["port"] = self.sc10.port_name
            self.save_config()

    def update_power_meter_resource(self, resource: str) -> None:
        with self.lock:
            self.power_meter.resource_name = str(resource).strip()
            self.config["power_meter"]["resource"] = self.power_meter.resource_name
            self.save_config()

    def get_latest_power(self):
        return self._latest_values.get("power_meter")

    def close(self) -> None:
        self.disconnect_all()
        try:
            self.save_config()
        except Exception:
            pass

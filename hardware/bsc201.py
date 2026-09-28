from __future__ import annotations

from typing import Optional

try:
    from pylablib.devices import Thorlabs
except ImportError:
    Thorlabs = None

from .base import ConnectionState, LockedAdapter


class BSC201DRV250(LockedAdapter):
    """Thorlabs BSC201 + DRV250 Kinesis adapter.

    Uses the project's existing PyLabLib scaling and serial-number selection.
    """

    def __init__(
        self,
        serial_number: str = "40368774",
        channel: int = 1,
        steps_per_mm: float = 409600.0,
        velocity_units_per_mm_s: float = 21987328.0,
        accel_units_per_mm_s2: float = 4506.0,
        default_speed_mm_s: float = 0.5,
        default_accel_mm_s2: float = 0.5,
    ):
        super().__init__("Motor")
        self.serial_number = str(serial_number)
        self.channel = int(channel)
        self.steps_per_mm = float(steps_per_mm)
        self.velocity_units_per_mm_s = float(velocity_units_per_mm_s)
        self.accel_units_per_mm_s2 = float(accel_units_per_mm_s2)
        self.default_speed_mm_s = float(default_speed_mm_s)
        self.default_accel_mm_s2 = float(default_accel_mm_s2)
        self.motor = None
        self.stage_name: Optional[str] = None

    def connect(self) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED and self.motor is not None:
                return True
            if Thorlabs is None:
                self._set_state(ConnectionState.ERROR, "pylablib missing", "Install pylablib.")
                return False
            self._set_state(ConnectionState.CONNECTING, f"BSC201 S/N {self.serial_number}")
            try:
                devices = Thorlabs.list_kinesis_devices()
                matching = [d for d in devices if str(d[0]) == self.serial_number]
                if not matching:
                    found = [str(d[0]) for d in devices]
                    raise RuntimeError(f"S/N {self.serial_number} not found. Found={found}")
                self.motor = Thorlabs.KinesisMotor(
                    matching[0][0],
                    scale=(self.steps_per_mm, self.velocity_units_per_mm_s, self.accel_units_per_mm_s2),
                    default_channel=self.channel,
                )
                self.motor.setup_velocity(
                    max_velocity=self.default_speed_mm_s,
                    acceleration=self.default_accel_mm_s2,
                )
                try:
                    self.stage_name = self.motor.get_stage()
                except Exception:
                    self.stage_name = None
                pos = float(self.motor.get_position())
                detail = f"S/N {self.serial_number} | {pos:.4f} mm"
                if self.stage_name:
                    detail += f" | {self.stage_name}"
                self._set_state(ConnectionState.CONNECTED, detail)
                return True
            except Exception as exc:
                self.motor = None
                self._set_state(ConnectionState.ERROR, "Motor connection failed", str(exc))
                return False

    def position_mm(self) -> float:
        with self.lock:
            self.require_connected()
            return float(self.motor.get_position())

    def move_to(self, position_mm: float, wait: bool = True) -> None:
        with self.lock:
            self.require_connected()
            self.motor.move_to(float(position_mm), wait=wait)

    def move_by(self, distance_mm: float, wait: bool = True) -> None:
        with self.lock:
            self.require_connected()
            self.motor.move_by(float(distance_mm), wait=wait)

    def wait_move(self, timeout: Optional[float] = None) -> None:
        with self.lock:
            self.require_connected()
            self.motor.wait_move(timeout=timeout)

    def home(self, wait: bool = True) -> None:
        with self.lock:
            self.require_connected()
            self.motor.home(sync=wait)

    def stop(self) -> None:
        with self.lock:
            if self.motor is not None:
                try:
                    self.motor.stop(immediate=True)
                except Exception:
                    pass

    def close(self) -> None:
        with self.lock:
            self.stop()
            if self.motor is not None:
                try:
                    self.motor.close()
                except Exception:
                    pass
            self.motor = None
            self._set_state(ConnectionState.OFF, "")

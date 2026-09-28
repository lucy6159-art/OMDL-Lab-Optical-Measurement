from __future__ import annotations

import time
from typing import Optional

try:
    import serial
except ImportError:
    serial = None

from .base import ConnectionState, LockedAdapter


class SC10Shutter(LockedAdapter):
    """Thorlabs SC10 serial adapter; one persistent port and serialized commands."""

    def __init__(self, port: Optional[str] = None, baudrate: int = 9600):
        super().__init__("SC10 Shutter")
        self.port_name = port or ""
        self.baudrate = int(baudrate)
        self.timeout = 0.5
        self.write_timeout = 0.5
        self.serial = None
        self.is_open = False

    def connect(self, port: Optional[str] = None) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED and self.serial is not None:
                return True
            self.port_name = (port or self.port_name).strip()
            if not self.port_name:
                self._set_state(ConnectionState.ERROR, "No COM port configured", "Select an SC10 COM port.")
                return False
            if serial is None:
                self._set_state(ConnectionState.ERROR, "pyserial not installed", "Install pyserial.")
                return False
            self._set_state(ConnectionState.CONNECTING, self.port_name)
            try:
                self.serial = serial.Serial(
                    self.port_name,
                    self.baudrate,
                    timeout=self.timeout,
                    write_timeout=self.write_timeout,
                )
                self.serial.reset_input_buffer()
                self._query_noexcept("ens?")
                self._set_state(ConnectionState.CONNECTED, self.port_name)
                return True
            except Exception as exc:
                self.serial = None
                self._set_state(ConnectionState.ERROR, "SC10 connection failed", str(exc))
                return False

    def _query_noexcept(self, command: str) -> str:
        if self.serial is None or not self.serial.is_open:
            return ""
        try:
            self.serial.reset_input_buffer()
            self.serial.write((command + "\r").encode("ascii"))
            self.serial.flush()
            time.sleep(0.05)
            return self.serial.read_all().decode(errors="ignore").strip()
        except Exception:
            return ""

    def command(self, command: str, wait_response: bool = False) -> str:
        with self.lock:
            self.require_connected()
            if self.serial is None or not self.serial.is_open:
                raise RuntimeError("SC10 serial port is closed.")
            try:
                self.serial.reset_input_buffer()
                self.serial.write((str(command).strip() + "\r").encode("ascii"))
                self.serial.flush()
                if wait_response:
                    time.sleep(0.05)
                    return self.serial.read_all().decode(errors="ignore").strip()
                return ""
            except Exception as exc:
                self._set_state(ConnectionState.ERROR, self.port_name, str(exc))
                raise

    def open(self) -> None:
        self.command("ens")
        self.is_open = True
        self._set_state(ConnectionState.CONNECTED, f"{self.port_name} | OPEN")

    def close_shutter(self) -> None:
        self.command("dis")
        self.is_open = False
        self._set_state(ConnectionState.CONNECTED, f"{self.port_name} | CLOSED")

    def query_status(self) -> str:
        return self.command("ens?", wait_response=True)

    def disconnect(self) -> None:
        with self.lock:
            if self.serial is not None:
                try:
                    if self.serial.is_open:
                        try:
                            self.serial.write(b"dis\r")
                            self.serial.flush()
                        except Exception:
                            pass
                        self.serial.close()
                except Exception:
                    pass
            self.serial = None
            self.is_open = False
            self._set_state(ConnectionState.OFF, "")

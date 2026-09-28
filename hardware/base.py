from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import threading
from typing import Any, Callable, Optional


class ConnectionState(str, Enum):
    OFF = "OFF"
    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    BUSY = "BUSY"
    ERROR = "ERROR"


@dataclass
class HardwareState:
    name: str
    state: ConnectionState = ConnectionState.OFF
    detail: str = ""
    error: str = ""


@dataclass
class HardwareSnapshot:
    devices: dict[str, HardwareState]
    values: dict[str, Any]


class LockedAdapter:
    """Small base class providing a device-specific re-entrant lock."""

    def __init__(self, name: str):
        self.name = name
        self.lock = threading.RLock()
        self._state = HardwareState(name=name)
        self._state_callback: Optional[Callable[[HardwareState], None]] = None

    @property
    def state(self) -> HardwareState:
        return self._state

    def set_state_callback(self, callback: Callable[[HardwareState], None]) -> None:
        self._state_callback = callback

    def _set_state(
        self,
        state: ConnectionState,
        detail: str = "",
        error: str = "",
    ) -> None:
        self._state = HardwareState(
            name=self.name,
            state=state,
            detail=str(detail),
            error=str(error),
        )
        if self._state_callback is not None:
            try:
                self._state_callback(self._state)
            except Exception:
                # Status callbacks are UI concerns and must never break hardware I/O.
                pass

    def require_connected(self) -> None:
        if self._state.state != ConnectionState.CONNECTED:
            raise RuntimeError(f"{self.name} is not connected.")

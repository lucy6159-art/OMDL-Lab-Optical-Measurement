"""OMDL centralized hardware layer.

The package owns one live connection per physical instrument and exposes
thread-safe adapters for measurement modules.
"""

from .manager import HardwareManager, HardwareState, HardwareSnapshot

__all__ = ["HardwareManager", "HardwareState", "HardwareSnapshot"]

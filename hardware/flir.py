from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import numpy as np

try:
    import PySpin
except ImportError:
    PySpin = None

from .base import ConnectionState, LockedAdapter


class FLIRBlackflyS(LockedAdapter):
    """FLIR Spinnaker/PySpin adapter with a dedicated acquisition thread."""

    def __init__(self, serial_number: str = "25322395"):
        super().__init__("Beam Profiler")
        self.serial_number = str(serial_number)
        self.system = None
        self.cam_list = None
        self.camera = None
        self.processor = None
        self.camera_model = ""
        self._stream_thread: Optional[threading.Thread] = None
        self._stream_stop = threading.Event()
        self._frame_callback: Optional[Callable[[np.ndarray, float], None]] = None

    def connect(self) -> bool:
        with self.lock:
            if self.state.state == ConnectionState.CONNECTED and self.camera is not None:
                return True
            if PySpin is None:
                self._set_state(ConnectionState.ERROR, "PySpin not installed", "Install Teledyne/FLIR Spinnaker Python bindings.")
                return False
            self._set_state(ConnectionState.CONNECTING, f"FLIR S/N {self.serial_number}")
            try:
                self.system = PySpin.System.GetInstance()
                self.cam_list = self.system.GetCameras()
                selected = None
                for i in range(self.cam_list.GetSize()):
                    cam = self.cam_list.GetByIndex(i)
                    cam.Init()
                    serial_no = str(cam.DeviceSerialNumber.GetValue())
                    model = str(cam.DeviceModelName.GetValue())
                    if serial_no == self.serial_number:
                        selected = cam
                        self.camera = cam
                        self.camera_model = model
                        break
                    cam.DeInit()
                if selected is None:
                    raise RuntimeError(f"FLIR S/N {self.serial_number} not found.")
                self.processor = PySpin.ImageProcessor()
                self.processor.SetColorProcessing(PySpin.HQ_LINEAR)
                self._configure_camera()
                self._set_state(ConnectionState.CONNECTED, f"{self.camera_model} | S/N {self.serial_number}")
                return True
            except Exception as exc:
                self._cleanup_noexcept()
                self._set_state(ConnectionState.ERROR, "FLIR connection failed", str(exc))
                return False

    def _configure_camera(self):
        cam = self.camera
        try:
            cam.AcquisitionMode.SetValue(PySpin.AcquisitionMode_Continuous)
        except Exception:
            pass
        self._safe_enum(cam, "ExposureAuto", "Off")
        self._safe_enum(cam, "GainAuto", "Off")
        self._safe_enum(cam, "BalanceWhiteAuto", "Off")
        self._safe_bool(cam, "GammaEnable", False)
        self._safe_bool(cam, "SharpeningEnable", False)
        self._try_set_pixel_format(cam, ("Mono8", "BayerRG8", "BayerGR8", "BayerGB8", "BayerBG8"))

    @staticmethod
    def _safe_enum(cam, node_name: str, value_name: str):
        try:
            node = getattr(cam, node_name)
            entry = getattr(PySpin, f"{node_name}_{value_name}")
            node.SetValue(entry)
        except Exception:
            pass

    @staticmethod
    def _safe_bool(cam, node_name: str, value: bool):
        try:
            getattr(cam, node_name).SetValue(bool(value))
        except Exception:
            pass

    @staticmethod
    def _try_set_pixel_format(cam, names):
        try:
            node = cam.PixelFormat
            for name in names:
                try:
                    entry = node.GetEntryByName(name)
                    if PySpin.IsAvailable(entry) and PySpin.IsReadable(entry) and PySpin.IsWritable(node):
                        node.SetIntValue(entry.GetValue())
                        return
                except Exception:
                    continue
        except Exception:
            pass

    def start_stream(self, callback: Callable[[np.ndarray, float], None]) -> None:
        with self.lock:
            self.require_connected()
            self._frame_callback = callback
            if self._stream_thread is not None and self._stream_thread.is_alive():
                return
            self._stream_stop.clear()
            self.camera.BeginAcquisition()
            self._stream_thread = threading.Thread(target=self._stream_loop, name="OMDL-FLIR", daemon=True)
            self._stream_thread.start()

    def _stream_loop(self):
        while not self._stream_stop.is_set():
            try:
                image = self.camera.GetNextImage(1000)
                try:
                    if image.IsIncomplete():
                        continue
                    converted = image.Convert(PySpin.PixelFormat_Mono8, PySpin.HQ_LINEAR)
                    frame = converted.GetNDArray().copy()
                    ts = time.time()
                finally:
                    image.Release()
                cb = self._frame_callback
                if cb is not None:
                    try:
                        cb(frame, ts)
                    except Exception:
                        pass
            except Exception as exc:
                if not self._stream_stop.is_set():
                    self._set_state(ConnectionState.ERROR, "FLIR stream error", str(exc))
                    break

    def stop_stream(self) -> None:
        with self.lock:
            self._stream_stop.set()
            t = self._stream_thread
            self._stream_thread = None
            if t is not None and t.is_alive():
                t.join(timeout=2.0)
            try:
                if self.camera is not None:
                    self.camera.EndAcquisition()
            except Exception:
                pass
            if self.camera is not None:
                self._set_state(ConnectionState.CONNECTED, f"{self.camera_model} | stream OFF")

    def _cleanup_noexcept(self):
        try:
            self.stop_stream()
        except Exception:
            pass
        try:
            if self.camera is not None:
                self.camera.DeInit()
        except Exception:
            pass
        self.camera = None
        try:
            if self.cam_list is not None:
                self.cam_list.Clear()
        except Exception:
            pass
        self.cam_list = None
        try:
            if self.system is not None:
                self.system.ReleaseInstance()
        except Exception:
            pass
        self.system = None

    def close(self) -> None:
        with self.lock:
            self._cleanup_noexcept()
            self._set_state(ConnectionState.OFF, "")

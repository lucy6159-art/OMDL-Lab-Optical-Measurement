"""Desktop-safe smoke test for the unified GUI.

Run from the project root:
    python tests/smoke_test.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tkinter as tk

from main_dashboard import OMDLMainboard


def main():
    root = tk.Tk()
    root.withdraw()
    app = OMDLMainboard(root, simulation=True)
    root.update_idletasks()
    expected = {
        "PL / ASE",
        "Threshold + Motor Scan",
        "Absorption",
        "VSL / SES",
        "Beam Profiler",
        "Fourier Analysis",
        "Photostability",
    }
    actual = {app.nb.tab(tab_id, "text").strip() for tab_id in app.nb.tabs()}
    assert expected == actual, (expected, actual)

    app.hw.connect_all(include_motor=True, include_flir=True)
    states = {name: state.state.value for name, state in app.hw.snapshot().devices.items()}
    assert all(v == "CONNECTED" for v in states.values()), states

    spectrum = app.hw.andor.acquire_spectrum()
    image = app.hw.andor.acquire_image(1024, 255)
    power = app.hw.power_meter.read_power_w()
    app.hw.motor.home()
    app.hw.motor.move_to(2.0)
    flir_received = []
    app.hw.flir.start_stream(lambda frame, ts: flir_received.append(frame))
    root.after(250, root.quit)
    root.deiconify()
    root.mainloop()
    app.hw.flir.stop_stream()

    assert spectrum.shape == (1024,), spectrum.shape
    assert image.shape == (255, 1024), image.shape
    assert 0 < power < 0.01, power
    assert abs(app.hw.motor.position_mm() - 2.0) < 1e-9
    assert flir_received, "No simulated FLIR frame received"

    app.close()
    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    main()

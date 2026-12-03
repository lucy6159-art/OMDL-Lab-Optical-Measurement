import math
import tkinter as tk
from tkinter import ttk

try:
    import numpy as np
except ImportError:
    np = None


C = {
    "bg": "#E7E9E9",
    "panel": "#F5F6F5",
    "white": "#FFFFFF",
    "white2": "#FBFBFB",
    "control": "#D9DDDD",
    "border": "#7E8789",
    "text": "#171717",
    "muted": "#555E60",
    "green": "#006A5B",
    "green_dark": "#004F45",
    "green_mid": "#18816F",
    "green_light": "#E1F0EC",
    "green_pale": "#EDF7F4",
    "red": "#C62828",
    "red_light": "#F8E3E3",
    "yellow": "#D59A00",
    "yellow_light": "#FFF2C7",
    "black": "#111111",
    "graph": "#FFFFFF",
    "grid": "#CDD2D3",
}


def configure_style(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("TNotebook", background=C["bg"], borderwidth=0)
    style.configure("Vertical.TScrollbar", width=14, arrowsize=12)
    style.configure("Horizontal.TScrollbar", height=14, arrowsize=12)
    style.configure(
        "TNotebook.Tab",
        padding=(12, 8),
        font=("맑은 고딕", 9, "bold"),
        background=C["control"],
        foreground=C["text"],
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", C["white"])],
        foreground=[("selected", C["green_dark"])],
    )
    style.configure(
        "Treeview",
        background=C["white"],
        fieldbackground=C["white"],
        foreground=C["text"],
        rowheight=22,
        font=("맑은 고딕", 8),
    )
    style.configure(
        "Treeview.Heading",
        background=C["control"],
        foreground=C["text"],
        font=("맑은 고딕", 8, "bold"),
    )
    style.map("Treeview", background=[("selected", C["green_light"])])


def section(parent, title, fg=None):
    box = tk.LabelFrame(
        parent,
        text=f"  {title}  ",
        font=("맑은 고딕", 9, "bold"),
        bg=C["panel"],
        fg=fg or C["green_dark"],
        bd=1,
        relief=tk.GROOVE,
        padx=7,
        pady=6,
    )
    box.pack(fill=tk.X, padx=7, pady=(0, 7))
    return box


def row(parent, label, variable, width=10, unit=None, label_width=14, justify="right"):
    line = tk.Frame(parent, bg=C["panel"])
    line.pack(fill=tk.X, pady=2)
    tk.Label(line, text=label, width=label_width, anchor="w", bg=C["panel"], fg=C["text"]).pack(side=tk.LEFT)
    ent = tk.Entry(line, textvariable=variable, width=width, justify=justify, bg=C["white"], fg=C["text"], relief=tk.SUNKEN, bd=1)
    ent.pack(side=tk.LEFT, fill=tk.X if width >= 18 else None, expand=(width >= 18))
    if unit:
        tk.Label(line, text=unit, bg=C["panel"], fg=C["muted"]).pack(side=tk.LEFT, padx=(4, 0))
    return ent


def button(parent, text, command, kind="normal", width=None):
    if kind == "green":
        bg, fg, abg = C["green"], C["white"], C["green_dark"]
    elif kind == "red":
        bg, fg, abg = C["red"], C["white"], "#9E1B1B"
    elif kind == "yellow":
        bg, fg, abg = C["yellow"], C["white"], "#AD7600"
    else:
        bg, fg, abg = C["control"], C["text"], C["green_light"]
    b = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=abg,
        activeforeground=fg,
        relief=tk.RAISED,
        bd=1,
        font=("맑은 고딕", 8, "bold"),
        cursor="hand2",
        padx=6,
        pady=4,
    )
    if width:
        b.config(width=width)
    return b


def make_figure(parent, figsize=(7.6, 4.6)):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

    fig = Figure(figsize=figsize, dpi=100, facecolor=C["graph"])
    canvas = FigureCanvasTkAgg(fig, master=parent)
    canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
    return fig, canvas


def style_ax(ax, title, xlabel, ylabel):
    ax.clear()
    ax.set_title(title, fontsize=10, fontweight="bold", loc="left")
    ax.set_xlabel(xlabel, fontsize=8)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.grid(True, which="major", color=C["grid"], linewidth=0.8)
    ax.grid(True, which="minor", color="#E7EAEB", linewidth=0.5, alpha=0.9)
    ax.minorticks_on()
    ax.set_facecolor(C["graph"])
    for sp in ax.spines.values():
        sp.set_color(C["border"])


def safe_float(var, default=0.0):
    try:
        return float(var.get())
    except Exception:
        return float(default)


def trapz(x, y):
    if len(x) < 2:
        return 0.0
    if np is not None:
        return float(np.trapezoid(y, x))
    total = 0.0
    for a, b, ya, yb in zip(x[:-1], x[1:], y[:-1], y[1:]):
        total += 0.5 * (b - a) * (ya + yb)
    return total


def normalized_profile(arr):
    if np is None:
        return arr
    arr = np.asarray(arr, dtype=float)
    if len(arr) == 0:
        return arr
    base = np.nanmin(arr)
    peak = np.nanmax(arr)
    if peak - base <= 0:
        return np.zeros_like(arr)
    return (arr - base) / (peak - base)


def width_at_level(profile, level):
    if np is None:
        return math.nan
    p = normalized_profile(profile)
    idx = np.where(p >= level)[0]
    return float(idx[-1] - idx[0]) if len(idx) >= 2 else math.nan

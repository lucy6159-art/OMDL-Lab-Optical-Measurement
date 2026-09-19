"""
OMDL standardized CSV naming / metadata helper.

Filename schema:
    YYYYMMDD_SampleID_Material_Amount_Geometry_Measurement_Condition_Rxx.csv

Examples:
    20260919_S01_MAPbBr3_0p10umol_Surface_PL_532nm_R01.csv
    20260919_S01_MAPbBr3_0p10umol_Edge_VSL_780nm_R01.csv
    20260919_S01_MAPbBr3_0p10umol_Edge_SES_780nm_R01.csv

CSV metadata schema:
    # OMDL_CSV_FORMAT,1.0
    # Date,2026-09-19
    # SampleID,S01
    # Material,MAPbBr3
    # Amount,0.10 umol
    # Geometry,Edge
    # MeasurementType,VSL
    # Condition,780nm
    # Replicate,1
    ...
"""

from datetime import datetime
import re
import tkinter as tk
from tkinter import messagebox, ttk


LAST_METADATA = {}


def safe_token(value):
    value = str(value or "").strip()

    # Decimal point is easier to read as "p" in filenames.
    value = value.replace(".", "p")

    # Remove spaces and path-invalid / punctuation characters.
    value = re.sub(r"\s+", "", value)
    value = re.sub(r"[^0-9A-Za-z가-힣\-+]+", "_", value)
    value = re.sub(r"_+", "_", value).strip("_")

    return value or "NA"


def build_filename(
    metadata,
    extension=".csv",
):
    date = metadata.get(
        "Date",
        datetime.now().strftime("%Y%m%d")
    )

    if "-" in date:
        date = date.replace("-", "")

    sample_id = safe_token(
        metadata.get("SampleID", "S01")
    )
    material = safe_token(
        metadata.get("Material", "UnknownMaterial")
    )
    amount = safe_token(
        metadata.get("Amount", "NA")
    )
    geometry = safe_token(
        metadata.get("Geometry", "Surface")
    )
    measurement = safe_token(
        metadata.get("MeasurementType", "Measurement")
    )
    condition = safe_token(
        metadata.get("Condition", "")
    )

    try:
        rep = int(
            metadata.get("Replicate", 1)
        )
    except Exception:
        rep = 1

    parts = [
        date,
        sample_id,
        material,
        amount,
        geometry,
        measurement,
    ]

    if condition and condition != "NA":
        parts.append(condition)

    parts.append(
        f"R{rep:02d}"
    )

    return "_".join(parts) + extension


class MetadataDialog:
    def __init__(
        self,
        parent,
        measurement_type,
        defaults=None,
        geometry_options=None,
    ):
        self.result = None

        defaults = defaults or {}
        geometry_options = geometry_options or [
            "Surface",
            "Edge",
        ]

        dialog = tk.Toplevel(parent)
        dialog.title(
            f"OMDL Save Metadata — {measurement_type}"
        )
        dialog.geometry("500x390")
        dialog.transient(parent)
        dialog.grab_set()
        dialog.resizable(False, False)

        self.dialog = dialog
        self.vars = {}

        fields = [
            ("SampleID", "S01"),
            ("Material", "MAPbBr3"),
            ("Amount", "0.10 umol"),
            ("Geometry", geometry_options[0]),
            ("Condition", ""),
            ("Replicate", "1"),
        ]

        frame = tk.Frame(
            dialog,
            bg="#ECEFF1",
            padx=15,
            pady=12
        )
        frame.pack(
            fill=tk.BOTH,
            expand=True
        )

        tk.Label(
            frame,
            text="Measurement Type",
            font=("맑은 고딕", 9, "bold"),
            bg="#ECEFF1",
            fg="#455A64",
        ).grid(
            row=0,
            column=0,
            sticky="w",
            pady=5
        )

        tk.Label(
            frame,
            text=measurement_type,
            font=("Consolas", 10, "bold"),
            bg="#ECEFF1",
            fg="#1565C0",
        ).grid(
            row=0,
            column=1,
            sticky="w",
            padx=8,
            pady=5
        )

        for row, (key, default) in enumerate(
            fields,
            start=1
        ):
            tk.Label(
                frame,
                text=key,
                font=("맑은 고딕", 9, "bold"),
                bg="#ECEFF1",
                fg="#455A64",
            ).grid(
                row=row,
                column=0,
                sticky="w",
                pady=5
            )

            var = tk.StringVar(
                value=str(
                    LAST_METADATA.get(
                        f"{measurement_type}:{key}",
                        defaults.get(key, default)
                    )
                )
            )

            self.vars[key] = var

            if key == "Geometry":
                widget = ttk.Combobox(
                    frame,
                    textvariable=var,
                    state="readonly",
                    values=geometry_options,
                    width=28
                )
            else:
                widget = tk.Entry(
                    frame,
                    textvariable=var,
                    width=31,
                    justify="center"
                )

            widget.grid(
                row=row,
                column=1,
                padx=8,
                pady=5
            )

        tk.Label(
            frame,
            text=(
                "파일명:\n"
                "YYYYMMDD_SampleID_Material_Amount_Geometry_"
                "Measurement_Condition_Rxx.csv"
            ),
            font=("Consolas", 8),
            fg="#607D8B",
            bg="#ECEFF1",
            justify=tk.LEFT,
        ).grid(
            row=8,
            column=0,
            columnspan=2,
            sticky="w",
            pady=(10, 8)
        )

        button_frame = tk.Frame(
            frame,
            bg="#ECEFF1"
        )
        button_frame.grid(
            row=9,
            column=0,
            columnspan=2,
            pady=10
        )

        def save():
            data = {
                "Date": datetime.now().strftime(
                    "%Y-%m-%d"
                ),
                "SampleID": self.vars[
                    "SampleID"
                ].get().strip(),
                "Material": self.vars[
                    "Material"
                ].get().strip(),
                "Amount": self.vars[
                    "Amount"
                ].get().strip(),
                "Geometry": self.vars[
                    "Geometry"
                ].get().strip(),
                "MeasurementType": measurement_type,
                "Condition": self.vars[
                    "Condition"
                ].get().strip(),
                "Replicate": self.vars[
                    "Replicate"
                ].get().strip(),
            }

            if not data["SampleID"]:
                messagebox.showwarning(
                    "Metadata",
                    "SampleID를 입력하세요.",
                    parent=dialog
                )
                return

            if not data["Material"]:
                messagebox.showwarning(
                    "Metadata",
                    "Material을 입력하세요.",
                    parent=dialog
                )
                return

            try:
                rep = int(
                    data["Replicate"]
                )
                if rep < 1:
                    raise ValueError
                data["Replicate"] = rep
            except Exception:
                messagebox.showwarning(
                    "Metadata",
                    "Replicate는 1 이상의 정수여야 합니다.",
                    parent=dialog
                )
                return

            self.result = data

            for key, value in data.items():
                if key in fields_map:
                    LAST_METADATA[
                        f"{measurement_type}:{key}"
                    ] = value

            dialog.destroy()

        def cancel():
            self.result = None
            dialog.destroy()

        fields_map = {
            "SampleID": None,
            "Material": None,
            "Amount": None,
            "Geometry": None,
            "Condition": None,
            "Replicate": None,
        }

        tk.Button(
            button_frame,
            text="SAVE",
            width=12,
            bg="#1565C0",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=save
        ).pack(
            side=tk.LEFT,
            padx=5
        )

        tk.Button(
            button_frame,
            text="CANCEL",
            width=12,
            bg="#78909C",
            fg="white",
            font=("맑은 고딕", 9, "bold"),
            relief=tk.FLAT,
            command=cancel
        ).pack(
            side=tk.LEFT,
            padx=5
        )

        dialog.protocol(
            "WM_DELETE_WINDOW",
            cancel
        )

        parent.wait_window(
            dialog
        )


def prompt_metadata(
    parent,
    measurement_type,
    defaults=None,
    geometry_options=None,
):
    dialog = MetadataDialog(
        parent,
        measurement_type,
        defaults=defaults,
        geometry_options=geometry_options,
    )
    return dialog.result


def write_metadata(
    file_handle,
    metadata,
    extra=None,
):
    merged = dict(metadata)

    if extra:
        merged.update(
            extra
        )

    file_handle.write(
        "# OMDL_CSV_FORMAT,1.0\n"
    )

    for key, value in merged.items():
        file_handle.write(
            f"# {key},{value}\n"
        )


def infer_measurement_type_from_filename(filename):
    name = str(filename or "").upper()

    mappings = [
        ("ABSORPTION", "Absorption"),
        ("VSL", "VSL"),
        ("SES", "SES"),
        ("STABILITY", "Stability"),
        ("BEAM", "Beam"),
        ("MOTORSCAN", "MotorScan"),
        ("PL_ASE", "PL_ASE"),
        ("PLASE", "PL_ASE"),
        ("ASE", "PL_ASE"),
        ("PL", "PL_ASE"),
    ]

    for token, result in mappings:
        if token in name:
            return result

    return "Unknown"

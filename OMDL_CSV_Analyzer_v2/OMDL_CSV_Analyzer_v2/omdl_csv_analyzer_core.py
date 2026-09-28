import csv
import os
import re
from PIL import Image
import numpy as np
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import (
    FigureCanvasTkAgg,
    NavigationToolbar2Tk
)

# =========================================
# Fixed Beam Calibration
# =========================================
# Calibration target: Thorlabs R2L2S6P, 10.00 lp/mm
# One line pair = 100 µm on the target.
# Measured from the 532 nm calibration image:
# approximately 52.1 pixels / period.
# Therefore: 100 / 52.1 ≈ 1.92 µm/pixel.
BEAM_CALIBRATION_SCALE_X = 1.92
BEAM_CALIBRATION_SCALE_Y = 1.92
BEAM_CALIBRATION_WAVELENGTH = "532 nm"
BEAM_CALIBRATION_TUBE_LENS = "MAP1040100-A (40→100 mm)"
BEAM_CALIBRATION_TARGET = "Thorlabs R2L2S6P (10.00 lp/mm)"
#------------------------------------------
#csv 파일 열기 
#------------------------------------------

def load_csv_file(file_path):

        metadata={}
        header=[]
        data=[]

        with open(file_path,"r", encoding="utf-8-sig", newline="") as f:
            reader=csv.reader(f)
            for row in reader:
               if not row:
                   continue

               # meata data 읽기 
               if row[0].startswith("#"):
                text=",".join(row)[1:].strip()
                if "," in text:
                       key, value = text.split(",", 1)
                       metadata[key.strip()] = value.strip() 

                else: 
                       metadata[text]=""

                continue 
               
            # Header 읽기 
               if not header:
                    header=[item.strip() for item in row]
                    continue     

               #data 읽기
               data.append(row) 

        return {
            "file_path": file_path,
            "file_name": os.path.basename(file_path),
            "metadata": metadata,
            "header": header,
            "data": data
        }    
#==============================
# csv 파일 유효성 검사
# =============================    
def validate_csv(result):

            if not result["header"]:
                return False, "Header is missing"

            if not result["data"]:
                return False, "Data is missing"

            return True, "CSV file is valid"

    #최대 3개 업로드 (다크 이미지는 1개로 제한)
    # 다크 이미지 csv 파일과 Others 구분
        #파일의 metadata를 읽어서 laser image와 dark image를 구분
#==============================
# Dark image csv 파일과 Others 구분
#=============================
def get_csv_type(result):
    metadata = result.get("metadata", {})

    # Standardized OMDL CSV format takes priority.
    measurement_type = str(
        metadata.get("MeasurementType", "")
    ).strip()

    if measurement_type:
        normalized = measurement_type.lower().replace("-", "_")

        standardized = {
            "pl_ase": "PL_ASE",
            "plase": "PL_ASE",
            "pl": "PL_ASE",
            "ase": "PL_ASE",
            "absorption": "Absorption",
            "beam": "Beam",
            "beam_profiler": "Beam",
            "stability": "Stability",
            "vsl": "VSL",
            "ses": "SES",
            "motorscan": "MotorScan",
            "motor_scan": "MotorScan",
        }

        if normalized in standardized:
            return standardized[normalized]

    # Legacy Beam Profiler CSV support.
    image_type = metadata.get(
        "ImageType",
        ""
    )

    image_type = image_type.strip().lower()

    if image_type == "dark":
        return "Dark"

    if image_type == "laser":
        return "Laser"

    # Filename fallback for older files.
    name = result.get(
        "file_name",
        ""
    ).upper()

    if "VSL" in name:
        return "VSL"

    if "SES" in name:
        return "SES"

    if "STABILITY" in name:
        return "Stability"

    if "MOTORSCAN" in name:
        return "MotorScan"

    if "ABSORPTION" in name:
        return "Absorption"

    if "BEAM" in name:
        return "Beam"

    if "PL_ASE" in name or "PLASE" in name:
        return "PL_ASE"

    return "Unknown"

#=============================
#측정 파일 분류 (얘가 beam 파일인지, 측정값 파일인지)
#=============================
def classify_csv_file(csv_files):

    dark_files = []
    laser_files = []
    unknown_files = []

    for result in csv_files:

        csv_type = get_csv_type(result)

        if csv_type == "Dark":
            dark_files.append(result)

        elif csv_type == "Laser":
            laser_files.append(result)

        else:
            unknown_files.append(result)

    return dark_files, laser_files, unknown_files
# 측정값 파일이라면 어떤 분석을 적용해야되는 케이스인가?
#=============================
def get_unknown_analysis_type(result):
    csv_type = get_csv_type(result)

    if csv_type != "Unknown":
        return csv_type

    header = set(result.get("header", []))

    if {"Wavelength_nm", "Intensity_Count"}.issubset(header):
        return "PL_ASE"

    if (
        {"Wavelength_nm", "Absorbance"}.issubset(header)
        or {"Wavelength(nm)", "Value"}.issubset(header)
    ):
        return "Absorption"

    if (
        {"Y_um", "X_um", "Intensity"}.issubset(header)
        or {"Y", "X", "Intensity"}.issubset(header)
    ):
        return "Beam"

    if (
        {"Length_mm", "Edge_Emission_Intensity"}.issubset(header)
    ):
        return "VSL"

    if (
        {"Distance_mm", "Edge_Emission_Intensity"}.issubset(header)
    ):
        return "SES"

    if (
        {"Time_s", "Relative_Peak_percent"}.issubset(header)
        or {"Time_Seconds", "Relative_Peak_percent"}.issubset(header)
    ):
        return "Stability"

    if (
        {"Position_mm", "Peak_Intensity_a.u."}.issubset(header)
        or {"Position_mm", "Peak_Intensity"}.issubset(header)
    ):
        return "MotorScan"

    return "Unknown"

#==============================
def get_beam_calibration(result):

    # ----------------------------------------
    # Fixed calibration for the current setup
    # ----------------------------------------
    # The optical setup is now fixed as:
    # R2L2S6P → 40 mm → 100 mm → CMOS
    #
    # Calibration was obtained at 532 nm using
    # the 10.00 lp/mm pattern of R2L2S6P.
    # The measured period was approximately 52.1 pixels,
    # while one target period is 100 µm.
    # ----------------------------------------

    # Keep the rotation value recorded by the Beam Profiler
    # because the camera/optical setup may be physically rotated.
    metadata = result.get("metadata", {})

    try:
        rotation_value = metadata.get(
            "Rotation",
            metadata.get("Rotation_deg", "")
        )
        rotation = float(
            str(rotation_value)
            .replace("deg", "")
            .strip()
        )
    except (ValueError, AttributeError):
        rotation = None

    return {
        "scale_x": BEAM_CALIBRATION_SCALE_X,
        "scale_y": BEAM_CALIBRATION_SCALE_Y,
        "rotation": rotation,
        "wavelength": BEAM_CALIBRATION_WAVELENGTH,
        "tube_lens": BEAM_CALIBRATION_TUBE_LENS,
        "target": BEAM_CALIBRATION_TARGET
    }

#==================================
# 모든 분석에 기본이 되는 빔 프로파일 분석부터
#==============================
def analyze_beam_profile(dark_result, laser_result):

    # --------------------------------
    # 1. CSV 데이터 가져오기
    # --------------------------------

    dark_data = dark_result["data"]
    laser_data = laser_result["data"]

    # --------------------------------
    # Calibration 정보 가져오기
    # --------------------------------

    calibration = get_beam_calibration(laser_result)

    scale_x = calibration["scale_x"]
    scale_y = calibration["scale_y"]
    rotation = calibration["rotation"]
    wavelength = calibration["wavelength"]
    tube_lens = calibration["tube_lens"]
    # --------------------------------
    # 2. CSV 데이터를 숫자 배열로 변환
    #    Y, X, Intensity
    # --------------------------------

    dark_y = np.array([float(row[0]) for row in dark_data])
    dark_x = np.array([float(row[1]) for row in dark_data])
    dark_intensity = np.array([float(row[2]) for row in dark_data])

    laser_y = np.array([float(row[0]) for row in laser_data])
    laser_x = np.array([float(row[1]) for row in laser_data])
    laser_intensity = np.array([float(row[2]) for row in laser_data])

    # --------------------------------
    # 3. Dark / Laser 좌표가 같은지 확인
    # --------------------------------

    if not np.array_equal(dark_x, laser_x):
        raise ValueError("Dark와 Laser의 X 좌표가 서로 다릅니다.")

    if not np.array_equal(dark_y, laser_y):
        raise ValueError("Dark와 Laser의 Y 좌표가 서로 다릅니다.")

    # --------------------------------
    # 4. 1차원 데이터를 2D image로 복원
    # --------------------------------

    csv_x_values = np.unique(laser_x)
    csv_y_values = np.unique(laser_y)

    nx = len(csv_x_values)
    ny = len(csv_y_values)

    dark_image = dark_intensity.reshape(ny, nx)
    laser_image = laser_intensity.reshape(ny, nx)

    # --------------------------------
    # Physical coordinates from fixed calibration
    # --------------------------------
    # Use the calibrated object-side scale rather than
    # relying on the coordinate values stored in the CSV.
    # The center of the image is defined as X = Y = 0.
    x_values = (
        np.arange(nx) - (nx - 1) / 2.0
    ) * scale_x

    y_values = (
        np.arange(ny) - (ny - 1) / 2.0
    ) * scale_y

    # --------------------------------
    # 5. Dark subtraction
    # --------------------------------

    beam_image = laser_image - dark_image

    # 음수 값 제거
    beam_image = np.clip(beam_image, 0, None)

    # 추가) 회전 보정 확인 
    residual_rotation = calculate_residual_rotation(beam_image)

    rotation_tolerance = 0.1  # degree

    if residual_rotation is not None:

        if abs(residual_rotation) > rotation_tolerance:

            # 주축을 X축에 맞추기 위한 추가 회전
            correction_angle = -residual_rotation

            beam_image = rotate_beam_image(
                beam_image,
                correction_angle
            )

        # 추가 보정 후 residual rotation 재계산
            residual_rotation = calculate_residual_rotation(
                beam_image
            )
    # --------------------------------
    # 6. 기본 Beam Profile 계산
    # --------------------------------

    integrated = np.sum(beam_image)

    if integrated <= 0:
        raise ValueError("Dark subtraction 후 beam intensity가 없습니다.")

    yy, xx = np.indices(beam_image.shape)

    # Centroid in pixel coordinates for profile extraction
    centroid_x_px = np.sum(beam_image * xx) / integrated
    centroid_y_px = np.sum(beam_image * yy) / integrated

    # Convert centroid to calibrated physical coordinates
    centroid_x = (
        centroid_x_px - (nx - 1) / 2.0
    ) * scale_x

    centroid_y = (
        centroid_y_px - (ny - 1) / 2.0
    ) * scale_y

    peak = np.max(beam_image)
    mean = np.mean(beam_image)

    # --------------------------------
    # 7. Center-line profile
    # --------------------------------

    x_profile, y_profile = get_beam_profiles(
        beam_image,
        centroid_x_px,
        centroid_y_px
    )
    # Center-line FWHM
    fwhm_x_center = calculate_fwhm(x_profile, x_values)
    fwhm_y_center = calculate_fwhm(y_profile, y_values)
    fwhm_area_center = calculate_fwhm_area(
        fwhm_x_center,
        fwhm_y_center
    )   

    # Center-line 1/e² width
    e2_x_center = calculate_1e2_width(x_profile, x_values)
    e2_y_center = calculate_1e2_width(y_profile, y_values)

    # Center-line 1/e² Area
    e2_area_center = calculate_1e2_area(
    e2_x_center,
    e2_y_center
    )


    # --------------------------------
    # 8. Marginal profile
    # --------------------------------

    x_marginal, y_marginal = get_marginal_profiles(
        beam_image
    )
    # Marginal FWHM
    fwhm_x_marginal = calculate_fwhm(x_marginal, x_values)
    fwhm_y_marginal = calculate_fwhm(y_marginal, y_values)
    fwhm_area_marginal = calculate_fwhm_area(
        fwhm_x_marginal,
        fwhm_y_marginal
    )

    # Marginal 1/e² width
    e2_x_marginal = calculate_1e2_width(x_marginal, x_values)
    e2_y_marginal = calculate_1e2_width(y_marginal, y_values)

    # Marginal 1/e² Area
    e2_area_marginal = calculate_1e2_area(
    e2_x_marginal,
    e2_y_marginal
    )

    # effective beam image
    effective_area = calculate_effective_area(
    beam_image,
    scale_x,
    scale_y
    )   

    aspect_ratio_center = calculate_aspect_ratio(
    e2_x_center,
    e2_y_center
    )

    aspect_ratio_marginal = calculate_aspect_ratio(
    e2_x_marginal,
    e2_y_marginal
    )
    # --------------------------------
    # 9. 결과 반환
    # --------------------------------

   # --------------------------------
# 9. 결과 반환
# --------------------------------

    return {
        "x": x_values,
        "y": y_values,

        "dark_image": dark_image,
        "laser_image": laser_image,
        "beam_image": beam_image,

        "centroid_x": centroid_x,
        "centroid_y": centroid_y,

        "peak": peak,
        "mean": mean,
        "integrated": integrated,

        "x_profile": x_profile,
        "y_profile": y_profile,

        "x_marginal": x_marginal,
        "y_marginal": y_marginal,

        "fwhm_x_center": fwhm_x_center,
        "fwhm_y_center": fwhm_y_center,

        "fwhm_x_marginal": fwhm_x_marginal,
        "fwhm_y_marginal": fwhm_y_marginal,

        "fwhm_area_center": fwhm_area_center,
        "fwhm_area_marginal": fwhm_area_marginal,

        "e2_x_center": e2_x_center,
        "e2_y_center": e2_y_center,

        "e2_x_marginal": e2_x_marginal,
        "e2_y_marginal": e2_y_marginal,

        "e2_area_center": e2_area_center,
        "e2_area_marginal": e2_area_marginal,

        "effective_area": effective_area,

        "aspect_ratio_center": aspect_ratio_center,
        "aspect_ratio_marginal": aspect_ratio_marginal,

        "rotation": rotation,
        "residual_rotation": residual_rotation,
        "calibration_scale_x": scale_x,
        "calibration_scale_y": scale_y,
        "calibration_wavelength": wavelength,
        "calibration_tube_lens": tube_lens,
        "calibration_target": calibration.get("target", "")
    }
#===========================
# centroid 근처의 한 줄을 잘라서 보는 profile
#================================
def get_beam_profiles(
    beam_image,
    centroid_x,
    centroid_y,
    half_width=0
):

    beam_row = int(round(centroid_y))
    beam_col = int(round(centroid_x))

    beam_row = max(0, min(beam_image.shape[0] - 1, beam_row))
    beam_col = max(0, min(beam_image.shape[1] - 1, beam_col))

    y_start = max(0, beam_row - half_width)
    y_end = min(beam_image.shape[0], beam_row + half_width + 1)

    x_start = max(0, beam_col - half_width)
    x_end = min(beam_image.shape[1], beam_col + half_width + 1)

    # X profile:
    # centroid 주변 여러 row의 평균
    x_profile = np.mean(
        beam_image[y_start:y_end, :],
        axis=0
    )

    # Y profile:
    # centroid 주변 여러 column의 평균
    y_profile = np.mean(
        beam_image[:, x_start:x_end],
        axis=1
    )

    return x_profile, y_profile

  
    

#================================
#전체 2D 분포를 축 방향으로 합산한 profile
#================================
def get_marginal_profiles(beam_image):

    # X profile:
    # 각 X 위치에서 Y 방향의 intensity를 모두 합산
    x_profile = np.sum(beam_image, axis=0)

    # Y profile:
    # 각 Y 위치에서 X 방향의 intensity를 모두 합산
    y_profile = np.sum(beam_image, axis=1)

    return x_profile, y_profile
#===================================
# FWHM(빔이 얼마나 퍼져있는가) 계산 공통 함수
#===================================
def calculate_fwhm(profile, coordinates):

    peak = np.max(profile)

    if peak <= 0:
        return None

    half_max = peak / 2.0

    indices = np.where(profile >= half_max)[0]

    if len(indices) < 2:
        return None

    left_index = indices[0]
    right_index = indices[-1]

    fwhm = coordinates[right_index] - coordinates[left_index]

    return fwhm
#===========================================
# FWHM 기준 Beam Area (타원 기준)
#=============================================
def calculate_fwhm_area(fwhm_x, fwhm_y):

    if fwhm_x is None or fwhm_y is None:
        return None

    if fwhm_x <= 0 or fwhm_y <= 0:
        return None

    area = (np.pi / 4.0) * fwhm_x * fwhm_y

    return area
        
    #2. 파일 데이터 주출 
        # Spec. 따로 추출
        # CSV xy intensity 분류 표 저장을 array 복원해야 -> 2d beam image로 표시되도록.
            # 전처리 과정 필요 
                #background dark signal remove
                    #실제 레이저 intensity =측정 intensity-background
                    # dark image csv and laser image csv 비교 
#============================================
# 1/e^2 기준 beam width 
#==========================================
def calculate_1e2_width(profile, coordinates):

    # profile의 최대 intensity
    peak = np.max(profile)

    # 최대 intensity가 0 이하이면 계산 불가
    if peak <= 0:
        return None

    # 최대값의 1/e² 지점
    threshold = peak * np.exp(-2)

    # 1/e² 이상의 intensity를 가지는 위치
    indices = np.where(profile >= threshold)[0]

    # 양쪽 경계를 찾을 수 없으면 계산 불가
    if len(indices) < 2:
        return None

    # 1/e² 영역의 왼쪽과 오른쪽 경계
    left_index = indices[0]
    right_index = indices[-1]

    # 실제 좌표를 이용한 1/e² width
    width = coordinates[right_index] - coordinates[left_index]

    return width
#================================
# 1/e^2 기준 beam area
#==================================
def calculate_1e2_area(e2_x, e2_y):

    # 1/e² 폭을 계산할 수 없는 경우
    if e2_x is None or e2_y is None:
        return None

    # 폭이 0 이하인 경우
    if e2_x <= 0 or e2_y <= 0:
        return None

    # 1/e² 폭을 지름으로 하는 타원 면적
    area = (np.pi / 4.0) * e2_x * e2_y

    return area

#=================================
# effective area
#==================================

def calculate_effective_area(beam_image, scale_x, scale_y):

    # Scale 정보가 없는 경우
    if scale_x is None or scale_y is None:
        return None

    # Scale은 양수여야 함
    if scale_x <= 0 or scale_y <= 0:
        return None

    # 한 픽셀의 실제 면적
    pixel_area = scale_x * scale_y

    # 전체 intensity
    total = np.sum(beam_image)

    # 빔 신호가 없는 경우
    if total <= 0:
        return None

    # intensity 제곱의 합
    sum_squared = np.sum(beam_image ** 2)

    # 계산 불가능한 경우
    if sum_squared <= 0:
        return None

    # Effective Area
    effective_area = (total ** 2 / sum_squared) * pixel_area

    return effective_area

#===========================================
# 회전 변환 (beam profiler code와 동일한 방식)
#========================================
def calculate_residual_rotation(beam_image):

    # intensity를 가중치로 사용
    weight = np.clip(beam_image, 0, None)

    total = np.sum(weight)

    if total <= 0:
        return None

    # 각 픽셀의 좌표
    yy, xx = np.indices(beam_image.shape)

    # intensity-weighted centroid
    centroid_x = np.sum(weight * xx) / total
    centroid_y = np.sum(weight * yy) / total

    # centroid 기준 좌표
    dx = xx - centroid_x
    dy = yy - centroid_y

    # intensity-weighted second moments
    cxx = np.sum(weight * dx * dx) / total
    cyy = np.sum(weight * dy * dy) / total
    cxy = np.sum(weight * dx * dy) / total

    # principal axis angle
    theta = 0.5 * np.degrees(
        np.arctan2(
            2 * cxy,
            cxx - cyy
        )
    )

    return float(theta)
#====================================
# 추가 회전 보정 판단 
#====================================
def rotate_beam_image(beam_image, angle):

    # 회전이 거의 없으면 원본 그대로 반환
    if abs(angle) < 1e-6:
        return beam_image

    # floating-point intensity 보존
    image = Image.fromarray(
        beam_image.astype(np.float32),
        mode="F"
    )

    # 이미지 중심을 기준으로 회전
    rotated = image.rotate(
        float(angle),
        resample=Image.Resampling.BILINEAR,
        expand=False
    )

    return np.asarray(rotated, dtype=np.float32)
#===========================================
# Aspect Ratio
#===========================================
def calculate_aspect_ratio(width_x, width_y):

    if width_x is None or width_y is None:
        return None

    if width_x <= 0 or width_y <= 0:
        return None

    aspect_ratio = width_x / width_y

    return aspect_ratio

 #==============
# PL / ASE spectrum 데이터 추출
#===========================================
def get_pl_ase_data(result):

    data = result["data"]

    wavelength = np.array(
        [float(row[0]) for row in data]
    )

    intensity = np.array(
        [float(row[1]) for row in data]
    )

    return wavelength, intensity
#===========================================
# PL / ASE Peak intensity
#===========================================
def calculate_peak_intensity(intensity):

    if len(intensity) == 0:
        return None

    peak = np.max(intensity)

    return peak
#===========================================
# Peak wavelength
#===========================================
def calculate_peak_wavelength(wavelength, intensity):

    if len(wavelength) == 0 or len(intensity) == 0:
        return None

    peak_index = np.argmax(intensity)

    return wavelength[peak_index]
#===========================================
# PL / ASE Integrated Intensity
#===========================================
def calculate_integrated_intensity(intensity):

    if len(intensity) == 0:
        return None

    integrated = np.sum(intensity)

    return integrated
#===========================================
# PL / ASE Power
#===========================================
def get_pl_ase_power(result):

    metadata = result["metadata"]

    power_mw = metadata.get("Power_mW", "")

    try:
        power_mw = float(power_mw)
    except ValueError:
        power_mw = None

    return power_mw
#===========================================
# Energy Density
#===========================================
def calculate_energy_density(power_mw, rep_rate_hz, beam_area_mm2):

    if power_mw is None or rep_rate_hz is None or beam_area_mm2 is None:
        return None

    if power_mw <= 0 or rep_rate_hz <= 0 or beam_area_mm2 <= 0:
        return None

    # mW / Hz = mJ
    pulse_energy_mj = power_mw / rep_rate_hz

    # mJ → J
    pulse_energy_j = pulse_energy_mj * 1e-3

    # mm² → cm²
    beam_area_cm2 = beam_area_mm2 * 1e-2

    energy_density = pulse_energy_j / beam_area_cm2

    return energy_density
#===========================================
# PL / ASE Spectrum Plot
#===========================================
def plot_pl_ase_spectrum(wavelength, intensity):

    import matplotlib.pyplot as plt

    plt.figure(figsize=(8, 5))

    plt.plot(
        wavelength,
        intensity,
        linewidth=1.5
    )

    plt.xlabel("Wavelength (nm)")
    plt.ylabel("Intensity (Count)")
    plt.title("PL / ASE Spectrum")

    plt.grid(True, alpha=0.2)

    plt.tight_layout()
    plt.show()
#===========================================
# PL / ASE Spectral FWHM
#===========================================
def calculate_spectral_fwhm(wavelength, intensity):

    if len(wavelength) < 2 or len(intensity) < 2:
        return None

    peak = np.max(intensity)

    if peak <= 0:
        return None

    half_max = peak / 2.0

    indices = np.where(intensity >= half_max)[0]

    if len(indices) < 2:
        return None

    left_index = indices[0]
    right_index = indices[-1]

    fwhm = wavelength[right_index] - wavelength[left_index]

    return fwhm
#===========================================
# Absorption spectrum 데이터 추출
#===========================================
def get_absorption_data(result):

    data = result["data"]

    wavelength = np.array(
        [float(row[0]) for row in data]
    )

    value = np.array(
        [float(row[1]) for row in data]
    )

    return wavelength, value
#===========================================
# Absorbance 계산
#===========================================
def calculate_absorbance(sample, reference, dark):

    if len(sample) == 0:
        return None

    if len(sample) != len(reference) or len(sample) != len(dark):
        raise ValueError("Sample, Reference, Dark 데이터 길이가 서로 다릅니다.")

    denom = reference - dark
    num = sample - dark

    # Log 계산 오류 방지
    denom = np.where(denom <= 0, 1e-5, denom)
    num = np.where(num <= 0, 1e-5, num)

    transmittance = np.clip(num / denom, 1e-4, 1.0)

    absorbance = -np.log10(transmittance)

    return absorbance
#===========================================
# Absorption wavelength axis 확인
#===========================================
def validate_absorption_wavelengths(
    sample_wavelength,
    reference_wavelength,
    dark_wavelength
):

    if not np.array_equal(sample_wavelength, reference_wavelength):
        return False

    if not np.array_equal(sample_wavelength, dark_wavelength):
        return False

    return True
#===========================================
# Maximum Absorbance
#===========================================
def calculate_max_absorbance(absorbance):

    if len(absorbance) == 0:
        return None

    return np.max(absorbance)
#===========================================
# Absorbance peak wavelength
#===========================================
def calculate_max_absorbance_wavelength(wavelength, absorbance):

    if len(wavelength) == 0 or len(absorbance) == 0:
        return None

    peak_index = np.argmax(absorbance)

    return wavelength[peak_index]
#===========================================
# OMDL Data Analyzer GUI
#===========================================
class OMDLDataAnalyzer:

    def __init__(self, root):

        self.root = root
        self.root.title("OMDL Data Analyzer")
        self.root.geometry("1500x950")
        self.root.minsize(1200, 750)

        # ------------------------------------
        # Loaded CSV files
        # ------------------------------------
        self.csv_files = []
        self.filtered_csv_files = []
        self.displayed_files = []

        # Global filename / metadata filters
        self.filter_fields = [
            "Date", "SampleID", "Material", "Amount",
            "Geometry", "MeasurementType", "Condition", "Replicate"
        ]
        self.filter_vars = {}
        self.filter_combos = {}
        self.filter_count_label = None

        # ------------------------------------
        # Analysis results
        # ------------------------------------
        self.beam_result = None
        self.absorbance_result = None

        # Saved absorbance overlay
        self.abs_overlay_mode_var = None
        self.abs_overlay_file_vars = {}

        # ------------------------------------
        # PL / ASE datasets
        # ------------------------------------
        self.pl_all_datasets = []
        self.pl_datasets = []

        self.pl_selected_dataset = None
        self.pl_selected_index = None
        self.pl_selected_fwhm = None

        self.pl_file_vars = {}
        self.pl_selected_dataset_name = None
        self.pl_wavelength = None
        self.pl_intensity = None

        # ------------------------------------
        # Other standardized measurement datasets
        # ------------------------------------
        self.other_file_vars = {}
        self.other_plot_mode_var = None
        self.other_ax = None
        self.other_canvas = None

        # ------------------------------------
        # GUI
        # ------------------------------------
        self.build_gui()

    # =========================================
    # Main GUI
    # =========================================
    def build_gui(self):

        # --------------------------------------
        # Header
        # --------------------------------------
        header = tk.Frame(
            self.root,
            bg="#00695C",
            height=58
        )
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header,
            text="OMDL DATA ANALYZER",
            fg="white",
            bg="#00695C",
            font=("Consolas", 18, "bold")
        ).pack(
            side=tk.LEFT,
            padx=18
        )

        tk.Button(
            header,
            text="CSV 파일 추가",
            command=self.add_csv_files,
            bg="#00796B",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.RIGHT,
            padx=8
        )

        tk.Button(
            header,
            text="전체 초기화",
            command=self.clear_files,
            bg="#546E7A",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.RIGHT,
            padx=3
        )

        # --------------------------------------
        # Main
        # --------------------------------------
        main = tk.Frame(
            self.root,
            bg="#EEF3F1"
        )
        main.pack(
            fill=tk.BOTH,
            expand=True
        )

        # --------------------------------------
        # Left panel
        # --------------------------------------
        left = tk.Frame(
            main,
            bg="#EEF3F1",
            width=330
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=10,
            pady=10
        )
        left.pack_propagate(False)

        # --------------------------------------
        # Right panel
        # --------------------------------------
        right = tk.Frame(
            main,
            bg="#EEF3F1"
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 10),
            pady=10
        )

        # ======================================
        # Global dataset filter
        # ======================================
        filter_box = tk.LabelFrame(
            left,
            text=" DATASET FILTER / OVERLAY GROUP ",
            bg="#EEF3F1",
            font=("맑은 고딕", 9, "bold")
        )
        filter_box.pack(fill=tk.X, pady=(0, 8))

        filter_grid = tk.Frame(filter_box, bg="#EEF3F1")
        filter_grid.pack(fill=tk.X, padx=6, pady=6)

        for idx, field in enumerate(self.filter_fields):
            row = idx // 2
            col = (idx % 2) * 2
            tk.Label(
                filter_grid,
                text=field.replace("MeasurementType", "Measurement"),
                bg="#EEF3F1",
                font=("맑은 고딕", 8, "bold"),
                anchor="w"
            ).grid(row=row, column=col, sticky="w", padx=(0, 3), pady=2)

            var = tk.StringVar(value="All")
            self.filter_vars[field] = var
            combo = ttk.Combobox(
                filter_grid, textvariable=var, state="readonly", width=13
            )
            combo.grid(row=row, column=col + 1, sticky="ew", padx=(0, 5), pady=2)
            self.filter_combos[field] = combo

        filter_grid.columnconfigure(1, weight=1)
        filter_grid.columnconfigure(3, weight=1)

        filter_buttons = tk.Frame(filter_box, bg="#EEF3F1")
        filter_buttons.pack(fill=tk.X, padx=6, pady=(0, 6))
        tk.Button(
            filter_buttons, text="필터 적용", command=self.apply_filters,
            bg="#00796B", fg="white", relief=tk.FLAT,
            font=("맑은 고딕", 8, "bold")
        ).pack(side=tk.LEFT, padx=2)
        tk.Button(
            filter_buttons, text="전체 해제", command=self.clear_filters,
            bg="#90A4AE", fg="white", relief=tk.FLAT,
            font=("맑은 고딕", 8, "bold")
        ).pack(side=tk.LEFT, padx=2)
        tk.Button(
            filter_buttons, text="선택 파일 조건", command=self.filter_from_selected_file,
            bg="#90A4AE", fg="white", relief=tk.FLAT,
            font=("맑은 고딕", 8, "bold")
        ).pack(side=tk.LEFT, padx=2)
        self.filter_count_label = tk.Label(
            filter_buttons, text="0 / 0 files", bg="#EEF3F1",
            fg="#546E7A", font=("Consolas", 8, "bold")
        )
        self.filter_count_label.pack(side=tk.RIGHT, padx=2)

        # ======================================
        # File list
        # ======================================
        file_box = tk.LabelFrame(
            left,
            text=" FILES ",
            bg="#EEF3F1",
            font=("맑은 고딕", 10, "bold")
        )
        file_box.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.file_listbox = tk.Listbox(
            file_box,
            font=("Consolas", 9),
            activestyle="none"
        )
        self.file_listbox.pack(
            fill=tk.BOTH,
            expand=True,
            padx=8,
            pady=8
        )

        self.file_listbox.bind(
            "<<ListboxSelect>>",
            self.on_file_select
        )

        # ======================================
        # File information
        # ======================================
        info_box = tk.LabelFrame(
            left,
            text=" FILE INFORMATION ",
            bg="#EEF3F1",
            font=("맑은 고딕", 10, "bold")
        )
        info_box.pack(
            fill=tk.X,
            pady=(10, 0)
        )

        self.file_info = tk.Label(
            info_box,
            text="파일을 선택하세요.",
            bg="#EEF3F1",
            justify="left",
            anchor="nw",
            font=("Consolas", 8)
        )
        self.file_info.pack(
            fill=tk.X,
            padx=8,
            pady=8
        )

        # ======================================
        # Notebook
        # ======================================
        self.notebook = ttk.Notebook(
            right
        )
        self.notebook.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.beam_tab = tk.Frame(
            self.notebook,
            bg="#FAFBFA"
        )

        self.pl_tab = tk.Frame(
            self.notebook,
            bg="#FAFBFA"
        )

        self.abs_tab = tk.Frame(
            self.notebook,
            bg="#FAFBFA"
        )

        self.other_tab = tk.Frame(
            self.notebook,
            bg="#FAFBFA"
        )

        self.notebook.add(
            self.beam_tab,
            text="  Beam Profile  "
        )

        self.notebook.add(
            self.pl_tab,
            text="  PL / ASE  "
        )

        self.notebook.add(
            self.abs_tab,
            text="  Absorption  "
        )

        self.notebook.add(
            self.other_tab,
            text="  VSL / SES / Stability  "
        )

        self.build_beam_tab()
        self.build_pl_tab()
        self.build_absorption_tab()
        self.build_other_tab()
        self.filtered_csv_files=[]
        self._update_filter_choices()

    # =========================================
    # CSV 파일 추가
    # =========================================
    def get_dataset_metadata(self, result):
        """Normalized OMDL metadata; standardized filename is a fallback."""
        metadata = dict(result.get("metadata", {}))
        filename = result.get("file_name", "")
        pattern = re.compile(
            r"^(?P<Date>\d{8})_(?P<SampleID>[^_]+)_(?P<Material>[^_]+)_"
            r"(?P<Amount>[^_]+)_(?P<Geometry>Surface|Edge|Optics)_"
            r"(?P<MeasurementType>PL_ASE|Absorption|VSL|SES|Beam|Stability|MotorScan)"
            r"(?:_(?P<Condition>.*?))?_R(?P<Replicate>\d+)\.csv$",
            re.IGNORECASE
        )
        match=pattern.match(filename)
        if match:
            for key,value in match.groupdict().items():
                if value is not None and not str(metadata.get(key," ")).strip():
                    metadata[key]=value
        measurement=str(metadata.get("MeasurementType","")).strip()
        metadata["MeasurementType"] = measurement or get_unknown_analysis_type(result)
        if "Replicate" in metadata:
            try:
                metadata["Replicate"]=str(int(float(metadata["Replicate"])))
            except Exception:
                metadata["Replicate"]=str(metadata["Replicate"]).strip()
        return metadata

    @staticmethod
    def _norm_filter_value(value, field=None):
        text = str(value or "").strip().casefold()
        text = re.sub(r"\s+", "", text)
        if field == "Date":
            text = text.replace("-", "")
        if field == "Amount":
            text = text.replace("p", ".")
        return text

    def _matches_filters(self, result, filters=None):
        if filters is None:
            filters={field:var.get() for field,var in self.filter_vars.items()}
        metadata=self.get_dataset_metadata(result)
        for field,wanted in filters.items():
            if str(wanted or "All")=="All":
                continue
            if self._norm_filter_value(metadata.get(field,""), field) != self._norm_filter_value(wanted, field):
                return False
        return True

    def _update_filter_choices(self):
        for field in self.filter_fields:
            values={"All"}
            for result in self.csv_files:
                value=str(self.get_dataset_metadata(result).get(field,"")).strip()
                if value: values.add(value)
            ordered=["All"]+sorted([v for v in values if v!="All"],key=lambda x:x.casefold())
            combo=self.filter_combos.get(field)
            if combo is not None:
                combo["values"]=ordered
                if self.filter_vars[field].get() not in ordered:
                    self.filter_vars[field].set("All")

    def apply_filters(self):
        filters={field:var.get() for field,var in self.filter_vars.items()}
        self.filtered_csv_files=[r for r in self.csv_files if self._matches_filters(r,filters)]
        if self.filter_count_label is not None:
            self.filter_count_label.config(text=f"{len(self.filtered_csv_files)} / {len(self.csv_files)} files")
        self.refresh_file_list()

    def clear_filters(self):
        for var in self.filter_vars.values(): var.set("All")
        self.apply_filters()

    def filter_from_selected_file(self):
        selection=self.file_listbox.curselection()
        if not selection or selection[0]>=len(self.displayed_files):
            messagebox.showwarning("필터","파일 목록에서 기준 파일을 하나 선택하세요.")
            return
        metadata=self.get_dataset_metadata(self.displayed_files[selection[0]])
        for field in self.filter_fields:
            value=str(metadata.get(field,"")).strip()
            if value: self.filter_vars[field].set(value)
        self.apply_filters()

    def select_all_checkboxes(self, vars_dict, callback=None):
        for var in vars_dict.values(): var.set(True)
        if callback: callback()

    def select_none_checkboxes(self, vars_dict, callback=None):
        for var in vars_dict.values(): var.set(False)
        if callback: callback()

    def get_matching_condition_results(self, reference_name, allowed_types=None):
        reference=self.find_result_by_name(reference_name)
        if reference is None: return []
        ref_md=self.get_dataset_metadata(reference)
        fields=["SampleID","Material","Amount","Geometry","Condition"]
        matches=[]
        for result in self.filtered_csv_files:
            csv_type=get_csv_type(result)
            if allowed_types is not None and csv_type not in allowed_types: continue
            md=self.get_dataset_metadata(result)
            if all(self._norm_filter_value(md.get(f,""), f)==self._norm_filter_value(ref_md.get(f,""), f) for f in fields):
                matches.append(result["file_name"])
        return matches

    def add_csv_files(self):

        paths = filedialog.askopenfilenames(
            title="CSV 파일 선택",
            filetypes=[
                ("CSV files", "*.csv"),
                ("All files", "*.*")
            ]
        )

        if not paths:
            return

        for path in paths:

            try:

                result = load_csv_file(path)

                valid, message = validate_csv(
                    result
                )

                if not valid:

                    messagebox.showwarning(
                        "CSV 오류",
                        f"{os.path.basename(path)}\n{message}"
                    )
                    continue

                self.csv_files.append(
                    result
                )

            except Exception as e:

                messagebox.showerror(
                    "파일 오류",
                    f"{os.path.basename(path)}\n{e}"
                )

        if all(var.get()=="All" for var in self.filter_vars.values()):
            self.filtered_csv_files=list(self.csv_files)
        else:
            self.apply_filters()
            return

        self.refresh_file_list()

    # =========================================
    # 파일 목록 갱신
    # =========================================
    def refresh_file_list(self):
        self.displayed_files=list(self.filtered_csv_files)
        self.file_listbox.delete(0,tk.END)
        for result in self.displayed_files:
            csv_type=get_csv_type(result)
            analysis_type=get_unknown_analysis_type(result)
            display_type=analysis_type if csv_type=="Unknown" and analysis_type!="Unknown" else csv_type
            self.file_listbox.insert(tk.END,f"[{display_type:<10}] {result['file_name']}")
        self._update_filter_choices()
        if self.filter_count_label is not None:
            self.filter_count_label.config(text=f"{len(self.displayed_files)} / {len(self.csv_files)} files")
        self.refresh_file_choices()

    def on_file_select(self,event=None):
        selection=self.file_listbox.curselection()
        if not selection or selection[0]>=len(self.displayed_files): return
        result=self.displayed_files[selection[0]]
        csv_type=get_csv_type(result)
        analysis_type=get_unknown_analysis_type(result)
        display_type=analysis_type if csv_type=="Unknown" and analysis_type!="Unknown" else csv_type
        self.file_info.config(text=(
            f"File : {result['file_name']}\n"
            f"Type : {display_type}\n"
            f"Rows : {len(result['data'])}\n"
            f"Header: {', '.join(result['header'])}\n\n"
            f"Metadata\n{self.format_metadata(result['metadata'])}"
        ))

    # =========================================
    # Metadata 표시
    # =========================================
    @staticmethod
    def format_metadata(metadata):

        if not metadata:
            return "(none)"

        lines = []

        for key, value in metadata.items():

            lines.append(
                f"{key}: {value}"
            )

        return "\n".join(
            lines[:15]
        )

    # =========================================
    # 파일 선택지
    # =========================================
    def refresh_file_choices(self):

        filtered = list(self.filtered_csv_files)
        all_choices = [result["file_name"] for result in filtered]

        # Beam: keep legacy Dark/Laser and standardized Beam files visible.
        beam_choices = [
            result["file_name"]
            for result in filtered
            if get_csv_type(result) in {"Dark", "Laser", "Beam"}
        ]
        self.beam_dark_combo["values"] = beam_choices
        self.beam_laser_combo["values"] = beam_choices

        # --------------------------------------
        # PL / ASE checkbox list
        # --------------------------------------
        for widget in self.pl_file_check_frame.winfo_children():
            widget.destroy()

        self.pl_file_vars = {}
        pl_results = [
            result for result in filtered
            if get_csv_type(result) == "PL_ASE"
        ]

        for result in pl_results:
            name = result["file_name"]
            var = tk.BooleanVar(value=True)
            self.pl_file_vars[name] = var

            check = tk.Checkbutton(
                self.pl_file_check_frame,
                text=name,
                variable=var,
                anchor="w",
                bg="#FAFBFA",
                activebackground="#FAFBFA",
                command=self.update_pl_visible_datasets
            )
            check.pack(anchor="w")

        # --------------------------------------
        # Absorption calculation choices
        # --------------------------------------
        abs_choices = [
            result["file_name"]
            for result in filtered
            if get_csv_type(result) in {"Absorption", "Dark", "Laser"}
        ]
        self.abs_dark_combo["values"] = abs_choices
        self.abs_ref_combo["values"] = abs_choices
        self.abs_sample_combo["values"] = abs_choices

        # --------------------------------------
        # VSL / SES / Stability / MotorScan
        # --------------------------------------
        for widget in self.other_file_check_frame.winfo_children():
            widget.destroy()

        self.other_file_vars = {}
        selected_type = self.other_type_var.get() if hasattr(self,"other_type_var") else "All"

        for result in filtered:
            file_type = get_csv_type(result)
            if file_type not in {"VSL", "SES", "Stability", "MotorScan"}:
                continue
            if selected_type != "All" and file_type != selected_type:
                continue

            name = result["file_name"]
            var = tk.BooleanVar(value=True)
            self.other_file_vars[name] = var

            check = tk.Checkbutton(
                self.other_file_check_frame,
                text=f"[{file_type}] {name}",
                variable=var,
                bg="#FAFBFA",
                activebackground="#FAFBFA",
                anchor="w",
                command=self.update_other_plot
            )
            check.pack(anchor="w")

    # =========================================
    # 파일 검색
    # =========================================
    def find_result_by_name(self, name):

        for result in self.csv_files:

            if result["file_name"] == name:
                return result

        return None

    # =========================================
    # 공통 Graph Scale
    # =========================================
    def apply_graph_scale(
        self,
        ax,
        canvas,
        mode_var,
        xmin_entry,
        xmax_entry,
        ymin_entry,
        ymax_entry
    ):

        mode = mode_var.get()

        if mode == "Auto":

            ax.relim()
            ax.autoscale_view()

        else:

            try:

                xmin = float(
                    xmin_entry.get()
                )

                xmax = float(
                    xmax_entry.get()
                )

                ymin = float(
                    ymin_entry.get()
                )

                ymax = float(
                    ymax_entry.get()
                )

                if xmax <= xmin:
                    raise ValueError(
                        "X max must be greater than X min."
                    )

                if ymax <= ymin:
                    raise ValueError(
                        "Y max must be greater than Y min."
                    )

                ax.set_xlim(
                    xmin,
                    xmax
                )

                ax.set_ylim(
                    ymin,
                    ymax
                )

            except ValueError as e:

                messagebox.showwarning(
                    "Fixed scale",
                    str(e)
                )

                return

        canvas.draw_idle()

    # =========================================
    # Auto / Fixed 변경
    # =========================================
    def update_scale_mode(
        self,
        mode_var,
        entries
    ):

        if mode_var.get() == "Auto":

            for entry in entries:

                entry.config(
                    state=tk.DISABLED
                )

        else:

            for entry in entries:

                entry.config(
                    state=tk.NORMAL
                )

    # =========================================
    # Cursor coordinate
    # =========================================
    def show_cursor_position(
        self,
        event,
        label
    ):

        if (
            event.xdata is None
            or event.ydata is None
        ):

            label.config(
                text="X = --    Y = --"
            )

            return

        label.config(
            text=(
                f"X = {event.xdata:.4f}    "
                f"Y = {event.ydata:.5g}"
            )
        )

    # =========================================
    # Beam TAB
    # =========================================
    def build_beam_tab(self):

        # --------------------------------------
        # Top controls
        # --------------------------------------
        control = tk.Frame(
            self.beam_tab,
            bg="#FAFBFA"
        )
        control.pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        tk.Label(
            control,
            text="Dark",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT
        )

        self.beam_dark_combo = ttk.Combobox(
            control,
            state="readonly",
            width=28
        )
        self.beam_dark_combo.pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Label(
            control,
            text="Laser",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.beam_laser_combo = ttk.Combobox(
            control,
            state="readonly",
            width=28
        )
        self.beam_laser_combo.pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Button(
            control,
            text="Analyze Beam",
            command=self.run_beam_analysis,
            bg="#00796B",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=8
        )

        tk.Label(
            control,
            text="Calibration: 1.92 µm/px (532 nm)",
            bg="#FAFBFA",
            fg="#37474F",
            font=("Consolas", 8)
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        # --------------------------------------
        # Graph controls
        # --------------------------------------
        scale_frame = tk.LabelFrame(
            self.beam_tab,
            text=" Graph controls ",
            bg="#FAFBFA"
        )
        scale_frame.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 6)
        )

        self.beam_scale_mode = tk.StringVar(
            value="Auto"
        )

        tk.Radiobutton(
            scale_frame,
            text="Auto",
            variable=self.beam_scale_mode,
            value="Auto",
            command=lambda:
            self.update_scale_mode(
                self.beam_scale_mode,
                [
                    self.beam_xmin,
                    self.beam_xmax,
                    self.beam_ymin,
                    self.beam_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Radiobutton(
            scale_frame,
            text="Fixed",
            variable=self.beam_scale_mode,
            value="Fixed",
            command=lambda:
            self.update_scale_mode(
                self.beam_scale_mode,
                [
                    self.beam_xmin,
                    self.beam_xmax,
                    self.beam_ymin,
                    self.beam_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        for text, attr in [
            ("X min", "beam_xmin"),
            ("X max", "beam_xmax"),
            ("Y min", "beam_ymin"),
            ("Y max", "beam_ymax")
        ]:

            tk.Label(
                scale_frame,
                text=text,
                bg="#FAFBFA"
            ).pack(
                side=tk.LEFT,
                padx=(7, 2)
            )

            entry = tk.Entry(
                scale_frame,
                width=9,
                state=tk.DISABLED
            )

            entry.pack(
                side=tk.LEFT,
                padx=2
            )

            setattr(
                self,
                attr,
                entry
            )

        tk.Button(
            scale_frame,
            text="Apply",
            command=lambda:
            self.apply_graph_scale(
                self.beam_ax,
                self.beam_canvas,
                self.beam_scale_mode,
                self.beam_xmin,
                self.beam_xmax,
                self.beam_ymin,
                self.beam_ymax
            )
        ).pack(
            side=tk.LEFT,
            padx=6
        )

        # --------------------------------------
        # Body
        # --------------------------------------
        body = tk.Frame(
            self.beam_tab,
            bg="#FAFBFA"
        )
        body.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        plot_frame = tk.LabelFrame(
            body,
            text=" Beam intensity ",
            bg="#FAFBFA"
        )
        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        result_frame = tk.LabelFrame(
            body,
            text=" Beam parameters ",
            width=290,
            bg="#FAFBFA"
        )
        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )
        result_frame.pack_propagate(False)

        # --------------------------------------
        # Figure
        # --------------------------------------
        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.beam_ax = fig.add_subplot(
            111
        )

        self.beam_ax.set_xlabel(
            "X (µm)"
        )

        self.beam_ax.set_ylabel(
            "Y (µm)"
        )

        self.beam_canvas = FigureCanvasTkAgg(
            fig,
            master=plot_frame
        )

        self.beam_canvas.draw()

        self.beam_canvas.get_tk_widget().pack(
            fill=tk.BOTH,
            expand=True
        )

        toolbar = NavigationToolbar2Tk(
            self.beam_canvas,
            plot_frame,
            pack_toolbar=False
        )

        toolbar.update()

        toolbar.pack(
            fill=tk.X
        )

        # Cursor
        self.beam_cursor_label = tk.Label(
            plot_frame,
            text="X = --    Y = --",
            bg="#FAFBFA",
            fg="#37474F",
            font=("Consolas", 9)
        )

        self.beam_cursor_label.pack(
            side=tk.BOTTOM,
            anchor="e",
            padx=8
        )

        self.beam_canvas.mpl_connect(
            "motion_notify_event",
            lambda event:
            self.show_cursor_position(
                event,
                self.beam_cursor_label
            )
        )

        # --------------------------------------
        # Result labels
        # --------------------------------------
        self.beam_result_labels = {}

        names = [
            "Centroid X",
            "Centroid Y",
            "FWHM X",
            "FWHM Y",
            "FWHM Area",
            "1/e² X",
            "1/e² Y",
            "1/e² Area",
            "Effective Area",
            "Aspect ratio",
            "Rotation",
            "Residual rotation"
        ]

        for name in names:

            row = tk.Frame(
                result_frame,
                bg="#FAFBFA"
            )
            row.pack(
                fill=tk.X,
                padx=8,
                pady=3
            )

            tk.Label(
                row,
                text=name,
                bg="#FAFBFA",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            label = tk.Label(
                row,
                text="—",
                bg="#FAFBFA",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            label.pack(
                side=tk.RIGHT
            )

            self.beam_result_labels[
                name
            ] = label

    # =========================================
    # Beam 분석
    # =========================================
    def run_beam_analysis(self):

        dark_name = self.beam_dark_combo.get()
        laser_name = self.beam_laser_combo.get()

        if not dark_name or not laser_name:

            messagebox.showwarning(
                "Beam 분석",
                "Dark와 Laser CSV를 선택하세요."
            )

            return

        dark_result = self.find_result_by_name(
            dark_name
        )

        laser_result = self.find_result_by_name(
            laser_name
        )

        try:

            self.beam_result = analyze_beam_profile(
                dark_result,
                laser_result
            )

            result = self.beam_result

            # ----------------------------------
            # Physical coordinates
            # ----------------------------------
            x_values = result["x"]
            y_values = result["y"]

            self.beam_ax.clear()

            self.beam_ax.imshow(
                result["beam_image"],
                origin="lower",
                aspect="auto",
                extent=[
                    x_values[0],
                    x_values[-1],
                    y_values[0],
                    y_values[-1]
                ]
            )

            self.beam_ax.set_title(
                "Beam Profile"
            )

            self.beam_ax.set_xlabel(
                "X (µm)"
            )

            self.beam_ax.set_ylabel(
                "Y (µm)"
            )

            self.beam_canvas.draw_idle()

            values = {
                "Centroid X":
                    result["centroid_x"],

                "Centroid Y":
                    result["centroid_y"],

                "FWHM X":
                    result["fwhm_x_center"],

                "FWHM Y":
                    result["fwhm_y_center"],

                "FWHM Area":
                    result["fwhm_area_center"],

                "1/e² X":
                    result["e2_x_center"],

                "1/e² Y":
                    result["e2_y_center"],

                "1/e² Area":
                    result["e2_area_center"],

                "Effective Area":
                    result["effective_area"],

                "Aspect ratio":
                    result["aspect_ratio_center"],

                "Rotation":
                    result.get(
                        "rotation"
                    ),

                "Residual rotation":
                    result.get(
                        "residual_rotation"
                    )
            }

            self.update_beam_result_labels(
                values
            )

        except Exception as e:

            messagebox.showerror(
                "Beam 분석 오류",
                str(e)
            )

    # =========================================
    # Beam 결과 표시
    # =========================================
    def update_beam_result_labels(
        self,
        values
    ):

        if values is None:

            for label in self.beam_result_labels.values():

                label.config(
                    text="—"
                )

            return

        for key, label in self.beam_result_labels.items():

            value = values.get(
                key
            )

            if value is None:

                label.config(
                    text="—"
                )

            else:

                label.config(
                    text=f"{value:.5g}"
                )

    # =========================================
    # PL / ASE TAB
    # =========================================
    def build_pl_tab(self):

        # ======================================
        # PL / ASE file selection
        # ======================================

        file_select_frame = tk.Frame(
            self.pl_tab,
            bg="#FAFBFA"
        )

        file_select_frame.pack(
            fill=tk.X,
            padx=10,
            pady=(8, 5)
        )

        tk.Label(
            file_select_frame,
            text="PL / ASE Files",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(0, 5)
        )

         # ------------------------------------
        # PL file checkbox list
        # ------------------------------------
        self.pl_file_list_container = tk.Frame(
            file_select_frame,
            bg="#FAFBFA"
        )

        self.pl_file_list_container.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True,
            padx=4
        )

        self.pl_file_canvas = tk.Canvas(
            self.pl_file_list_container,
            bg="#FAFBFA",
            highlightthickness=0,
            height=120
        )

        self.pl_file_scrollbar = ttk.Scrollbar(
            self.pl_file_list_container,
            orient="vertical",
            command=self.pl_file_canvas.yview
        )

        self.pl_file_check_frame = tk.Frame(
            self.pl_file_canvas,
            bg="#FAFBFA"
        )

        self.pl_file_check_frame.bind(
            "<Configure>",
            lambda e: self.pl_file_canvas.configure(
                scrollregion=self.pl_file_canvas.bbox("all")
            )
        )

        self.pl_file_canvas.create_window(
            (0, 0),
            window=self.pl_file_check_frame,
            anchor="nw"
        )

        self.pl_file_canvas.configure(
            yscrollcommand=self.pl_file_scrollbar.set
        )

        self.pl_file_canvas.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        self.pl_file_scrollbar.pack(
            side=tk.RIGHT,
            fill=tk.Y
        )

        pl_select_buttons=tk.Frame(self.pl_tab,bg="#FAFBFA")
        pl_select_buttons.pack(fill=tk.X,padx=10,pady=(0,5))
        tk.Button(pl_select_buttons,text="PL 전체",command=lambda:self.select_all_checkboxes(self.pl_file_vars,self.update_pl_visible_datasets)).pack(side=tk.LEFT,padx=2)
        tk.Button(pl_select_buttons,text="PL 해제",command=lambda:self.select_none_checkboxes(self.pl_file_vars,self.update_pl_visible_datasets)).pack(side=tk.LEFT,padx=2)
        tk.Button(pl_select_buttons,text="같은 조건 Overlay",command=self.select_matching_pl_files).pack(side=tk.LEFT,padx=8)

        #
  
        # --------------------------------------
        # Plot view mode
        # --------------------------------------

        control = tk.Frame(
            self.pl_tab,
            bg="#FAFBFA"
        )
        control.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 6)
        )

        tk.Label(
            control,
            text="View",
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=(15, 3)
        )

        self.pl_plot_mode_var = tk.StringVar(
            value="Overlay"
        )

        tk.Radiobutton(
            control,
            text="Individual",
            variable=self.pl_plot_mode_var,
            value="Individual",
            command=self.update_pl_plot,
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Radiobutton(
            control,
            text="Overlay",
            variable=self.pl_plot_mode_var,
            value="Overlay",
            command=self.update_pl_plot,
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=3
        )
        # ======================================
        # Graph scale controls
        # ======================================

        scale_frame = tk.LabelFrame(
            self.pl_tab,
            text=" Graph controls ",
            bg="#FAFBFA"
        )

        scale_frame.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 6)
        )

        self.pl_scale_mode = tk.StringVar(
            value="Auto"
        )

        tk.Radiobutton(
            scale_frame,
            text="Auto",
            variable=self.pl_scale_mode,
            value="Auto",
            command=lambda:
            self.update_scale_mode(
                self.pl_scale_mode,
                [
                    self.pl_xmin,
                    self.pl_xmax,
                    self.pl_ymin,
                    self.pl_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Radiobutton(
            scale_frame,
            text="Fixed",
            variable=self.pl_scale_mode,
            value="Fixed",
            command=lambda:
            self.update_scale_mode(
                self.pl_scale_mode,
                [
                    self.pl_xmin,
                    self.pl_xmax,
                    self.pl_ymin,
                    self.pl_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        for text, attr in [
            ("X min", "pl_xmin"),
            ("X max", "pl_xmax"),
            ("Y min", "pl_ymin"),
            ("Y max", "pl_ymax")
        ]:

            tk.Label(
                scale_frame,
                text=text,
                bg="#FAFBFA"
            ).pack(
                side=tk.LEFT,
                padx=(7, 2)
            )

            entry = tk.Entry(
                scale_frame,
                width=9,
                state=tk.DISABLED
            )

            entry.pack(
                side=tk.LEFT,
                padx=2
            )

            setattr(
                self,
                attr,
                entry
            )

        tk.Button(
            scale_frame,
            text="Apply",
            command=lambda:
            self.apply_graph_scale(
                self.pl_ax,
                self.pl_canvas,
                self.pl_scale_mode,
                self.pl_xmin,
                self.pl_xmax,
                self.pl_ymin,
                self.pl_ymax
            )
        ).pack(
            side=tk.LEFT,
            padx=6
        )

        # ======================================
        # Body
        # ======================================

        body = tk.Frame(
            self.pl_tab,
            bg="#FAFBFA"
        )

        body.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        plot_frame = tk.LabelFrame(
            body,
            text=" PL / ASE Spectrum ",
            bg="#FAFBFA"
        )

        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        result_frame = tk.LabelFrame(
            body,
            text=" PL / ASE parameters ",
            width=300,
            bg="#FAFBFA"
        )

        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )

        result_frame.pack_propagate(
            False
        )

        # ======================================
        # Figure
        # ======================================

        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.pl_ax = fig.add_subplot(
            111
        )

        self.pl_ax.set_xlabel(
            "Wavelength (nm)"
        )

        self.pl_ax.set_ylabel(
            "Intensity (a.u.)"
        )

        self.pl_canvas = FigureCanvasTkAgg(
            fig,
            master=plot_frame
        )

        self.pl_canvas.draw()

        self.pl_canvas.get_tk_widget().pack(
            fill=tk.BOTH,
            expand=True
        )

        toolbar = NavigationToolbar2Tk(
            self.pl_canvas,
            plot_frame,
            pack_toolbar=False
        )

        toolbar.update()
        toolbar.pack(
            fill=tk.X
        )

        # Cursor
        self.pl_cursor_label = tk.Label(
            plot_frame,
            text="X = --    Y = --",
            bg="#FAFBFA",
            fg="#37474F",
            font=("Consolas", 9)
        )

        self.pl_cursor_label.pack(
            side=tk.BOTTOM,
            anchor="e",
            padx=8
        )

        self.pl_canvas.mpl_connect(
            "motion_notify_event",
            lambda event:
            self.show_cursor_position(
                event,
                self.pl_cursor_label
            )
        )

        self.pl_canvas.mpl_connect(
            "button_press_event",
            self.select_pl_peak
        )

        # ======================================
        # Result labels
        # ======================================

        self.pl_result_labels = {}

        names = [
            "Selected dataset",
            "Peak intensity",
            "Peak wavelength",
            "Integrated",
            "FWHM",
            "Power",
            "Pulse energy",
            "Energy density",
            "Selected peak"
        ]

        for name in names:

            row = tk.Frame(
                result_frame,
                bg="#FAFBFA"
            )

            row.pack(
                fill=tk.X,
                padx=8,
                pady=4
            )

            tk.Label(
                row,
                text=name,
                bg="#FAFBFA",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            label = tk.Label(
                row,
                text="—",
                bg="#FAFBFA",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            label.pack(
                side=tk.RIGHT
            )

            self.pl_result_labels[
                name
            ] = label
    # =========================================
    # PL 그래프 표시
    # =========================================

    def select_matching_pl_files(self):
        reference=next((name for name,var in self.pl_file_vars.items() if var.get()),None)
        if reference is None:
            messagebox.showwarning("PL / ASE","PL / ASE 파일을 하나 이상 선택하세요.")
            return
        matches=set(self.get_matching_condition_results(reference,{"PL_ASE"}))
        for name,var in self.pl_file_vars.items(): var.set(name in matches)
        self.update_pl_visible_datasets()

    def update_pl_plot(self):

        if not self.pl_datasets:
            return

        # --------------------------------------
        # 기존 그래프 삭제
        # --------------------------------------
        self.pl_ax.clear()

        # ======================================
        # Individual
        # ======================================

        if self.pl_plot_mode_var.get() == "Individual":

            if self.pl_selected_dataset is None:
                self.pl_selected_dataset = 0

            dataset = self.pl_datasets[
                self.pl_selected_dataset
            ]

            self.pl_ax.plot(
                dataset["wavelength"],
                dataset["intensity"],
                linewidth=1.3,
                label=dataset["name"]
            )

            self.pl_ax.legend(
                loc="best",
                fontsize=8
            )

        # ======================================
        # Overlay
        # ======================================

        else:
            for dataset in self.pl_datasets:

                if dataset["name"] == self.pl_selected_dataset_name:
                    self.pl_ax.plot(
                        dataset["wavelength"],
                        dataset["intensity"],
                        label=dataset["name"],
                        linewidth=2.5,
                        zorder=3
                    )
                else:
                    self.pl_ax.plot(
                        dataset["wavelength"],
                        dataset["intensity"],
                        label=dataset["name"],
                        linewidth=1.2,
                        alpha=0.6,
                        zorder=1
                    )

            self.pl_ax.legend()
        

        # ======================================
        # Graph settings
        # ======================================

        self.pl_ax.set_title(
            "PL / ASE Spectrum"
        )

        self.pl_ax.set_xlabel(
            "Wavelength (nm)"
        )

        self.pl_ax.set_ylabel(
            "Intensity (a.u.)"
        )

        self.pl_ax.grid(
            True,
            alpha=0.2
        )

        # ======================================
        # Selection marker
        # ======================================

        self.pl_selected_point, = (
            self.pl_ax.plot(
                [],
                [],
                marker="o",
                markersize=7,
                linestyle="None"
            )
        )

        self.pl_selected_peak_line = (
            self.pl_ax.axvline(
                0,
                linestyle="--",
                visible=False
            )
        )

        self.pl_fwhm_left_line = (
            self.pl_ax.axvline(
                0,
                linestyle=":",
                visible=False
            )
        )

        self.pl_fwhm_right_line = (
            self.pl_ax.axvline(
                0,
                linestyle=":",
                visible=False
            )
        )

        self.pl_fwhm_half_line = (
            self.pl_ax.axhline(
                0,
                linestyle=":",
                visible=False
            )
        )

        self.pl_selected_label = (
            self.pl_ax.annotate(
                "",
                xy=(0, 0),
                xytext=(10, 10),
                textcoords="offset points",
                visible=False
            )
        )

        # ======================================
        # 기존 선택 peak 다시 표시
        # ======================================

        if (
            self.pl_selected_dataset is not None
            and self.pl_selected_index is not None
        ):

            self.update_pl_selected_peak()

        # ======================================
        # Scale
        # ======================================

        if self.pl_scale_mode.get() == "Auto":

            self.pl_ax.relim()
            self.pl_ax.autoscale_view()

        else:

            self.apply_graph_scale(
                self.pl_ax,
                self.pl_canvas,
                self.pl_scale_mode,
                self.pl_xmin,
                self.pl_xmax,
                self.pl_ymin,
                self.pl_ymax
            )

        self.pl_canvas.draw_idle()
    # =========================================
# PL 표시 dataset 갱신
# =========================================

    def update_pl_visible_datasets(self):

        if not self.pl_all_datasets:
            return

        # --------------------------------------
        # 체크된 파일 이름
        # --------------------------------------

        selected_names = {
            name
            for name, var in self.pl_file_vars.items()
            if var.get()
        }

        # --------------------------------------
        # 실제 표시할 dataset 구성
        # --------------------------------------

        self.pl_datasets = [
            dataset
            for dataset in self.pl_all_datasets
            if dataset["name"] in selected_names
        ]

        # --------------------------------------
        # 아무것도 선택되지 않은 경우
        # --------------------------------------

        if not self.pl_datasets:

            self.pl_ax.clear()

            self.pl_canvas.draw_idle()

            return

        # --------------------------------------
        # 현재 선택 dataset 확인
        # --------------------------------------

        if self.pl_selected_dataset is None:

            self.pl_selected_dataset = 0

        else:

            # 기존 index가 새 목록 범위를 벗어난 경우
            if (
                self.pl_selected_dataset
                >= len(self.pl_datasets)
            ):

                self.pl_selected_dataset = 0

        # --------------------------------------
        # 선택된 dataset 업데이트
        # --------------------------------------

        selected_dataset = self.pl_datasets[
            self.pl_selected_dataset
        ]

        self.pl_wavelength = (
            selected_dataset["wavelength"]
        )

        self.pl_intensity = (
            selected_dataset["intensity"]
        )

        # --------------------------------------
        # 그래프 갱신
        # --------------------------------------

        self.update_pl_plot()
        # =========================================
        # PL 분석
        # =========================================
    def run_pl_analysis(self):
        selected_names=[name for name,var in self.pl_file_vars.items() if var.get()]
        if not selected_names:
            messagebox.showwarning("PL / ASE 분석","PL / ASE CSV를 하나 이상 선택하세요.")
            return

        self.pl_all_datasets=[]
        for name in selected_names:
            result=self.find_result_by_name(name)
            if result is None: continue
            try:
                wavelength,intensity=get_pl_ase_data(result)
            except Exception:
                continue
            self.pl_all_datasets.append({"name":name,"result":result,"wavelength":wavelength,"intensity":intensity})

        self.pl_selected_dataset = 0
        self.pl_selected_dataset_name = None
        self.pl_selected_index = None
        self.pl_selected_fwhm = None
        self.update_pl_visible_datasets()
        if not self.pl_datasets:
            messagebox.showwarning("PL / ASE 분석","선택한 파일에서 PL / ASE 데이터를 읽지 못했습니다.")
            return

        self.pl_selected_dataset=0
        first=self.pl_datasets[0]
        self.pl_selected_dataset_name=first["name"]
        self.pl_wavelength=first["wavelength"]
        self.pl_intensity=first["intensity"]

        peak=calculate_peak_intensity(self.pl_intensity)
        peak_wavelength=calculate_peak_wavelength(self.pl_wavelength,self.pl_intensity)
        integrated=calculate_integrated_intensity(self.pl_intensity)
        fwhm=calculate_spectral_fwhm(self.pl_wavelength,self.pl_intensity)
        power=get_pl_ase_power(first["result"])
        pulse_energy=None; density=None
        try: rep=float(self.pl_rep_entry.get())
        except (ValueError,AttributeError): rep=None
        if power is not None and rep is not None and rep>0:
            pulse_energy=(power/rep)*1000.0
            if self.beam_result is not None:
                area_key={
                    "1/e² Area (center)":"e2_area_center",
                    "1/e² Area (marginal)":"e2_area_marginal",
                    "FWHM Area (center)":"fwhm_area_center",
                    "FWHM Area (marginal)":"fwhm_area_marginal",
                    "Effective Area":"effective_area"
                }.get(self.pl_area_combo.get())
                if area_key:
                    area_um2=self.beam_result.get(area_key)
                    if area_um2 is not None:
                        density=calculate_energy_density(power,rep,area_um2/1e6)

        self.update_pl_result_labels({
            "Selected dataset":first["name"],"Peak intensity":peak,
            "Peak wavelength":peak_wavelength,"Integrated":integrated,
            "FWHM":fwhm,"Power":power,"Pulse energy":pulse_energy,
            "Energy density":density,"Selected peak":peak_wavelength
        })

    def select_pl_peak(self,event):
        if (event.inaxes!=self.pl_ax or not self.pl_datasets or event.xdata is None or event.ydata is None):
            return
        best_dataset_index=None; best_point_index=None; best_distance=None
        x_scale=max(np.ptp(d["wavelength"]) or 1.0 for d in self.pl_datasets)
        y_scale=max(np.ptp(d["intensity"]) or 1.0 for d in self.pl_datasets)
        for dataset_index,dataset in enumerate(self.pl_datasets):
            wavelength=dataset["wavelength"]; intensity=dataset["intensity"]
            point_index=int(np.argmin(np.abs(wavelength-event.xdata)))
            dx=(wavelength[point_index]-event.xdata)/x_scale
            dy=(intensity[point_index]-event.ydata)/y_scale
            distance=float(np.hypot(dx,dy))
            if best_distance is None or distance<best_distance:
                best_distance=distance; best_dataset_index=dataset_index; best_point_index=point_index
        if best_dataset_index is None: return
        selected_dataset=self.pl_datasets[best_dataset_index]
        self.pl_selected_dataset=best_dataset_index
        self.pl_selected_dataset_name=selected_dataset["name"]
        self.pl_selected_index=best_point_index
        self.pl_wavelength=selected_dataset["wavelength"]
        self.pl_intensity=selected_dataset["intensity"]
        self.update_pl_plot()
        self.update_pl_selected_peak()

    def update_pl_selected_peak(self):

        if (
            self.pl_selected_dataset_name is None
            or not self.pl_datasets
        ):
            return

        dataset = None

        for item in self.pl_datasets:
            if item["name"] == self.pl_selected_dataset_name:
                dataset = item
                break

        if dataset is None:
            return

        wavelength = dataset["wavelength"]
        intensity = dataset["intensity"]

        self.pl_wavelength = wavelength
        self.pl_intensity = intensity

        x = wavelength[self.pl_selected_index]
        y = intensity[self.pl_selected_index]

        self.pl_selected_point.set_data([x], [y])

        self.pl_selected_point.set_visible(True)

        self.pl_selected_peak_line.set_xdata([x, x])
        self.pl_selected_peak_line.set_visible(True)

        self.pl_selected_label.xy = (x, y)
        self.pl_selected_label.set_text(
            f"λ = {x:.3f} nm\nI = {y:.5g}"
        )
        self.pl_selected_label.set_visible(True)

        # ------------------------------------
        # FWHM
        # ------------------------------------
        fwhm_data = self.calculate_selected_peak_fwhm()

        if fwhm_data is not None:
            left_x = fwhm_data["left"]
            right_x = fwhm_data["right"]
            half_y = fwhm_data["half"]

            self.pl_fwhm_left_line.set_xdata([left_x, left_x])
            self.pl_fwhm_right_line.set_xdata([right_x, right_x])
            self.pl_fwhm_half_line.set_ydata([half_y, half_y])

            self.pl_fwhm_left_line.set_visible(True)
            self.pl_fwhm_right_line.set_visible(True)
            self.pl_fwhm_half_line.set_visible(True)

            self.pl_selected_fwhm = right_x - left_x

        else:
            self.pl_fwhm_left_line.set_visible(False)
            self.pl_fwhm_right_line.set_visible(False)
            self.pl_fwhm_half_line.set_visible(False)

            self.pl_selected_fwhm = None

        # ------------------------------------
        # Selected dataset analysis
        # ------------------------------------
        peak = calculate_peak_intensity(intensity)
        peak_wavelength = calculate_peak_wavelength(
            wavelength,
            intensity
        )
        integrated = calculate_integrated_intensity(intensity)
        power = get_pl_ase_power(dataset["result"])

        # ------------------------------------
        # Result labels
        # ------------------------------------
        if hasattr(self, "pl_result_labels"):

            self.pl_result_labels["Selected dataset"].config(
                text=dataset["name"]
            )

            self.pl_result_labels["Peak intensity"].config(
                text=(
                    f"{peak:.5g}"
                    if peak is not None
                    else "—"
                )
            )

            self.pl_result_labels["Peak wavelength"].config(
                text=(
                    f"{peak_wavelength:.5g} nm"
                    if peak_wavelength is not None
                    else "—"
                )
            )

            self.pl_result_labels["Integrated"].config(
                text=(
                    f"{integrated:.5g}"
                    if integrated is not None
                    else "—"
                )
            )

            self.pl_result_labels["Power"].config(
                text=(
                    f"{power:.5g} mW"
                    if power is not None
                    else "—"
                )
            )

            self.pl_result_labels["Selected peak"].config(
                text=f"{x:.5g} nm"
            )

            self.pl_result_labels["FWHM"].config(
                text=(
                    f"{self.pl_selected_fwhm:.5g} nm"
                    if self.pl_selected_fwhm is not None
                    else "—"
                )
            )

        self.pl_canvas.draw_idle()
        
        # =========================================
        # 선택된 Peak의 FWHM
        # =========================================
    def calculate_selected_peak_fwhm(self):

        if (
            self.pl_selected_index is None
            or self.pl_wavelength is None
            or self.pl_intensity is None
        ):
            return None

        wavelength = self.pl_wavelength
        intensity = self.pl_intensity

        index = self.pl_selected_index

        peak = intensity[index]

        if peak <= 0:
            return None

        half = peak / 2.0

        # --------------------------------------
        # 왼쪽 경계
        # --------------------------------------
        left = index

        while left > 0 and intensity[left] >= half:
            left -= 1

        # --------------------------------------
        # 오른쪽 경계
        # --------------------------------------
        right = index

        while (
            right < len(intensity) - 1
            and intensity[right] >= half
        ):
            right += 1

        if left == index:
            left_x = wavelength[index]

        else:

            x1 = wavelength[left]
            x2 = wavelength[left + 1]

            y1 = intensity[left]
            y2 = intensity[left + 1]

            if y2 == y1:

                left_x = x1

            else:

                left_x = (
                    x1
                    + (half - y1)
                    * (x2 - x1)
                    / (y2 - y1)
                )

        if right == index:
            right_x = wavelength[index]

        else:

            x1 = wavelength[right - 1]
            x2 = wavelength[right]

            y1 = intensity[right - 1]
            y2 = intensity[right]

            if y2 == y1:

                right_x = x2

            else:

                right_x = (
                    x1
                    + (half - y1)
                    * (x2 - x1)
                    / (y2 - y1)
                )

        if right_x <= left_x:
            return None

        return {
            "left": left_x,
            "right": right_x,
            "half": half
        }

    # =========================================
    # PL 결과 표시
    # =========================================
    def update_pl_result_labels(
        self,
        values
    ):

        if values is None:

            for label in self.pl_result_labels.values():

                label.config(
                    text="—"
                )

            return

        for key, label in self.pl_result_labels.items():

            value = values.get(
                key
            )

            if value is None:

                label.config(
                    text="—"
                )

                continue

            if key == "Selected dataset":
                label.config(text=str(value))
                continue

            suffix = {
                "Peak wavelength": " nm",
                "FWHM": " nm",
                "Power": " mW",
                "Pulse energy": " µJ",
                "Energy density": " J/cm²",
                "Selected peak": " nm"
            }.get(key, "")

            try:
                formatted = f"{float(value):.5g}{suffix}"
            except (TypeError, ValueError):
                formatted = f"{value}{suffix}"

            label.config(text=formatted)

    # =========================================
    # VSL / SES / Stability / MotorScan TAB
    # =========================================
    def build_other_tab(self):
        control = tk.Frame(
            self.other_tab,
            bg="#FAFBFA"
        )
        control.pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        tk.Label(
            control,
            text="Standardized scan / time-series CSV",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(0, 8)
        )

        self.other_plot_mode_var = tk.StringVar(
            value="Overlay"
        )

        tk.Radiobutton(
            control,
            text="Individual",
            variable=self.other_plot_mode_var,
            value="Individual",
            command=self.update_other_plot,
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Radiobutton(
            control,
            text="Overlay",
            variable=self.other_plot_mode_var,
            value="Overlay",
            command=self.update_other_plot,
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Button(
            control,
            text="Plot",
            bg="#00796B",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold"),
            command=self.update_other_plot
        ).pack(side=tk.LEFT,padx=8)

        tk.Label(control,text="Type",bg="#FAFBFA",font=("맑은 고딕",8,"bold")).pack(side=tk.LEFT,padx=(8,2))
        self.other_type_var=tk.StringVar(value="All")
        self.other_type_combo=ttk.Combobox(
            control,textvariable=self.other_type_var,state="readonly",
            values=["All","VSL","SES","Stability","MotorScan"],width=11
        )
        self.other_type_combo.pack(side=tk.LEFT,padx=2)
        self.other_type_combo.bind("<<ComboboxSelected>>",lambda e:self.refresh_file_choices())
        tk.Button(control,text="같은 조건 Overlay",command=self.select_matching_other_files).pack(side=tk.LEFT,padx=8)

        body = tk.Frame(
            self.other_tab,
            bg="#FAFBFA"
        )
        body.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        file_frame = tk.LabelFrame(
            body,
            text=" Files ",
            width=330,
            bg="#FAFBFA"
        )
        file_frame.pack(
            side=tk.LEFT,
            fill=tk.Y
        )
        file_frame.pack_propagate(False)

        self.other_file_canvas = tk.Canvas(
            file_frame,
            bg="#FAFBFA",
            highlightthickness=0
        )
        self.other_file_canvas.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        self.other_file_check_frame = tk.Frame(
            self.other_file_canvas,
            bg="#FAFBFA"
        )

        self.other_file_canvas.create_window(
            (0, 0),
            window=self.other_file_check_frame,
            anchor="nw"
        )

        self.other_file_check_frame.bind(
            "<Configure>",
            lambda e: self.other_file_canvas.configure(
                scrollregion=self.other_file_canvas.bbox("all")
            )
        )

        scrollbar = ttk.Scrollbar(
            file_frame,
            orient="vertical",
            command=self.other_file_canvas.yview
        )
        scrollbar.pack(
            side=tk.RIGHT,
            fill=tk.Y
        )

        self.other_file_canvas.configure(
            yscrollcommand=scrollbar.set
        )

        plot_frame = tk.LabelFrame(
            body,
            text=" Plot ",
            bg="#FAFBFA"
        )
        plot_frame.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(10, 0)
        )

        fig = Figure(
            figsize=(8, 5),
            dpi=100
        )

        self.other_ax = fig.add_subplot(
            111
        )

        self.other_ax.set_xlabel(
            "X"
        )
        self.other_ax.set_ylabel(
            "Y"
        )

        self.other_canvas = FigureCanvasTkAgg(
            fig,
            master=plot_frame
        )

        self.other_canvas.draw()

        self.other_canvas.get_tk_widget().pack(
            fill=tk.BOTH,
            expand=True
        )

        toolbar = NavigationToolbar2Tk(
            self.other_canvas,
            plot_frame,
            pack_toolbar=False
        )
        toolbar.update()
        toolbar.pack(
            fill=tk.X
        )

        self.other_file_label = tk.Label(
            plot_frame,
            text="선택된 파일의 metadata / x-y mapping은 자동으로 적용됩니다.",
            bg="#FAFBFA",
            fg="#90A4AE",
            font=("Consolas", 8)
        )
        self.other_file_label.pack(
            fill=tk.X,
            padx=8,
            pady=3
        )

    def select_matching_other_files(self):
        reference=next((name for name,var in self.other_file_vars.items() if var.get()),None)
        if reference is None:
            messagebox.showwarning("Scan / Stability","기준 파일을 하나 이상 선택하세요.")
            return
        ref_result=self.find_result_by_name(reference)
        selected_type=self.other_type_var.get()
        allowed={selected_type} if selected_type!="All" else ({get_csv_type(ref_result)} if ref_result else None)
        matches=set(self.get_matching_condition_results(reference,allowed))
        for name,var in self.other_file_vars.items(): var.set(name in matches)
        self.update_other_plot()

    def get_other_xy(self, result):
        measurement_type = get_csv_type(result)
        header = result.get("header", [])
        rows = result.get("data", [])

        if not rows:
            return None

        h_lower = [h.strip().lower() for h in header]

        def col_index(*names):
            targets = {n.lower() for n in names}
            for i, h in enumerate(h_lower):
                if h in targets:
                    return i
            return None

        if measurement_type == "Stability":
            xi = col_index(
                "time_s",
                "time_seconds"
            )
            yi = col_index(
                "relative_peak_percent"
            )

            if xi is None:
                xi = 0
            if yi is None:
                yi = 2

            xlabel = "Time (s)"
            ylabel = "Relative Peak (%)"

        elif measurement_type == "VSL":
            xi = col_index(
                "length_mm"
            )
            yi = col_index(
                "edge_emission_intensity"
            )

            if xi is None:
                xi = 0
            if yi is None:
                yi = 1

            xlabel = "Stripe Length (mm)"
            ylabel = "Edge Emission Intensity"

        elif measurement_type == "SES":
            xi = col_index(
                "distance_mm"
            )
            yi = col_index(
                "edge_emission_intensity"
            )

            if xi is None:
                xi = 0
            if yi is None:
                yi = 1

            xlabel = "Distance from Edge (mm)"
            ylabel = "Edge Emission Intensity"

        elif measurement_type == "MotorScan":
            xi = col_index(
                "position_mm"
            )
            yi = col_index(
                "peak_intensity_a.u.",
                "peak_intensity"
            )

            if xi is None:
                xi = 0
            if yi is None:
                yi = 3

            xlabel = "Motor Position (mm)"
            ylabel = "Peak Intensity"

        else:
            xi = 0
            yi = 1
            xlabel = header[xi] if len(header) > xi else "X"
            ylabel = header[yi] if len(header) > yi else "Y"

        x = []
        y = []

        for row in rows:
            try:
                if max(xi, yi) >= len(row):
                    continue

                xv = float(row[xi])
                yv = float(row[yi])

                if np.isfinite(xv) and np.isfinite(yv):
                    x.append(xv)
                    y.append(yv)
            except Exception:
                continue

        if len(x) < 2:
            return None

        return (
            np.asarray(x, dtype=float),
            np.asarray(y, dtype=float),
            xlabel,
            ylabel
        )

    def update_other_plot(self):
        if self.other_ax is None: return
        self.other_ax.clear()
        selected=[name for name,var in self.other_file_vars.items() if var.get()]
        if not selected:
            self.other_ax.set_title("No selected scan / time-series file")
            self.other_canvas.draw_idle(); return

        datasets=[]
        for name in selected:
            result=self.find_result_by_name(name)
            if result is None: continue
            xy=self.get_other_xy(result)
            if xy is not None: datasets.append((name,result,xy))
        if not datasets:
            self.other_ax.set_title("No plottable numeric data")
            self.other_canvas.draw_idle(); return

        groups={}
        for item in datasets:
            groups.setdefault((item[2][2],item[2][3]),[]).append(item)
        group=max(groups.values(),key=len)
        if self.other_plot_mode_var.get()=="Individual": group=group[:1]

        xlabel,ylabel=group[0][2][2],group[0][2][3]
        for name,_,(x,y,_,_) in group:
            self.other_ax.plot(x,y,linewidth=1.4,label=name)
        self.other_ax.set_xlabel(xlabel); self.other_ax.set_ylabel(ylabel)
        self.other_ax.grid(True,alpha=0.2)
        title=" / ".join(sorted({get_csv_type(r) for _,r,_ in group}))
        if len(groups)>1: title += " [axis-compatible group only]"
        self.other_ax.set_title(title)
        if len(group)<=12: self.other_ax.legend(fontsize=7)

        md=self.get_dataset_metadata(group[0][1])
        self.other_file_label.config(text=(
            f"Group: SampleID={md.get('SampleID','—')} | Material={md.get('Material','—')} | "
            f"Amount={md.get('Amount','—')} | Geometry={md.get('Geometry','—')} | "
            f"Condition={md.get('Condition','—')} | Files={len(group)}"
        ))
        self.other_canvas.draw_idle()

    # =========================================
    # Absorption TAB
    # =========================================
    def build_absorption_tab(self):

        # --------------------------------------
        # Controls
        # --------------------------------------
        control = tk.Frame(
            self.abs_tab,
            bg="#FAFBFA"
        )
        control.pack(
            fill=tk.X,
            padx=10,
            pady=8
        )

        tk.Label(
            control,
            text="Dark",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT
        )

        self.abs_dark_combo = ttk.Combobox(
            control,
            state="readonly",
            width=25
        )

        self.abs_dark_combo.pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Label(
            control,
            text="Reference",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.abs_ref_combo = ttk.Combobox(
            control,
            state="readonly",
            width=25
        )

        self.abs_ref_combo.pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Label(
            control,
            text="Sample",
            bg="#FAFBFA",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.abs_sample_combo = ttk.Combobox(
            control,
            state="readonly",
            width=25
        )

        self.abs_sample_combo.pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Button(
            control,
            text="Calculate Absorbance",
            command=self.run_absorption_analysis,
            bg="#00796B",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=8
        )

        self.abs_overlay_mode_var = tk.StringVar(value="Overlay")
        tk.Button(
            control,
            text="Saved Absorbance Overlay",
            command=self.update_absorbance_overlay
        ).pack(side=tk.LEFT, padx=4)

        # --------------------------------------
        # Graph controls
        # --------------------------------------
        scale_frame = tk.LabelFrame(
            self.abs_tab,
            text=" Graph controls ",
            bg="#FAFBFA"
        )

        scale_frame.pack(
            fill=tk.X,
            padx=10,
            pady=(0, 6)
        )

        self.abs_scale_mode = tk.StringVar(
            value="Auto"
        )

        tk.Radiobutton(
            scale_frame,
            text="Auto",
            variable=self.abs_scale_mode,
            value="Auto",
            command=lambda:
            self.update_scale_mode(
                self.abs_scale_mode,
                [
                    self.abs_xmin,
                    self.abs_xmax,
                    self.abs_ymin,
                    self.abs_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        tk.Radiobutton(
            scale_frame,
            text="Fixed",
            variable=self.abs_scale_mode,
            value="Fixed",
            command=lambda:
            self.update_scale_mode(
                self.abs_scale_mode,
                [
                    self.abs_xmin,
                    self.abs_xmax,
                    self.abs_ymin,
                    self.abs_ymax
                ]
            ),
            bg="#FAFBFA"
        ).pack(
            side=tk.LEFT,
            padx=4
        )

        self.abs_xmin = tk.Entry(
            scale_frame,
            width=9,
            state=tk.DISABLED
        )

        self.abs_xmax = tk.Entry(
            scale_frame,
            width=9,
            state=tk.DISABLED
        )

        self.abs_ymin = tk.Entry(
            scale_frame,
            width=9,
            state=tk.DISABLED
        )

        self.abs_ymax = tk.Entry(
            scale_frame,
            width=9,
            state=tk.DISABLED
        )

        for text, entry in [
            ("X min", self.abs_xmin),
            ("X max", self.abs_xmax),
            ("Y min", self.abs_ymin),
            ("Y max", self.abs_ymax)
        ]:

            tk.Label(
                scale_frame,
                text=text,
                bg="#FAFBFA"
            ).pack(
                side=tk.LEFT,
                padx=(7, 2)
            )

            entry.pack(
                side=tk.LEFT,
                padx=2
            )

        tk.Button(
            scale_frame,
            text="Apply",
            command=lambda:
            self.apply_graph_scale(
                self.abs_ax,
                self.abs_canvas,
                self.abs_scale_mode,
                self.abs_xmin,
                self.abs_xmax,
                self.abs_ymin,
                self.abs_ymax
            )
        ).pack(
            side=tk.LEFT,
            padx=6
        )

        # --------------------------------------
        # Body
        # --------------------------------------
        body = tk.Frame(
            self.abs_tab,
            bg="#FAFBFA"
        )
        body.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        plot_frame = tk.LabelFrame(
            body,
            text=" Absorbance Spectrum ",
            bg="#FAFBFA"
        )

        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        result_frame = tk.LabelFrame(
            body,
            text=" Absorption parameters ",
            width=300,
            bg="#FAFBFA"
        )

        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )

        result_frame.pack_propagate(False)

        # --------------------------------------
        # Figure
        # --------------------------------------
        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.abs_ax = fig.add_subplot(
            111
        )

        self.abs_ax.set_xlabel(
            "Wavelength (nm)"
        )

        self.abs_ax.set_ylabel(
            "Absorbance Intensity (a.u.)"
        )

        self.abs_canvas = FigureCanvasTkAgg(
            fig,
            master=plot_frame
        )

        self.abs_canvas.draw()

        self.abs_canvas.get_tk_widget().pack(
            fill=tk.BOTH,
            expand=True
        )

        toolbar = NavigationToolbar2Tk(
            self.abs_canvas,
            plot_frame,
            pack_toolbar=False
        )

        toolbar.update()

        toolbar.pack(
            fill=tk.X
        )

        # Cursor
        self.abs_cursor_label = tk.Label(
            plot_frame,
            text="X = --    Y = --",
            bg="#FAFBFA",
            fg="#37474F",
            font=("Consolas", 9)
        )

        self.abs_cursor_label.pack(
            side=tk.BOTTOM,
            anchor="e",
            padx=8
        )

        self.abs_canvas.mpl_connect(
            "motion_notify_event",
            lambda event:
            self.show_cursor_position(
                event,
                self.abs_cursor_label
            )
        )

        # --------------------------------------
        # Result labels
        # --------------------------------------
        self.abs_result_labels = {}

        names = [
            "Maximum absorbance",
            "Peak wavelength"
        ]

        for name in names:

            row = tk.Frame(
                result_frame,
                bg="#FAFBFA"
            )

            row.pack(
                fill=tk.X,
                padx=8,
                pady=4
            )

            tk.Label(
                row,
                text=name,
                bg="#FAFBFA",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            label = tk.Label(
                row,
                text="—",
                bg="#FAFBFA",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            label.pack(
                side=tk.RIGHT
            )

            self.abs_result_labels[
                name
            ] = label

    # =========================================
    # Absorption 분석
    # =========================================
    def run_absorption_analysis(self):

        dark_name = self.abs_dark_combo.get()
        ref_name = self.abs_ref_combo.get()
        sample_name = self.abs_sample_combo.get()

        if (
            not dark_name
            or not ref_name
            or not sample_name
        ):

            messagebox.showwarning(
                "Absorption 분석",
                "Dark, Reference, Sample을 모두 선택하세요."
            )

            return

        dark_result = self.find_result_by_name(
            dark_name
        )

        ref_result = self.find_result_by_name(
            ref_name
        )

        sample_result = self.find_result_by_name(
            sample_name
        )

        try:

            dark_wavelength, dark_value = (
                get_absorption_data(
                    dark_result
                )
            )

            ref_wavelength, ref_value = (
                get_absorption_data(
                    ref_result
                )
            )

            sample_wavelength, sample_value = (
                get_absorption_data(
                    sample_result
                )
            )

            valid = (
                validate_absorption_wavelengths(
                    sample_wavelength,
                    ref_wavelength,
                    dark_wavelength
                )
            )

            if not valid:

                raise ValueError(
                    "Sample, Reference, Dark의 "
                    "wavelength 축이 서로 다릅니다."
                )

            absorbance = calculate_absorbance(
                sample_value,
                ref_value,
                dark_value
            )

            self.absorbance_result = {
                "wavelength":
                    sample_wavelength,

                "absorbance":
                    absorbance
            }

            # ----------------------------------
            # Graph
            # ----------------------------------
            self.abs_ax.clear()

            self.abs_ax.plot(
                sample_wavelength,
                absorbance,
                linewidth=1.3
            )

            self.abs_ax.set_title(
                "Absorbance Spectrum"
            )

            self.abs_ax.set_xlabel(
                "Wavelength (nm)"
            )

            self.abs_ax.set_ylabel(
                "Absorbance Intensity (a.u.)"
            )

            self.abs_ax.grid(
                True,
                alpha=0.2
            )

            if self.abs_scale_mode.get() == "Auto":

                self.abs_ax.relim()
                self.abs_ax.autoscale_view()

            else:

                self.apply_graph_scale(
                    self.abs_ax,
                    self.abs_canvas,
                    self.abs_scale_mode,
                    self.abs_xmin,
                    self.abs_xmax,
                    self.abs_ymin,
                    self.abs_ymax
                )

            self.abs_canvas.draw_idle()

            # ----------------------------------
            # Maximum absorbance
            # ----------------------------------
            maximum = (
                calculate_max_absorbance(
                    absorbance
                )
            )

            peak_wave = (
                calculate_max_absorbance_wavelength(
                    sample_wavelength,
                    absorbance
                )
            )

            self.update_abs_result_labels(
                {
                    "Maximum absorbance":
                        maximum,

                    "Peak wavelength":
                        peak_wave
                }
            )

        except Exception as e:

            messagebox.showerror(
                "Absorption 분석 오류",
                str(e)
            )

    # =========================================
    # Absorption 결과 표시
    # =========================================
    def update_abs_result_labels(
        self,
        values
    ):

        if values is None:

            for label in self.abs_result_labels.values():

                label.config(
                    text="—"
                )

            return

        for key, label in self.abs_result_labels.items():

            value = values.get(
                key
            )

            if value is None:

                label.config(
                    text="—"
                )

            else:

                suffix = ""

                if key == "Peak wavelength":
                    suffix = " nm"

                label.config(
                    text=f"{value:.5g}{suffix}"
                )

    def get_absorbance_xy(self, result):
        header=[h.strip().lower() for h in result.get("header",[])]
        rows=result.get("data",[])
        if not rows: return None

        def find(names):
            for i,h in enumerate(header):
                if h in names: return i
            return None

        xi=find({"wavelength_nm","wavelength(nm)"})
        yi=find({"absorbance"})
        if xi is None or yi is None: return None

        x=[]; y=[]
        for row in rows:
            try:
                if max(xi,yi)>=len(row): continue
                xv=float(row[xi]); yv=float(row[yi])
                if np.isfinite(xv) and np.isfinite(yv):
                    x.append(xv); y.append(yv)
            except Exception:
                continue
        if len(x)<2: return None
        return np.asarray(x,dtype=float), np.asarray(y,dtype=float)

    def update_absorbance_overlay(self):
        if self.abs_ax is None: return
        self.abs_ax.clear()
        datasets=[]
        for result in self.filtered_csv_files:
            xy=self.get_absorbance_xy(result)
            if xy is None: continue
            datasets.append((result["file_name"],xy))

        if not datasets:
            self.abs_ax.set_title("No saved Absorbance CSV in current filter")
            self.abs_ax.set_xlabel("Wavelength (nm)")
            self.abs_ax.set_ylabel("Absorbance")
            self.abs_canvas.draw_idle()
            return

        for name,(x,y) in datasets:
            self.abs_ax.plot(x,y,linewidth=1.3,label=name)
        self.abs_ax.set_title(f"Saved Absorbance Overlay ({len(datasets)} files)")
        self.abs_ax.set_xlabel("Wavelength (nm)")
        self.abs_ax.set_ylabel("Absorbance")
        self.abs_ax.grid(True,alpha=0.2)
        if len(datasets)<=12:
            self.abs_ax.legend(fontsize=7)
        self.abs_canvas.draw_idle()

    # =========================================
    # 전체 초기화
    # =========================================
    def clear_files(self):

        self.csv_files.clear()
        self.filtered_csv_files.clear()
        self.displayed_files.clear()
        for var in self.filter_vars.values(): var.set("All")

        self.file_listbox.delete(
            0,
            tk.END
        )

        self.file_info.config(
            text="파일을 선택하세요."
        )

        self.beam_result = None
        self.absorbance_result = None

        self.pl_wavelength = None
        self.pl_intensity = None
        self.pl_selected_index = None
        self.pl_selected_fwhm = None

        self.refresh_file_choices()

        # Beam
        self.beam_ax.clear()
        self.beam_ax.set_xlabel(
            "X (µm)"
        )
        self.beam_ax.set_ylabel(
            "Y (µm)"
        )
        self.beam_canvas.draw_idle()

        self.update_beam_result_labels(
            None
        )

        # PL
        self.pl_ax.clear()
        self.pl_ax.set_xlabel(
            "Wavelength (nm)"
        )
        self.pl_ax.set_ylabel(
            "Intensity (a.u.)"
        )
        self.pl_canvas.draw_idle()

        self.update_pl_result_labels(
            None
        )

        # Absorption
        self.abs_ax.clear()
        self.abs_ax.set_xlabel(
            "Wavelength (nm)"
        )
        self.abs_ax.set_ylabel(
            "Absorbance Intensity (a.u.)"
        )
        self.abs_canvas.draw_idle()

        self.update_abs_result_labels(
            None
        )

        if self.abs_overlay_mode_var is not None:
            self.abs_ax.set_title("")
            self.abs_canvas.draw_idle()


#===========================================
# GUI 실행
#===========================================
if __name__ == "__main__":

    root = tk.Tk()

    app = OMDLDataAnalyzer(
        root
    )

    root.mainloop()

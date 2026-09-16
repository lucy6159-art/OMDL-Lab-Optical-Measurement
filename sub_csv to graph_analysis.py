import csv
import os 
from PIL import Image
import numpy as np
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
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

     image_type=result["metadata"].get("ImageType","")
     image_type=image_type.strip().lower()

     if image_type=="dark":
          return "Dark"

     elif image_type =="laser":
          return "Laser"

     else:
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

    header = set(result["header"])

    # PL / ASE
    if {"Wavelength_nm", "Intensity_Count"}.issubset(header):
        return "PL_ASE"

    # Absorption
    elif {"Wavelength(nm)", "Value"}.issubset(header):
        return "Absorption"

    else:
        return "Unknown"

#==============================
def get_beam_calibration(result):

    metadata = result["metadata"]

    try:
        scale_x = float(
            metadata.get("Scale X", "")
            .replace("um/px", "")
            .strip()
        )
    except ValueError:
        scale_x = None

    try:
        scale_y = float(
            metadata.get("Scale Y", "")
            .replace("um/px", "")
            .strip()
        )
    except ValueError:
        scale_y = None

    try:
        rotation = float(
            metadata.get("Rotation", "")
            .replace("deg", "")
            .strip()
        )
    except ValueError:
        rotation = None

    wavelength = metadata.get("Wavelength", "")
    tube_lens = metadata.get("TubeLens", "")

    return {
        "scale_x": scale_x,
        "scale_y": scale_y,
        "rotation": rotation,
        "wavelength": wavelength,
        "tube_lens": tube_lens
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

    x_values = np.unique(laser_x)
    y_values = np.unique(laser_y)

    nx = len(x_values)
    ny = len(y_values)

    dark_image = dark_intensity.reshape(ny, nx)
    laser_image = laser_intensity.reshape(ny, nx)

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

    centroid_x = np.sum(beam_image * xx) / integrated
    centroid_y = np.sum(beam_image * yy) / integrated

    peak = np.max(beam_image)
    mean = np.mean(beam_image)

    # --------------------------------
    # 7. Center-line profile
    # --------------------------------

    x_profile, y_profile = get_beam_profiles(
        beam_image,
        centroid_x,
        centroid_y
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
        self.root.geometry("1450x900")
        self.root.minsize(1100, 700)

        self.csv_files = []

        self.beam_result = None
        self.absorbance_result = None
        self.selected_file_index = None

        self.build_gui()

    # =========================================
    # 전체 GUI
    # =========================================
    def build_gui(self):

        # ---------- Header ----------
        header = tk.Frame(
            self.root,
            bg="#263238",
            height=58
        )
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header,
            text="OMDL DATA ANALYZER",
            fg="white",
            bg="#263238",
            font=("Consolas", 18, "bold")
        ).pack(
            side=tk.LEFT,
            padx=18,
            pady=10
        )

        tk.Button(
            header,
            text="CSV 파일 추가",
            command=self.add_csv_files,
            bg="#546E7A",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.RIGHT,
            padx=8,
            pady=10
        )

        tk.Button(
            header,
            text="전체 초기화",
            command=self.clear_files,
            bg="#455A64",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.RIGHT,
            padx=3,
            pady=10
        )

        # ---------- Main ----------
        main = tk.Frame(
            self.root,
            bg="#ECEFF1"
        )
        main.pack(
            fill=tk.BOTH,
            expand=True
        )

        # ---------- Left ----------
        left = tk.Frame(
            main,
            bg="#ECEFF1",
            width=330
        )
        left.pack(
            side=tk.LEFT,
            fill=tk.Y,
            padx=10,
            pady=10
        )
        left.pack_propagate(False)

        # ---------- Right ----------
        right = tk.Frame(
            main,
            bg="#ECEFF1"
        )
        right.pack(
            side=tk.RIGHT,
            fill=tk.BOTH,
            expand=True,
            padx=(0, 10),
            pady=10
        )

        # =========================================
        # FILE LIST
        # =========================================
        file_box = tk.LabelFrame(
            left,
            text=" FILES ",
            bg="#ECEFF1",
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

        # =========================================
        # FILE INFORMATION
        # =========================================
        info_box = tk.LabelFrame(
            left,
            text=" FILE INFORMATION ",
            bg="#ECEFF1",
            font=("맑은 고딕", 10, "bold")
        )
        info_box.pack(
            fill=tk.X,
            pady=(10, 0)
        )

        self.file_info = tk.Label(
            info_box,
            text="파일을 선택하세요.",
            bg="#ECEFF1",
            justify="left",
            anchor="w",
            font=("Consolas", 9)
        )
        self.file_info.pack(
            fill=tk.X,
            padx=8,
            pady=8
        )

        # =========================================
        # TABS
        # =========================================
        notebook_frame = tk.Frame(
            right,
            bg="#ECEFF1"
        )
        notebook_frame.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.notebook = ttk.Notebook(
            notebook_frame
        )
        self.notebook.pack(
            fill=tk.BOTH,
            expand=True
        )

        self.beam_tab = tk.Frame(
            self.notebook,
            bg="#F5F5F5"
        )

        self.pl_tab = tk.Frame(
            self.notebook,
            bg="#F5F5F5"
        )

        self.abs_tab = tk.Frame(
            self.notebook,
            bg="#F5F5F5"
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

        self.build_beam_tab()
        self.build_pl_tab()
        self.build_absorption_tab()

    # =========================================
    # 파일 추가
    # =========================================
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

                valid, message = validate_csv(result)

                if not valid:
                    messagebox.showwarning(
                        "CSV 오류",
                        f"{os.path.basename(path)}\n{message}"
                    )
                    continue

                self.csv_files.append(result)

            except Exception as e:

                messagebox.showerror(
                    "파일 오류",
                    f"{os.path.basename(path)}\n{e}"
                )

        self.refresh_file_list()

    # =========================================
    # 파일 목록 갱신
    # =========================================
    def refresh_file_list(self):

        self.file_listbox.delete(
            0,
            tk.END
        )

        for result in self.csv_files:

            csv_type = get_csv_type(result)

            analysis_type = get_unknown_analysis_type(
                result
            )

            if (
                csv_type == "Unknown"
                and analysis_type != "Unknown"
            ):
                display_type = analysis_type
            else:
                display_type = csv_type

            self.file_listbox.insert(
                tk.END,
                f"[{display_type:<9}] {result['file_name']}"
            )

        self.refresh_file_choices()

    # =========================================
    # 파일 선택
    # =========================================
    def on_file_select(self, event=None):

        selection = self.file_listbox.curselection()

        if not selection:
            return

        index = selection[0]

        self.selected_file_index = index

        result = self.csv_files[index]

        metadata = result["metadata"]

        analysis_type = get_unknown_analysis_type(
            result
        )

        csv_type = get_csv_type(
            result
        )

        if (
            csv_type == "Unknown"
            and analysis_type != "Unknown"
        ):
            display_type = analysis_type
        else:
            display_type = csv_type

        self.file_info.config(
            text=(
                f"File : {result['file_name']}\n"
                f"Type : {display_type}\n"
                f"Rows : {len(result['data'])}\n"
                f"Header: {', '.join(result['header'])}\n"
                f"\nMetadata\n"
                f"{self.format_metadata(metadata)}"
            )
        )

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
            lines[:10]
        )

    # =========================================
    # 파일 선택지 갱신
    # =========================================
    def refresh_file_choices(self):

        choices = [
            result["file_name"]
            for result in self.csv_files
        ]

        self.beam_dark_combo["values"] = choices
        self.beam_laser_combo["values"] = choices

        self.pl_file_combo["values"] = choices

        self.abs_dark_combo["values"] = choices
        self.abs_ref_combo["values"] = choices
        self.abs_sample_combo["values"] = choices

    # =========================================
    # 이름으로 파일 찾기
    # =========================================
    def find_result_by_name(self, name):

        for result in self.csv_files:

            if result["file_name"] == name:
                return result

        return None

    # =========================================
    # 그래프 초기화
    # =========================================
    @staticmethod
    def clear_axes(ax, title=""):

        ax.clear()

        if title:
            ax.set_title(title)

        ax.grid(
            True,
            alpha=0.2
        )

    # =========================================
    # 전체 초기화
    # =========================================
    def clear_files(self):

        self.csv_files.clear()

        self.file_listbox.delete(
            0,
            tk.END
        )

        self.file_info.config(
            text="파일을 선택하세요."
        )

        self.beam_result = None
        self.absorbance_result = None
        self.selected_file_index = None

        self.refresh_file_choices()

        self.clear_axes(
            self.beam_ax,
            "Beam Profile"
        )

        self.clear_axes(
            self.pl_ax,
            "PL / ASE Spectrum"
        )

        self.clear_axes(
            self.abs_ax,
            "Absorbance Spectrum"
        )

        self.beam_canvas.draw_idle()
        self.pl_canvas.draw_idle()
        self.abs_canvas.draw_idle()

        self.update_beam_result_labels(None)
        self.update_pl_result_labels(None)
        self.update_abs_result_labels(None)

    # =========================================
    # Beam Profile 탭
    # =========================================
    def build_beam_tab(self):

        controls = tk.Frame(
            self.beam_tab,
            bg="#F5F5F5"
        )
        controls.pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        # Dark
        tk.Label(
            controls,
            text="Dark",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT
        )

        self.beam_dark_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=28
        )
        self.beam_dark_combo.pack(
            side=tk.LEFT,
            padx=5
        )

        # Laser
        tk.Label(
            controls,
            text="Laser",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 0)
        )

        self.beam_laser_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=28
        )
        self.beam_laser_combo.pack(
            side=tk.LEFT,
            padx=5
        )

        tk.Button(
            controls,
            text="Analyze Beam",
            command=self.run_beam_analysis,
            bg="#546E7A",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=8
        )

        # ---------- Body ----------
        body = tk.Frame(
            self.beam_tab,
            bg="#F5F5F5"
        )
        body.pack(
            fill=tk.BOTH,
            expand=True,
            padx=10,
            pady=(0, 10)
        )

        # Plot
        plot_frame = tk.LabelFrame(
            body,
            text=" Beam intensity ",
            bg="#F5F5F5"
        )
        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        # Result
        result_frame = tk.LabelFrame(
            body,
            text=" Beam parameters ",
            bg="#F5F5F5",
            width=280
        )
        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )
        result_frame.pack_propagate(False)

        # Matplotlib
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import (
            FigureCanvasTkAgg,
            NavigationToolbar2Tk
        )

        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.beam_ax = fig.add_subplot(
            111
        )

        self.beam_ax.set_title(
            "Beam Profile"
        )

        self.beam_ax.set_xlabel(
            "X"
        )

        self.beam_ax.set_ylabel(
            "Y"
        )

        self.beam_fig = fig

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

        # Result labels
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
                bg="#F5F5F5"
            )
            row.pack(
                fill=tk.X,
                padx=8,
                pady=3
            )

            tk.Label(
                row,
                text=name,
                bg="#F5F5F5",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            lbl = tk.Label(
                row,
                text="—",
                bg="#F5F5F5",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            lbl.pack(
                side=tk.RIGHT
            )

            self.beam_result_labels[name] = lbl

    # =========================================
    # Beam 분석 실행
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

            # -----------------------------
            # 간단한 beam image 표시
            # -----------------------------
            self.beam_ax.clear()

            self.beam_ax.imshow(
                result["beam_image"],
                origin="lower",
                aspect="auto"
            )

            self.beam_ax.set_title(
                "Beam Profile"
            )

            self.beam_ax.set_xlabel(
                "X pixel"
            )

            self.beam_ax.set_ylabel(
                "Y pixel"
            )

            self.beam_ax.grid(
                False
            )

            self.beam_canvas.draw_idle()

            values = {
                "Centroid X": result["centroid_x"],
                "Centroid Y": result["centroid_y"],
                "FWHM X": result["fwhm_x_center"],
                "FWHM Y": result["fwhm_y_center"],
                "FWHM Area": result["fwhm_area_center"],
                "1/e² X": result["e2_x_center"],
                "1/e² Y": result["e2_y_center"],
                "1/e² Area": result["e2_area_center"],
                "Effective Area": result["effective_area"],
                "Aspect ratio": result["aspect_ratio_center"],
                "Rotation": result["rotation"],
                "Residual rotation": result["residual_rotation"]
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
    def update_beam_result_labels(self, values):

        if values is None:

            for label in self.beam_result_labels.values():
                label.config(text="—")

            return

        for key, label in self.beam_result_labels.items():

            value = values.get(key)

            if value is None:

                label.config(text="—")

            else:

                label.config(
                    text=f"{value:.5g}"
                )

    # =========================================
    # PL / ASE 탭
    # =========================================
    def build_pl_tab(self):

        controls = tk.Frame(
            self.pl_tab,
            bg="#F5F5F5"
        )
        controls.pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        tk.Label(
            controls,
            text="PL / ASE",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT
        )

        self.pl_file_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=28
        )

        self.pl_file_combo.pack(
            side=tk.LEFT,
            padx=5
        )

        tk.Label(
            controls,
            text="Rep. Rate (Hz)",
            bg="#F5F5F5"
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.pl_rep_entry = tk.Entry(
            controls,
            width=10,
            justify="center"
        )

        self.pl_rep_entry.insert(
            0,
            "1000"
        )

        self.pl_rep_entry.pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Label(
            controls,
            text="Beam Area",
            bg="#F5F5F5"
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.pl_area_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=23,
            values=[
                "1/e² Area (center)",
                "1/e² Area (marginal)",
                "FWHM Area (center)",
                "FWHM Area (marginal)",
                "Effective Area"
            ]
        )

        self.pl_area_combo.current(
            0
        )

        self.pl_area_combo.pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Button(
            controls,
            text="Analyze PL / ASE",
            command=self.run_pl_analysis,
            bg="#546E7A",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=8
        )

        # ---------- Body ----------
        body = tk.Frame(
            self.pl_tab,
            bg="#F5F5F5"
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
            bg="#F5F5F5"
        )
        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        result_frame = tk.LabelFrame(
            body,
            text=" Spectrum parameters ",
            bg="#F5F5F5",
            width=280
        )
        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )
        result_frame.pack_propagate(False)

        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import (
            FigureCanvasTkAgg,
            NavigationToolbar2Tk
        )

        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.pl_ax = fig.add_subplot(
            111
        )

        self.pl_ax.set_title(
            "PL / ASE Spectrum"
        )

        self.pl_ax.set_xlabel(
            "Wavelength (nm)"
        )

        self.pl_ax.set_ylabel(
            "Intensity (Count)"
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

        self.pl_result_labels = {}

        names = [
            "Peak intensity",
            "Peak wavelength",
            "Integrated",
            "FWHM",
            "Power",
            "Pulse energy",
            "Energy density"
        ]

        for name in names:

            row = tk.Frame(
                result_frame,
                bg="#F5F5F5"
            )

            row.pack(
                fill=tk.X,
                padx=8,
                pady=4
            )

            tk.Label(
                row,
                text=name,
                bg="#F5F5F5",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            lbl = tk.Label(
                row,
                text="—",
                bg="#F5F5F5",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            lbl.pack(
                side=tk.RIGHT
            )

            self.pl_result_labels[name] = lbl

    # =========================================
    # PL / ASE 분석 실행
    # =========================================
    def run_pl_analysis(self):

        name = self.pl_file_combo.get()

        if not name:

            messagebox.showwarning(
                "PL / ASE 분석",
                "PL/ASE CSV를 선택하세요."
            )

            return

        result = self.find_result_by_name(
            name
        )

        try:

            wavelength, intensity = get_pl_ase_data(
                result
            )

            peak = calculate_peak_intensity(
                intensity
            )

            peak_wavelength = calculate_peak_wavelength(
                wavelength,
                intensity
            )

            integrated = calculate_integrated_intensity(
                intensity
            )

            fwhm = calculate_spectral_fwhm(
                wavelength,
                intensity
            )

            power = get_pl_ase_power(
                result
            )

            # -----------------------------
            # Graph
            # -----------------------------
            self.pl_ax.clear()

            self.pl_ax.plot(
                wavelength,
                intensity,
                linewidth=1.3
            )

            self.pl_ax.set_title(
                "PL / ASE Spectrum"
            )

            self.pl_ax.set_xlabel(
                "Wavelength (nm)"
            )

            self.pl_ax.set_ylabel(
                "Intensity (Count)"
            )

            self.pl_ax.grid(
                True,
                alpha=0.2
            )

            self.pl_canvas.draw_idle()

            # -----------------------------
            # Rep. rate
            # -----------------------------
            pulse_energy = None
            density = None

            try:
                rep = float(
                    self.pl_rep_entry.get()
                )
            except ValueError:
                rep = None

            # -----------------------------
            # Pulse energy
            # -----------------------------
            if (
                power is not None
                and rep is not None
                and rep > 0
            ):

                pulse_energy = (
                    power / rep
                ) * 1000.0

                # -------------------------
                # Energy density
                # -------------------------
                if self.beam_result is not None:

                    area_key = {
                        "1/e² Area (center)": "e2_area_center",
                        "1/e² Area (marginal)": "e2_area_marginal",
                        "FWHM Area (center)": "fwhm_area_center",
                        "FWHM Area (marginal)": "fwhm_area_marginal",
                        "Effective Area": "effective_area"
                    }[
                        self.pl_area_combo.get()
                    ]

                    area_um2 = self.beam_result.get(
                        area_key
                    )

                    if area_um2 is not None:

                        # µm² → mm²
                        area_mm2 = (
                            area_um2 / 1e6
                        )

                        density = calculate_energy_density(
                            power,
                            rep,
                            area_mm2
                        )

            self.update_pl_result_labels(
                {
                    "Peak intensity": peak,
                    "Peak wavelength": peak_wavelength,
                    "Integrated": integrated,
                    "FWHM": fwhm,
                    "Power": power,
                    "Pulse energy": pulse_energy,
                    "Energy density": density
                }
            )

        except Exception as e:

            messagebox.showerror(
                "PL / ASE 분석 오류",
                str(e)
            )

    # =========================================
    # PL 결과 표시
    # =========================================
    def update_pl_result_labels(self, values):

        if values is None:

            for label in self.pl_result_labels.values():
                label.config(text="—")

            return

        for key, label in self.pl_result_labels.items():

            value = values.get(key)

            if value is None:

                label.config(text="—")

            else:

                suffix = {
                    "Peak wavelength": " nm",
                    "FWHM": " nm",
                    "Power": " mW",
                    "Pulse energy": " µJ",
                    "Energy density": " J/cm²"
                }.get(
                    key,
                    ""
                )

                label.config(
                    text=f"{value:.5g}{suffix}"
                )

    # =========================================
    # Absorption 탭
    # =========================================
    def build_absorption_tab(self):

        controls = tk.Frame(
            self.abs_tab,
            bg="#F5F5F5"
        )

        controls.pack(
            fill=tk.X,
            padx=10,
            pady=10
        )

        # Dark
        tk.Label(
            controls,
            text="Dark",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT
        )

        self.abs_dark_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=26
        )

        self.abs_dark_combo.pack(
            side=tk.LEFT,
            padx=3
        )

        # Reference
        tk.Label(
            controls,
            text="Reference",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.abs_ref_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=26
        )

        self.abs_ref_combo.pack(
            side=tk.LEFT,
            padx=3
        )

        # Sample
        tk.Label(
            controls,
            text="Sample",
            bg="#F5F5F5",
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=(12, 3)
        )

        self.abs_sample_combo = ttk.Combobox(
            controls,
            state="readonly",
            width=26
        )

        self.abs_sample_combo.pack(
            side=tk.LEFT,
            padx=3
        )

        tk.Button(
            controls,
            text="Calculate Absorbance",
            command=self.run_absorption_analysis,
            bg="#546E7A",
            fg="white",
            relief=tk.FLAT,
            font=("맑은 고딕", 9, "bold")
        ).pack(
            side=tk.LEFT,
            padx=8
        )

        # ---------- Body ----------
        body = tk.Frame(
            self.abs_tab,
            bg="#F5F5F5"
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
            bg="#F5F5F5"
        )

        plot_frame.pack(
            side=tk.LEFT,
            fill=tk.BOTH,
            expand=True
        )

        result_frame = tk.LabelFrame(
            body,
            text=" Absorption parameters ",
            bg="#F5F5F5",
            width=280
        )

        result_frame.pack(
            side=tk.RIGHT,
            fill=tk.Y,
            padx=(10, 0)
        )

        result_frame.pack_propagate(False)

        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import (
            FigureCanvasTkAgg,
            NavigationToolbar2Tk
        )

        fig = Figure(
            figsize=(7, 5),
            dpi=100
        )

        self.abs_ax = fig.add_subplot(
            111
        )

        self.abs_ax.set_title(
            "Absorbance"
        )

        self.abs_ax.set_xlabel(
            "Wavelength (nm)"
        )

        self.abs_ax.set_ylabel(
            "Absorbance"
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

        self.abs_result_labels = {}

        names = [
            "Maximum absorbance",
            "Peak wavelength"
        ]

        for name in names:

            row = tk.Frame(
                result_frame,
                bg="#F5F5F5"
            )

            row.pack(
                fill=tk.X,
                padx=8,
                pady=4
            )

            tk.Label(
                row,
                text=name,
                bg="#F5F5F5",
                anchor="w",
                font=("Consolas", 8)
            ).pack(
                side=tk.LEFT
            )

            lbl = tk.Label(
                row,
                text="—",
                bg="#F5F5F5",
                anchor="e",
                font=("Consolas", 8, "bold")
            )

            lbl.pack(
                side=tk.RIGHT
            )

            self.abs_result_labels[name] = lbl

    # =========================================
    # Absorption 분석 실행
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
                "Dark, Reference, Sample CSV를 모두 선택하세요."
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

            dark_wavelength, dark_value = get_absorption_data(
                dark_result
            )

            ref_wavelength, ref_value = get_absorption_data(
                ref_result
            )

            sample_wavelength, sample_value = get_absorption_data(
                sample_result
            )

            valid = validate_absorption_wavelengths(
                sample_wavelength,
                ref_wavelength,
                dark_wavelength
            )

            if not valid:

                raise ValueError(
                    "Sample, Reference, Dark의 wavelength 축이 서로 다릅니다."
                )

            absorbance = calculate_absorbance(
                sample_value,
                ref_value,
                dark_value
            )

            self.absorbance_result = {
                "wavelength": sample_wavelength,
                "absorbance": absorbance
            }

            # -----------------------------
            # Graph
            # -----------------------------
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
                "Absorbance"
            )

            self.abs_ax.grid(
                True,
                alpha=0.2
            )

            self.abs_canvas.draw_idle()

            # -----------------------------
            # Max absorbance
            # -----------------------------
            max_abs = calculate_max_absorbance(
                absorbance
            )

            max_wave = calculate_max_absorbance_wavelength(
                sample_wavelength,
                absorbance
            )

            self.update_abs_result_labels(
                {
                    "Maximum absorbance": max_abs,
                    "Peak wavelength": max_wave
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
    def update_abs_result_labels(self, values):

        if values is None:

            for label in self.abs_result_labels.values():
                label.config(text="—")

            return

        for key, label in self.abs_result_labels.items():

            value = values.get(key)

            if value is None:

                label.config(text="—")

            else:

                suffix = ""

                if key == "Peak wavelength":
                    suffix = " nm"

                label.config(
                    text=f"{value:.5g}{suffix}"
                )


#===========================================
# GUI 실행
#===========================================
if __name__ == "__main__":

    root = tk.Tk()

    app = OMDLDataAnalyzer(
        root
    )

    root.mainloop()

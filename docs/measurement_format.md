# OMDL Measurement CSV Format

## Filename

```text
YYYYMMDD_SampleID_Material_Amount_Geometry_Measurement_Condition_Rxx.csv
```

## Fields

| Field | Meaning |
|---|---|
| Date | 측정 날짜 (`YYYYMMDD`) |
| SampleID | 시료 식별자 |
| Material | 물질명 |
| Amount | 투입량 / 농도 / nominal amount |
| Geometry | `Surface`, `Edge`, `Optics` |
| Measurement | `PL_ASE`, `Absorption`, `VSL`, `SES`, `Beam`, `Stability`, `MotorScan` |
| Condition | excitation wavelength, filter, measurement condition 등 |
| Replicate | `R01`, `R02`, ... |

## Metadata

CSV 시작 부분에 다음과 같이 metadata가 기록됩니다.

```text
# OMDL_CSV_FORMAT,1.0
# Date,20260919
# SampleID,S01
# Material,MAPbBr3
# Amount,0p10umol
# Geometry,Edge
# Measurement,VSL
# Condition,780nm
# Replicate,R01
```

`analysis/csv_graph_analysis.py`는 이 metadata를 우선적으로 읽어 파일을 분류하고 필터 / overlay에 사용합니다.

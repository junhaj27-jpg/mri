# 복셀 기반 부피 측정

[README](../README.md) · [DICOM/NIfTI](dicom-pipeline.md) · [3D 재구성](3d-reconstruction.md) · [한계](limitations.md)

## 1. 공식

이진 마스크 $M$의 복셀 수에 복셀 하나의 부피를 곱합니다.

$$V_{\text{mm}^3} = N \cdot s_z \cdot s_y \cdot s_x, \qquad N = \sum_{z,y,x} M_{zyx}$$

$$V_{\text{mL}} = V_{\text{cm}^3} = \frac{V_{\text{mm}^3}}{1000}$$

$s_z, s_y, s_x$는 mm 단위의 복셀 간격입니다.

**계산 예.** 합성 볼륨에서 복셀 17,656개, 간격 2.0×1.0×1.0 mm일 때 17,656 × 2.0 = 35,312 mm³ = 35.312 mL입니다. 실행한 서버의 `/api/volume-result` 응답과 일치했습니다.

## 2. 코드 위치

| 기능 | 위치 | 결과 |
|---|---|---|
| 현재 뇌 마스크 부피 | [backend/server.py](../backend/server.py) `mask_volume_info` | `/api/volume-result`의 `mask_volume` |
| 영역별 부피 | [region_segmentation.py](../region_segmentation.py) `compute_region_volumes` | 영역별 복셀 수, mm³, mL |
| CSV 내보내기 | 같은 파일 `export_region_volumes_csv` | `outputs/region_volumes.csv` |
| 2D 면적 | [utils/tumor_analysis.py](../utils/tumor_analysis.py) `calculate_mask_area_mm2` | mm² |

```mermaid
flowchart LR
    A["마스크 NIfTI"] --> B["load_nifti_mask<br/>0.5 초과 → True"]
    B --> C{"영상과 형태가 같은가"}
    C -- 아니오 --> X["available: false"]
    C -- 예 --> D["복셀 수"]
    E["DICOM 태그 또는<br/>NIfTI 헤더의 간격"] --> F["복셀 부피"]
    D --> G["mm³ → mL"]
    F --> G
```

## 3. 수치 확인

반지름 20 mm 구의 해석적 부피 $\frac{4}{3}\pi r^3 = 33.510$ mL와 비교했습니다. 이번 문서 작업에서 새로 실행한 결과입니다.

| 간격 (z/y/x, mm) | 계산값 (mL) | 오차 |
|---|---:|---:|
| 1 / 1 / 1 | 33.552 | +0.12% |
| 2 / 1 / 1 | 33.680 | +0.51% |
| 5 / 1 / 1 | 33.880 | +1.10% |

공식 구현이 맞다는 근거이지, 실제 MRI에서의 측정 정확도는 아닙니다. 실제 오차는 대부분 분할 마스크와 촬영 간격에서 생깁니다.

## 4. 실측값과 예시값의 구분

| 항목 | 성격 |
|---|---|
| `/api/volume-result`의 `mask_volume` | 현재 마스크에서 계산한 값 |
| `/api/volume-result`의 `mock_tracking_latest_cm3` | **예시값** |
| `/api/tracking` 전체 (T01~T14) | **예시값.** `api_tracking`에 숫자가 고정되어 있음 |

시점별 변화 추적 화면은 UI 시연용입니다. 여러 시점의 영상을 정합하거나 실제 부피를 비교하는 기능은 구현되어 있지 않습니다. 화면의 감소 추세를 치료 효과나 환자 경과로 해석하면 안 됩니다.

## 5. 해석할 때 주의할 점

1. **디버그 마스크도 부피가 표시됩니다.** 외부 도구가 없으면 임계값 마스크의 부피가 나옵니다. `reliable_for_3d`가 `false`이면 뇌 부피로 볼 수 없습니다.
2. **"뇌 부피"는 채운 마스크 기준일 수 있습니다.** SynthStrip 경로에서는 뇌실을 채우고 closing한 표면용 마스크를 저장해 부피에 사용합니다. 원본 마스크보다 클 수 있습니다.
3. **간격은 태그를 그대로 신뢰합니다.** 실제 슬라이스 위치와 비교하지 않으므로, 간격이 불균일하거나 태그가 틀리면 부피도 비례해서 틀립니다.
4. **부분 용적 효과를 보정하지 않습니다.** 경계 복셀을 0 또는 1로만 셉니다.
5. **불확실도를 제공하지 않습니다.** 반복 측정 오차나 신뢰구간이 없습니다.

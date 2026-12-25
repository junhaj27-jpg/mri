# 분할: 뇌 추출, 영역 분할, 합성 ROI 실험

[README](../README.md) · [아키텍처](architecture.md) · [모델 평가](model-evaluation.md) · [한계](limitations.md)

저장소에는 목적이 다른 세 가지 분할이 있습니다. **서로의 결과로 바꿔 해석하면 안 됩니다.**

| 구분 | 대상 | 방법 | 정답 기반 평가 |
|---|---|---|---|
| 뇌 추출 | 뇌 전체 | 외부 도구 SynthStrip / HD-BET, 없으면 디버그 임계값 | 없음 |
| 영역 분할 | 대뇌·소뇌 등 | 외부 도구 SynthSeg 또는 준비된 라벨맵 | 없음 |
| 합성 ROI 실험 | 자체 생성한 타원체 | 백분위수 임계값, Tiny U-Net | Dice / IoU |

종양·병변 분할 모델은 **없습니다.** `Target Region/Tumor`는 사용자가 별도로 준비한 `outputs/target_mask.nii.gz`를 표시하는 자리일 뿐입니다.

## 1. 뇌 추출과 신뢰 등급

코드: [skull_stripping.py](../skull_stripping.py), [brain_mask.py](../brain_mask.py), [backend/server.py](../backend/server.py)

```mermaid
flowchart TD
    A["ensure_mask_result"] --> B{"data/processed/<br/>brain_mask.nii.gz?"}
    B -- 있음 --> T["cached_brain_mask<br/>신뢰"]
    B -- 없음 --> C{"출처가 기록된<br/>캐시 마스크?"}
    C -- 있음 --> T
    C -- 없음 --> D["SynthStrip 시도"]
    D -- 실패 --> E["HD-BET 시도"]
    D -- 성공 --> F["정제 · 표면 마스크 · 품질 검사"]
    E -- 성공 --> F
    E -- 실패 --> G["create_brain_mask<br/>Otsu 기반, debug_only"]
    F --> H{"is_final_mask_allowed"}
    H -- 통과 --> I["최종 3D 허용"]
    H -- 거부 --> J["디버그 미리보기만"]
    T --> H
    G --> J
```

| 단계 | 함수 | 내용 |
|---|---|---|
| 외부 도구 | `run_synthstrip`, `run_hdbet` | subprocess 실행. HD-BET은 여러 실행 경로와 CUDA→CPU 순서로 시도 |
| 정리 | `clean_external_mask` | 작은 조각 제거, 최대 연결 요소, 구멍 채우기 |
| 정제 | `refine_brain_mask` | 단면별·3D 구멍 채우기, closing, Gaussian 후 0.45 임계값 |
| 표면용 | `create_filled_brain_surface_mask` | 뇌실까지 채운 닫힌 외곽 마스크 |
| 품질 검사 | `validate_brain_mask`, `mask_diagnostics` | 부피 비율, 연결 요소, 구멍, 가장자리 접촉, 타원 유사도 |
| 디버그 대체 | `create_brain_mask` | Otsu와 80 백분위수 중 큰 값, 거리 변환 기반 중심 seed |

디버그 마스크는 항상 `invalid_threshold_noise`, `reliable_mask=False`로 표시되고 `build_final_brain_mesh_from_mask`에서도 차단됩니다.

**확인된 허점.** 신뢰 등급은 마스크의 품질이 아니라 주로 **출처**에 근거합니다.

- `api_run_hdbet`은 진단을 계산한 뒤 상태를 `"valid"`로 덮어씁니다.
- `data/processed/brain_mask.nii.gz`라는 이름의 파일은 출처 확인 없이 신뢰합니다.

HD-BET, SynthStrip, SynthSeg는 이번에 설치하거나 실행하지 않았습니다. 기존 [verification.json](../artifacts/synthetic_segmentation/verification.json)에도 `Not run`으로 기록되어 있습니다.

## 2. 영역 분할

코드: [region_segmentation.py](../region_segmentation.py)

- `run_region_segmentation`은 `mri_synthseg` 또는 `SynthSeg` 명령을 찾아 실행합니다.
- FastSurfer는 존재 여부만 감지합니다. 자동 실행은 구현되어 있지 않습니다.
- 둘 다 없으면 `disabled`를 반환합니다. 임계값으로 해부학적 영역을 흉내 내지 않습니다.
- `REGION_GROUPS`가 FreeSurfer 계열 라벨 번호를 화면용 영역으로 묶습니다.

## 3. 합성 ROI 분할 실험

코드: [segmentation/](../segmentation/) · 상세 실험 기록: [synthetic_segmentation.md](synthetic_segmentation.md)

### 3.1 데이터

`segmentation.data.generate`가 60개 볼륨(8×64×64, 간격 1.5/1/1 mm)을 만듭니다. 머리를 닮은 타원 배경 안에 임의 위치·크기의 타원체 ROI를 넣고, ROI가 아닌 밝은 방해물도 추가합니다.

| 조건 | 볼륨 수 | ROI 대비 | 잡음 표준편차 |
|---|---:|---:|---:|
| standard | 20 | 0.45 | 0.025 |
| low_contrast | 20 | 0.07 | 0.035 |
| high_noise | 20 | 0.30 | 0.14 |

조건마다 2개, 모두 6개 볼륨은 ROI가 비어 있습니다.

### 3.2 기준선: 백분위수 임계값

`utils.tumor_analysis.find_bright_candidate_mask`를 단면마다 적용합니다.

$$M = \{\, I \ge P_q(I \mid I > 0) \,\}$$

이어서 8픽셀 미만 제거, 반지름 2 closing, 큰 연결 요소 3개 유지를 거칩니다. $q$는 validation에서 70~99 중 골랐고 선택값은 **90**입니다.

함수 파일 이름에 `tumor`가 들어 있지만 종양을 찾는 알고리즘이 아니라 밝은 영역 후보를 찾는 규칙입니다.

### 3.3 Tiny U-Net

`segmentation.model.TinyUNet` — 파라미터 **29,321개**

```mermaid
flowchart LR
    I["입력 1×H×W"] --> E1["enc1 · 8ch"]
    E1 --> P1["MaxPool"] --> E2["enc2 · 16ch"]
    E2 --> P2["MaxPool"] --> C["center · 32ch"]
    C --> U2["ConvTranspose"] --> D2["dec2 · 16ch"]
    E2 -- skip --> D2
    D2 --> U1["ConvTranspose"] --> D1["dec1 · 8ch"]
    E1 -- skip --> D1
    D1 --> O["1×1 Conv<br/>logit"]
```

각 블록은 3×3 Conv와 ReLU 두 번이며 정규화 층은 없습니다. 2D 단면을 하나씩 예측하므로 단면 사이의 3D 문맥은 사용하지 않습니다.

### 3.4 학습

$$\mathcal{L} = \mathrm{BCE}_{w}(z, y) + 1 - \frac{2\sum \sigma(z)\,y + 1}{\sum \sigma(z) + \sum y + 1}$$

| 항목 | 값 |
|---|---|
| 양성 가중치 $w$ | train 픽셀 비율로 계산, 1~15로 제한 → 15 |
| 최적화 | Adam, 학습률 0.001, 배치 16 |
| epoch | 40 (선택된 epoch도 40) |
| 확률 임계값 | validation에서 0.35 / 0.5 / 0.65 중 0.65 |
| 재현성 | seed 42, 결정적 알고리즘, CPU 1스레드 |

데이터 분할과 결과는 [모델 평가](model-evaluation.md)에 있습니다.

### 3.5 실행

```bash
python -m segmentation.generate --out data/synthetic_segmentation --seed 42
python -m segmentation.train --data data/synthetic_segmentation --out runs/exp1 --epochs 40 --seed 42
python -m segmentation.evaluate --data data/synthetic_segmentation --run runs/exp1
```

`train`은 이미 결과가 있는 폴더에서 중단합니다. 반면 **`evaluate`는 `--run` 폴더의 지표와 그림을 덮어씁니다.** 저장소의 기록을 보존하려면 위처럼 별도 폴더를 사용하세요. `runs/`는 `.gitignore`에 없으므로 커밋할 때 주의해야 합니다.

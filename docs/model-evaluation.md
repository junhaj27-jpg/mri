# 모델 평가: 임계값 기준선과 Tiny U-Net

[README](../README.md) · [분할](segmentation.md) · [한계](limitations.md) · [상세 실험 기록](synthetic_segmentation.md)

> **적용 범위.** 아래 수치는 모두 코드로 생성한 합성 타원체 ROI에 대한 것입니다. 실제 환자 MRI, 종양, 해부학적 구조에 대한 성능이 아니며 임상적 유효성을 뜻하지 않습니다.

## 1. 합성 평가와 실제 검증의 구분

| 구분 | 상태 |
|---|---|
| 합성 ROI 분할 정확도 (Dice / IoU) | **평가함.** 이 문서의 내용 |
| 실제 환자 MRI에서의 분할 정확도 | **평가하지 않음.** 정답 라벨 없음 |
| 외부 기관·장비 일반화 | **평가하지 않음** |
| HD-BET / SynthStrip / SynthSeg 출력 품질 | **평가하지 않음** |
| 임상적 유효성, 진단 보조 효과 | **평가하지 않음** |

## 2. 데이터 분할과 누수 방지

단면이 아니라 **볼륨 ID 단위**로, 조건별 비율을 맞춰 나눴습니다.

| 세트 | 볼륨 | 단면 | 용도 |
|---|---:|---:|---|
| train | 36 | 288 | 가중치 학습, 양성 가중치 계산 |
| validation | 12 | 96 | 임계값·epoch·확률 임계값 선택 |
| test | 12 | 96 | 최종 평가 |

```mermaid
flowchart LR
    G["generate<br/>60개 볼륨 + SHA-256"] --> S["split_ids<br/>볼륨 단위 60/20/20"]
    S --> TR["train 36"]
    S --> VA["validation 12"]
    S --> TE["test 12"]
    TR --> T["train.py"]
    VA --> T
    T --> F["best.pt + selection.json<br/>선택값 고정"]
    F --> E["evaluate.py"]
    TE --> E
    E --> M["metrics.json"]
```

| 누수 경로 | 방지 방법 | 근거 |
|---|---|---|
| 같은 볼륨의 단면이 여러 세트에 포함 | 볼륨 ID 단위 분할 | `split_ids`, `validate_split` |
| 학습 중 test 참조 | `train.py`는 train·validation만 로딩 | `test_training_never_loads_test_and_selects_on_validation` |
| test로 설정 조정 | 선택값을 `selection.json`에 고정 | `load_checkpoint` |
| 정규화 통계 공유 | 볼륨별 백분위수, 라벨 미사용 | `normalize_intensity` |
| 데이터·가중치 교체 | SHA-256 검사 | `load_group`, `load_checkpoint` |

**남는 한계.** 세 세트는 같은 생성식에서 나왔습니다. ID가 겹치지 않는다는 뜻이지, 분포가 다른 데이터에서 검증했다는 뜻은 아닙니다.

## 3. 지표

$$\text{Dice} = \frac{2|P \cap G|}{|P| + |G|}, \qquad \text{IoU} = \frac{|P \cap G|}{|P \cup G|}$$

- 예측과 정답이 모두 비면 둘 다 1, 한쪽만 비면 둘 다 0입니다.
- **주 지표는 볼륨별 점수의 평균(macro-volume)** 입니다. 단면 예측을 볼륨으로 쌓아 복셀 단위로 계산합니다.

구현: [segmentation/metrics.py](../segmentation/metrics.py)

## 4. 기록된 결과

출처: [metrics.json](../artifacts/synthetic_segmentation/metrics.json), [selection.json](../artifacts/synthetic_segmentation/selection.json)

| 집계 방식 (test) | 임계값 Dice / IoU | Tiny U-Net Dice / IoU |
|---|---:|---:|
| **볼륨 평균 (주 지표, 12개)** | **0.5368 / 0.4283** | **0.9687 / 0.9399** |
| ROI가 있는 볼륨만 (10개) | 0.6441 / 0.5140 | 0.9625 / 0.9279 |
| ROI가 있는 단면만 (40개) | 0.7600 / 0.6770 | 0.9615 / 0.9262 |
| 모든 단면 (96개) | 0.3271 / 0.2925 | 0.9840 / 0.9693 |
| 전체 복셀 합산 | 0.6360 / 0.4663 | 0.9631 / 0.9289 |

| 조건 (볼륨 4개씩) | 임계값 Dice / IoU | Tiny U-Net Dice / IoU |
|---|---:|---:|
| standard | 0.7143 / 0.5587 | 0.9714 / 0.9446 |
| low_contrast | 0.2523 / 0.1619 | 0.9662 / 0.9354 |
| high_noise | 0.6438 / 0.5642 | 0.9685 / 0.9397 |

![합성 ROI 비교: 입력, 정답, 임계값, U-Net](../artifacts/synthetic_segmentation/comparison.png)

그림의 예시는 점수가 아니라 미리 정한 규칙(조건별 첫 ID의 최대 단면)으로 골랐습니다.

## 5. 해석

- test 볼륨 12개 모두에서 U-Net의 Dice가 높았습니다. 가장 작은 차이는 0.071입니다.
- **차이의 일부는 기준선의 구조에서 생깁니다.** 단면마다 상위 10%를 고르는 방식이라 ROI가 없는 단면에서도 거의 항상 무언가를 검출합니다. 빈 단면 56개 중 기준선은 1개, U-Net은 56개를 빈 마스크로 예측했습니다.
- 그래서 빈 사례를 제외한 비교(0.644 대 0.963)를 함께 봐야 합니다.
- 기준선의 가장 큰 약점은 저대비 조건입니다.
- 선택된 epoch가 상한인 40이므로 학습이 수렴했다고 단정할 수 없습니다.
- test 볼륨이 12개뿐이고 신뢰구간이나 여러 seed의 분산은 계산하지 않았습니다.

## 6. 재현 결과

**과거 기록**과 이번 문서 작업에서 **새로 실행한 결과**를 구분합니다. 새 실행은 모두 저장소 밖의 임시 사본에서 했으며 저장소의 산출물은 바꾸지 않았습니다.

| 항목 | 과거 기록 (2026-12-08) | 새 실행 (2026-12-26) |
|---|---|---|
| 환경 | Windows 11, Python 3.12.14, torch 2.10.0 CPU | Windows 11, Python 3.12.16, torch 2.10.0 CPU, 다른 CPU |
| 분할 실험 테스트 | 13 passed | **13 passed** |
| QA Replay 테스트 | 29 passed ([자체 문서](../qa-replay/README.md)의 별도 기록) | **29 passed** (11 + 9 + 9) |
| 데이터 생성 | manifest 해시 `ca52aad1…` | **같은 해시** |
| 저장된 `best.pt` 재평가 | U-Net 0.9687 / 0.9399 | **test 지표 전체가 동일** |
| 처음부터 재학습 | epoch 40, 임계값 0.65, test 0.9687 / 0.9399 | epoch 39, 임계값 0.50, **test 0.9612 / 0.9262** |

재학습 결과는 기록과 비트 단위로 같지 않습니다. seed와 결정적 알고리즘을 고정해도 CPU 등 실행 환경이 다르면 결과가 달라질 수 있습니다. 정확한 원인은 분리해서 확인하지 않았습니다. 결론(U-Net이 기준선보다 높음)은 같았습니다.

기록끼리의 일치도 확인했습니다.

- `per_volume.csv`와 `verification.json`의 수치가 `metrics.json`과 일치
- `best.pt`의 SHA-256이 `selection.json`과 일치
- `history.csv`의 최고 epoch가 선택된 epoch와 일치
- 분할 ID 교집합 0, 영상 해시 60개가 모두 고유

## 7. 재현 명령

실행 환경 준비는 [README의 실행 방법](../README.md#실행-방법)을 참고하세요.

```bash
python -m segmentation.generate --out data/synthetic_segmentation --seed 42
python -m segmentation.train --data data/synthetic_segmentation --out runs/exp1 --epochs 40 --seed 42
python -m segmentation.evaluate --data data/synthetic_segmentation --run runs/exp1
python -m pytest -q tests
```

- `evaluate`는 `--run` 폴더의 `metrics.json`, `per_volume.csv`, PNG를 덮어씁니다. 저장된 체크포인트를 다시 평가할 때는 `artifacts/synthetic_segmentation`을 복사한 폴더를 지정하세요.
- 저장된 체크포인트의 manifest 해시는 Windows 줄바꿈(CRLF)을 기준으로 기록되었습니다. Linux에서 새로 만든 manifest는 줄바꿈이 달라 해시 검사에서 거부됩니다. Linux에서는 새로 학습한 결과를 평가하세요.
- 재학습에는 이번 환경의 CPU 1스레드로 약 111초가 걸렸습니다.

## 8. 테스트가 보장하는 범위

[tests/test_segmentation.py](../tests/test_segmentation.py)는 분할의 완전성, NIfTI 왕복, 지표 계산, 빈 마스크 처리, 체크포인트 무결성을 검사합니다. DICOM 로더, 메시 생성, 웹 서버, Streamlit에 대한 자동 테스트는 **없습니다.**

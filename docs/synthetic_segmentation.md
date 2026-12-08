# CPU 2D 합성 ROI 분할 비교 실험

[README](../README.md) · [데이터 생성](../segmentation/data.py) · [학습](../segmentation/train.py) · [평가](../segmentation/evaluate.py) · [테스트](../tests/test_segmentation.py)

## 범위와 기존 코드 재사용

이 실험은 **자체 생성 CC0 합성 ellipsoid ROI**를 분할하는 엔지니어링 데모입니다. 실제 환자 MRI, 종양, 해부학적 뇌 영역 라벨이나 진단 결과가 아닙니다. 기존 Brain MRI 저장소의 `main`, 시작점 `f9f4830`에서 작업했고 시작 시 미커밋 변경과 적용할 AGENTS.md, 기존 pytest는 없었습니다. 기존 `tools/check_mri_slice_api.py`는 실제 뷰어의 로드된 영상이 필요하므로 이번 실험 결과와 구분합니다.

| 경로 | 재사용 내용 |
|---|---|
| [mri_loader.py](../mri_loader.py) | 기존 NIfTI volume/mask 저장과 로딩, z/y/x 순서 및 spacing 유지 |
| [preprocessing.py](../preprocessing.py) | `normalize_intensity`, `slice_from_plane`으로 정규화와 axial 슬라이스 추출 |
| [utils/tumor_analysis.py](../utils/tumor_analysis.py) | `find_bright_candidate_mask`를 그대로 임계값 기준선으로 사용. 기존 함수 이름과 달리 이번 target은 합성 ROI이며 종양 실험이 아님 |
| [utils/overlays.py](../utils/overlays.py) | 서버의 기존 노란색 alpha=.35 PNG 렌더러를 공통 모듈로 분리. 서버와 실험에서 같은 코드 사용 |
| [backend/server.py](../backend/server.py) | 기존 `draw_slice_png` 진입점은 유지하고 공통 렌더러로 위임 |

기존 3D `create_brain_mask`는 전체 뇌 추출용 debug 임계값이며 이번 2D ROI와 target이 다릅니다. 2D 밝은 후보 함수가 더 직접적인 기준선이어서 이를 사용했습니다. HD-BET·SynthStrip·SynthSeg·FastSurfer는 설치·실행하지 않았습니다.

## 데이터와 볼륨 단위 분할

seed 42로 각 조건 20개씩 총 60개의 8×64×64 볼륨과 binary ROI 정답을 NIfTI로 생성합니다. spacing은 z/y/x = 1.5/1/1 mm입니다. ROI는 임의 위치·크기의 타원체이며 영상 강도·잡음 생성에 쓰이는 정답과 별도 파일로 저장합니다. 일부 전체 볼륨과 양끝 슬라이스는 정답이 비어 있습니다. 정답이 아닌 작은 밝은 distractor도 포함합니다.

| 조건 | ROI 대비 | Gaussian noise 표준편차 |
|---|---:|---:|
| standard | 0.45 | 0.025 |
| low_contrast | 0.07 | 0.035 |
| high_noise | 0.30 | 0.14 |

원본 **volume ID를 조건별로 먼저 60/20/20% 분할**합니다. train 36개/288슬라이스, validation 12개/96슬라이스, test 12개/96슬라이스이며 테스트는 조건별 4개 볼륨입니다. 같은 ID의 8개 슬라이스는 서로 다른 세트로 갈 수 없습니다. manifest에 ID·역할·파일 SHA-256을 남기며 누락·중복·교차 ID를 검사합니다. 생성된 원본 파일은 Git에서 제외하고 [실행 manifest 사본](../artifacts/synthetic_segmentation/manifest.json)을 제공합니다.

각 볼륨의 영상 픽셀만으로 기존 1/99.5 percentile 정규화를 적용합니다. 이는 label-free per-volume 입력 변환이며 전체 데이터에 scaler를 fit하는 방식이 아닙니다. 정답 마스크는 정규화나 추론 입력에 사용하지 않습니다. U-Net의 BCE positive weight는 train 정답 픽셀 비율에서만 계산합니다.

## 학습·선택·평가

- **기준선:** 기존 `find_bright_candidate_mask`의 70/80/85/90/92/95/97/99 percentile 후보를 validation의 macro-volume Dice로 선택합니다. min_area_px=8은 작은 합성 영상용 사전 고정값이며 closing/상위 3개 연결 요소 처리는 기존 함수 그대로입니다. percentile은 선택된 값으로 고정하되 그 강도값 계산은 각 입력 슬라이스에서 수행하는 기존 알고리즘입니다.
- **모델:** base channel 8, 두 번 down/up하는 소형 2D U-Net. 입력 1채널, 출력 1채널 logit, batch 16, Adam lr=.001, 최대 40 epoch, CPU 1 thread입니다. 가중 BCE + soft Dice loss를 사용합니다.
- **선택:** 각 epoch validation 확률에서 .35/.5/.65 임계값을 비교하고 macro-volume Dice가 가장 높은 checkpoint와 threshold를 저장합니다. 동률이면 먼저 관측한 후보를 유지합니다. **train 명령은 test 영상·마스크를 로딩하지 않습니다.**
- **평가:** 별도 evaluate 명령이 체크포인트/manifest 해시를 검사한 뒤 같은 test에 두 방법을 적용합니다. 테스트 결과를 보고 재학습하거나 설정을 조정하지 않습니다. 반복 평가를 하더라도 새로운 독립 검증으로 표현하지 않습니다.

## Dice·IoU와 빈 마스크

`Dice = 2|P∩G|/(|P|+|G|)`, `IoU = |P∩G|/|P∪G|`입니다. 예측과 정답 모두 비면 둘 다 1, 한쪽만 비면 둘 다 0으로 정의합니다. shape가 다르면 오류를 냅니다. 확률 threshold 후 binary mask에 대해 계산하며 background Dice를 별도로 평균하지 않습니다.

주 지표는 **2D 예측 슬라이스를 원래 볼륨으로 다시 쌓아 각 볼륨의 voxel Dice/IoU를 계산한 뒤 12개 볼륨에 동일 가중치로 평균**합니다. 3D CNN 학습을 의미하지 않습니다. 큰 ROI가 점수를 지배하지 않도록 macro-volume을 주 지표로 선택했습니다.

빈 정답의 쉬운 사례가 평균을 높일 수 있어 nonempty-truth volume 평균, 모든 슬라이스 macro, nonempty-truth slice macro, 전체 voxel pooled 지표를 별도로 기록합니다. 빈 정답 슬라이스·볼륨 수와 조건별/per-volume 결과도 남깁니다. soft Dice loss의 smoothing=1은 학습 안정화용이며 hard metric 계산에는 사용하지 않습니다.

## 재현 명령 (별도 Python 3.12 환경 권장)

```bash
python -m venv .venv-segmentation
source .venv-segmentation/bin/activate
pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-segmentation.txt
python -m segmentation.generate --out data/synthetic_segmentation --seed 42
python -m segmentation.train --data data/synthetic_segmentation --out artifacts/synthetic_segmentation --epochs 40 --seed 42
python -m segmentation.evaluate --data data/synthetic_segmentation --run artifacts/synthetic_segmentation
python -m pytest -q
```

Windows 활성화는 `.venv-segmentation\Scripts\Activate.ps1`입니다. 기존 뷰어 requirements와 별도로 작은 실험 환경을 사용하며 서버·외부 분할 도구 설치는 필요하지 않습니다. 생성 폴더나 학습 결과가 이미 있으면 덮어쓰지 않으므로 새로운 `--out`과 대응하는 `--data`/`--run` 경로를 지정하세요.

## 실제 실행 결과

| 방법 | validation Dice | test Dice | test IoU |
|---|---:|---:|---:|
| Threshold | 0.5973 | 0.5368 | 0.4283 |
| Tiny U-Net | 0.9602 | 0.9687 | 0.9399 |

| 조건 (각 4개 test 볼륨) | Threshold Dice / IoU | U-Net Dice / IoU |
|---|---:|---:|
| standard | 0.7143 / 0.5587 | 0.9714 / 0.9446 |
| low_contrast | 0.2523 / 0.1619 | 0.9662 / 0.9354 |
| high_noise | 0.6438 / 0.5642 | 0.9685 / 0.9397 |

원본 볼륨 ID 60개 중 test 12개·96슬라이스입니다. 56개 슬라이스와 2개 볼륨의 정답이 비어 있습니다. nonempty-GT 볼륨 10개에만 집계한 Dice/IoU는 Threshold 0.6441/0.5140, U-Net 0.9625/0.9279입니다. nonempty-GT 슬라이스 40개 평균은 Threshold 0.7600/0.6770, U-Net 0.9615/0.9262입니다. 빈 사례가 포함된 높은 slice 평균을 단독 성과로 제시하지 않습니다.

선택된 기존 기준선은 90 percentile입니다. U-Net은 29,321 parameters, epoch 40, 확률 threshold 0.65이며 validation Dice는 0.9602입니다. Windows CPU 1 thread에서 기준선 선택은 약 1.07초, U-Net 학습·검증은 약 140.69초였습니다. 실행 환경의 정확한 버전은 selection/verification JSON에 있습니다.

이번 단일 합성 생성식에서는 U-Net이 두 방법의 모든 test 조건 평균에서 높았습니다. 특히 저대비 예시에서 기준선의 조각난 후보와 U-Net 예측 차이를 관찰할 수 있습니다. 다만 대비·배경·ROI 형상과 위치 분포가 제한된 같은 생성식 안의 비교이며 임상적 일반화나 기존 HD-BET 등과의 비교를 의미하지 않습니다. 최적 epoch가 사전에 정한 40 epoch 상한이어서 학습 수렴 여부는 확인하지 않았습니다. 테스트를 본 뒤 epoch를 늘리거나 threshold를 바꾸지 않았습니다.

최종 테스트는 **13 passed, 17.59초**입니다. 초기 11개 테스트에 test 로딩 금지/validation 선택 및 파일 변조 검사를 추가한 뒤 전체를 재실행했습니다. 기존 renderer와 공통 renderer의 PNG 바이트가 원본/마스크/빈 마스크 3개 fixture에서 동일했습니다. 실제 환자 뷰어 API smoke와 외부 뇌 추출 도구는 실행하지 않았습니다.


## 그림과 산출물

![합성 ROI 입력·정답·예측 비교](../artifacts/synthetic_segmentation/comparison.png)

일반·저대비·고노이즈 각각에서 **ID 정렬상 첫 번째 nonempty-GT test 볼륨의 최대 정답 면적 슬라이스**를 선택하고, 별도 행에는 첫 empty-GT test 슬라이스를 표시합니다. 좋은 점수를 기준으로 골라낸 예시는 아닙니다. 원본 입력은 정규화된 표시 강도이며 정답·기준선·U-Net binary mask와 동일한 기존 렌더러의 오버레이를 나란히 표시합니다. 그림 선택은 평가 후 설명용으로만 사용하고 모델 선택에는 사용하지 않았습니다.

- [검증 선택·환경·체크포인트 해시](../artifacts/synthetic_segmentation/selection.json)
- [가중치](../artifacts/synthetic_segmentation/best.pt), [학습 곡선 CSV](../artifacts/synthetic_segmentation/history.csv)
- [전체 지표·빈 마스크 수·조건별 결과](../artifacts/synthetic_segmentation/metrics.json), [볼륨별 CSV](../artifacts/synthetic_segmentation/per_volume.csv)
- [명령·테스트·기존 코드 회귀 기록](../artifacts/synthetic_segmentation/verification.json)

## 해석 한계

타원체 생성식, 일정한 크기·축 방향, 단일 seed와 작은 합성 분할에 제한된 결과입니다. 저대비·고노이즈별 작은 그룹의 평균을 실제 스캐너·병변·환자 집단의 성능으로 해석하지 않습니다. annotation uncertainty·외부 코호트·도메인 이동·다른 영상 방향의 분할 성능은 미검증입니다. 영상 로더의 synthetic roundtrip은 실제 사선 DICOM의 기하학적 정확성을 입증하지 않습니다. U-Net 예측은 연구용 합성 ROI 마스크이며 기존 신뢰 가능한 뇌 추출/최종 3D 승인 경로를 대체하지 않습니다.

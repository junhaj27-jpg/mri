# Brain MRI 시각화 · 분할 평가 · 부피 측정

DICOM/NIfTI 뇌 MRI를 읽어 2D 단면과 3D 표면으로 보여 주고, 마스크의 부피를 계산하는 **로컬 연구용 웹 뷰어**입니다. 별도로, 합성 데이터에서 임계값 방식과 소형 U-Net을 비교하는 **재현 가능한 분할 실험**을 포함합니다.

> **의료기기가 아닙니다.** 진단이나 치료 판단에 사용할 수 없습니다. 분할 성능 수치는 모두 합성 데이터의 결과이며, 실제 환자 MRI에서는 검증하지 않았습니다.

![합성 ROI 비교: 입력, 정답, 임계값, U-Net](artifacts/synthetic_segmentation/comparison.png)

*코드로 생성한 합성 영상입니다. 환자 데이터가 아닙니다.*

## 핵심 요약

| 영역 | 구현 내용 | 근거 |
|---|---|---|
| 의료영상 입출력 | DICOM 시리즈 탐색, Rescale 적용, NIfTI 축 표준화 | [DICOM/NIfTI](docs/dicom-pipeline.md) |
| 분할 실험 | 볼륨 단위 분할, 누수 방지, U-Net과 기준선 비교 | [모델 평가](docs/model-evaluation.md) |
| 뇌 추출 연동 | SynthStrip·HD-BET 실행, 신뢰 등급에 따른 3D 차단 | [분할](docs/segmentation.md) |
| 부피 측정 | 복셀 수 × 간격, 영역별 CSV | [부피 측정](docs/volume-measurement.md) |
| 3D 재구성 | Marching Cubes, 메시 정리, GLB/STL | [3D 재구성](docs/3d-reconstruction.md) |
| 웹 서비스 | 표준 라이브러리 HTTP 서버, 세션 인증, Three.js | [아키텍처](docs/architecture.md) |
| QA 도구 | 요구사항 버전, 실행 증빙, 릴리스 검토 (FastAPI, 독립 앱) | [QA Replay](qa-replay/README.md) |

## 분할 실험 결과

합성 test 볼륨 12개(단면 96개)의 결과입니다.

| 방법 | Dice | IoU | ROI가 있는 볼륨만: Dice / IoU |
|---|---:|---:|---:|
| 임계값 (90 백분위수) | 0.5368 | 0.4283 | 0.6441 / 0.5140 |
| **Tiny U-Net** (29,321 파라미터) | **0.9687** | **0.9399** | **0.9625 / 0.9279** |

- **분할:** 볼륨 단위로 train 36 / validation 12 / test 12. 같은 볼륨의 단면은 한 세트에만 들어갑니다.
- **선택:** 임계값과 epoch는 validation으로만 정했고, 학습 코드는 test를 읽지 않습니다.
- **재현:** 저장된 체크포인트를 다시 평가해 같은 수치를 얻었습니다. 다른 CPU에서 처음부터 재학습하면 0.9612 / 0.9262로 조금 달랐습니다.
- **주의:** 임계값 방식은 ROI가 없는 단면에서도 거의 항상 영역을 검출하므로 불리합니다. 그래서 ROI가 있는 볼륨만의 결과를 함께 적었습니다.

원본 기록: [metrics.json](artifacts/synthetic_segmentation/metrics.json) · [selection.json](artifacts/synthetic_segmentation/selection.json)

## 구조

```mermaid
flowchart LR
    A["DICOM / NIfTI"] --> B["로딩 · 정규화"]
    B --> C["2D 단면 뷰어"]
    B --> D["뇌 추출<br/>SynthStrip / HD-BET"]
    D --> E{"신뢰 가능한<br/>마스크인가"}
    E -- 예 --> F["Marching Cubes<br/>최종 3D"]
    E -- 아니오 --> G["디버그 미리보기"]
    D --> H["복셀 부피"]
    B -. 로더 공유 .-> I["합성 ROI 실험<br/>임계값 vs U-Net"]
```

U-Net 실험은 웹 뷰어와 연결되어 있지 않은 별도 오프라인 실험입니다.

```text
mri/
├─ run_backend_frontend.py    MRI 웹 뷰어 실행 (포트 8000)
├─ app.py                     Streamlit MVP (포트 8501)
├─ backend/server.py          ThreadingHTTPServer, 인증, API
├─ frontend/                  HTML · CSS · JavaScript
├─ mri_loader.py              DICOM/NIfTI → MRIData
├─ utils/dicom_loader.py      시리즈 탐색, 볼륨 구성
├─ preprocessing.py           강도 정규화, 단면 추출
├─ skull_stripping.py         SynthStrip · HD-BET 연동, 품질 검사
├─ brain_mask.py              마스크 정제, 디버그 마스크
├─ region_segmentation.py     SynthSeg 연동, 영역별 부피
├─ mesh_builder.py            Marching Cubes, GLB/STL
├─ segmentation/              합성 ROI 생성 · 학습 · 평가
├─ tests/                     분할 실험 테스트
├─ artifacts/                 체크포인트와 평가 기록
├─ qa-replay/                 독립 FastAPI + React 앱
└─ docs/                      기술 문서
```

## 실행 방법

Python **3.12**가 필요합니다. 뷰어와 분할 실험은 NumPy 버전이 다르므로 가상환경을 따로 만듭니다.

### 1. MRI 웹 뷰어

Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_backend_frontend.py
```

Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run_backend_frontend.py
```

브라우저에서 `http://127.0.0.1:8000`을 엽니다. 볼륨은 `data/processed/*.nii.gz`, `data/input/*.nii.gz`, `data/dicom/` 순으로 찾습니다. 첫 실행 때 고정된 기본 관리자 계정이 만들어지므로 외부에 공개하지 마세요.

> 이 서버는 FastAPI가 아닙니다. 루트에서 `uvicorn backend.main:app`은 동작하지 않습니다.

### 2. Streamlit MVP

Windows (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501 --server.address 127.0.0.1
```

Linux

```bash
.venv/bin/python -m streamlit run app.py --server.port 8501 --server.address 127.0.0.1
```

인증이 없으므로 `127.0.0.1`로 제한해 실행하세요.

### 3. 분할 실험

Windows (PowerShell)

```powershell
python -m venv .venv-segmentation
.\.venv-segmentation\Scripts\Activate.ps1
pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-segmentation.txt
```

Linux

```bash
python3.12 -m venv .venv-segmentation
source .venv-segmentation/bin/activate
pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-segmentation.txt
```

공통

```bash
python -m segmentation.generate --out data/synthetic_segmentation --seed 42
python -m segmentation.train --data data/synthetic_segmentation --out runs/exp1 --epochs 40 --seed 42
python -m segmentation.evaluate --data data/synthetic_segmentation --run runs/exp1
python -m pytest -q tests
```

`evaluate`는 `--run` 폴더의 결과를 덮어씁니다. 저장소의 기록을 보존하려면 `artifacts/`를 직접 지정하지 마세요.

### 4. QA Replay

Windows (PowerShell)

```powershell
cd qa-replay
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8003
```

Linux

```bash
cd qa-replay
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8003
```

화면을 빌드하지 않으면 API만 제공됩니다. API 문서는 `http://127.0.0.1:8003/docs`에서 볼 수 있습니다. 화면 빌드는 [QA Replay 문서](qa-replay/README.md)를 참고하세요.

### 5. Docker (Streamlit만 실행)

```bash
docker build -t brain-mri-viewer .
docker run --rm -p 127.0.0.1:8501:8501 -v /path/to/data:/data:ro brain-mri-viewer
```

실행 후 화면의 데이터 폴더에 `/data`를 입력합니다. [.dockerignore](.dockerignore)는 Streamlit 실행에 필요한 파일만 이미지에 넣는 허용 목록입니다. 실제 Docker 빌드로는 아직 확인하지 못했으므로, 이미지를 공유하기 전에 내용을 확인하세요. [자세한 설명](docs/limitations.md#33-docker)

## 검증 현황

| 항목 | 상태 (2026-12-26) |
|---|---|
| 분할 실험 테스트 13개 | 새로 실행, 통과 |
| QA Replay 테스트 29개 | 새로 실행, 통과 |
| 저장된 체크포인트 재평가 | 새로 실행, 기록과 동일 |
| 웹 서버 주요 화면·API | 새로 실행, 합성 볼륨으로 확인 |
| Streamlit 첫 화면 | 새로 실행, 기동 확인 |
| Linux 명령, Docker 빌드 | **확인하지 못함** |
| HD-BET · SynthStrip · SynthSeg | **실행하지 않음** |
| QA Replay 화면 빌드 | **이번에 실행하지 않음** |
| 실제 환자 MRI 정확도 | **평가하지 않음** |

과거 기록과 새 결과의 비교는 [모델 평가](docs/model-evaluation.md#6-재현-결과)에 있습니다.

## 알려진 한계

- 슬라이스 간격이 축마다 다르면 최종 GLB의 비율이 왜곡됩니다.
- DICOM 촬영 방향에 따라 화면의 단면 이름이 실제와 다를 수 있습니다.
- 시점별 부피 추적 화면은 **고정된 예시값**입니다.
- 종양·병변을 자동으로 분할하는 모델은 없습니다.
- DICOM 비식별화 기능이 없습니다.

재현 방법, 보안 위험, 개선 순서는 [한계와 로드맵](docs/limitations.md)에 정리했습니다.

## 이 프로젝트가 보여 주는 역량

| 역량 | 코드에서 확인할 부분 |
|---|---|
| 의료영상 데이터 이해 | 복셀 간격, 축 순서, Rescale, 방향 벡터 처리 |
| 신뢰할 수 있는 평가 | 볼륨 단위 분할, test 격리 테스트, 해시 검증, 빈 마스크 분리 집계 |
| 컴퓨터 비전 | U-Net 구현, 형태학 연산, 연결 요소, Marching Cubes |
| 안전을 고려한 설계 | 신뢰할 수 없는 마스크의 최종 3D 생성 차단 |
| 서비스 구현 | 영상 처리 API, 세션 인증, 3D 웹 뷰어 |
| 정직한 보고 | 합성 결과와 임상 성능 구분, 결함과 미검증 항목 공개 |

## 문서

- [시스템 아키텍처](docs/architecture.md)
- [DICOM/NIfTI 파이프라인](docs/dicom-pipeline.md)
- [분할](docs/segmentation.md)
- [부피 측정](docs/volume-measurement.md)
- [3D 재구성](docs/3d-reconstruction.md)
- [모델 평가](docs/model-evaluation.md)
- [한계와 로드맵](docs/limitations.md)
- [합성 분할 실험 상세 기록](docs/synthetic_segmentation.md)

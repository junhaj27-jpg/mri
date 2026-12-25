# 시스템 아키텍처

[README](../README.md) · [DICOM/NIfTI](dicom-pipeline.md) · [분할](segmentation.md) · [부피](volume-measurement.md) · [3D](3d-reconstruction.md) · [평가](model-evaluation.md) · [한계](limitations.md)

이 문서는 저장소의 실제 코드를 기준으로 작성했습니다. 계획 단계의 기능은 [로드맵](limitations.md#로드맵)에만 적습니다.

## 1. 실행 단위

한 저장소에 서로 독립된 실행 단위 네 개가 있습니다. 서버 프로세스와 의존성이 다르므로 구분해서 봐야 합니다.

| 실행 단위 | 진입점 | 기술 | 기본 주소 | 의존성 |
|---|---|---|---|---|
| MRI 웹 뷰어 (주 앱) | [run_backend_frontend.py](../run_backend_frontend.py) → `backend.server.run()` | 표준 라이브러리 `ThreadingHTTPServer` + 정적 HTML/JS | `127.0.0.1:8000` | [requirements.txt](../requirements.txt) |
| Streamlit MVP | [app.py](../app.py) | Streamlit, Plotly | `8501` | [requirements.txt](../requirements.txt) |
| 합성 ROI 분할 실험 | `python -m segmentation.{generate,train,evaluate}` | PyTorch CPU | CLI | [requirements-segmentation.txt](../requirements-segmentation.txt) |
| QA Replay | `uvicorn backend.main:app` (`qa-replay/`에서 실행) | FastAPI, SQLAlchemy, SQLite, React | `127.0.0.1:8000` | [qa-replay/requirements.txt](../qa-replay/requirements.txt) |

- **MRI 웹 뷰어는 FastAPI가 아닙니다.** 저장소 루트에는 `backend/main.py`가 없어 `uvicorn backend.main:app`을 루트에서 실행하면 실패합니다. 이 명령은 `qa-replay/` 안에서만 유효합니다.
- MRI 뷰어와 QA Replay의 기본 포트가 같으므로 동시에 실행하려면 QA Replay에 `--port 8003`처럼 다른 포트를 지정합니다.
- [backend_server.py](../backend_server.py)는 같은 `run()`을 호출하는 호환용 래퍼입니다.
- [web_app.py](../web_app.py)는 초기 버전의 단일 파일 뷰어입니다. 현재 로더와 인자 형식이 맞지 않아 볼륨을 열 때 `TypeError`가 납니다. 사용하지 않습니다.

## 2. 구성 요소

```mermaid
flowchart LR
    subgraph Browser["브라우저"]
        UI["frontend/*.html + static/js"]
        THREE["Three.js 뷰어<br/>(CDN, 실패 시 canvas)"]
    end
    subgraph Main["MRI 웹 뷰어 : 8000"]
        H["BackendHandler<br/>인증 · 라우팅"]
        S["STATE / SESSIONS<br/>프로세스 메모리"]
    end
    subgraph Core["공용 영상 처리 모듈"]
        L["mri_loader.py<br/>utils/dicom_loader.py"]
        P["preprocessing.py"]
        K["skull_stripping.py<br/>brain_mask.py"]
        R["region_segmentation.py"]
        M["mesh_builder.py"]
    end
    ST["app.py<br/>Streamlit : 8501"]
    EXT["외부 도구 (선택 설치)<br/>SynthStrip · HD-BET · SynthSeg"]
    OUT[("outputs/")]
    SEG["segmentation/<br/>PyTorch CPU 실험"]
    UI --> H
    THREE --> H
    H --> S
    H --> L & P & K & R & M
    ST --> L & P & K & R & M
    K -. subprocess .-> EXT
    R -. subprocess .-> EXT
    K & R & M --> OUT
    SEG --> L & P
```

`segmentation/`의 U-Net은 **웹 뷰어와 연결되어 있지 않습니다.** 로더·정규화·오버레이 코드를 공유하는 별도 오프라인 실험입니다. `qa-replay/`는 영상 처리 코드를 전혀 사용하지 않습니다.

## 3. 요청 처리 흐름

```mermaid
sequenceDiagram
    participant B as 브라우저
    participant H as BackendHandler
    participant S as STATE (메모리)
    participant C as 영상 처리 모듈
    B->>H: POST /api/auth/login
    H-->>B: aidlc_session 쿠키 (HttpOnly, SameSite=Lax)
    B->>H: GET /api/load?series_key=...
    H->>C: load_dicom → normalize_intensity
    C->>S: mri_data, normalized 저장
    B->>H: GET /api/mri/slice?plane=axial&index=middle
    H->>S: 정규화 볼륨 조회
    H-->>B: PNG
    B->>H: GET /api/mask
    H->>C: run_skull_stripping
    C-->>H: 마스크 + 신뢰 등급
    H-->>B: reliable_mask / debug_only
```

## 4. 주요 API (MRI 웹 뷰어)

라우팅은 [backend/server.py](../backend/server.py)의 `BackendHandler.do_GET` / `do_POST`에 있습니다. `/login`, `/health`, `/static/*`, `/assets/*`와 로그인 API를 제외한 모든 경로에 세션이 필요합니다.

| 분류 | 경로 | 처리 함수 | 비고 |
|---|---|---|---|
| 인증 | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/session` | `handle_login` | PBKDF2-SHA256 120,000회 |
| 관리 | `GET·POST /api/admin/users` | `handle_create_user` | admin 역할만 |
| 데이터 | `GET /api/series`, `/api/studies`, `/api/load` | `api_series`, `api_load` | DICOM 폴더 또는 NIfTI 경로 |
| 2D | `GET /api/mri/metadata`, `/api/mri/slice`, `/api/slice-info` | `api_mri_slice_png` | PNG 응답 |
| 마스크 | `GET /api/mask`, `/api/mask_overlay`, `/api/run_hdbet` | `api_mask`, `api_run_hdbet` | 외부 도구가 없으면 디버그 마스크 |
| 부피 | `GET /api/volume-result` | `mask_volume_info` | 현재 마스크 실측 |
| 추적 | `GET /api/tracking` | `api_tracking` | **코드에 고정된 mock 값** |
| 3D | `GET /api/build-mesh`, `/api/build-preview-mesh`, `/api/mesh_plot`, `/api/threejs_viewer` | `api_build_mesh` 등 | 최종 메시는 신뢰 마스크 필요 |
| 영역 | `GET /api/regions/{status,run,load,build-mesh,export-volumes}` | `api_run_region_segmentation` 등 | SynthSeg 또는 외부 라벨맵 필요 |

QA Replay의 API는 [qa-replay/README.md](../qa-replay/README.md)를 참고하세요.

## 5. 상태와 저장

| 위치 | 내용 | 수명 |
|---|---|---|
| `STATE` | 현재 볼륨, 정규화 결과, 마스크, 메시 | 프로세스. **모든 사용자가 공유** |
| `SESSIONS` | 세션 토큰과 만료 시각(8시간) | 프로세스 |
| `data/auth/users.json` | 사용자와 비밀번호 해시 | 파일 |
| `outputs/` | 입력 NIfTI 사본, 마스크, 메시, CSV | 파일 |
| `frontend/static/meshes/` | 웹에 제공되는 GLB | 파일. **인증 없이 접근 가능** |

`ThreadingHTTPServer`는 요청마다 스레드를 만들지만 `STATE`에는 잠금이 없습니다. 여러 사용자가 서로 다른 볼륨을 열면 상태가 섞입니다. 로컬 1인 사용을 전제로 한 구조입니다.

## 6. 설계 판단

| 판단 | 이유 | 대가 |
|---|---|---|
| 최종 3D를 신뢰 가능한 뇌 마스크로 제한 | 임계값 마스크가 뇌로 오해되는 것을 차단 | 외부 도구가 없으면 디버그 메시만 가능 |
| 웹 프레임워크 없이 표준 라이브러리 사용 | 의존성 최소화, 로컬 실행 단순화 | 라우팅·검증·문서화를 직접 구현 |
| 실험 의존성 분리 | PyTorch 없이 뷰어 실행 가능 | 환경 두 개 관리 |
| 로더·정규화 공유 | 실험과 뷰어가 같은 축·정규화 규칙 사용 | 로더 결함이 양쪽에 영향 |

## 7. 이번에 확인한 동작

합성 NIfTI 볼륨(48×64×64)을 넣은 임시 사본에서 서버를 실행해 확인했습니다.

- 비로그인 상태: `/`는 302, `/api/status`는 401, `/static/meshes/*.glb`는 200
- 로그인 후: 화면 8개와 메타데이터·슬라이스·마스크·부피·메시 API가 200
- 외부 도구가 없을 때: `/api/build-mesh`는 `debug_only`로 차단, `/api/build-preview-mesh`는 디버그 메시 생성, `/api/regions/run`은 `disabled`
- 첫 점검에서 정적 GLB 응답을 읽는 중 연결 재설정이 한 번 발생했고, 재실행에서는 재현되지 않았습니다. 원인은 확인하지 못했습니다.
- Streamlit 앱: 기동과 첫 화면 렌더링까지 확인. 실제 데이터를 이용한 상호작용은 확인하지 않음

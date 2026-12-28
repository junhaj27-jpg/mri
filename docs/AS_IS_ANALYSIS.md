# AIDLC-MRI Co-Scientist | Phase 0 현황 분석과 개발 계획

2026-12-28 · [junhaj27-jpg/mri](https://github.com/junhaj27-jpg/mri) · main 기준 8c4173f · 연구 지원 전용

**판정** 기존 단일 시점 뷰어와 정량 함수를 재사용할 수 있다. 현재 종단 그래프는 예시 데이터다. 실제 시점 비교를 시작하려면 물리 좌표, 마스크 정렬, 입력 출처, 시점 격리를 먼저 검증해야 한다. Phase 1은 승인 대기 중이다. 대회 사전제안서 양식은 프로젝트 트리에서 찾지 못했다. 공식 요강 적합성이나 출품 자격을 검증한 결과가 아니다.

## 1. 조사 범위

조사 시작 시 작업 트리와 인덱스가 깨끗했다. git ls-remote로 확인한 원격 main과 로컬 HEAD는 8c4173f8b58c85950c8d64cdbb8ec00aeae8b431이다. 로컬 이력 4개, 추적 파일 159개, Python 파일 45개를 기준으로 분류했다. 모든 Python 파일의 구문을 검사했고 주요 처리 경로는 함수 단위로 확인했다. 구문 검사는 실행 보증이 아니다.

| 위치 | 역할 및 범위 |
|---|---|
| [README](../README.md), INSTALL.md, COMMANDS.md, docs/ | 뷰어와 독립 합성 실험, 화면 설계, 과거 검증. 실행 절차는 실제 진입점 우선 |
| 루트 Python, utils/, tools/ | 로더, 정규화, 뇌 추출, 영역·메시·PDF, 일괄 처리와 점검 스크립트 |
| backend/, frontend/ | 로컬 HTTP 서버와 HTML·JS. app.py의 Streamlit과 별도 실행 |
| segmentation/, tests/, artifacts/synthetic_segmentation/ | CPU 학습·평가, 테스트, 선택·가중치·지표·그림 기록 |
| data/ | 추적되는 파일은 자리 표시자 3개. 비공개 MRI를 입력으로 사용하지 않음 |
| qa-replay/ | 별도 FastAPI·SQLAlchemy·React 요구사항 검증 데모. MRI 에이전트 평가에서 제외 |
| Dockerfile, .dockerignore, .gitignore, requirements*.txt | Streamlit 이미지, 파일 제외, 환경별 버전 고정 |

## 2. 기능별 판정

구현 완료는 명시한 범위의 경로가 존재하고 확인됐다는 뜻이다. 부분 구현은 목표 기능 일부만 제공하며 실행 오류에는 틀린 결과가 재현되는 경우도 포함한다. 이전 재현의 근거는 [기존 결함 기록](limitations.md)과 [평가 기록](model-evaluation.md)이다. 413378d 이후 현재까지 Python 소스 차이는 없다.

| 기능 | 상태 | 근거와 제한 |
|---|---|---|
| DICOM 시리즈 읽기 | 부분 구현 | utils/dicom_loader.py의 discover_dicom_series, load_dicom_volume과 mri_loader.load_dicom 재사용 가능. slice_sort_key의 InstanceNumber 우선 정렬, 대각 affine, 간격 기본값 때문에 사선·역순·누락에 취약 |
| NIfTI 3D 읽기·쓰기 | 구현 완료 | mri_loader.MRIData, load_nifti, save_nifti_volume. canonical 변환 후 z,y,x 순서. 4D는 첫 프레임만 사용 |
| 외부 마스크 정렬 | 실행 오류 | load_nifti_mask는 영상과 달리 canonical 변환 없이 이진화. 이전 비표준 방향에서 좌우 불일치 재현. 다중 라벨에는 별도 로더 필요 |
| 전처리·2D | 부분 구현 | preprocessing.normalize_intensity의 볼륨별 1~99.5 백분위, slice_from_plane, utils/overlays.py. DICOM 획득 방향에 따라 단면 이름 불일치 |
| Skull stripping | 검증 필요 | skull_stripping.run_skull_stripping의 SynthStrip·HD-BET 외부 호출, brain_mask.refine_brain_mask의 연결 성분·형태학 처리. 임계값 대체는 디버그 전용. 도구 성공 플래그만으로 품질 승인 금지 |
| ROI·구조물 | 부분 구현 | region_segmentation.run_region_segmentation, load_region_labelmap, compute_region_volumes, CSV. SynthSeg 호출 경로, FastSurfer 수동 라벨 필요. 외부 target_mask 사용 가능. 중첩 그룹 합산 주의 |
| 합성 ROI 평가 | 구현 완료 | segmentation/data.py, model.py, train.py, evaluate.py, metrics.py. Threshold와 TinyUNet 비교 전용. 임상 추론과 미연결 |
| 단일 부피 | 부분 구현 | backend/server.py의 mask_volume_info와 구조물 계산. mm 단위·직교 격자 전제. 디버그 마스크 수치도 노출 가능 |
| 종단 관리·변화율 | 미구현 | api_tracking은 고정 예시. tools/batch_hdbet_14.py는 시리즈 나열이며 동일 대상의 시간순 검사임을 보장하지 않음 |
| 시점 정합·품질·3D 비교 | 미구현 | 기준 영상 변환, 정합 판정, 시점 간 동기화 미확인. 공통 좌표계 필요 |
| STL·GLB 및 표면 | 부분 구현 | mesh_builder.py의 Marching Cubes, export_stl, export_glb. Streamlit STL 및 서버 GLB 경로 분리. STL 재로딩 시험 필요 |
| 비등방 GLB | 실행 오류 | api_build_mesh, api_build_debug_mesh에서 축과 spacing 순서 불일치. 과거 합성 상자 18×12×18 mm가 54×12×6 mm로 왜곡. prepare_mesh_mask의 sigma 적용 여부도 회귀 검사 |
| 3D 시각화 | 검증 필요 | Plotly, frontend/static/js/three_d.js와 서버 Three.js·CDN 경로. 브라우저 표시, 좌우 방향 및 오프라인 실행 확인 필요 |
| 웹·Streamlit | 부분 구현 | run_backend_frontend.py 또는 backend_server.py → backend.server.run, ThreadingHTTPServer 127.0.0.1:8000. app.py의 show_2d_mode와 show_3d_mode는 8501. 기본 폴더 하드코딩. 요구한 5개 화면 미구성 |
| web_app.py | 실행 오류 | 이전 get_volume에서 목록을 폴더 인자로 전달해 TypeError. 8501 포트도 중복 |
| 뷰어 PDF | 구현 완료 | report.create_viewer_report로 기본 PDF 생성 확인. 한글·그래프·인용·검증 통합 및 Markdown은 미구현 |
| 4개 에이전트·RAG·평가 | 미구현 | MRI 코드에 LangGraph, PubMed 검색, FAISS 근거 인덱스, 재검증 루프, A/B/C 측정기 없음 |
| Docker | 검증 필요 | python:3.12-slim, Streamlit만 기동. 허용 목록에 신규 모듈 추가와 실제 빌드 시험 필요 |

## 3. 로컬 환경과 실행 증거

- Windows 11 빌드 26300, Intel Core 7 240H, OS에서 보이는 메모리 31.71 GiB. NVIDIA GeForce RTX 5050 Laptop GPU, VRAM 8151 MiB, 드라이버 581.34, compute capability 12.0. nvidia-smi의 CUDA 13.0은 드라이버 지원 표시다. nvcc와 CUDA_PATH는 확인되지 않았다.
- uv 0.14.0, uv 설치 목록에 CPython 3.12.16 및 3.15.3. 3.11은 목록에 없으며 기본 python은 WindowsApps 경로다. 프로젝트 .venv 없음. 이번에는 이전 임시 3.12.16 환경을 재사용했다. 새 설치나 전역 설정 변경은 없다.
- requirements.txt의 NumPy 2.5.1과 SciPy 1.18.0은 설치 메타데이터상 Python >=3.12다. 3.12를 우선 유지한다. 3.11이 필수라면 별도 환경에서 호환 버전 재선정 후 전체 회귀 시험을 거친다. 분할용 NumPy 2.4.2, SciPy 1.18.1은 별도 환경에 둔다.
- 분할 환경 torch 2.10.0+cpu, torch.version.cuda=None, torch.cuda.is_available()=False. GPU 연산 미검증. Phase 1에서 별도 uv 환경에 sm_120 지원 CUDA 빌드를 선정하고 장치 확인, 작은 텐서 연산과 동기화, CPU 대조 및 최대 VRAM 측정 후 사용한다. OOM 시 배치·패치 축소, sliding window, 혼합 정밀도 오차 검증, CPU 순으로 검토한다.
- PATH에서 Docker, HD-BET, mri_synthstrip, mri_synthseg, run_fastsurfer.sh를 찾지 못했다. MONAI는 실제 추론 요구가 생길 때 검토하고 재학습은 제외한다.

| 근거 | 결과 |
|---|---|
| 이번 검사 | 추적 Python 45개 AST 파싱 성공. 임시 소스 사본에서 backend.server 및 Streamlit 1.41.1 import 성공 |
| 이번 합성 검사 | 4×5×6 배열, xyz 간격 1·2·3으로 NIfTI 저장 후 배열 및 zyx 간격 3·2·1 일치. 기본 PDF 헤더 확인, 2,023바이트. 화면·본문 정확도는 미검증 |
| 이번 pytest | 분할 환경에서 python -m pytest -q tests -p no:cacheprovider --tb=short, 13 passed in 48.68s. 분할 누수·빈 마스크·오버레이·체크포인트 등. 종단 정합 시험은 없음 |
| 이전 결과만 인용 | artifacts/synthetic_segmentation/tests.txt의 13개 17.59초, 별도 QA Replay 29개, HTTP 및 Streamlit 초기 기동. 이번에는 서버를 열거나 QA·재학습을 반복하지 않음 |
| 이전 합성 실험 | test 12볼륨의 macro Dice/IoU는 Threshold 0.5368/0.4283, Tiny U-Net 0.9687/0.9399. 동일 생성기 결과이며 환자·종단·에이전트 성능으로 전용 금지 |

승인 후 뷰어 환경 재구성 예시(저장소 루트 PowerShell). 최초 검증은 합성 데이터만 있는 격리 사본에서 진행한다.

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

## 4. 우선순위와 검증 설계

**P0 개인정보와 입력 격리** · 최초 커밋 f9f4830부터 화면·메시가 존재하고 이전 README에 치료 시점 예시가 있었다. 실제 출처와 동의 여부는 미확인이다. .gitignore에도 불구하고 미리보기 GLB·JSON은 이미 추적 중이다. 정적 공개, 고정 기본 계정, 경로·오류 노출, 서버 전역 STATE와 공유 outputs로 인한 검사 혼합을 먼저 다룬다. 개인 데이터 삭제, 이력 변경, 업로드는 별도 승인 전 금지한다. 연구 실행별 로컬 경로를 분리하고 .env 비밀값과 로그를 제외한다. 공개용 파일은 합성 자료로 검토한다.

**P0 물리 좌표** · 동일 대상·프로토콜·구조물·시간순 검사를 로컬 가명 ID로 매핑한다. DICOM 방향 벡터 외적에 위치를 투영해 정렬하고 중복·간격 불균일·단위 누락 시 측정을 보류한다. LPS/RAS, xyz/zyx, 원점과 방향을 왕복 시험한다. 라벨은 최근접 보간한다. 원래 격자에서 구조물별 V(mL)=N×sx×sy×sz/1000을 적용하고 mm 단위와 직교성을 검사한다. affine 행렬식 절댓값과 교차 확인한다. 변화율은 100×(현재−기준)/기준으로 최초와 직전을 별도 계산한다. 기준 0·누락은 사유가 있는 미산출로 처리한다.

**P1 정합과 연구 흐름** · SimpleITK 강체 정합부터 시작한다. 비교용 변환과 원본 부피를 분리한다. 알려진 변환의 합성 팬텀으로 위치 오차, 겹침, 전후 유사도를 보고 품질 기준을 사전 결정한다. 기준 미달 시 비교 보류 표시를 유지한다.

- Research는 질문·가설·계획을 만들고 식별정보 없는 승인된 일반 검색어만 PubMed로 보낸다. PMID, 제목, 연도, 검색일, 근거 문장과 문서 버전을 로컬 저장하고 FAISS로 검색한다. 개인 영상·경로·자유 입력의 외부 전송은 차단한다.
- Imaging은 입력 해시·간격·변환·라벨별 수치·CSV/JSON·메시를 반환한다. Validation은 원본에서 수치와 변화율을 독립 재계산하고 정합 및 인용의 실재성과 주장 일치 여부를 구분한다.
- LangGraph 상태에 실행 ID, 입력·계획 버전, 근거, 검사 결과, 실패 코드, 수정 지시, 누적 재시도 수를 둔다. 인용 오류는 Research로, 수치·정합 오류는 Imaging으로 보낸다. 변경된 계획에 종속된 결과는 무효화한다. 전체 재시도 합계 최대 2회 후 실패도 Report로 보내 한계와 미산출 사유를 기록한다.
- Report는 Markdown/PDF, 그래프, 출처와 검증 내역을 작성한다. Streamlit은 Dashboard, MRI Viewer, 3D Viewer, Research Analysis, Validation & Report로 제한하고 데이터가 없으면 미실행으로 표시한다.

## 5. 단계별 계획과 완료 기준

1인 순작업 추정이다. 승인 대기, 외부 데이터 권한 확보, 공식 심사 일정은 제외한다.

| 단계 | 시간 | 산출물과 통과 조건 |
|---|---:|---|
| 0 현황 | 이번 조사 | 환경·기능·위험·실행 근거와 본 보고서 확인 후 사용자 승인 |
| 1 기존 경로 | 16~24h | 격리 환경, CUDA 또는 CPU 경로 명시. 합성 DICOM·NIfTI·방향·부피·메시·PDF 회귀, 시점 격리와 개인정보 점검. 결함 수정 범위 기록 |
| 2 연구 정의 | 6~10h | REQUIREMENTS, RESEARCH_PLAN, PROPOSAL_DRAFT, TEST_PLAN에 가설·대조군·판정 기준 고정. 공식 양식 확보 여부 명시 |
| 3 에이전트 | 28~44h | 네 모듈별 입력·출력 계약. 다중 시점 팬텀의 알려진 체적·변환, 기준 0 및 오류 반환 단위 시험 |
| 4 그래프 | 10~16h | ARCHITECTURE와 LangGraph 통합. 양쪽 복귀, 재실행 성공, 2회 소진 및 종료 시험 |
| 5 검색·보고 | 14~22h | PubMed·FAISS 연결, 인용 불일치·오프라인 처리, 한글 PDF·Markdown 및 CSV/JSON 대조 |
| 6 UI | 12~20h | 5개 화면에서 동일 실행 ID와 실제 결과 표시. 예시·오류·미실행 상태 분리 |
| 7 비교 | 16~28h | 동일 입력 반복 실측과 오류 주입, TEST_REPORT와 EVALUATION_REPORT. 미측정은 명시 |
| 8 제출 준비 | 8~12h | README, COST_REPORT, PRIVACY, DEVELOPMENT_LOG, 두 합성 전용 노트북, budget.yaml, .env.example, Dockerfile 점검. 재설치·비밀정보·공식 양식 대조 후 제출 별도 승인 |

**잔여 110~176시간**, 주 20시간 기준 약 6~9주. 개발 로그와 비용 원장은 Phase 1부터 누적한다. Windows에서 docs/architecture.md와 요구 파일 ARCHITECTURE.md가 충돌하므로 기존 문서를 보존하며 대소문자 변경 및 링크 갱신을 함께 계획한다.

## 6. 실험과 비용

가설은 C가 동일 입력의 오류 탐지와 복구를 개선하는지다. A는 기존 단일 시점 함수를 고정하고 mock 값은 배제한다. B는 동일 영상 함수와 단일 계획·실행 경로, C는 다중 에이전트·검색·검증이다. 공통 과제와 확장 과제를 분리하며 미지원은 별도 표시한다. 동일 팬텀·공개 허용 자료, 시드, 버전과 하드웨어를 고정한다. 정상 사례와 간격·축·정합·인용 오류 주입 사례를 구분해 각 3회 이상 반복할 계획이다.

- 성공 건수/시도 수, 벽시계 시간 중앙값, 참부피 대비 절대 및 상대 오차, 주입 오류 탐지율과 정상 오탐률, 재시도 성공/재시도 사례를 집계한다.
- 인용은 PMID·서지 일치율과 근거 문장 검토를 구분한다. 반복 수치 편차, 최대 GPU 할당량, 호출별 실제 과금도 기록한다. 정답 마스크가 있을 때만 Dice·IoU를 산출한다. 분모 0이나 미측정은 N/A다. A/B/C 실측은 아직 없다.
- Phase 0에서 유료 API·GPU 결제 실행 0건. 로컬 우선 추가 외부 지출 예상 0원, 구독·전력·인건비 및 실제 Codex 잔액은 미산정이다. 총한도 50,000원은 OpenAI 20,000원, RunPod 15,000원, Codex 추가 예비비 10,000원, 기타 5,000원이다. 무료 Colab·Kaggle에는 합성 또는 공개 허용 데이터만 사용한다. 로컬·무료 환경 한계 확인 후에도 유료 사용은 사전 승인과 잔여 한도 확인을 거친다.

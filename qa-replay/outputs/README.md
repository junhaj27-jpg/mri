# QA Replay MVP

ALFRED의 요구사항 기반 시나리오 생성을 검토·승인, 실행, 재시험 비교, 증빙 다운로드까지 확장한 로컬 QA 도구입니다. 화면과 문서는 한국어이며 API 키가 필요하지 않습니다.

## 빠른 시작

Python 3.12 이상, Node.js 22 이상 및 npm을 준비합니다. 아래 명령은 저장소 루트에서 실행합니다.

### 백엔드 (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

macOS/Linux에서는 `.venv/Scripts/python.exe` 대신 `.venv/bin/python`을 사용합니다.

첫 실행 시 루트의 `qa_replay.db`를 생성하고 예시 요구사항 5개를 자동 초기화합니다. 서버 재시작, 화면의 **예시 데이터 초기화**, `POST /api/seed`를 반복해도 기존 요구사항을 중복 생성하거나 실행 이력을 지우지 않습니다. 다른 DB를 쓰려면 서버 시작 전에 `DATABASE_URL`을 SQLite URL로 지정합니다.

### 프런트엔드 (다른 터미널)

```powershell
cd frontend
npm install
npm run dev
```

[개발 화면](http://127.0.0.1:5173)을 엽니다. Vite가 `/api` 요청을 8000번 백엔드로 전달하므로 별도 CORS 설정은 필요하지 않습니다. pnpm을 사용하는 경우 `pnpm install --frozen-lockfile`, `pnpm dev`도 사용할 수 있습니다.

### 빌드 및 테스트

```powershell
# 루트
.\.venv\Scripts\python.exe -m pytest -q

# frontend 폴더
npm run build
```

이 실행 환경처럼 Node의 하위 프로세스 실행이 `spawn EPERM`으로 제한되는 경우에는 `npm run build:portable`을 사용합니다. TypeScript 타입 검사 후 TypeScript 변환기와 Vite/Rollup으로 동일한 앱을 빌드합니다. 이 경로는 압축을 생략합니다. 실제 검증은 이 명령에 해당하는 타입 검사와 `node build-portable.mjs`로 완료했습니다.

빌드한 후 백엔드를 재시작하면 [통합 화면](http://127.0.0.1:8000)에서도 앱을 제공합니다. 빌드 디렉터리가 없으면 백엔드는 API만 제공합니다. [API 문서](http://127.0.0.1:8000/docs)에서 엔드포인트를 확인할 수 있습니다.

## 시연 순서

1. **REQ-002 · 같은 일련번호는 중복 등록할 수 없다**를 선택합니다.
2. **템플릿 초안 생성**을 누릅니다. 1단계는 장비 등록 201, 2단계는 같은 일련번호 등록 409를 기대합니다.
3. JSON 초안을 검토합니다. 수정했다면 **새 버전으로 저장**을 누릅니다. **검토 완료 · 승인**을 누릅니다.
4. 대상 **v1 · 중복 허용 결함**에서 **승인 버전 실행**을 누릅니다. 2단계의 기대값 409, 실제값 201과 FAIL을 확인합니다.
5. 결과 카드의 **동일 승인 버전으로 v2 재시험**을 누릅니다. 같은 revision ID로 실행되며 2단계 409와 PASS가 표시됩니다.
6. 첫 실행과 재시험 카드를 비교하고 각 카드에서 **JSON 증빙**, **CSV 증빙**을 다운로드합니다. CSV는 UTF-8 BOM을 포함합니다.

작업 폴더의 현재 DB에는 브라우저 시연에서 생성한 최초 실행 #1(v1 FAIL), 재시험 #2(v2 PASS)가 남아 있습니다. 새 환경의 빈 DB에서는 요구사항부터 자동 생성됩니다.

## 요구사항 및 시나리오

| ID | 요구사항 | 검증 |
| --- | --- | --- |
| REQ-001 | 장비 등록 성공 | 201, 장비명·일련번호 |
| REQ-002 | 일련번호 중복 차단 | 같은 실행에서 2회 등록, 두 번째 409 |
| REQ-003 | 필수값 누락 차단 | 422, 누락된 name 필드·오류 유형 |
| REQ-004 | 등록 장비 조회 | 등록 후 ID 1 조회, 200·저장 정보 |
| REQ-005 | 없는 장비 조회 | 404·오류 메시지 |

새 요구사항은 목록 아래에서 ID·제목·설명을 입력해 등록합니다. 기본 5개에만 생성 템플릿이 제공됩니다. 추가 요구사항은 JSON 초안을 직접 입력하고 저장할 수 있습니다. 템플릿이 없는 요구사항의 생성 요청은 화면에 명확한 오류를 표시합니다. LLM 연결은 이번 MVP에 포함하지 않았습니다.

```json
{
  "title": "없는 장비 조회",
  "steps": [
    {
      "action": "get",
      "input": {"device_id": 999},
      "expected_status": 404,
      "expected_json": {"detail": "장비를 찾을 수 없습니다"}
    }
  ]
}
```

허용 동작은 `register`와 `get`뿐입니다. `register.input`에는 `name`, `serial_number`, `get.input`에는 `device_id`를 사용합니다. 필수값 누락 테스트를 위해 입력은 일반 JSON 객체로 받습니다. 임의 URL이나 코드를 실행하는 동작은 없습니다. `expected_json`은 `detail.0.loc.1`처럼 객체·배열의 점 경로를 지원합니다. 필드 누락은 JSON null과 구분해 실패 처리합니다. Pydantic 스키마에 맞지 않는 초안과 JSON 문법 오류는 화면에 표시됩니다.

## 저장과 실행 방식

- `requirements.id → test_cases.requirement_id → revisions.case_id → runs.revision_id`를 외래키로 연결하고 SQLite 외래키 검증을 켭니다.
- 요구사항별 테스트 케이스 하나와 여러 시나리오 버전을 저장합니다. 초안 수정·재생성은 새 버전을 만들며, 기존 버전의 내용은 수정하지 않습니다. 승인 전 실행은 서버에서 409로 차단합니다.
- 실행은 당시 승인된 revision ID와 시나리오 전체를 증빙에 보존합니다. 재시험은 `original_run_id`를 저장하며, 다른 시나리오 버전의 실행을 원본으로 지정하면 서버가 거부합니다.
- 실행마다 새 메모리 SQLite DB와 장비 FastAPI 앱을 만들고 종료 시 폐기합니다. 서버 내부 TestClient로 실제 장비 API에 요청하므로 실행 간 장비가 섞이지 않습니다.
- `PASS`는 모든 비교 통과, `FAIL`은 상태 코드 또는 JSON 필드 불일치, `ERROR`는 실행 시스템 예외입니다. 각 비교의 단계·필드·기대값·실제값·판정과 시스템 오류를 별도로 저장합니다.
- `/demo/v1/docs`, `/demo/v2/docs`에는 수동 확인용 장비 API도 제공합니다. 수동 API 데이터는 서버 프로세스 동안 유지되며 QA 실행 DB와 분리됩니다.
- 증빙은 요구사항 ID, 테스트 케이스 ID·버전, revision ID, 실행 ID, 대상 버전, 원본 실행 ID, UTC ISO 실행 시각, 판정, 시나리오, 항목별 기대·실제값을 포함합니다. 화면은 시각을 브라우저 현지 시간으로 표시합니다.
- JSON은 구조화된 원본, CSV는 비교 항목별 행입니다. CSV는 UTF-8 BOM과 수식 시작 문자 이스케이프를 적용합니다.

## 주요 API

| 메서드 | 경로 | 기능 |
| --- | --- | --- |
| GET / POST | `/api/requirements` | 목록 / 등록 |
| GET | `/api/requirements/{id}` | 연결된 케이스·모든 버전·실행 이력 |
| POST | `/api/requirements/{id}/generate` | 템플릿 초안 생성 |
| POST | `/api/requirements/{id}/revisions` | 새 버전 저장 |
| POST | `/api/revisions/{id}/approve` | 승인 |
| POST | `/api/revisions/{id}/runs` | 실행 (`target`, 선택적 `original_run_id`) |
| GET | `/api/runs/{id}` | 증빙 조회 |
| GET | `/api/runs/{id}/export?format=json` | JSON 다운로드 |
| GET | `/api/runs/{id}/export?format=csv` | BOM CSV 다운로드 |
| POST | `/api/seed` | 예시 요구사항 반복 초기화 |

## 구조와 검증 범위

`backend/main.py`: DB 모델·스키마·장비 API·실행기·증빙 API, `frontend/src`: React 한국어 화면, `tests/test_replay.py`: 회귀 테스트입니다. 인증과 다중 사용자 동시 승인, 외부 장비 연동, LLM 생성은 범위 밖이며 로컬 단일 사용자 시연용입니다.

pytest 11개로 승인 전 실행 차단, v1 FAIL/v2 PASS, 실행 간 데이터 격리, 수정 후 과거 실행 보존, 다른 버전 재시험 거부, 증빙 필드와 BOM CSV, 5개 예시, 스키마·허용 목록, 시스템 오류, 누락 필드 비교를 검증했습니다. 브라우저에서 생성→승인→v1→v2→비교까지 확인했습니다. 브라우저 다운로드 완료 이벤트는 자동화 도구 응답 중단으로 끝까지 확인하지 못했으며, 다운로드 API의 내용·파일 형식은 테스트와 저장 파일로 확인했습니다.

# QA Replay · 실행 증빙과 릴리스 조치 관리

MRI 저장소 안의 독립 QA 데모입니다. 아래 명령은 `qa-replay/` 폴더에서 실행하며 MRI 앱과 DB·의존성을 공유하지 않습니다.

ALFRED의 요구사항 기반 시나리오 생성을 검토·승인, 실행, 재시험 비교, 증빙 다운로드까지 확장한 로컬 QA 도구입니다. 화면과 문서는 한국어이며 API 키가 필요하지 않습니다.

**요구사항 → 실패 실행 → 조치 티켓 → 동일 승인 버전 재시험 → 후속 릴리스 전체 회귀 → 검토 결정**을 추적합니다. 기존 단건 실행·재시험·다운로드를 공유하며, 원본 실패 판정과 과거 결정을 덮어쓰지 않습니다. [구현·검증 근거와 상세 API](docs/release-actions.md), [실제 HTTP 시연 결과](outputs/release-actions/http-result.json), [v2 승인 JSON](outputs/release-actions/v2-approved.json), [CSV 증빙](outputs/release-actions/v2-approved.csv)을 확인하세요.

## 요구사항 버전·변경 영향 분석

**고정 요구사항 ID → 불변 요구사항 버전 → 시나리오별 재검토 → 버전이 고정된 릴리스 계획 → 새 실행과 증빙**을 연결했습니다. [설계·API·검증 상세](docs/requirement-versions.md), [실제 HTTP 결과](outputs/requirement-versions/http-result.json), [변경 전 릴리스](outputs/requirement-versions/previous-release-unchanged.json), [새 버전 검증 JSON](outputs/requirement-versions/v3-verified.json), [CSV](outputs/requirement-versions/v3-verified.csv)를 확인하세요.

### 변경 등록부터 재검토·재검증까지

1. REQ-002의 템플릿을 생성·승인합니다. 버전·변경 영향 화면의 **버전·변경 영향 새로고침**을 누릅니다. 릴리스 화면에서 현재 요구사항 버전을 선택해 대상 `v2`의 변경 전 계획을 확정·실행하면 기존 409 검증이 통과합니다.
2. **요구사항 새 버전 등록**에서 제목·본문을 `중복 일련번호 등록 시 409와 오류 코드 DUPLICATE_SERIAL 반환`으로 바꾸고 변경 사유를 입력합니다. 변경 전후 제목·본문을 비교하고 기존 시나리오의 **재검토 필요** 상태를 확인합니다.
3. 릴리스 화면에서 **현재 요구사항 목록 새로고침** 후 새 버전을 선택하고 **검증 범위·보류 사유 확인**을 누릅니다. 재검토가 남거나 승인된 연결이 없으면 **검증 보류**이며 서버가 계획 확정을 409로 차단합니다. 이전 PASS를 가져오지 않습니다.
4. 버전 화면의 **시나리오 검토·수정**에서 기존 JSON을 복사해 두 번째 단계의 `expected_status: 409`를 유지하고 `expected_json`에 `"code": "DUPLICATE_SERIAL"`을 추가합니다. **시나리오 새 버전 저장 → 선택 초안 승인**을 누릅니다. 편집 중인 JSON은 먼저 새 버전으로 저장해야 합니다.
5. 재검토 패널의 데모 사용자를 `reviewer`로 전환하고 **시나리오 수정**, 새 revision, 사유를 선택해 **요구사항·시나리오 연결 재검토 승인**을 누릅니다. 기존 시나리오가 충분하다고 판단하는 경우에는 원본 승인 revision과 **기존 시나리오 재사용**을 선택할 수 있습니다. 두 경우 모두 명시적 승인 기록이 남습니다. 여러 독립 시나리오가 있으면 각각 검토해야 합니다.
6. 현재 요구사항 목록을 다시 읽고 새 계획을 확정합니다. 기존 v2 데모에는 오류 코드가 없으므로 실행이 **FAIL**입니다. 누락된 `code`의 기대값·실제값을 확인합니다.
7. 필요하면 이 실패에서 기존 조치 티켓을 생성합니다. 수정 내용을 등록한 뒤 대상 `v3`에서 동일 요구사항·시나리오 버전으로 재시험해 완료합니다. 후속 대상 `v3`을 선택해 **동일 계획 후속 릴리스 복제** 후 전체 회귀를 별도로 실행하면 **PASS**가 됩니다. 관련 티켓이 있다면 종결 후 검토자가 릴리스를 승인할 수 있습니다.
8. 이전 릴리스를 선택해 변경 전 요구사항 스냅샷·시나리오·실행을 확인합니다. 새 JSON/CSV에는 요구사항 버전 ID, 시나리오 버전 ID, 재검토 결정 ID, 실행 ID가 포함됩니다. 근거 없는 과거 실행/계획은 **버전 정보 없음**으로 표시합니다.

실행 대상의 `v2/v3`과 요구사항의 `v1/v2`는 서로 다른 버전 체계입니다. 재사용 승인은 검토자의 판단이며 자연어 요구사항의 의미적 충족을 자동 증명하지 않습니다. 상태 코드만 확인하는 시나리오를 재사용했다고 오류 코드까지 검증한 것으로 해석하지 않습니다.

### 독립된 실제 HTTP 시연

```powershell
# 루트에서, 기존 파일이 아닌 새 DB 경로 사용
New-Item -ItemType Directory -Force work | Out-Null
$env:DATABASE_URL='sqlite:///./work/new-requirement-demo.db'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8003
# 다른 터미널, 루트에서
.\.venv\Scripts\python.exe tools/requirement_version_demo.py --url http://127.0.0.1:8003
```

[요구사항 변경 화면](http://127.0.0.1:8003/#requirement-versions) · [릴리스 화면](http://127.0.0.1:8003/#releases). 통합 화면은 아래 프런트 빌드 후 제공됩니다. 이번 검증은 **pytest 29개 통과**, TypeScript 검사·portable 빌드 성공, 실제 HTTP에서 오류 코드 없는 v2 FAIL → 코드가 있는 v3 PASS와 이전 릴리스 JSON 불변까지 확인했습니다. 화면 클릭은 브라우저 도구 초기화 오류로 미검증입니다.

## DB 업그레이드와 보존

기존 DB를 지우지 마세요. 서버를 종료한 뒤 프로젝트 루트에서 다음 명령을 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m backend.migrate
# 다른 SQLite 파일을 지정하는 경우
.\.venv\Scripts\python.exe -m backend.migrate --database-url sqlite:///./work/my-demo.db
```

기존 파일은 SQLite backup API로 `*.db.backup-시각`에 복사한 뒤 신규 테이블만 생성하고 `schema_migrations`에 버전 1·2를 기록합니다. 002는 요구사항 최초 버전을 이관 시점 스냅샷으로 추가하며, 기존 케이스·시나리오·실행·계획의 행은 바꾸지 않습니다. 과거 실행의 요구사항 버전은 추정하지 않습니다. [001 마이그레이션 SQL](backend/migrations/001_release_actions.sql)과 [002 추가 마이그레이션](backend/migrations/v002_requirement_versions.py)을 제공하며, CLI의 백업 및 무결성 확인 경로를 권장합니다. 앱 시작 시에도 같은 멱등 업그레이드를 적용합니다. 기존 앱의 예시 요구사항 seed는 계속 동작하며 기존 실행을 지우지 않습니다. DB·백업·시연 DB는 커밋하지 않습니다.

## v1 실패부터 v2 승인까지

화면의 **릴리스·조치·검토** 메뉴를 사용합니다. 작업자가 기존 데이터를 보존하며 직접 재현할 수 있는 절차입니다.

1. 각 예시 요구사항에서 템플릿을 생성하고 승인합니다. 특히 REQ-002의 두 번째 등록 기대값이 **409**인지 확인합니다.
2. `새 릴리스의 확정 계획 만들기`를 펼쳐 **현재 요구사항 목록 새로고침**을 누릅니다. 승인 시나리오가 연결된 현재 요구사항 버전을 선택하고 이름 `릴리스 v1`, 대상 `v1`로 계획을 확정합니다.
3. **확정 계획 전체 회귀 실행**을 누릅니다. REQ-002에서 기대 409 / 실제 201 FAIL을 확인하고 **실패 실행 조치 티켓 열기**를 누릅니다.
4. 제목·담당자·기한·우선순위를 입력해 티켓을 생성합니다. 동일 실패의 생성 요청을 반복하면 기존 티켓을 반환하며 DB 고유 제약으로 중복을 막습니다.
5. 담당자를 변경하고 수정 내용과 선택 PR/커밋 참조를 저장합니다. **조치 시작 → 재시험 대기로 전환**을 누릅니다. 수정 내용이 없거나 상태를 건너뛰면 서버가 거절합니다.
6. 대상 `v2`에서 **동일 승인 버전 재시험**을 실행합니다. 원본 실행과 같은 revision ID, 두 번째 등록 실제 409, PASS를 확인합니다. 실패/ERROR는 전체 재시험 이력에 남고 대기 상태를 유지합니다. **최근 통과 재시험으로 완료**를 누릅니다.
7. 후속 대상 `v2`를 선택해 **동일 계획 후속 릴리스 복제** 후 전체 회귀를 별도로 실행합니다. 원본 v1 FAIL은 보존되고 v2는 5건 PASS가 됩니다. 티켓을 닫기 전에도 복제·회귀는 가능하지만 승인은 차단됩니다.
8. **데모 사용자**를 `reviewer`로 바꾸고 사유를 입력해 승인/보류를 기록합니다. 승인은 최신 전체 회귀 PASS 및 해당 릴리스와 원본 계보의 미완료 티켓 0개일 때만 가능합니다. 데모 사용자 전환은 운영 인증이 아닙니다.
9. 릴리스 JSON/CSV를 내려받아 티켓 ID·원본/재시험 실행 ID·상태·검토 ID를 확인합니다. 재실행하면 현재 결정은 미검토가 되고 새 결정을 기록할 수 있으며 과거 기록은 남습니다.

### 격리된 DB의 실제 HTTP 시연

기본 DB 대신 **빈 파일 경로**를 사용합니다. 이미 릴리스가 있는 DB에서 스크립트는 중단합니다. 이 작업의 서버는 8000번의 기존 프로젝트와 충돌하지 않도록 8002번에서 실행했습니다.

```powershell
$env:DATABASE_URL='sqlite:///./work/new-release-demo.db'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8002
# 다른 터미널, 루트에서
.\.venv\Scripts\python.exe tools/release_demo.py --url http://127.0.0.1:8002
```

[통합 화면](http://127.0.0.1:8002/#releases), [API 문서](http://127.0.0.1:8002/docs). 시연 스크립트는 가상 장비만 사용하며 `outputs/release-actions/`에 결과를 저장합니다. 이전 조치 관리 확장 당시 pytest **20개 통과**, TypeScript 검사·portable 빌드 성공, 실제 HTTP로 v1 실패→티켓 #1→v2 재시험 #6→후속 전체 회귀·승인 및 CSV BOM을 확인했습니다. 브라우저 도구 초기화와 headless Chrome 실행은 환경 오류로 막혔으므로 이번 화면 클릭·브라우저 다운로드 완료는 미검증입니다. [상세 한계와 실행 명령](docs/release-actions.md)을 참고하세요.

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

`backend/models.py`: 기존 DB 모델, `backend/main.py`: 스키마·장비 API·공유 실행기·단건 증빙, `backend/workflow.py`: 릴리스·조치·검토 모델/API, `backend/migrate.py`: 업그레이드, `frontend/src`: React 한국어 화면입니다. `tests/test_replay.py`는 기존 단건 회귀, `tests/test_release_actions.py`는 신규 연결 흐름과 동시 생성·DB 보존을 검증합니다. 운영 인증·외부 장비 연동·LLM 생성은 범위 밖이며 로컬 데모입니다.

기존 MVP 당시에는 pytest 11개로 승인 전 실행 차단, v1 FAIL/v2 PASS, 실행 간 데이터 격리, 수정 후 과거 실행 보존, 다른 버전 재시험 거부, 증빙 필드와 BOM CSV, 5개 예시, 스키마·허용 목록, 시스템 오류, 누락 필드 비교를 검증했습니다. 당시 브라우저에서 생성→승인→v1→v2→비교를 확인했으며 다운로드 완료 이벤트는 확인하지 못했습니다. 이전 조치 확장은 20개, 이번 요구사항 버전 확장은 29개 테스트 및 각각의 실제 HTTP 결과로 구분합니다.

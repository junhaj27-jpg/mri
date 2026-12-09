# 요구사항 버전 관리와 변경 영향 분석

## 구현과 기존 경로 재사용

기존 README, DB 모델, 버전 001 마이그레이션, 시나리오 승인, 확정 계획, 조치 티켓과 테스트를 확인했습니다. 작업 전 기존 pytest 20개가 통과했습니다. 작업 폴더에는 `.git`이 없어 Git 상태 조회는 불가능했고, 기존 파일과 DB를 `work/pre-versioning-backup/`에 보존한 후 수정했습니다. 커밋·푸시·외부 배포는 하지 않았습니다.

| 기능 | 구현 | 확인 방법 |
|---|---|---|
| 고정 요구사항 ID와 불변 버전 | [versioning.py](../backend/versioning.py)의 `RequirementVersion`, `VersionInput` | 제목·본문·변경 사유·수행자·시각, 직전 버전 ID 충돌 검사 |
| 여러 독립 시나리오 | `ScenarioTrack`, `DraftContext` + 기존 `Revision` | 한 요구사항에서 시나리오 2개 각각 재검토, 일부만 승인한 범위 거절 |
| 변경 영향과 재검토 | `ChangeImpact`, `ChangeReview`, `ScenarioLink` | 변경 전후 비교, 원본 승인 시나리오·최근 실행·조치 티켓 표시 |
| 초안 저장·승인 재사용 | [main.py](../backend/main.py)의 기존 `save`/`approve` | 수정 초안 승인 전 적용 연결 차단; 일반 초안 승인만으로 재검토를 대체하지 않음 |
| 검증 보류와 계획 고정 | [workflow.py](../backend/workflow.py), `readiness`, `PlanItem` | 재검토 잔여·승인 연결 부재·이전 버전 선택 시 보류 사유와 409 |
| 버전별 실행·종결·검토 | 기존 `persist_run`/`execute`, 티켓 재시험·검토 API | 원본 재시험의 요구사항 버전 유지, 계획과 다른 버전의 PASS로 릴리스 승인 불가 |
| DB 업그레이드 | [002 마이그레이션](../backend/migrations/v002_requirement_versions.py), [기존 CLI](../backend/migrate.py) | 기존 행 불변·최초 버전 생성·멱등 적용·외래키/무결성 확인 |
| 버전 비교·결정 화면 | [RequirementVersions.tsx](../frontend/src/RequirementVersions.tsx), [릴리스 화면](../frontend/src/ReleaseWorkspace.tsx) | TypeScript 검사·portable 빌드 통과; 이번 브라우저 클릭은 미검증 |
| 회귀 검증 | [새 pytest](../tests/test_requirement_versions.py), [기존 실행 테스트](../tests/test_replay.py), [조치 테스트](../tests/test_release_actions.py) | 전체 29개 통과 |

기존 `TestCase`의 요구사항당 1개 제약을 삭제하거나 DB를 재구축하지 않았습니다. 그 컨테이너 안에 별도의 `ScenarioTrack`을 추가해 독립 시나리오 ID를 관리합니다. 각 시나리오에는 여러 기존 `Revision`이 연결되며 새 버전 번호는 기존 케이스의 순번을 그대로 사용합니다. API의 `scenario_id`는 독립 시나리오 ID, `scenario_version_id`는 기존 `revision_id`의 별칭입니다.

## 버전과 승인 규칙

- 요구사항 변경은 기존 ID를 유지한 채 새 `RequirementVersion`을 추가합니다. 기존 `Requirement.title/description`은 현재 값 조회를 위한 호환 필드로만 갱신합니다. 버전별 제목·본문·사유는 수정하지 않습니다.
- `previous_version_id`가 최신 버전과 다르면 409입니다. 동시 요청 4건 중 1건만 새 버전을 만들고 나머지는 충돌로 거절됐습니다.
- 직전 요구사항 버전에 연결된 독립 시나리오마다 변경 영향 항목을 생성합니다. 미완료 재검토 상태에서 다시 변경해도 원본 시나리오 연결을 이어받아 누락하지 않습니다.
- `기존 시나리오 재사용`은 영향 항목의 원본 승인 revision을 명시적으로 선택합니다. `시나리오 수정`은 새 요구사항 버전에서 저장한 **새 revision**을 승인한 뒤 선택합니다. 두 경우 모두 검토자 데모 역할, 사유와 명시적 적용 연결 승인이 필요합니다.
- 최초 요구사항 v1의 일반 시나리오 승인은 기존 API 동작과 함께 최초 연결을 기록합니다. 이후 요구사항 버전에서는 일반 시나리오 승인과 요구사항 적용 재검토를 분리합니다.
- 재검토 결정은 수행자·사유·시각·요구사항 버전·시나리오 버전을 저장합니다. 후속 수정의 재검토는 새 결정을 추가하며 과거 결정과 연결을 덮어쓰지 않습니다. 동일한 승인 연결의 반복 등록은 409입니다.
- 재사용 승인 여부는 검토자의 의미적 판단입니다. 시스템이 자연어 요구사항과 시나리오의 충분성을 자동으로 증명하지는 않습니다. 상태 코드만 확인하는 시나리오를 재사용하면 오류 코드까지 확인한 것으로 해석하면 안 됩니다. 테스트에서도 이 한계를 명시했습니다.

기존 인증은 없으며 `X-Demo-User: reviewer`는 **데모용 역할 선택**입니다. 화면에서도 운영 인증 아님을 표시합니다. 서버 역할 검사를 구현했지만 로그인·신원 인증·운영 권한 체계를 구현했다고 주장하지 않습니다.

## 보류와 확정 계획

`POST /api/releases/preflight`에서 현재 요구사항 버전의 검토 상태·승인 연결을 확인합니다. 재검토가 남았거나 독립 시나리오 하나라도 승인 연결이 없으면 `verdict: "검증 보류"`와 사유를 반환합니다. 이 상태에서 계획 확정 요청은 409이며 **불완전한 확정 계획을 저장하지 않습니다**.

검토가 끝나면 현재 요구사항 버전에 승인된 각 시나리오를 포함해 계획을 확정합니다. `PlanItem`에는 요구사항 버전 ID·제목/본문 스냅샷, 시나리오 버전 ID, 적용 연결 ID, 재검토 결정 ID를 저장합니다. 이전 방식의 `revision_ids` 요청도 현재 요구사항의 승인 범위와 정확히 일치해야 하므로 재검토 우회가 불가능합니다. 과거 요구사항 버전을 새 계획에 선택하는 것도 차단합니다.

확정 후 요구사항 또는 승인 시나리오가 바뀌어도 기존 계획을 최신 값으로 바꾸지 않습니다. 기존 계획 재실행과 같은 요구사항 범위의 복제는 원래 revision/연결/결정 ID를 사용합니다. 요구사항 버전이 바뀐 후 원본 계획을 복제해 새 버전 검증인 것처럼 사용하는 것은 차단하며, 현재 버전으로 새 계획을 확정해야 합니다.

새 계획의 결과는 `NOT_RUN`에서 시작합니다. 과거 PASS를 복사하지 않고 새 batch와 새 run을 생성합니다. 릴리스 승인 시에도 각 run의 요구사항 버전·시나리오 버전·적용 연결·재검토 결정이 해당 계획 항목과 일치하는지 확인합니다. 기존 전체 회귀 PASS 및 계보의 미완료 조치 0개 규칙도 유지합니다.

기존 조치 티켓은 계속 원본과 동일한 시나리오 및 **동일한 요구사항 버전**으로 재시험합니다. 요구사항이 나중에 바뀌어도 과거 티켓의 통과를 새 버전의 검증으로 집계하지 않습니다. 새 요구사항 시나리오의 실패에서도 티켓을 만들고 v3 재시험→종결→후속 전체 회귀·승인 흐름을 재사용했습니다.

## 업그레이드와 과거 버전 정보

```powershell
# 실행 중인 해당 DB의 서버를 종료하고 QA Replay 루트에서
.\.venv\Scripts\python.exe -m backend.migrate
# 별도 파일의 업그레이드
.\.venv\Scripts\python.exe -m backend.migrate --database-url sqlite:///./work/existing.db
```

CLI가 SQLite backup API로 원본 백업을 만든 뒤 001과 002를 적용합니다. 002는 테이블을 추가하고 기존 요구사항의 최초 버전을 이관 시점 스냅샷으로 생성합니다. 이관 당시 최신 승인 시나리오를 현재 기준 연결로 기록하지만 **과거 승인·실행 당시 요구사항의 버전을 증명한 것은 아닙니다**. 이 근거와 시각을 이관 사유에 남깁니다.

기존 `runs.evidence`와 `release_plans.revision_ids`는 수정하지 않습니다. 버전 근거가 없는 기존 실행·계획에는 요구사항 버전 ID/스냅샷을 `null`로 제공하고 `버전 정보 없음`을 표시합니다. 임의로 최초 버전을 배정하지 않습니다. 과거 버전이 없는 계획을 새 계획으로 복제하지 않고 현재 요구사항으로 다시 확정하도록 안내합니다.

실제 기존 조치 관리 데모 DB의 복사본 `work/legacy-actions-upgrade-proof.db`를 CLI로 업그레이드했습니다. 기존 요구사항·시나리오·실행·릴리스·티켓·감사/검토의 행을 비교하고 무결성을 검사한 결과는 [마이그레이션 증빙](../outputs/requirement-versions/migration-result.json)에 저장했습니다. 기존 사용자 DB와 작업 전 복사본도 변경 전 행이 같은지 확인했습니다. 백업과 DB는 Git 대상에서 제외합니다.

## 실제 HTTP 시연 결과

[재현 스크립트](../tools/requirement_version_demo.py)는 빈 릴리스 DB에서 실행하며 기존 데이터가 있으면 중단합니다.

```powershell
# QA Replay 루트, 새 데모 DB와 별도 포트 사용
$env:DATABASE_URL='sqlite:///./work/new-requirement-demo.db'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8003
# 다른 터미널
.\.venv\Scripts\python.exe tools/requirement_version_demo.py --url http://127.0.0.1:8003
```

| 확인 | 실제 값 |
|---|---|
| 변경 전 요구사항 | REQ-002 v1, 요구사항 버전 ID #2 / 시나리오 #1 / 실행 #1 PASS |
| 변경 후 요구사항 | v2, 버전 ID #6: 409와 `DUPLICATE_SERIAL` 반환 |
| 변경 영향 | 시나리오 재검토 필요, 계획 보류 및 우회 요청 409 |
| 초안 승인 전 재검토 | 409 |
| 일반 초안 승인만 한 상태 | 계획 확정 409 |
| 명시적 재검토 | 결정 #1, 시나리오 수정 revision #2, 검토자·사유·시각 저장 |
| v2 데모 실행 | 실행 #2 FAIL, `code` 기대 `DUPLICATE_SERIAL` / 실제 필드 없음 |
| 기존 조치 흐름 재사용 | 티켓 #1 → 같은 요구사항/시나리오의 v3 재시험 #3 PASS → 완료 |
| v3 후속 전체 회귀 | 릴리스 #3 / 실행 #4 PASS, `code` 값 일치, 릴리스 승인 #1 |
| 이전 릴리스 | 변경 전 스냅샷과 실행 결과를 포함한 전체 JSON 불변 |
| 다운로드 | JSON/UTF-8 BOM CSV, 요구사항/시나리오/재검토/실행 ID 일치 |

증빙: [HTTP 요청 기록](../outputs/requirement-versions/http-result.json), [재검토 전 영향](../outputs/requirement-versions/impact-before-review.json), [재검토 후 영향](../outputs/requirement-versions/impact-after-review.json), [이전 릴리스](../outputs/requirement-versions/previous-release-unchanged.json), [오류 코드 누락 실패](../outputs/requirement-versions/v2-code-missing.json), [v3 JSON](../outputs/requirement-versions/v3-verified.json), [v3 CSV](../outputs/requirement-versions/v3-verified.csv).

## API와 증빙 필드

| API | 기능 |
|---|---|
| GET/POST `/api/requirements/{id}/versions` | 버전 목록·직전 비교 / 변경 등록 |
| GET `/api/requirements/{id}/change-impacts` | 시나리오별 영향·검토 이력·최근 실행·티켓·보류 사유 |
| POST `/api/requirements/{id}/scenarios` | 독립 시나리오 추가 |
| 기존 POST `.../generate?scenario_id=...`, `.../revisions?scenario_id=...` | 지정 시나리오의 초안 생성·새 버전 저장 |
| 기존 POST `/api/revisions/{id}/approve` | 저장된 시나리오 초안 승인 |
| POST `/api/requirements/{id}/versions/{version_id}/reviews` | 재사용/수정 판단과 적용 연결 승인 |
| POST `/api/releases/preflight` | 선택한 현재 요구사항의 범위·검증 보류 사유 |
| 기존 POST `/api/releases` | `requirement_version_ids` 선택 확정; 기존 `revision_ids`도 검증 후 지원 |

단건·릴리스 JSON과 CSV에는 기존 필드를 유지하고 `requirement_version_id`, `requirement_version_label`, `requirement_snapshot`, `scenario_version_id`, `scenario_id`, `scenario_link_id`, `change_review_id`를 추가했습니다. `run_id`와 기존 `revision_id`도 유지합니다. CSV는 기존 열 순서를 유지하고 새 열을 뒤에 추가하며 UTF-8 BOM·수식 시작 문자 이스케이프를 유지합니다.

## 테스트·빌드와 확인하지 못한 범위

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
cd frontend
node node_modules/typescript/bin/tsc -b
node build-portable.mjs
```

기존 20개와 신규 9개, 전체 **29개 테스트가 통과**했습니다. v3를 새로 지원하므로 기존 허용 목록 테스트의 미지원 대상은 v4로 갱신했고, 마이그레이션 버전 기대값은 001+002로 갱신했습니다. 나머지 기존 단건·티켓·릴리스 검증을 유지했습니다. 신규 검증은 변경/비교, 재사용·수정, 승인 전 차단, 다중 시나리오 일부 검토 차단, 연속/동시 변경, 과거 계획·실행 보존, 요구사항 버전이 다른 PASS의 승인 차단, 티켓 연결, 기존 DB 업그레이드를 포함합니다.

TypeScript와 기존 portable 프런트 빌드가 성공했습니다. 표준 Vite 빌드는 esbuild `spawn EPERM`으로 실패했습니다. 이번 브라우저 초기화도 `failed to write kernel assets: 지정된 경로를 찾을 수 없습니다. (os error 3)`로 실패해 화면 클릭·레이아웃·브라우저 다운로드는 미검증입니다. 실제 로컬 HTTP 시연과 다운로드 본문 검증은 별도로 완료했습니다. 브라우저 검증에 성공했다고 기록하지 않습니다.

## 백엔드 자기소개서 문장

QA Replay에 요구사항의 불변 버전과 변경 영향 분석을 구현하고, 시나리오별 재검토 결정부터 확정 계획·실행 증빙까지 연결했습니다. 변경 전 통과 결과가 새 요구사항의 검증으로 집계되지 않도록 승인 연결과 버전 일치를 서버에서 검사했으며, 기존 DB 보존과 동시 변경 충돌을 포함한 pytest 29개 및 실제 HTTP 시연으로 검증했습니다. 오류 코드가 누락된 데모의 실패와 수정 버전의 통과를 재현하고, 과거 릴리스 기록을 보존한 상태에서 기존 조치·재시험·승인 흐름을 재사용했습니다.

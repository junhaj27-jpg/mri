# 실패 조치와 릴리스 검토 (2026-12-09)

## 기존 기능 확인과 이번 구현

최초 구현 위치는 기존 `qa-replay-mvp-db-alfred-qa` 폴더이며, 사용자 지시에 따라 MRI 저장소의 `qa-replay/`에 추가했습니다. 이 폴더와 상위 경로에 Git 저장소가 없어 `git status --short`, `git remote -v`, `git branch --show-current`는 `not a git repository`로 끝났습니다. 해당 문단의 Git 상태는 최초 구현 시점의 기록입니다. 기존 README, DB·실행기·결과 화면, pytest를 확인했으며 별도 저장소 지침은 발견되지 않았습니다.

기존 코드에는 단건 실행, 승인 버전 고정, 원본 실행 연결 재시험, JSON/UTF-8 BOM CSV 다운로드가 있었고 기존 테스트 11개가 통과했습니다. 릴리스·계획·일괄 실행 API와 화면 및 마이그레이션은 없었습니다. 이번에는 그 선행 기능을 필요한 범위까지 추가하고 같은 `persist_run`/`execute` 실행기를 공유했습니다. 기존 단건 API·필드·CSV 인코딩은 유지했습니다.

## 구현 근거

| 기능 | 코드 | 검증 |
|---|---|---|
| 확정 계획·일괄 회귀·계보 복제 | [workflow.py](../backend/workflow.py), [공유 실행기](../backend/main.py) | 5개 승인 시나리오 전체 실행, v1 FAIL·v2 PASS |
| 중복 없는 티켓 | `action_tickets.original_run_id UNIQUE`, SQLite `BEGIN IMMEDIATE` | 동시 요청 12건 → 티켓 1개, DB 직접 중복 INSERT 거절 |
| 상태·필수값·감사 이력 | `TicketEdit`, `action_events` | 누락 수정 내용 422, 상태 건너뛰기 409, 수행자·UTC 시각·before/after 저장 |
| 동일 승인 버전 재시험·종결 | `valid_retest`, `action_retests` | 다른 케이스/버전·미연결 실행·동일 대상·실패/오류 거절 |
| 릴리스 승인과 과거 결정 보존 | `release_reviews`, `review` | 원본·상위 계보 미완료 조치 차단, 최신 완료 일괄 실행만 결정, 보류·재실행·후속 승인 보존 |
| 연결 화면 | [ReleaseWorkspace.tsx](../frontend/src/ReleaseWorkspace.tsx) | 타입 검사·프런트 빌드 통과, 브라우저 시연 미검증 |
| 비파괴 DB 업그레이드 | [migrate.py](../backend/migrate.py), [001 SQL](../backend/migrations/001_release_actions.sql) | ORM/SQL 각각 2회 적용 후 기존 행·무결성 보존 |
| 증빙 확장 | `/api/releases/{id}/export` | 원본·재시험·티켓·검토 ID, CSV BOM 및 수식 문자 이스케이프 |

상태는 `등록 → 조치 중 → 재시험 대기 → 완료`입니다. `재시험 대기 → 조치 중`도 추가 수정에 사용합니다. 완료 티켓은 편집·재시험을 차단합니다. 수정 내용이 있어야 재시험 대기로 이동하며, 티켓에 연결된 **가장 최근 재시험**이 동일 원본·케이스·시나리오·승인 버전을 사용하고 새 대상 버전에서 통과해야 완료할 수 있습니다. 실패/ERROR는 기록하고 대기 상태를 유지합니다. 커밋/PR은 사용자 입력 참조이며 실제 Git 기여를 증명하거나 검증하지 않습니다.

확정 계획은 케이스당 승인 버전 하나를 선택해 생성하며 API로 수정할 수 없습니다. 후속 릴리스는 `/clone`으로 계획의 revision ID를 그대로 복제하고 `parent_id`를 기록합니다. 승인은 현재 릴리스의 최신 완료 일괄 실행에 계획 전체가 포함돼 모두 PASS이며 **현재 릴리스와 모든 원본 계보**에 미완료 티켓이 없을 때만 허용합니다. 티켓 재시험이 통과해도 원본 릴리스 판정을 고치지 않습니다. 새 일괄 실행에는 새 검토 결정이 필요하고 기존 결정은 해당 plan/batch ID에 남습니다.

## 인증 범위

기존 인증은 없었습니다. 화면의 `engineer`/`reviewer`는 `X-Demo-User` 헤더로 전환하는 데모 역할입니다. 서버도 검토자 역할과 알 수 없는 사용자 값을 검사하지만 헤더를 사용자가 지정할 수 있으므로 **로그인·신원 인증·운영 RBAC를 구현한 것이 아닙니다**. 결정에는 서버가 읽은 데모 수행자, 시각, 사유, 확정 계획 ID, 참조 batch ID를 저장합니다. 운영 적용에는 인증된 사용자 연결과 접근 제어가 필요합니다.

## 실제 실행 결과

실제 로컬 uvicorn HTTP로 [release_demo.py](../tools/release_demo.py)를 실행했습니다. 기존 사용자 DB 대신 `work/release-browser-demo.db`를 사용했습니다.

| 단계 | 확인한 값 |
|---|---|
| v1 릴리스 | #1 / 계획 #1 / 일괄 실행 #1, 5건 중 REQ-002 FAIL |
| 원본 실패 | 실행 #2, 2단계 HTTP 기대 409 / 실제 201 |
| 조치 티켓 | #1, 같은 실패 실행 2회 요청 모두 #1 반환 |
| 담당자·수정 내용 | A → B 변경, 중복 검사 후 409 반환, 데모 PR 참조 |
| v2 재시험 | 실행 #6, 동일 revision #2 / 원본 #2 / PASS |
| v2 전체 회귀 | 릴리스 #2 / 계획 #2, 5건 모두 PASS |
| 조치 종결 전 승인 | 409; 담당자 역할 승인 요청은 403 |
| 검토 이력 | 보류 #1 → 승인 #2 → 재실행 후 새 승인 #3 모두 보존 |
| 원본 보존 | v1 FAIL과 원본 실행 JSON 불변 |
| 다운로드 | JSON/CSV HTTP 200, CSV UTF-8 BOM 확인 |

증빙: [HTTP 요청·결과](../outputs/release-actions/http-result.json), [v1 실패](../outputs/release-actions/v1-failed.json), [v2 승인](../outputs/release-actions/v2-approved.json), [연결 ID 포함 CSV](../outputs/release-actions/v2-approved.csv).

전체 pytest는 **20개 통과**입니다. 기존 11개와 새 9개(매개변수 포함)로, 테스트의 FAIL/ERROR 유도는 패치로 실행기 반환을 제어한 회귀 테스트이며 실제 장비 연결 장애를 발생시켰다는 뜻이 아닙니다. 전체 회귀 HTTP 시연은 패치 없이 실제 로컬 장비 데모 API를 사용했습니다. 초기 이전 DB 보존 테스트에서 앱의 기존 seed 동작이 새 요구사항을 추가하는 것을 포착했고, 순수 마이그레이션의 보존 검증과 앱 초기화를 분리해 검증했습니다.

프런트는 `node node_modules/typescript/bin/tsc -b`와 `node build-portable.mjs`로 성공했습니다. 표준 `node node_modules/vite/bin/vite.js build`는 esbuild의 `spawn EPERM`으로 실패했습니다. portable 경로는 기존 프로젝트가 제공하던 경로이며 압축을 생략합니다.

브라우저 도구와 Windows 제어 도구는 `failed to write kernel assets: 지정된 경로를 찾을 수 없습니다. (os error 3)`로 초기화하지 못했습니다. 별도 headless Chrome도 Node `spawn EPERM`, Chrome `platform_channel.cc:112 ... 액세스가 거부되었습니다. (0x5)`로 종료됐습니다. 따라서 **이번 화면 클릭·레이아웃·브라우저 다운로드는 확인하지 못했습니다**. 정적 HTML/JS 제공 HTTP 200, 프런트 빌드와 실제 API 응답·다운로드 본문만 확인했습니다. 과거 README의 브라우저 검증은 기존 단건 MVP 당시 기록입니다.

기존 사용자 DB는 작업 전 백업했고 업그레이드 후 기존 요구사항 5개, 케이스 1개, 버전 1개, 실행 2개의 모든 행이 동일함을 확인했습니다. CLI 추가 백업과 작업 전 복사본은 `work/` 또는 `*.db.backup-*`로 Git 대상에서 제외합니다. 환자 데이터나 외부 서비스는 사용하지 않았습니다.

`git diff --check`는 Git 저장소 부재로 실행할 수 없었습니다. 대신 작업 전 파일과 신규 파일의 빈 기준 파일을 대상으로 `git -c core.autocrlf=false diff --no-index --check`를 수행해 변경 소스·문서 14개의 공백 오류가 없음을 확인했습니다. [최종 검증 기록](../outputs/release-actions/validation.json)에 변경 파일, 명령, DB 보존 결과와 미검증 범위를 정리했습니다.

## API 요약

| 메서드 | 경로 | 기능 |
|---|---|---|
| GET | `/api/demo-users` | 데모 역할과 운영 인증 아님 표시 |
| GET / POST | `/api/releases` | 목록 / 승인 버전 확정 계획 생성 |
| GET | `/api/releases/{id}` | 계획·전체 실행·계보 티켓·검토 이력 |
| POST | `/api/releases/{id}/clone` | 동일 계획 후속 릴리스 복제 |
| POST | `/api/releases/{id}/batches` | 기존 실행기로 전체 회귀 |
| POST | `/api/releases/{id}/tickets` | 실패 실행 티켓 생성/기존 반환 |
| GET / POST | `/api/tickets/{id}` | 상세 / 담당자·수정 내용·상태 변경 |
| POST | `/api/tickets/{id}/retests` | 동일 승인 버전의 새 대상 재시험 |
| POST | `/api/releases/{id}/reviews` | 승인/보류 이력 추가 |
| GET | `/api/releases/{id}/export?format=json` 또는 `csv` | 연결 증빙 |

JSON은 릴리스·plan·batches·tickets(원본 증빙, 전체 재시험, 변경 이벤트)·reviews를 포함합니다. CSV는 기존 단건의 메타데이터·비교 필드를 유지하며 `release_id`, `plan_id`, `batch_id`, `action_ticket_ids`, `action_original_run_ids`, `retest_run_ids`, `action_statuses`, `review_decision_refs`를 추가합니다. 계보 티켓은 같은 revision에 연결하며 다른 케이스의 티켓을 섞지 않습니다. 검토 참조는 해당 batch의 결정만 담습니다. 기존 단건 export는 그대로입니다.

## 백엔드 자기소개서 문단

요구사항 기반 테스트 도구 QA Replay에서 기존 단건 실행기를 재사용해 확정 계획의 릴리스 회귀와 실패 조치 티켓을 연결했습니다. 원본 실행 고유 제약과 트랜잭션으로 동시 생성 요청 12건이 하나의 티켓으로 처리되는 것을 검증하고, 동일 승인 시나리오의 통과 재시험과 수정 내용이 있어야 종결되도록 서버 검증을 구현했습니다. v1의 기대 409·실제 201 실패 기록을 보존하면서 v2 전체 회귀 통과와 계보의 미완료 조치 해소 후에만 검토 승인을 허용하고, 변경·재시험·검토 이력을 JSON과 CSV 증빙에 연결했습니다. 기존 DB를 보존하는 업그레이드, pytest 20개, 프런트엔드 빌드와 실제 HTTP 시연으로 확인했으며 데모 사용자 전환과 운영 인증의 범위를 구분해 문서화했습니다.

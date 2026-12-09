import csv
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from backend.main import create_app
from backend.workflow import upgrade

REVIEWER = {'X-Demo-User': 'reviewer'}


@pytest.fixture
def client():
    app = create_app('sqlite://')
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def prepare(c):
    rev = c.post('/api/requirements/REQ-002/generate').json()
    assert c.post(f'/api/revisions/{rev["id"]}/approve').status_code == 200
    old = c.get('/api/requirements/REQ-002/versions').json()[-1]
    release = c.post('/api/releases', json={'name': '변경 전', 'target': 'v2', 'requirement_version_ids': [old['id']]}).json()
    release = c.post(f'/api/releases/{release["id"]}/batches').json()
    assert release['automatic_verdict'] == 'PASS'
    return rev, old, release


def change(c, old):
    response = c.post('/api/requirements/REQ-002/versions', json={
        'title': '일련번호 중복 등록 오류 코드', 'description': '중복 일련번호 등록 시 409와 오류 코드 DUPLICATE_SERIAL을 반환한다.',
        'change_reason': '호출 클라이언트의 오류 구분', 'previous_version_id': old['id']})
    assert response.status_code == 201
    return response.json()


def modify(c, rev):
    scenario = json.loads(json.dumps(rev['scenario']))
    scenario['steps'][1]['expected_json']['code'] = 'DUPLICATE_SERIAL'
    response = c.post('/api/requirements/REQ-002/revisions', params={'scenario_id': rev['scenario_id']}, json=scenario)
    assert response.status_code == 201
    return response.json()


def review(c, version, rev, decision='시나리오 수정'):
    return c.post(f'/api/requirements/REQ-002/versions/{version["id"]}/reviews', headers=REVIEWER,
        json={'scenario_id': rev['scenario_id'], 'revision_id': rev['id'], 'decision': decision, 'reason': '기존 409 검증 유지 및 오류 코드 검증 추가'})


def test_change_modify_freeze_and_revalidate(client):
    c = client
    rev, old, release = prepare(c)
    previous = c.get(f'/api/releases/{release["id"]}/export').json()
    new = change(c, old)
    assert new['version'] == 2 and new['diff']['description']['changed']
    impacts = c.get('/api/requirements/REQ-002/change-impacts').json()
    item = impacts['impacts'][-1]
    assert item['status'] == '재검토 필요' and item['scenario']['id'] == rev['id']
    assert item['latest_run']['verdict'] == 'PASS'
    assert impacts['readiness']['verdict'] == '검증 보류'
    request = {'name': '변경 후', 'target': 'v2', 'requirement_version_ids': [new['id']]}
    assert c.post('/api/releases', json=request).status_code == 409
    assert c.post('/api/releases', json={'name': '우회', 'target': 'v2', 'revision_ids': [rev['id']]}).status_code == 409
    assert c.post(f'/api/revisions/{rev["id"]}/runs', json={'target': 'v2'}).status_code == 409
    assert c.post(f'/api/releases/{release["id"]}/clone', json={'name': '이전 버전 우회', 'target': 'v3'}).status_code == 409
    draft = modify(c, rev)
    assert review(c, new, draft).status_code == 409
    c.post(f'/api/revisions/{draft["id"]}/approve')
    assert c.post('/api/releases', json=request).status_code == 409
    decision = review(c, new, draft)
    assert decision.status_code == 201
    assert review(c, new, draft).status_code == 409
    updated = c.post('/api/releases', json=request)
    assert updated.status_code == 201
    updated = c.post(f'/api/releases/{updated.json()["id"]}/batches').json()
    assert updated['automatic_verdict'] == 'FAIL'
    code = next(x for x in updated['batches'][0]['runs'][0]['checks'] if x['field'] == 'code')
    assert code['expected'] == 'DUPLICATE_SERIAL' and code['present'] is False
    final = c.post(f'/api/releases/{updated["id"]}/clone', json={'name': '오류 코드 포함 v3', 'target': 'v3'}).json()
    final = c.post(f'/api/releases/{final["id"]}/batches').json()
    assert final['automatic_verdict'] == 'PASS'
    result = final['batches'][0]['runs'][0]
    assert result['requirement_version_id'] == new['id']
    assert result['scenario_version_id'] == draft['id'] and result['change_review_id'] == decision.json()['id']
    assert result['run_id'] != previous['batches'][0]['runs'][0]['run_id']
    assert result['requirement_snapshot']['description'] == new['description']
    assert c.get(f'/api/releases/{release["id"]}/export').json() == previous
    assert previous['plan']['items'][0]['requirement_snapshot']['description'] == old['description']
    response = c.get(f'/api/releases/{final["id"]}/export?format=csv')
    assert response.content.startswith(b'\xef\xbb\xbf')
    rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    for key, expected in [('requirement_version_id', new['id']), ('scenario_version_id', draft['id']), ('change_review_id', decision.json()['id']), ('run_id', result['run_id'])]:
        assert rows[0][key] == str(expected)
    single = c.get(f'/api/runs/{result["run_id"]}/export?format=csv')
    assert single.content.startswith(b'\xef\xbb\xbf') and b'requirement_version_id' in single.content


def test_reuse_requires_role_reason_and_fresh_execution(client):
    rev, old, _ = prepare(client)
    new = change(client, old)
    body = {'scenario_id': rev['scenario_id'], 'revision_id': rev['id'], 'decision': '기존 시나리오 재사용', 'reason': '변경 영향 검토'}
    url = f'/api/requirements/REQ-002/versions/{new["id"]}/reviews'
    assert client.post(url, json=body).status_code == 403
    assert client.post(url, json={**body, 'reason': '  '}, headers=REVIEWER).status_code == 422
    response = client.post(url, json=body, headers=REVIEWER)
    assert response.status_code == 201
    created = client.post('/api/releases', json={'name': '재사용', 'target': 'v2', 'requirement_version_ids': [new['id']]}).json()
    assert created['automatic_verdict'] == 'NOT_RUN' and created['batches'] == []
    result = client.post(f'/api/releases/{created["id"]}/batches').json()
    run = result['batches'][0]['runs'][0]
    assert run['requirement_version_id'] == new['id'] and run['change_review_id'] == response.json()['id']
    # Reuse is a human applicability decision, not proof of semantic test completeness.
    assert not any(x['field'] == 'code' for x in run['checks'])
    # A later correction appends a new applicability decision, keeping the first.
    revised = modify(client, rev)
    client.post(f'/api/revisions/{revised["id"]}/approve')
    corrected = review(client, new, revised)
    assert corrected.status_code == 201
    impact = client.get('/api/requirements/REQ-002/change-impacts').json()['impacts'][-1]
    assert [x['id'] for x in impact['reviews']] == [response.json()['id'], corrected.json()['id']]
    # The already frozen plan still runs its originally approved revision and decision.
    cloned = client.post(f'/api/releases/{created["id"]}/clone', json={'name': '원래 확정 계획 복제', 'target': 'v3'}).json()
    assert cloned['plan']['revision_ids'] == [rev['id']]
    assert cloned['plan']['items'][0]['change_review_id'] == response.json()['id']


def test_multiple_scenarios_independent_review_and_no_partial_scope(client):
    rev, old, _ = prepare(client)
    track = client.post('/api/requirements/REQ-002/scenarios', json={'name': '독립 사례'}).json()
    second = client.post('/api/requirements/REQ-002/generate', params={'scenario_id': track['id']}).json()
    client.post(f'/api/revisions/{second["id"]}/approve')
    new = change(client, old)
    assert len(client.get('/api/requirements/REQ-002/change-impacts').json()['impacts']) == 2
    assert review(client, new, rev, '기존 시나리오 재사용').status_code == 201
    impacts = client.get('/api/requirements/REQ-002/change-impacts').json()['impacts']
    assert [i['status'] for i in impacts].count('재검토 필요') == 1
    assert client.post('/api/releases', json={'name': '일부만', 'target': 'v2', 'revision_ids': [rev['id']]}).status_code == 409
    assert review(client, new, second, '기존 시나리오 재사용').status_code == 201
    release = client.post('/api/releases', json={'name': '둘 다', 'target': 'v2', 'requirement_version_ids': [new['id']]}).json()
    assert len(release['plan']['items']) == 2
    release = client.post(f'/api/releases/{release["id"]}/batches').json()
    assert len(release['batches'][0]['runs']) == 2 and release['automatic_verdict'] == 'PASS'


def test_stale_change_and_unresolved_change_carry_forward(client):
    rev, old, _ = prepare(client)
    second = change(client, old)
    assert client.post('/api/requirements/REQ-002/versions', json={'title': '뒤늦은 수정', 'description': '충돌', 'change_reason': '충돌', 'previous_version_id': old['id']}).status_code == 409
    third = client.post('/api/requirements/REQ-002/versions', json={'title': '추가 변경', 'description': '중복 코드와 추가 설명', 'change_reason': '연속 변경', 'previous_version_id': second['id']}).json()
    assert review(client, second, rev, '기존 시나리오 재사용').status_code == 409
    impact = client.get('/api/requirements/REQ-002/change-impacts').json()['impacts'][-1]
    assert impact['requirement_version_id'] == third['id'] and impact['source_revision_id'] == rev['id']
    assert impact['status'] == '재검토 필요'


def test_cross_requirement_and_retest_version_rejected(client):
    rev, old, release = prepare(client)
    other = client.post('/api/requirements/REQ-001/generate').json()
    client.post(f'/api/revisions/{other["id"]}/approve')
    new = change(client, old)
    assert review(client, new, other, '기존 시나리오 재사용').status_code == 409
    assert client.post('/api/requirements/REQ-001/revisions', params={'scenario_id': rev['scenario_id']}, json=rev['scenario']).status_code == 409
    original = release['batches'][0]['runs'][0]
    assert client.post(f'/api/revisions/{rev["id"]}/runs', json={'target': 'v3', 'original_run_id': original['run_id'], 'requirement_version_id': new['id']}).status_code == 409
    retry = client.post(f'/api/revisions/{rev["id"]}/runs', json={'target': 'v3', 'original_run_id': original['run_id']}).json()
    assert retry['requirement_version_id'] == old['id']


def test_upgrade_old_data_unknown_versions_and_idempotency():
    folder = Path('work/tests') / uuid4().hex
    folder.mkdir(parents=True)
    path = folder / 'v1.db'
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE requirements(id VARCHAR PRIMARY KEY, title VARCHAR NOT NULL, description TEXT NOT NULL);
        CREATE TABLE test_cases(id INTEGER PRIMARY KEY, requirement_id VARCHAR NOT NULL UNIQUE REFERENCES requirements(id));
        CREATE TABLE revisions(id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES test_cases(id), version INTEGER NOT NULL, scenario TEXT NOT NULL, approved BOOLEAN NOT NULL, UNIQUE(case_id,version));
        CREATE TABLE runs(id INTEGER PRIMARY KEY, revision_id INTEGER NOT NULL REFERENCES revisions(id), target VARCHAR NOT NULL, original_run_id INTEGER REFERENCES runs(id), executed_at VARCHAR NOT NULL, verdict VARCHAR NOT NULL, evidence TEXT NOT NULL);
        """)
        db.executescript(Path('backend/migrations/001_release_actions.sql').read_text(encoding='utf-8'))
        db.execute("INSERT INTO requirements VALUES ('OLD', '기존 제목', '기존 본문')")
        db.execute("INSERT INTO test_cases VALUES (1, 'OLD')")
        db.execute("INSERT INTO revisions VALUES (1, 1, 1, '{}', 1)")
        db.execute("INSERT INTO runs VALUES (1,1,'v2',NULL,'old','PASS',?)", (json.dumps({'requirement_id': 'OLD', 'run_id': 1, 'revision_id': 1, 'verdict': 'PASS'}),))
        db.execute("INSERT INTO releases VALUES (1,'기존 릴리스','v2',NULL,'old')")
        db.execute("INSERT INTO release_plans VALUES (1,1,'[1]','old')")
        before = {t: db.execute(f'SELECT * FROM {t}').fetchall() for t in ['requirements', 'revisions', 'runs', 'release_plans']}
    url = 'sqlite:///' + str(path.resolve()).replace('\\', '/')
    engine = create_engine(url)
    for _ in range(2):
        upgrade(engine)
    engine.dispose()
    with sqlite3.connect(path) as db:
        assert before == {t: db.execute(f'SELECT * FROM {t}').fetchall() for t in before}
        assert db.execute('SELECT count(*) FROM requirement_versions').fetchone()[0] == 1
        assert db.execute('SELECT requirement_version_id FROM release_plan_items').fetchall() == [(None,)]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    app = create_app(url)
    with TestClient(app) as c:
        legacy = c.get('/api/runs/1').json()
        assert legacy['requirement_version_id'] is None and legacy['requirement_version_label'] == '버전 정보 없음'
        plan = c.get('/api/releases/1').json()['plan']['items'][0]
        assert plan['requirement_snapshot'] is None and plan['requirement_version_label'] == '버전 정보 없음'
    app.state.engine.dispose()


def test_approval_rejects_wrong_requirement_version_in_batch(client):
    _, _, release = prepare(client)
    from backend.main import Run
    with client.app.state.Session.begin() as db:
        run = db.get(Run, release['batches'][0]['runs'][0]['run_id'])
        evidence = json.loads(run.evidence)
        evidence['requirement_version_id'] = -1
        run.evidence = json.dumps(evidence)
    assert client.post(f'/api/releases/{release["id"]}/reviews', json={'decision': '승인', 'reason': '다른 버전 PASS 삽입 거절', 'batch_id': release['batches'][0]['id']}, headers=REVIEWER).status_code == 409


def test_impacts_include_tickets_and_old_ticket_retest_keeps_old_version(client):
    rev, old, _ = prepare(client)
    release = client.post('/api/releases', json={'name': '이전 요구사항 결함', 'target': 'v1', 'revision_ids': [rev['id']]}).json()
    release = client.post(f'/api/releases/{release["id"]}/batches').json()
    failed = release['batches'][0]['runs'][0]
    ticket = client.post(f'/api/releases/{release["id"]}/tickets', json={'original_run_id': failed['run_id'], 'title': '중복 차단', 'assignee': '담당자 A', 'due_date': '2026-12-20'}).json()
    change(client, old)
    impact = client.get('/api/requirements/REQ-002/change-impacts').json()['impacts'][-1]
    assert impact['latest_run']['run_id'] == failed['run_id']
    assert impact['related_tickets'][0]['id'] == ticket['id']
    client.post(f'/api/tickets/{ticket["id"]}', json={'status': '조치 중'})
    client.post(f'/api/tickets/{ticket["id"]}', json={'status': '재시험 대기', 'correction': '중복 검사'})
    retry = client.post(f'/api/tickets/{ticket["id"]}/retests', json={'target': 'v2'}).json()['retests'][0]['evidence']
    assert retry['requirement_version_id'] == old['id']
    assert client.post(f'/api/tickets/{ticket["id"]}', json={'status': '완료', 'retest_run_id': retry['run_id']}).status_code == 200
    assert client.get('/api/requirements/REQ-002/change-impacts').json()['readiness']['verdict'] == '검증 보류'


def test_concurrent_requirement_change_detects_conflict():
    folder = Path('work/tests') / uuid4().hex
    folder.mkdir(parents=True)
    app = create_app('sqlite:///' + str((folder/'concurrent.db').resolve()).replace('\\', '/'))
    with TestClient(app) as c:
        old = c.get('/api/requirements/REQ-002/versions').json()[-1]
        body = {'title': '변경 제목', 'description': '변경 본문', 'change_reason': '동시 변경', 'previous_version_id': old['id']}
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: c.post('/api/requirements/REQ-002/versions', json=body), range(4)))
        assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
        assert [v['version'] for v in c.get('/api/requirements/REQ-002/versions').json()] == [1, 2]
    app.state.engine.dispose()

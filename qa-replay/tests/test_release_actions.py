import codecs
import csv
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError

from backend.main import Base, create_app, Run
from backend.workflow import Ticket, Attempt, upgrade


@pytest.fixture
def client():
    app = create_app('sqlite://')
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def prepared(c, count=5):
    ids = []
    for n in range(1, count + 1):
        rev = c.post(f'/api/requirements/REQ-{n:03d}/generate').json()
        assert c.post(f'/api/revisions/{rev["id"]}/approve').status_code == 200
        ids.append(rev['id'])
    release = c.post('/api/releases', json={'name': '원본 v1', 'target': 'v1', 'revision_ids': ids}).json()
    data = c.post(f'/api/releases/{release["id"]}/batches').json()
    failed = next(r for r in data['batches'][0]['runs'] if r['verdict'] == 'FAIL')
    return data, failed


def ticket(c, release, failed):
    return c.post(f'/api/releases/{release["id"]}/tickets', json={
        'original_run_id': failed['run_id'], 'title': '일련번호 중복 차단', 'assignee': '담당자 A',
        'due_date': '2026-12-20', 'priority': '높음'})


def edit(c, id, **body):
    return c.post(f'/api/tickets/{id}', json=body)


def waiting(c, t):
    assert edit(c, t['id'], status='조치 중', assignee='담당자 B').status_code == 200
    assert edit(c, t['id'], status='재시험 대기', correction='중복 시 409 반환', reference='PR #12').status_code == 200


def test_end_to_end_preserves_history_and_exports(client):
    c = client
    release, failed = prepared(c)
    assert release['automatic_verdict'] == 'FAIL'
    status = next(x for x in failed['checks'] if x['step'] == 2 and x['field'] == 'http_status')
    assert (status['expected'], status['actual']) == (409, 201)
    original = c.get(f'/api/runs/{failed["run_id"]}').json()
    t = ticket(c, release, failed).json()
    assert ticket(c, release, failed).json()['id'] == t['id']
    assert t['requirement_id'] == 'REQ-002'
    waiting(c, t)
    result = c.post(f'/api/tickets/{t["id"]}/retests', json={'target': 'v2'}).json()
    retry = result['retests'][-1]['evidence']
    assert retry['verdict'] == 'PASS' and retry['revision_id'] == original['revision_id']
    assert retry['original_run_id'] == original['run_id']
    v2 = c.post(f'/api/releases/{release["id"]}/clone', json={'name': '후속 v2', 'target': 'v2'}).json()
    v2 = c.post(f'/api/releases/{v2["id"]}/batches').json()
    review_url = f'/api/releases/{v2["id"]}/reviews'
    body = {'decision': '승인', 'reason': '전체 회귀 검토', 'batch_id': v2['batches'][-1]['id']}
    assert c.post(review_url, json=body).status_code == 403
    assert c.post(review_url, json=body, headers={'X-Demo-User': 'reviewer'}).status_code == 409
    done = edit(c, t['id'], status='완료', retest_run_id=retry['run_id'])
    assert done.status_code == 200 and done.json()['status'] == '완료'
    assert all(e['actor'] == 'engineer' and e['occurred_at'] for e in done.json()['events'])
    approved = c.post(review_url, json=body, headers={'X-Demo-User': 'reviewer'})
    assert approved.status_code == 201
    assert c.get(f'/api/runs/{original["run_id"]}').json() == original
    assert c.get(f'/api/releases/{release["id"]}').json()['automatic_verdict'] == 'FAIL'
    exported = c.get(f'/api/releases/{v2["id"]}/export').json()
    assert exported['tickets'][0]['closed_run_id'] == retry['run_id']
    assert exported['reviews'][0]['id'] == approved.json()['id']
    response = c.get(f'/api/releases/{v2["id"]}/export?format=csv')
    assert response.content.startswith(codecs.BOM_UTF8)
    rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    row = next(x for x in rows if x['requirement_id'] == 'REQ-002')
    assert json.loads(row['action_ticket_ids']) == [t['id']]
    assert json.loads(row['action_original_run_ids']) == [original['run_id']]
    assert json.loads(row['retest_run_ids']) == [retry['run_id']]
    assert json.loads(row['review_decision_refs']) == [approved.json()['id']]


def test_validation_and_invalid_transitions(client):
    r, f = prepared(client)
    t = ticket(client, r, f).json()
    assert edit(client, t['id'], status='완료').status_code == 409
    assert edit(client, t['id'], assignee='  ').status_code == 422
    assert edit(client, t['id'], correction=None).status_code == 422
    assert edit(client, t['id'], status='조치 중').status_code == 200
    assert edit(client, t['id'], status='재시험 대기').status_code == 422
    assert client.post(f'/api/tickets/{t["id"]}/retests', json={'target': 'v2'}).status_code == 409
    assert client.post('/api/releases', json={'name': '빈 계획', 'target': 'v2', 'revision_ids': []}).status_code == 422
    draft = client.post('/api/requirements/REQ-002/generate').json()
    assert client.post('/api/releases', json={'name': '미승인', 'target': 'v2', 'revision_ids': [draft['id']]}).status_code == 409
    passed = next(x for x in r['batches'][0]['runs'] if x['verdict'] == 'PASS')
    assert ticket(client, r, passed).status_code == 409


@pytest.mark.parametrize('verdict', ['FAIL', 'ERROR'])
def test_retest_failure_and_error_remain_waiting(client, verdict):
    r, f = prepared(client)
    t = ticket(client, r, f).json()
    waiting(client, t)
    with patch('backend.main.execute', return_value=(verdict, [], '오류' if verdict == 'ERROR' else None)):
        first = client.post(f'/api/tickets/{t["id"]}/retests', json={'target': 'v2'}).json()
    failed_retry = first['retests'][0]['run_id']
    assert first['status'] == '재시험 대기'
    assert edit(client, t['id'], status='완료', retest_run_id=failed_retry).status_code == 409
    second = client.post(f'/api/tickets/{t["id"]}/retests', json={'target': 'v2'}).json()
    assert [x['evidence']['verdict'] for x in second['retests']] == [verdict, 'PASS']
    assert edit(client, t['id'], status='완료', retest_run_id=second['retests'][-1]['run_id']).status_code == 200


def test_other_case_revision_unlinked_and_target_rejected(client):
    r, f = prepared(client)
    t = ticket(client, r, f).json()
    waiting(client, t)
    assert client.post(f'/api/tickets/{t["id"]}/retests', json={'target': 'v1'}).status_code == 409
    # A passing run of another case, or same revision without ticket retest, is insufficient.
    other = next(x for x in r['batches'][0]['runs'] if x['verdict'] == 'PASS')
    assert edit(client, t['id'], status='완료', retest_run_id=other['run_id']).status_code == 409
    unlinked = client.post(f'/api/revisions/{f["revision_id"]}/runs', json={'target': 'v2', 'original_run_id': f['run_id']}).json()
    assert edit(client, t['id'], status='완료', retest_run_id=unlinked['run_id']).status_code == 409
    rev = client.post('/api/requirements/REQ-002/generate').json()
    client.post(f'/api/revisions/{rev["id"]}/approve')
    assert client.post(f'/api/revisions/{rev["id"]}/runs', json={'target': 'v2', 'original_run_id': f['run_id']}).status_code == 409
    # Even a forged attempt association cannot bypass server's revision/case/original checks.
    with client.app.state.Session.begin() as db:
        db.add(Attempt(ticket_id=t['id'], run_id=other['run_id'], actor='engineer', created_at='test'))
    assert edit(client, t['id'], status='완료', retest_run_id=other['run_id']).status_code == 409


def test_review_history_stale_batch_and_lineage(client):
    r, f = prepared(client)
    reviewer = {'X-Demo-User': 'reviewer'}
    url = f'/api/releases/{r["id"]}/reviews'
    body = {'decision': '보류', 'reason': '중복 등록 결함', 'batch_id': r['batches'][0]['id']}
    first = client.post(url, json=body, headers=reviewer).json()
    assert client.post(url, json={**body, 'reason': ''}, headers=reviewer).status_code == 422
    assert client.post(url, json={**body, 'decision': '승인'}, headers=reviewer).status_code == 409
    rerun = client.post(f'/api/releases/{r["id"]}/batches').json()
    assert client.post(url, json=body, headers=reviewer).status_code == 409
    second = client.post(url, json={**body, 'batch_id': rerun['batches'][-1]['id']}, headers=reviewer).json()
    data = client.get(f'/api/releases/{r["id"]}').json()
    assert [x['id'] for x in data['reviews']] == [first['id'], second['id']]
    assert first['batch_id'] != second['batch_id']
    t = ticket(client, r, f).json()
    v2 = client.post(f'/api/releases/{r["id"]}/clone', json={'name': 'v2', 'target': 'v2'}).json()
    v3 = client.post(f'/api/releases/{v2["id"]}/clone', json={'name': 'v2 후속', 'target': 'v2'}).json()
    data = client.post(f'/api/releases/{v3["id"]}/batches').json()
    assert data['automatic_verdict'] == 'PASS' and data['tickets'][0]['id'] == t['id']
    assert client.post(f'/api/releases/{v3["id"]}/reviews', json={'decision': '승인', 'reason': '검토', 'batch_id': data['batches'][-1]['id']}, headers=reviewer).status_code == 409


def test_concurrent_duplicate_ticket_db_constraint():
    folder = Path('work/tests') / uuid4().hex
    folder.mkdir(parents=True)
    app = create_app('sqlite:///' + str((folder / 'concurrency.db').resolve()).replace('\\', '/'))
    with TestClient(app) as c:
        r, f = prepared(c)
        with ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(lambda _: ticket(c, r, f), range(12)))
        assert all(x.status_code == 200 for x in responses)
        assert len({x.json()['id'] for x in responses}) == 1
        with app.state.Session() as db:
            assert len(list(db.scalars(select(Ticket)))) == 1
        with pytest.raises(IntegrityError):
            with app.state.Session.begin() as db:
                original = db.scalar(select(Ticket))
                db.add(Ticket(**{k: v for k, v in vars(original).items() if not k.startswith('_') and k != 'id'}))
    app.state.engine.dispose()


@pytest.mark.parametrize('method', ['orm', 'sql'])
def test_upgrade_preserves_legacy_database(method):
    folder = Path('work/tests') / uuid4().hex
    folder.mkdir(parents=True)
    path = folder / 'old.db'
    legacy = create_engine('sqlite:///' + str(path.resolve()).replace('\\', '/'))
    for name in ['requirements', 'test_cases', 'revisions', 'runs']:
        Base.metadata.tables[name].create(legacy)
    legacy.dispose()
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO requirements VALUES ('LEGACY', '기존 요구사항', '보존')")
        db.execute("INSERT INTO test_cases VALUES (1, 'LEGACY')")
        db.execute("INSERT INTO revisions VALUES (1, 1, 1, '{}', 1)")
        db.execute("INSERT INTO runs VALUES (1, 1, 'v1', NULL, '2026-12-07', 'FAIL', '{}')")
    with sqlite3.connect(path) as db:
        before = {t: db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ['requirements', 'test_cases', 'revisions', 'runs']}
    engine = create_engine('sqlite:///' + str(path.resolve()).replace('\\', '/'))
    for _ in range(2):
        if method == 'orm':
            upgrade(engine)
        else:
            with sqlite3.connect(path) as db:
                db.executescript(Path('backend/migrations/001_release_actions.sql').read_text(encoding='utf-8'))
    engine.dispose()
    with sqlite3.connect(path) as db:
        assert before == {t: db.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in before}
        assert db.execute('SELECT version FROM schema_migrations').fetchall() == ([(1,), (2,)] if method == 'orm' else [(1,)])
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()

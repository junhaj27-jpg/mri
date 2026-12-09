import codecs
import csv
import io

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.fixture
def client():
    app = create_app('sqlite://')
    with TestClient(app) as client:
        yield client
    app.state.engine.dispose()


def draft(client, req='REQ-002'):
    response = client.post(f'/api/requirements/{req}/generate')
    assert response.status_code == 200
    return response.json()


def approve(client, revision):
    assert client.post(f'/api/revisions/{revision["id"]}/approve').status_code == 200


def run(client, revision, target, original=None):
    return client.post(f'/api/revisions/{revision["id"]}/runs', json={'target': target, 'original_run_id': original})


def test_seed_idempotent_and_registration(client):
    for _ in range(3):
        assert client.post('/api/seed').status_code == 200
    assert len(client.get('/api/requirements').json()) == 5
    req = {'id': 'CUSTOM-1', 'title': '추가 요구사항', 'description': '직접 작성 테스트'}
    assert client.post('/api/requirements', json=req).status_code == 201
    assert client.post('/api/requirements', json=req).status_code == 409
    assert client.post('/api/requirements/CUSTOM-1/generate').status_code == 422


def test_approval_guard_and_retest(client):
    revision = draft(client)
    assert run(client, revision, 'v1').status_code == 409
    approve(client, revision)
    first = run(client, revision, 'v1').json()
    second = run(client, revision, 'v2', first['run_id']).json()
    assert first['verdict'] == 'FAIL'
    assert second['verdict'] == 'PASS'
    status = next(c for c in first['checks'] if c['step'] == 2 and c['field'] == 'http_status')
    assert (status['expected'], status['actual'], status['passed']) == (409, 201, False)
    assert second['original_run_id'] == first['run_id']
    assert first['revision_id'] == second['revision_id']
    assert first['target_version'] == 'v1' and second['target_version'] == 'v2'
    assert run(client, revision, 'v2').json()['verdict'] == 'PASS'


def test_revision_preserves_history(client):
    old = draft(client)
    approve(client, old)
    first = run(client, old, 'v1').json()
    scenario = old['scenario']
    scenario['steps'][1]['expected_status'] = 201
    new = client.post('/api/requirements/REQ-002/revisions', json=scenario).json()
    assert new['version'] == 2 and not new['approved']
    assert run(client, new, 'v1').status_code == 409
    approve(client, new)
    assert run(client, new, 'v2', first['run_id']).status_code == 409
    assert client.get(f'/api/runs/{first["run_id"]}').json() == first
    replay = run(client, old, 'v2', first['run_id']).json()
    assert replay['verdict'] == 'PASS' and replay['test_case_version'] == 1


def test_evidence_exports(client):
    revision = draft(client)
    approve(client, revision)
    evidence = run(client, revision, 'v1').json()
    for key in ['requirement_id', 'test_case_id', 'test_case_version', 'revision_id', 'run_id', 'target_version', 'original_run_id', 'executed_at', 'verdict', 'checks', 'scenario', 'system_error']:
        assert key in evidence
    url = f'/api/runs/{evidence["run_id"]}/export'
    assert client.get(url).json() == evidence
    response = client.get(url, params={'format': 'csv'})
    assert response.content.startswith(codecs.BOM_UTF8)
    rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
    status = next(r for r in rows if r['step'] == '2' and r['field'] == 'http_status')
    assert status['expected'] == '409' and status['actual'] == '201'
    assert status['requirement_id'] == 'REQ-002'


@pytest.mark.parametrize('req', ['REQ-001', 'REQ-003', 'REQ-004', 'REQ-005'])
def test_other_templates(client, req):
    revision = draft(client, req)
    approve(client, revision)
    assert run(client, revision, 'v2').json()['verdict'] == 'PASS'


def test_schema_and_allowlist(client):
    revision = draft(client)
    revision['scenario']['steps'][0]['action'] = 'http://external.invalid'
    assert client.post('/api/requirements/REQ-002/revisions', json=revision['scenario']).status_code == 422
    assert run(client, revision, 'v4').status_code == 422
    assert client.get('/api/runs/999').status_code == 404


def test_system_error_separate_from_failure(client):
    revision = draft(client)
    approve(client, revision)
    def broken(*args, **kwargs):
        raise RuntimeError('실행 연결 오류')
    from unittest.mock import patch
    with patch('fastapi.testclient.TestClient.get', side_effect=broken):
        get_revision = draft(client, 'REQ-005')
        approve(client, get_revision)
        result = run(client, get_revision, 'v2').json()
    assert result['verdict'] == 'ERROR'
    assert 'RuntimeError' in result['system_error']


def test_missing_field_is_not_null(client):
    revision = draft(client, 'REQ-001')
    scenario = revision['scenario']
    scenario['steps'][0]['expected_json'] = {'missing': None}
    revision = client.post('/api/requirements/REQ-001/revisions', json=scenario).json()
    approve(client, revision)
    result = run(client, revision, 'v2').json()
    assert result['verdict'] == 'FAIL'
    assert result['checks'][-1]['present'] is False

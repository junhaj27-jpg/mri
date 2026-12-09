"""HTTP demonstration on a NEW disposable demo database, never the user's DB."""
import argparse
import csv
import io
import json
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8002')
    args = parser.parse_args()
    output = Path('outputs/release-actions')
    output.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(base_url=args.url, timeout=60)
    log = []

    def request(method, path, body=None, expected=200, reviewer=False):
        response = client.request(method, '/api' + path, json=body,
                                  headers={'X-Demo-User': 'reviewer' if reviewer else 'engineer'})
        log.append({'method': method, 'path': path, 'status': response.status_code})
        assert response.status_code == expected, response.text
        return response

    assert not request('GET', '/releases').json(), 'Use a NEW demo database, not an existing release workspace'
    ids = []
    for n in range(1, 6):
        req = f'REQ-{n:03d}'
        revs = request('GET', '/requirements/' + req).json()['revisions']
        rev = next((r for r in reversed(revs) if r['approved']), None)
        if rev is None:
            rev = request('POST', '/requirements/' + req + '/generate').json()
            request('POST', f'/revisions/{rev["id"]}/approve')
        ids.append(rev['id'])
    v1 = request('POST', '/releases', {'name': '시연 v1', 'target': 'v1', 'revision_ids': ids}, 201).json()
    v1 = request('POST', f'/releases/{v1["id"]}/batches', expected=201).json()
    failed = next(r for r in v1['batches'][0]['runs'] if r['verdict'] == 'FAIL')
    check = next(c for c in failed['checks'] if c['step'] == 2 and c['field'] == 'http_status')
    assert (check['expected'], check['actual']) == (409, 201)
    original = request('GET', f'/runs/{failed["run_id"]}').content
    body = {'original_run_id': failed['run_id'], 'title': '중복 일련번호 조치', 'assignee': '담당자 A',
            'due_date': '2026-12-20', 'priority': '높음'}
    ticket_url = f'/releases/{v1["id"]}/tickets'
    ticket = request('POST', ticket_url, body).json()
    assert request('POST', ticket_url, body).json()['id'] == ticket['id']
    url = f'/tickets/{ticket["id"]}'
    request('POST', url, {'status': '조치 중', 'assignee': '담당자 B'})
    request('POST', url, {'status': '재시험 대기'}, 422)
    request('POST', url, {'status': '재시험 대기', 'correction': '일련번호 중복 검사 후 409 반환', 'reference': 'PR #12 (demo)'})
    other = next(r for r in v1['batches'][0]['runs'] if r['verdict'] == 'PASS')
    request('POST', url, {'status': '완료', 'retest_run_id': other['run_id']}, 409)
    request('POST', url + '/retests', {'target': 'v1'}, 409)
    ticket = request('POST', url + '/retests', {'target': 'v2'}, 201).json()
    retry = ticket['retests'][-1]['evidence']
    assert retry['verdict'] == 'PASS' and retry['revision_id'] == failed['revision_id']
    v2 = request('POST', f'/releases/{v1["id"]}/clone', {'name': '시연 v2', 'target': 'v2'}, 201).json()
    v2 = request('POST', f'/releases/{v2["id"]}/batches', expected=201).json()
    review_url = f'/releases/{v2["id"]}/reviews'
    decision = {'decision': '승인', 'reason': '전체 회귀 검토', 'batch_id': v2['batches'][-1]['id']}
    request('POST', review_url, decision, 403)
    request('POST', review_url, decision, 409, reviewer=True)
    request('POST', review_url, {**decision, 'decision': '보류', 'reason': '원본 티켓 종결 대기'}, 201, True)
    request('POST', url, {'status': '완료', 'retest_run_id': retry['run_id']})
    approved = request('POST', review_url, decision, 201, True).json()
    # A rerun invalidates the current-decision display but never deletes old decisions.
    v2 = request('POST', f'/releases/{v2["id"]}/batches', expected=201).json()
    request('POST', review_url, decision, 409, True)
    request('POST', review_url, {**decision, 'batch_id': v2['batches'][-1]['id'], 'reason': '재실행 전체 통과 재검토'}, 201, True)
    assert request('GET', f'/runs/{failed["run_id"]}').content == original
    exported = request('GET', f'/releases/{v2["id"]}/export').json()
    assert len(exported['reviews']) == 3
    assert exported['tickets'][0]['status'] == '완료'
    v1 = request('GET', f'/releases/{v1["id"]}/export').json()
    assert v1['automatic_verdict'] == 'FAIL'
    csv_response = request('GET', f'/releases/{v2["id"]}/export?format=csv')
    assert csv_response.content.startswith(b'\xef\xbb\xbf')
    rows = list(csv.DictReader(io.StringIO(csv_response.content.decode('utf-8-sig'))))
    row = next(r for r in rows if r['requirement_id'] == 'REQ-002')
    assert json.loads(row['action_ticket_ids']) == [ticket['id']]
    assert json.loads(row['retest_run_ids']) == [retry['run_id']]
    assert json.loads(row['action_original_run_ids']) == [failed['run_id']]
    (output / 'v1-failed.json').write_text(json.dumps(v1, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / 'v2-approved.json').write_text(json.dumps(exported, ensure_ascii=False, indent=2), encoding='utf-8')
    (output / 'v2-approved.csv').write_bytes(csv_response.content)
    result = {'transport': 'real HTTP to local uvicorn; not browser', 'base_url': args.url,
              'release_ids': [v1['id'], v2['id']], 'original_run_id': failed['run_id'], 'ticket_id': ticket['id'],
              'retest_run_id': retry['run_id'], 'first_approval_id': approved['id'],
              'latest_approval_id': exported['reviews'][-1]['id'], 'reviews_preserved': len(exported['reviews']),
              'v1_unchanged': True, 'csv_bom': True, 'requests': log}
    (output / 'http-result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    client.close()


if __name__ == '__main__':
    main()

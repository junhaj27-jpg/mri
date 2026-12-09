"""Real HTTP demo using a NEW disposable QA Replay database, no external services."""
import argparse
import csv
import io
import json
from pathlib import Path

import httpx


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:8003')
    args = parser.parse_args()
    output = Path('outputs/requirement-versions')
    output.mkdir(parents=True, exist_ok=True)
    log = []
    with httpx.Client(base_url=args.url, timeout=60) as client:
        def request(method, path, body=None, expected=200, reviewer=False):
            r = client.request(method, '/api' + path, json=body, headers={'X-Demo-User': 'reviewer' if reviewer else 'engineer'})
            log.append({'method': method, 'path': path, 'status': r.status_code})
            assert r.status_code == expected, r.text
            return r

        def save(name, value):
            (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

        assert not request('GET', '/releases').json(), 'Use a NEW demo database; existing releases are preserved'
        base = request('POST', '/requirements/REQ-002/generate').json()
        request('POST', f'/revisions/{base["id"]}/approve')
        old = request('GET', '/requirements/REQ-002/versions').json()[-1]
        previous = request('POST', '/releases', {'name': '변경 전 요구사항', 'target': 'v2', 'requirement_version_ids': [old['id']]}, 201).json()
        previous = request('POST', f'/releases/{previous["id"]}/batches', expected=201).json()
        assert previous['automatic_verdict'] == 'PASS'
        previous_export = request('GET', f'/releases/{previous["id"]}/export').json()
        original = previous['batches'][0]['runs'][0]
        current = request('POST', '/requirements/REQ-002/versions', {
            'title': '일련번호 중복 등록 오류 코드', 'description': '같은 일련번호로 중복 등록하면 409와 오류 코드 DUPLICATE_SERIAL을 반환한다.',
            'change_reason': '클라이언트가 오류 원인을 코드로 구분하도록 명세 강화', 'previous_version_id': old['id']}, 201).json()
        analysis = request('GET', '/requirements/REQ-002/change-impacts').json()
        assert analysis['impacts'][-1]['status'] == '재검토 필요'
        assert analysis['readiness']['verdict'] == '검증 보류'
        save('impact-before-review.json', analysis)
        selection = {'name': '변경 요구사항 검증', 'target': 'v2', 'requirement_version_ids': [current['id']]}
        held = request('POST', '/releases/preflight', selection).json()
        assert held['verdict'] == '검증 보류'
        request('POST', '/releases', selection, 409)
        request('POST', '/releases', {'name': '과거 결과 우회 금지', 'target': 'v2', 'revision_ids': [base['id']]}, 409)
        request('POST', f'/revisions/{base["id"]}/runs', {'target': 'v2'}, 409)
        scenario = base['scenario']
        scenario['steps'][1]['expected_json']['code'] = 'DUPLICATE_SERIAL'
        revised = request('POST', f'/requirements/REQ-002/revisions?scenario_id={base["scenario_id"]}', scenario, 201).json()
        review_url = f'/requirements/REQ-002/versions/{current["id"]}/reviews'
        review_body = {'scenario_id': base['scenario_id'], 'revision_id': revised['id'], 'decision': '시나리오 수정',
                       'reason': '기존 HTTP 409 비교를 유지하고 code 필드 비교를 추가함'}
        request('POST', review_url, review_body, 409, True)
        request('POST', f'/revisions/{revised["id"]}/approve')
        request('POST', '/releases', selection, 409)
        request('POST', review_url, review_body, 403)
        decision = request('POST', review_url, review_body, 201, True).json()
        ready = request('POST', '/releases/preflight', selection).json()
        assert ready['verdict'] == 'READY'
        updated = request('POST', '/releases', selection, 201).json()
        updated = request('POST', f'/releases/{updated["id"]}/batches', expected=201).json()
        assert updated['automatic_verdict'] == 'FAIL'
        failed = updated['batches'][0]['runs'][0]
        code_check = next(x for x in failed['checks'] if x['field'] == 'code')
        assert code_check['present'] is False and code_check['expected'] == 'DUPLICATE_SERIAL'
        save('v2-code-missing.json', updated)
        ticket = request('POST', f'/releases/{updated["id"]}/tickets', {
            'original_run_id': failed['run_id'], 'title': '중복 등록 응답 오류 코드 추가', 'assignee': '담당자 A',
            'due_date': '2026-12-20', 'priority': '높음'}).json()
        request('POST', f'/tickets/{ticket["id"]}', {'status': '조치 중'})
        request('POST', f'/tickets/{ticket["id"]}', {'status': '재시험 대기', 'correction': 'v3 데모 API의 409 응답에 DUPLICATE_SERIAL 추가'})
        ticket = request('POST', f'/tickets/{ticket["id"]}/retests', {'target': 'v3'}, 201).json()
        retry = ticket['retests'][-1]['evidence']
        assert retry['verdict'] == 'PASS' and retry['requirement_version_id'] == current['id']
        request('POST', f'/tickets/{ticket["id"]}', {'status': '완료', 'retest_run_id': retry['run_id']})
        final = request('POST', f'/releases/{updated["id"]}/clone', {'name': '오류 코드 포함 v3', 'target': 'v3'}, 201).json()
        final = request('POST', f'/releases/{final["id"]}/batches', expected=201).json()
        assert final['automatic_verdict'] == 'PASS'
        approval = request('POST', f'/releases/{final["id"]}/reviews', {'decision': '승인', 'reason': '오류 코드 검증 통과와 계보 조치 종결 확인', 'batch_id': final['batches'][-1]['id']}, 201, True).json()
        final = request('GET', f'/releases/{final["id"]}/export').json()
        assert request('GET', f'/releases/{previous["id"]}/export').json() == previous_export
        result = final['batches'][-1]['runs'][0]
        assert result['requirement_version_id'] == current['id'] and result['scenario_version_id'] == revised['id']
        assert result['change_review_id'] == decision['id']
        csv_response = request('GET', f'/releases/{final["id"]}/export?format=csv')
        assert csv_response.content.startswith(b'\xef\xbb\xbf')
        row = next(csv.DictReader(io.StringIO(csv_response.content.decode('utf-8-sig'))))
        for key in ['requirement_version_id', 'scenario_version_id', 'change_review_id', 'run_id']:
            assert row[key] == str(result[key]), key
        (output / 'v3-verified.csv').write_bytes(csv_response.content)
        save('v3-verified.json', final)
        save('previous-release-unchanged.json', previous_export)
        save('impact-after-review.json', request('GET', '/requirements/REQ-002/change-impacts').json())
        summary = {'transport': 'real HTTP to uvicorn', 'url': args.url, 'old_requirement_version_id': old['id'],
            'new_requirement_version_id': current['id'], 'old_scenario_version_id': base['id'],
            'new_scenario_version_id': revised['id'], 'change_review_id': decision['id'],
            'release_ids': [previous['id'], updated['id'], final['id']], 'original_run_id': original['run_id'],
            'missing_code_run_id': failed['run_id'], 'retest_run_id': retry['run_id'], 'final_run_id': result['run_id'],
            'ticket_id': ticket['id'], 'release_review_id': approval['id'], 'held_before_review': held,
            'v2_code_check': code_check, 'v3_code_check': next(x for x in result['checks'] if x['field']=='code'),
            'previous_release_unchanged': True, 'csv_bom': True, 'requests': log}
        save('http-result.json', summary)
        print(json.dumps({key: value for key, value in summary.items() if key not in ['requests', 'held_before_review']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

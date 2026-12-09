import csv
import io
import json
import os
from pathlib import Path
from datetime import datetime, timezone
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base, Requirement, TestCase, Revision, Run, Device
from .schemas import RunInput
from . import versioning


class DeviceInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    serial_number: str = Field(min_length=1, max_length=100)


def demo_app(target):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Device.__table__.create(engine)
    Session = sessionmaker(engine)
    app = FastAPI(title='장비 데모 API')

    @app.post('/devices', status_code=201)
    def register(body: DeviceInput):
        with Session.begin() as db:
            if target in ('v2', 'v3') and db.scalar(select(Device).where(Device.serial_number == body.serial_number)):
                if target == 'v3':
                    return JSONResponse(status_code=409, content={'detail': '동일 일련번호가 이미 등록되어 있습니다', 'code': 'DUPLICATE_SERIAL'})
                raise HTTPException(409, '동일 일련번호가 이미 등록되어 있습니다')
            item = Device(**body.model_dump())
            db.add(item)
            db.flush()
            return {'id': item.id, 'name': item.name, 'serial_number': item.serial_number}

    @app.get('/devices/{device_id}')
    def retrieve(device_id: int):
        with Session() as db:
            item = db.get(Device, device_id)
            if not item:
                raise HTTPException(404, '장비를 찾을 수 없습니다')
            return {'id': item.id, 'name': item.name, 'serial_number': item.serial_number}
    return app, engine


class Step(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['register', 'get']
    input: dict = Field(default_factory=dict)
    expected_status: int = Field(ge=100, le=599)
    expected_json: dict = Field(default_factory=dict)


class Scenario(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1)
    steps: list[Step] = Field(min_length=1, max_length=20)


class RequirementInput(BaseModel):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)


SEEDS = [
    ('REQ-001', '장비 등록에 성공한다', '장비명과 일련번호로 등록하면 201과 등록 정보를 반환한다.'),
    ('REQ-002', '같은 일련번호는 중복 등록할 수 없다', '같은 일련번호로 두 번 등록하면 두 번째 요청은 409를 반환한다.'),
    ('REQ-003', '필수값 누락을 차단한다', '장비명 없이 등록하면 422를 반환한다.'),
    ('REQ-004', '등록한 장비를 조회한다', '등록한 장비 ID로 조회하면 200과 저장된 정보를 반환한다.'),
    ('REQ-005', '존재하지 않는 장비 조회를 차단한다', '없는 장비 ID를 조회하면 404를 반환한다.'),
]


def template(req_id):
    register = {'action': 'register', 'input': {'name': 'QA 장비', 'serial_number': 'QA-001'}, 'expected_status': 201, 'expected_json': {'name': 'QA 장비', 'serial_number': 'QA-001'}}
    steps = {
        'REQ-001': [register],
        'REQ-002': [register, {**register, 'expected_status': 409, 'expected_json': {'detail': '동일 일련번호가 이미 등록되어 있습니다'}}],
        'REQ-003': [{'action': 'register', 'input': {'serial_number': 'QA-001'}, 'expected_status': 422, 'expected_json': {'detail.0.loc.1': 'name', 'detail.0.type': 'missing'}}],
        'REQ-004': [register, {'action': 'get', 'input': {'device_id': 1}, 'expected_status': 200, 'expected_json': {'name': 'QA 장비', 'serial_number': 'QA-001'}}],
        'REQ-005': [{'action': 'get', 'input': {'device_id': 999}, 'expected_status': 404, 'expected_json': {'detail': '장비를 찾을 수 없습니다'}}],
    }
    if req_id not in steps:
        raise HTTPException(422, '이 요구사항에는 템플릿이 없습니다. 직접 시나리오 JSON을 작성해 저장하세요.')
    return Scenario(title=dict((r[0], r[1]) for r in SEEDS)[req_id], steps=steps[req_id])


def lookup(data, path):
    try:
        for part in path.split('.'):
            data = data[int(part)] if isinstance(data, list) else data[part]
        return data, True
    except (KeyError, IndexError, ValueError, TypeError):
        return None, False


def execute(scenario, target):
    from fastapi.testclient import TestClient
    engine = None
    checks = []
    try:
        demo, engine = demo_app(target)
        with TestClient(demo) as client:
            for index, step in enumerate(scenario.steps, 1):
                response = client.post('/devices', json=step.input) if step.action == 'register' else client.get('/devices/' + str(step.input.get('device_id', 1)))
                body = response.json()
                checks.append({'step': index, 'field': 'http_status', 'expected': step.expected_status, 'actual': response.status_code, 'passed': response.status_code == step.expected_status})
                for key, expected in step.expected_json.items():
                    actual, present = lookup(body, key)
                    checks.append({'step': index, 'field': key, 'expected': expected, 'actual': actual, 'present': present, 'passed': present and type(actual) is type(expected) and actual == expected})
        return ('PASS' if all(c['passed'] for c in checks) else 'FAIL'), checks, None
    except Exception as exc:
        return 'ERROR', checks, f'{type(exc).__name__}: {exc}'
    finally:
        if engine is not None:
            engine.dispose()


def create_app(url=None):
    from .workflow import actor, install, lock, upgrade
    database_url = url or os.getenv('DATABASE_URL', 'sqlite:///./qa_replay.db')
    engine = create_engine(database_url, connect_args={'check_same_thread': False}, **({'poolclass': StaticPool} if database_url == 'sqlite://' else {}))
    @event.listens_for(engine, 'connect')
    def enable_foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')
    upgrade(engine)
    Session = sessionmaker(engine, expire_on_commit=False)
    app = FastAPI(title='QA Replay MVP')
    app.state.engine = engine
    app.state.Session = Session

    def required(db, model, key):
        item = db.get(model, key)
        if not item:
            raise HTTPException(404, '항목을 찾을 수 없습니다')
        return item

    def seed():
        with Session.begin() as db:
            for id, title, description in SEEDS:
                if not db.get(Requirement, id):
                    db.add(Requirement(id=id, title=title, description=description))
            db.flush()
            for requirement in db.scalars(select(Requirement)):
                versioning.initial_version(db, requirement)
    seed()

    def rev_data(r, db):
        return {'id': r.id, 'case_id': r.case_id, 'version': r.version, 'approved': r.approved, 'scenario': json.loads(r.scenario), **versioning.draft_info(db, r)}

    @app.post('/api/seed')
    def initialize():
        seed()
        return {'message': '예시 요구사항 초기화 완료'}

    @app.get('/api/requirements')
    def requirements():
        with Session() as db:
            return [{'id': r.id, 'title': r.title, 'description': r.description, 'test_case_id': db.scalar(select(TestCase.id).where(TestCase.requirement_id == r.id))} for r in db.scalars(select(Requirement).order_by(Requirement.id))]

    @app.post('/api/requirements', status_code=201)
    def add_requirement(body: RequirementInput):
        with Session.begin() as db:
            lock(db)
            if db.get(Requirement, body.id):
                raise HTTPException(409, '이미 존재하는 요구사항 ID입니다')
            requirement = Requirement(**body.model_dump())
            db.add(requirement)
            db.flush()
            versioning.initial_version(db, requirement)
        return body

    @app.get('/api/requirements/{req_id}')
    def detail(req_id: str):
        with Session() as db:
            r = required(db, Requirement, req_id)
            case = db.scalar(select(TestCase).where(TestCase.requirement_id == req_id))
            revisions = list(db.scalars(select(Revision).where(Revision.case_id == case.id).order_by(Revision.version))) if case else []
            ids = [v.id for v in revisions]
            runs = list(db.scalars(select(Run).where(Run.revision_id.in_(ids)).order_by(Run.id.desc()))) if ids else []
            return {'id': r.id, 'title': r.title, 'description': r.description, 'test_case_id': case.id if case else None, 'current_requirement_version_id': versioning.latest_version(db, req_id).id, 'revisions': [rev_data(v, db) for v in revisions], 'runs': [versioning.evidence_data(x) for x in runs]}

    def save(req_id, scenario, scenario_id=None):
        with Session.begin() as db:
            lock(db)
            required(db, Requirement, req_id)
            track = versioning.ensure_track(db, req_id, scenario_id)
            case = db.scalar(select(TestCase).where(TestCase.requirement_id == req_id))
            if not case:
                case = TestCase(requirement_id=req_id)
                db.add(case)
                db.flush()
            previous = list(db.scalars(select(Revision).where(Revision.case_id == case.id)))
            rev = Revision(case_id=case.id, version=max([v.version for v in previous], default=0) + 1, scenario=scenario.model_dump_json(), approved=False)
            db.add(rev)
            db.flush()
            db.add(versioning.DraftContext(revision_id=rev.id, track_id=track.id, requirement_version_id=versioning.latest_version(db, req_id).id))
            db.flush()
            return rev_data(rev, db)

    @app.post('/api/requirements/{req_id}/generate')
    def generate(req_id: str, scenario_id: int | None = None):
        return save(req_id, template(req_id), scenario_id)

    @app.post('/api/requirements/{req_id}/revisions', status_code=201)
    def edit(req_id: str, body: Scenario, scenario_id: int | None = None):
        return save(req_id, body, scenario_id)

    @app.post('/api/revisions/{revision_id}/approve')
    def approve(revision_id: int, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            rev = required(db, Revision, revision_id)
            Scenario.model_validate_json(rev.scenario)
            rev.approved = True
            versioning.approve_initial_link(db, rev, user)
            return rev_data(rev, db)

    def persist_run(db, revision_id, body, frozen=None):
        rev = required(db, Revision, revision_id)
        if not rev.approved:
            raise HTTPException(409, '승인된 시나리오만 실행할 수 있습니다')
        if body.original_run_id is not None:
            original = required(db, Run, body.original_run_id)
            if original.revision_id != revision_id:
                raise HTTPException(409, '재시험은 원본 실행과 동일한 승인 버전을 사용해야 합니다')
        case = required(db, TestCase, rev.case_id)
        context = versioning.run_context(db, rev, body, frozen)
        verdict, checks, error = execute(Scenario.model_validate_json(rev.scenario), body.target)
        item = Run(revision_id=rev.id, target=body.target, original_run_id=body.original_run_id, executed_at=datetime.now(timezone.utc).isoformat(), verdict=verdict, evidence='{}')
        db.add(item)
        db.flush()
        evidence = {'requirement_id': case.requirement_id, 'test_case_id': case.id, 'revision_id': rev.id, 'test_case_version': rev.version, 'run_id': item.id, 'target_version': item.target, 'original_run_id': item.original_run_id, 'executed_at': item.executed_at, 'verdict': verdict, 'scenario': json.loads(rev.scenario), 'checks': checks, 'system_error': error}
        evidence.update(context)
        item.evidence = json.dumps(evidence, ensure_ascii=False)
        return evidence

    @app.post('/api/revisions/{revision_id}/runs', status_code=201)
    def run(revision_id: int, body: RunInput):
        with Session.begin() as db:
            lock(db)
            return persist_run(db, revision_id, body)

    @app.get('/api/runs/{run_id}')
    def evidence(run_id: int):
        with Session() as db:
            return versioning.evidence_data(required(db, Run, run_id))

    @app.get('/api/runs/{run_id}/export')
    def export(run_id: int, format: Literal['json', 'csv'] = 'json'):
        data = evidence(run_id)
        if format == 'json':
            content = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
            media = 'application/json'
        else:
            stream = io.StringIO(newline='')
            metadata = ['requirement_id', 'test_case_id', 'test_case_version', 'revision_id', 'run_id', 'target_version', 'original_run_id', 'executed_at', 'verdict', 'system_error']
            writer = csv.writer(stream)
            extra = ['requirement_version_id', 'requirement_version_label', 'scenario_version_id', 'scenario_id', 'scenario_link_id', 'change_review_id', 'requirement_snapshot']
            writer.writerow(metadata + ['step', 'field', 'expected', 'actual', 'passed'] + extra)
            for check in data['checks'] or [{}]:
                row = [data[k] for k in metadata] + [check.get(k) for k in ['step', 'field', 'expected', 'actual', 'passed']]
                row += [data.get(k) for k in extra]
                cells = [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v) if v is not None else '' for v in row]
                writer.writerow(["'" + v if v.startswith(('=', '+', '-', '@', '\t', '\r')) else v for v in cells])
            content = stream.getvalue().encode('utf-8-sig')
            media = 'text/csv'
        return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="qa-replay-{run_id}.{format}"'})

    install(app, Session, run, persist_run)
    versioning.install(app, Session)
    for target in ['v1', 'v2', 'v3']:
        demo, _ = demo_app(target)
        app.mount('/demo/' + target, demo)
    dist = Path(__file__).resolve().parent.parent / 'frontend' / 'dist'
    if dist.is_dir():
        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
    return app


app = create_app()

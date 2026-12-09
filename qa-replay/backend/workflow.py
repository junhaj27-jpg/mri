"""Append-only release evidence and corrective-action workflow for the local demo.

No production authentication: X-Demo-User selects a fixed demonstration role.
SQLite BEGIN IMMEDIATE serializes ticket edits/closure and review decisions.
"""
import csv
import io
import json
from datetime import date, datetime, timezone
from typing import Literal

from fastapi import Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import ForeignKey, UniqueConstraint, select, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Revision, Run
from .schemas import RunInput
from . import versioning


def now():
    return datetime.now(timezone.utc).isoformat()


class Release(Base):
    __tablename__ = 'releases'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    target: Mapped[str]
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('releases.id'), nullable=True)
    created_at: Mapped[str]


class Plan(Base):
    __tablename__ = 'release_plans'
    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey('releases.id'), unique=True)
    revision_ids: Mapped[str]
    frozen_at: Mapped[str]


class Batch(Base):
    __tablename__ = 'release_batches'
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('release_plans.id'))
    started_at: Mapped[str]
    finished_at: Mapped[str | None] = mapped_column(nullable=True)
    verdict: Mapped[str]


class Member(Base):
    __tablename__ = 'release_run_members'
    __table_args__ = (UniqueConstraint('batch_id', 'revision_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey('release_batches.id'))
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'))
    run_id: Mapped[int] = mapped_column(ForeignKey('runs.id'), unique=True)


class Ticket(Base):
    __tablename__ = 'action_tickets'
    id: Mapped[int] = mapped_column(primary_key=True)
    original_run_id: Mapped[int] = mapped_column(ForeignKey('runs.id'), unique=True)
    release_id: Mapped[int] = mapped_column(ForeignKey('releases.id'))
    title: Mapped[str]
    assignee: Mapped[str]
    due_date: Mapped[str]
    priority: Mapped[str]
    correction: Mapped[str]
    reference: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[str]
    updated_at: Mapped[str]
    closed_run_id: Mapped[int | None] = mapped_column(ForeignKey('runs.id'), nullable=True)


class TicketEvent(Base):
    __tablename__ = 'action_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('action_tickets.id'))
    actor: Mapped[str]
    occurred_at: Mapped[str]
    changes: Mapped[str]


class Attempt(Base):
    __tablename__ = 'action_retests'
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey('action_tickets.id'))
    run_id: Mapped[int] = mapped_column(ForeignKey('runs.id'), unique=True)
    actor: Mapped[str]
    created_at: Mapped[str]


class Review(Base):
    __tablename__ = 'release_reviews'
    id: Mapped[int] = mapped_column(primary_key=True)
    release_id: Mapped[int] = mapped_column(ForeignKey('releases.id'))
    plan_id: Mapped[int] = mapped_column(ForeignKey('release_plans.id'))
    batch_id: Mapped[int] = mapped_column(ForeignKey('release_batches.id'))
    decision: Mapped[str]
    reviewer: Mapped[str]
    decided_at: Mapped[str]
    reason: Mapped[str]


def upgrade(engine):
    # Version 001 only adds tables. Existing requirements/revisions/runs remain untouched.
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)'))
        Base.metadata.create_all(connection)
        connection.execute(text('INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, :at)'), {'at': now()})
        if not connection.execute(text('SELECT version FROM schema_migrations WHERE version=2')).first():
            from .migrations.v002_requirement_versions import upgrade as upgrade_v2
            upgrade_v2(connection)
            connection.execute(text('INSERT INTO schema_migrations(version, applied_at) VALUES (2, :at)'), {'at': now()})


class StrictInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class ReleaseInput(StrictInput):
    name: str = Field(min_length=1, max_length=150)
    target: Literal['v1', 'v2', 'v3']


class NewRelease(ReleaseInput):
    revision_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)
    requirement_version_ids: list[int] | None = Field(default=None, min_length=1, max_length=200)


class TicketInput(StrictInput):
    original_run_id: int
    title: str = Field(min_length=1, max_length=200)
    assignee: str = Field(min_length=1, max_length=100)
    due_date: date
    priority: Literal['낮음', '보통', '높음', '긴급'] = '보통'
    correction: str = Field(default='', max_length=10000)
    reference: str = Field(default='', max_length=300)


class TicketEdit(StrictInput):
    assignee: str | None = Field(default=None, min_length=1, max_length=100)
    due_date: date | None = None
    priority: Literal['낮음', '보통', '높음', '긴급'] | None = None
    correction: str | None = Field(default=None, max_length=10000)
    reference: str | None = Field(default=None, max_length=300)
    status: Literal['등록', '조치 중', '재시험 대기', '완료'] | None = None
    retest_run_id: int | None = None

    @field_validator('assignee', 'due_date', 'priority', 'correction', 'reference', 'status', 'retest_run_id')
    @classmethod
    def explicit_null_forbidden(cls, value):
        if value is None:
            raise ValueError('생략하거나 유효한 값을 입력하세요')
        return value


class RetestInput(StrictInput):
    target: Literal['v1', 'v2', 'v3']


class ReviewInput(StrictInput):
    decision: Literal['승인', '보류']
    reason: str = Field(min_length=1, max_length=2000)
    batch_id: int


USERS = {'engineer': '담당자', 'reviewer': '검토자'}


def actor(x_demo_user: str = Header(default='engineer')):
    if x_demo_user not in USERS:
        raise HTTPException(403, '알 수 없는 데모 사용자')
    return x_demo_user


def required(db, model, key):
    item = db.get(model, key)
    if item is None:
        raise HTTPException(404, '항목을 찾을 수 없습니다')
    return item


def lock(db):
    db.execute(text('BEGIN IMMEDIATE'))


def columns(item):
    return {column.name: getattr(item, column.name) for column in item.__table__.columns}


def log_event(db, ticket, user, changes):
    ticket.updated_at = now()
    db.add(TicketEvent(ticket_id=ticket.id, actor=user, occurred_at=ticket.updated_at,
                       changes=json.dumps(changes, ensure_ascii=False)))


def ticket_data(db, ticket):
    data = columns(ticket)
    original = required(db, Run, ticket.original_run_id)
    evidence = versioning.evidence_data(original)
    data.update(requirement_id=evidence['requirement_id'], revision_id=original.revision_id,
                test_case_id=evidence['test_case_id'], original_evidence=evidence)
    data['events'] = [dict(columns(e), changes=json.loads(e.changes)) for e in db.scalars(
        select(TicketEvent).where(TicketEvent.ticket_id == ticket.id).order_by(TicketEvent.id))]
    data['retests'] = [dict(columns(a), evidence=versioning.evidence_data(required(db, Run, a.run_id)))
                       for a in db.scalars(select(Attempt).where(Attempt.ticket_id == ticket.id).order_by(Attempt.id))]
    return data


def lineage(db, release):
    ids = []
    while release:
        if release.id in ids:
            raise HTTPException(409, '잘못된 릴리스 계보')
        ids.append(release.id)
        release = db.get(Release, release.parent_id) if release.parent_id else None
    return ids


def release_data(db, release):
    plan = db.scalar(select(Plan).where(Plan.release_id == release.id))
    batches = []
    for batch in db.scalars(select(Batch).where(Batch.plan_id == plan.id).order_by(Batch.id)):
        members = list(db.scalars(select(Member).where(Member.batch_id == batch.id).order_by(Member.id)))
        batches.append(dict(columns(batch), runs=[versioning.evidence_data(required(db, Run, m.run_id)) for m in members]))
    tickets = [ticket_data(db, t) for t in db.scalars(select(Ticket).where(
        Ticket.release_id.in_(lineage(db, release))).order_by(Ticket.id))]
    reviews = [columns(r) for r in db.scalars(select(Review).where(Review.release_id == release.id).order_by(Review.id))]
    return dict(columns(release), plan=dict(columns(plan), revision_ids=json.loads(plan.revision_ids), items=[versioning.plan_item_data(i) for i in versioning.plan_items(db, plan.id)]),
                lineage_release_ids=lineage(db, release), batches=batches, tickets=tickets,
                automatic_verdict=batches[-1]['verdict'] if batches else 'NOT_RUN', reviews=reviews)


def valid_retest(db, ticket, run_id):
    original = required(db, Run, ticket.original_run_id)
    result = required(db, Run, run_id)
    a = db.scalar(select(Attempt).where(Attempt.ticket_id == ticket.id, Attempt.run_id == run_id))
    latest = db.scalar(select(Attempt.run_id).where(Attempt.ticket_id == ticket.id).order_by(Attempt.id.desc()))
    old, new = json.loads(original.evidence), json.loads(result.evidence)
    if (not a or latest != run_id or result.original_run_id != original.id or result.revision_id != original.revision_id
            or new['test_case_id'] != old['test_case_id'] or new['requirement_id'] != old['requirement_id']
            or new['scenario'] != old['scenario'] or result.target == original.target or result.verdict != 'PASS'):
        raise HTTPException(409, '동일 케이스·승인 버전·원본 연결과 새 대상의 통과 재시험이 필요합니다')
    if old.get('requirement_version_id') != new.get('requirement_version_id') or old.get('change_review_id') != new.get('change_review_id'):
        raise HTTPException(409, '원본과 동일한 요구사항 버전·재검토 연결이 필요합니다')
    return result


def install(app, Session, run_revision, persist_run):
    from fastapi import Depends

    @app.get('/api/demo-users')
    def users():
        return {'authentication': 'demo-only-not-production-auth', 'users': USERS}

    @app.get('/api/releases')
    def releases():
        with Session() as db:
            return [columns(r) for r in db.scalars(select(Release).order_by(Release.id))]

    def new_release(db, body, ids=None, parent=None, version_ids=None, frozen_items=None):
        result = versioning.readiness(db, version_ids, None if frozen_items else ids)
        versioning.blocked(result)
        if frozen_items:
            if {(x.requirement_version_id, x.track_id) for x in frozen_items} != {(x['requirement_version_id'], x['track_id']) for x in result['items']}:
                raise HTTPException(409, {'verdict': '검증 보류', 'reasons': ['현재 시나리오 범위가 바뀌었습니다. 새 계획을 확정하세요']})
            result['items'] = [{k: v for k, v in columns(i).items() if k not in ('id', 'plan_id')} for i in frozen_items]
        ids = sorted(x['revision_id'] for x in result['items'])
        release = Release(name=body.name, target=body.target, parent_id=parent, created_at=now())
        db.add(release)
        db.flush()
        plan = Plan(release_id=release.id, revision_ids=json.dumps(ids), frozen_at=now())
        db.add(plan)
        db.flush()
        for item in result['items']:
            db.add(versioning.PlanItem(plan_id=plan.id, **item))
        db.flush()
        return release_data(db, release)

    @app.post('/api/releases', status_code=201)
    def create_release(body: NewRelease, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            return new_release(db, body, body.revision_ids, version_ids=body.requirement_version_ids)

    @app.post('/api/releases/preflight')
    def preflight(body: NewRelease):
        with Session() as db:
            return versioning.readiness(db, body.requirement_version_ids, body.revision_ids)

    @app.post('/api/releases/{release_id}/clone', status_code=201)
    def clone(release_id: int, body: ReleaseInput, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            parent = required(db, Release, release_id)
            plan = db.scalar(select(Plan).where(Plan.release_id == parent.id))
            items = versioning.plan_items(db, plan.id)
            if any(i.requirement_version_id is None for i in items):
                raise HTTPException(409, '원본 계획의 요구사항 버전 정보 없음: 현재 버전으로 새 계획을 확정하세요')
            return new_release(db, body, parent=parent.id, version_ids=[i.requirement_version_id for i in items], frozen_items=items)

    @app.get('/api/releases/{release_id}')
    def detail(release_id: int):
        with Session() as db:
            return release_data(db, required(db, Release, release_id))

    @app.post('/api/releases/{release_id}/batches', status_code=201)
    def batch_run(release_id: int, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            release = required(db, Release, release_id)
            plan = db.scalar(select(Plan).where(Plan.release_id == release_id))
            ids, target = json.loads(plan.revision_ids), release.target
            contexts = {i.revision_id: columns(i) for i in versioning.plan_items(db, plan.id)}
            if set(contexts) != set(ids):
                raise HTTPException(409, '확정 계획 버전 연결이 불완전합니다')
            batch = Batch(plan_id=plan.id, started_at=now(), verdict='RUNNING')
            db.add(batch)
            db.flush()
            batch_id = batch.id
        # Reuse the exact existing single-run entrypoint and isolated demo executor.
        for revision_id in ids:
            with Session.begin() as db:
                lock(db)
                result = persist_run(db, revision_id, RunInput(target=target), frozen=contexts[revision_id])
                db.add(Member(batch_id=batch_id, revision_id=revision_id, run_id=result['run_id']))
        with Session.begin() as db:
            lock(db)
            batch = required(db, Batch, batch_id)
            verdicts = [required(db, Run, m.run_id).verdict for m in db.scalars(select(Member).where(Member.batch_id == batch_id))]
            batch.verdict = 'PASS' if len(verdicts) == len(ids) and all(v == 'PASS' for v in verdicts) else 'ERROR' if 'ERROR' in verdicts else 'FAIL'
            batch.finished_at = now()
        return detail(release_id)

    @app.post('/api/releases/{release_id}/tickets')
    def create_ticket(release_id: int, body: TicketInput, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            release = required(db, Release, release_id)
            original = required(db, Run, body.original_run_id)
            plan = db.scalar(select(Plan).where(Plan.release_id == release.id))
            member = db.scalar(select(Member).join(Batch, Member.batch_id == Batch.id).where(
                Member.run_id == original.id, Batch.plan_id == plan.id))
            if not member or original.verdict not in ('FAIL', 'ERROR'):
                raise HTTPException(409, '해당 릴리스의 실패·오류 실행을 선택하세요')
            existing = db.scalar(select(Ticket).where(Ticket.original_run_id == original.id))
            if existing:
                return ticket_data(db, existing)
            ticket = Ticket(release_id=release.id, status='등록', created_at=now(), updated_at=now(),
                            **body.model_dump(mode='json'))
            db.add(ticket)
            db.flush()
            log_event(db, ticket, user, {'created': body.model_dump(mode='json'), 'status': '등록'})
            db.flush()
            return ticket_data(db, ticket)

    @app.get('/api/tickets/{ticket_id}')
    def get_ticket(ticket_id: int):
        with Session() as db:
            return ticket_data(db, required(db, Ticket, ticket_id))

    @app.post('/api/tickets/{ticket_id}')
    def edit_ticket(ticket_id: int, body: TicketEdit, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            ticket = required(db, Ticket, ticket_id)
            if ticket.status == '완료':
                raise HTTPException(409, '완료 티켓은 변경할 수 없습니다')
            values = body.model_dump(mode='json', exclude_unset=True)
            status = values.get('status', ticket.status)
            allowed = {'등록': {'조치 중'}, '조치 중': {'재시험 대기'}, '재시험 대기': {'조치 중', '완료'}}
            if status != ticket.status and status not in allowed.get(ticket.status, set()):
                raise HTTPException(409, '허용되지 않은 상태 전이입니다')
            correction = values.get('correction', ticket.correction)
            if status in ('재시험 대기', '완료') and not correction.strip():
                raise HTTPException(422, '수정 내용이 필요합니다')
            if 'retest_run_id' in values and status != '완료':
                raise HTTPException(422, '종결할 때만 통과 재시험을 선택하세요')
            if status == '완료':
                if body.retest_run_id is None:
                    raise HTTPException(422, '종결할 통과 재시험 ID가 필요합니다')
                valid_retest(db, ticket, body.retest_run_id)
                ticket.closed_run_id = body.retest_run_id
            changes = {}
            for key, value in values.items():
                if key != 'retest_run_id':
                    changes[key] = {'before': getattr(ticket, key), 'after': value}
                    setattr(ticket, key, value)
            if body.retest_run_id is not None:
                changes['closed_run_id'] = body.retest_run_id
            if changes:
                log_event(db, ticket, user, changes)
            db.flush()
            return ticket_data(db, ticket)

    @app.post('/api/tickets/{ticket_id}/retests', status_code=201)
    def retest(ticket_id: int, body: RetestInput, user=Depends(actor)):
        # Share the existing run persister, under the same transaction as ticket state.
        with Session.begin() as db:
            lock(db)
            ticket = required(db, Ticket, ticket_id)
            original = required(db, Run, ticket.original_run_id)
            if ticket.status != '재시험 대기' or body.target == original.target:
                raise HTTPException(409, '재시험 대기 상태에서 새 대상 버전을 선택하세요')
            result = persist_run(db, original.revision_id, RunInput(target=body.target, original_run_id=original.id))
            db.add(Attempt(ticket_id=ticket.id, run_id=result['run_id'], actor=user, created_at=now()))
            log_event(db, ticket, user, {'retest_run_id': result['run_id'], 'verdict': result['verdict']})
            # Retests never auto-close or rewrite a release verdict.
            db.flush()
            return ticket_data(db, ticket)

    @app.post('/api/releases/{release_id}/reviews', status_code=201)
    def review(release_id: int, body: ReviewInput, user=Depends(actor)):
        if USERS[user] != '검토자':
            raise HTTPException(403, '검토자 데모 역할이 필요합니다 (운영 인증 아님)')
        with Session.begin() as db:
            lock(db)
            release = required(db, Release, release_id)
            plan = db.scalar(select(Plan).where(Plan.release_id == release_id))
            batch = required(db, Batch, body.batch_id)
            latest = db.scalar(select(Batch.id).where(Batch.plan_id == plan.id).order_by(Batch.id.desc()))
            if batch.plan_id != plan.id or batch.id != latest or not batch.finished_at:
                raise HTTPException(409, '현재 확정 계획의 최신 완료 일괄 실행을 선택하세요')
            members = list(db.scalars(select(Member).where(Member.batch_id == batch.id)))
            ids = json.loads(plan.revision_ids)
            all_pass = (sorted(m.revision_id for m in members) == ids and
                        all(required(db, Run, m.run_id).verdict == 'PASS' for m in members) and
                        versioning.validate_batch_context(db, plan, members))
            open_ticket = db.scalar(select(Ticket.id).where(Ticket.release_id.in_(lineage(db, release)), Ticket.status != '완료'))
            if body.decision == '승인' and (batch.verdict != 'PASS' or not all_pass or open_ticket):
                raise HTTPException(409, '확정 계획 전체 통과와 계보의 미완료 조치 해소가 필요합니다')
            record = Review(release_id=release.id, plan_id=plan.id, batch_id=batch.id,
                            decision=body.decision, reason=body.reason, reviewer=user, decided_at=now())
            db.add(record)
            db.flush()
            return columns(record)

    @app.get('/api/releases/{release_id}/export')
    def export(release_id: int, format: Literal['json', 'csv'] = 'json'):
        data = detail(release_id)
        if format == 'json':
            content = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
            media = 'application/json'
        else:
            stream = io.StringIO(newline='')
            writer = csv.writer(stream)
            headers = ['release_id', 'plan_id', 'batch_id', 'requirement_id', 'test_case_id', 'test_case_version', 'revision_id', 'run_id', 'target_version', 'original_run_id', 'executed_at', 'verdict', 'system_error', 'step', 'field', 'expected', 'actual', 'passed', 'action_ticket_ids', 'action_original_run_ids', 'retest_run_ids', 'action_statuses', 'review_decision_refs']
            extra = ['requirement_version_id', 'requirement_version_label', 'scenario_version_id', 'scenario_id', 'scenario_link_id', 'change_review_id', 'requirement_snapshot']
            writer.writerow(headers + extra)
            tickets = data['tickets']
            for batch in data['batches']:
                for run in batch['runs']:
                    related = [t for t in tickets if t['revision_id'] == run['revision_id']]
                    for check in run['checks'] or [{}]:
                        row = [data['id'], data['plan']['id'], batch['id']] + [run.get(k, '') for k in headers[3:13]] + [check.get(k, '') for k in headers[13:18]]
                        row += [[t['id'] for t in related], [t['original_run_id'] for t in related], [a['run_id'] for t in related for a in t['retests']], [t['status'] for t in related], [r['id'] for r in data['reviews'] if r['batch_id'] == batch['id']]]
                        row += [run.get(k) for k in extra]
                        cells = [json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v) if v is not None else '' for v in row]
                        writer.writerow(["'" + v if v.startswith(('=', '+', '-', '@', '\t', '\r')) else v for v in cells])
            content = stream.getvalue().encode('utf-8-sig')
            media = 'text/csv'
        return Response(content, media_type=media, headers={'Content-Disposition': f'attachment; filename="qa-release-{release_id}.{format}"'})

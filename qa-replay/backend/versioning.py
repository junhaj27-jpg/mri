"""Immutable requirement history, scenario applicability reviews and frozen evidence."""
import json
from datetime import datetime, timezone

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ForeignKey, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session as ORMSession, mapped_column

from .models import Base, Requirement, Revision, Run, TestCase


def now():
    return datetime.now(timezone.utc).isoformat()


class RequirementVersion(Base):
    __tablename__ = 'requirement_versions'
    __table_args__ = (UniqueConstraint('requirement_id', 'version'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey('requirements.id'))
    version: Mapped[int]
    title: Mapped[str]
    description: Mapped[str]
    change_reason: Mapped[str]
    actor: Mapped[str]
    created_at: Mapped[str]
    origin: Mapped[str]


class ScenarioTrack(Base):
    """Independent scenario identity inside the existing requirement's TestCase container."""
    __tablename__ = 'scenario_tracks'
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey('requirements.id'))
    name: Mapped[str]


class DraftContext(Base):
    __tablename__ = 'scenario_draft_contexts'
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'), primary_key=True)
    track_id: Mapped[int] = mapped_column(ForeignKey('scenario_tracks.id'))
    requirement_version_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_versions.id'), nullable=True)


class ChangeImpact(Base):
    __tablename__ = 'requirement_change_impacts'
    __table_args__ = (UniqueConstraint('requirement_version_id', 'track_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_version_id: Mapped[int] = mapped_column(ForeignKey('requirement_versions.id'))
    previous_version_id: Mapped[int] = mapped_column(ForeignKey('requirement_versions.id'))
    track_id: Mapped[int] = mapped_column(ForeignKey('scenario_tracks.id'))
    source_revision_id: Mapped[int | None] = mapped_column(ForeignKey('revisions.id'), nullable=True)
    created_at: Mapped[str]


class ChangeReview(Base):
    __tablename__ = 'requirement_change_reviews'
    id: Mapped[int] = mapped_column(primary_key=True)
    impact_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_change_impacts.id'), unique=True, nullable=True)
    requirement_version_id: Mapped[int] = mapped_column(ForeignKey('requirement_versions.id'))
    track_id: Mapped[int] = mapped_column(ForeignKey('scenario_tracks.id'))
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'))
    decision: Mapped[str]
    reviewer: Mapped[str]
    reason: Mapped[str]
    decided_at: Mapped[str]


class ScenarioLink(Base):
    __tablename__ = 'requirement_scenario_links'
    __table_args__ = (UniqueConstraint('requirement_version_id', 'revision_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_version_id: Mapped[int] = mapped_column(ForeignKey('requirement_versions.id'))
    track_id: Mapped[int] = mapped_column(ForeignKey('scenario_tracks.id'))
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'))
    change_review_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_change_reviews.id'), nullable=True)
    actor: Mapped[str]
    reason: Mapped[str]
    created_at: Mapped[str]


class PlanItem(Base):
    __tablename__ = 'release_plan_items'
    __table_args__ = (UniqueConstraint('plan_id', 'revision_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('release_plans.id'))
    requirement_id: Mapped[str] = mapped_column(ForeignKey('requirements.id'))
    requirement_version_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_versions.id'), nullable=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'))
    track_id: Mapped[int] = mapped_column(ForeignKey('scenario_tracks.id'))
    scenario_link_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_scenario_links.id'), nullable=True)
    change_review_id: Mapped[int | None] = mapped_column(ForeignKey('requirement_change_reviews.id'), nullable=True)
    requirement_snapshot: Mapped[str]


def data(item):
    return {c.name: getattr(item, c.name) for c in item.__table__.columns}


def latest_version(db, requirement_id):
    return db.scalar(select(RequirementVersion).where(RequirementVersion.requirement_id == requirement_id).order_by(RequirementVersion.version.desc()))


def initial_version(db, requirement, origin='initial'):
    version = latest_version(db, requirement.id)
    if version:
        return version
    version = RequirementVersion(requirement_id=requirement.id, version=1, title=requirement.title,
        description=requirement.description, change_reason='기존 요구사항 이관 시점 스냅샷; 과거 실행 버전은 증명하지 않음' if origin == 'migration' else '최초 등록',
        actor='migration' if origin == 'migration' else 'engineer', created_at=now(), origin=origin)
    db.add(version)
    db.flush()
    return version


def ensure_track(db, requirement_id, track_id=None):
    if track_id is not None:
        track = db.get(ScenarioTrack, track_id)
        if not track or track.requirement_id != requirement_id:
            raise HTTPException(409, '요구사항과 시나리오가 일치하지 않습니다')
        return track
    track = db.scalar(select(ScenarioTrack).where(ScenarioTrack.requirement_id == requirement_id).order_by(ScenarioTrack.id))
    if not track:
        track = ScenarioTrack(requirement_id=requirement_id, name='기본 시나리오')
        db.add(track)
        db.flush()

    return track


def active_links(db, version_id):
    latest = {}
    for link in db.scalars(select(ScenarioLink).where(ScenarioLink.requirement_version_id == version_id).order_by(ScenarioLink.id)):
        latest[link.track_id] = link
    return latest


def migrate_versions(connection):
    """Add snapshots at migration time; NEVER infer old plan/run requirement versions."""
    with ORMSession(bind=connection) as db:
        for req in db.scalars(select(Requirement)):
            version = initial_version(db, req, 'migration')
            case = db.scalar(select(TestCase).where(TestCase.requirement_id == req.id))
            if not case:
                continue
            track = ensure_track(db, req.id)
            revisions = list(db.scalars(select(Revision).where(Revision.case_id == case.id).order_by(Revision.id)))
            for revision in revisions:
                db.add(DraftContext(revision_id=revision.id, track_id=track.id, requirement_version_id=None))
            approved = [r for r in revisions if r.approved]
            if approved:
                db.add(ScenarioLink(requirement_version_id=version.id, track_id=track.id, revision_id=approved[-1].id,
                    actor='migration', reason='이관 시점 현재 연결만 설정; 과거 승인·실행 버전 추정 아님', created_at=now()))
        db.flush()
        # Legacy plans have no provable requirement version. Keep their original fields intact.
        from .workflow import Plan
        for plan in db.scalars(select(Plan)):
            for revision_id in json.loads(plan.revision_ids):
                rev = db.get(Revision, revision_id)
                case = db.get(TestCase, rev.case_id)
                ctx = db.get(DraftContext, rev.id)
                db.add(PlanItem(plan_id=plan.id, requirement_id=case.requirement_id, requirement_version_id=None,
                    revision_id=rev.id, track_id=ctx.track_id, scenario_link_id=None, change_review_id=None, requirement_snapshot='null'))
        db.flush()
        db.commit()


def draft_info(db, revision):
    ctx = db.get(DraftContext, revision.id)
    return {'scenario_id': ctx.track_id if ctx else None, 'draft_requirement_version_id': ctx.requirement_version_id if ctx else None}


def approve_initial_link(db, revision, user):
    ctx = db.get(DraftContext, revision.id)
    if not ctx:
        return
    case = db.get(TestCase, revision.case_id)
    version = latest_version(db, case.requirement_id)
    if version.version != 1 or (ctx.requirement_version_id is not None and ctx.requirement_version_id != version.id):
        return  # Changed requirements require an EXPLICIT reviewer applicability decision.
    existing = db.scalar(select(ScenarioLink).where(ScenarioLink.requirement_version_id == version.id, ScenarioLink.revision_id == revision.id))
    if not existing:
        db.add(ScenarioLink(requirement_version_id=version.id, track_id=ctx.track_id, revision_id=revision.id,
            actor=user, reason='최초 요구사항 버전에 대한 시나리오 승인', created_at=now()))


def pending_impacts(db, version_id):
    return [i for i in db.scalars(select(ChangeImpact).where(ChangeImpact.requirement_version_id == version_id))
            if not db.scalar(select(ChangeReview.id).where(ChangeReview.impact_id == i.id))]


def readiness(db, version_ids=None, revision_ids=None):
    reasons, selected, scopes = [], [], []
    revision_ids = sorted(set(revision_ids or []))
    if not version_ids:
        version_ids = []
        for rid in revision_ids:
            rev = db.get(Revision, rid)
            if not rev:
                raise HTTPException(404, '시나리오 버전을 찾을 수 없습니다')
            req = db.get(TestCase, rev.case_id).requirement_id
            version_ids.append(latest_version(db, req).id)
    version_ids = sorted(set(version_ids))
    for vid in version_ids:
        version = db.get(RequirementVersion, vid)
        if not version:
            raise HTTPException(404, '요구사항 버전을 찾을 수 없습니다')
        scopes.append(data(version))
        if latest_version(db, version.requirement_id).id != vid:
            reasons.append(f'{version.requirement_id}: 현재 요구사항 버전을 선택하세요')
        if pending_impacts(db, vid):
            reasons.append(f'{version.requirement_id} v{version.version}: 재검토 필요 항목이 남아 있습니다')
        links = active_links(db, vid)
        tracks = list(db.scalars(select(ScenarioTrack).where(ScenarioTrack.requirement_id == version.requirement_id)))
        for track in tracks:
            link = links.get(track.id)
            if not link or not db.get(Revision, link.revision_id).approved:
                reasons.append(f'{version.requirement_id} / {track.name}: 승인된 시나리오 연결이 없습니다')
            else:
                selected.append({'requirement_id': version.requirement_id, 'requirement_version_id': vid,
                    'revision_id': link.revision_id, 'track_id': track.id, 'scenario_link_id': link.id,
                    'change_review_id': link.change_review_id, 'requirement_snapshot': json.dumps(data(version), ensure_ascii=False)})
        if not tracks:
            reasons.append(f'{version.requirement_id}: 승인된 시나리오가 없습니다')
    if revision_ids and sorted(x['revision_id'] for x in selected) != revision_ids:
        reasons.append('선택한 시나리오가 현재 요구사항 버전의 승인된 전체 시나리오와 일치하지 않습니다')
    if not version_ids:
        reasons.append('검증할 요구사항 버전을 선택하세요')
    return {'verdict': '검증 보류' if reasons else 'READY', 'reasons': reasons, 'requirement_versions': scopes, 'items': selected}


def blocked(result):
    if result['reasons']:
        raise HTTPException(409, {'verdict': '검증 보류', 'reasons': result['reasons']})


def context_evidence(context):
    snapshot = context.get('requirement_snapshot')
    if isinstance(snapshot, str):
        snapshot = json.loads(snapshot)
    return {'requirement_version_id': context.get('requirement_version_id'),
            'requirement_version_label': f"v{snapshot['version']}" if snapshot else '버전 정보 없음',
            'requirement_snapshot': snapshot, 'scenario_version_id': context['revision_id'],
            'scenario_id': context.get('track_id'), 'scenario_link_id': context.get('scenario_link_id'),
            'change_review_id': context.get('change_review_id')}


def evidence_data(run):
    evidence = json.loads(run.evidence)
    return {**context_evidence({'revision_id': run.revision_id}), **evidence}


def run_context(db, revision, body, frozen=None):
    if frozen is not None:
        if frozen['revision_id'] != revision.id:
            raise HTTPException(409, '확정 계획과 시나리오 버전이 다릅니다')
        return context_evidence(frozen)
    if body.original_run_id is not None:
        original = evidence_data(db.get(Run, body.original_run_id))
        if body.requirement_version_id is not None and original['requirement_version_id'] != body.requirement_version_id:
            raise HTTPException(409, '원본과 다른 요구사항 버전으로 재시험할 수 없습니다')
        return {k: original[k] for k in context_evidence({'revision_id': revision.id})}
    case = db.get(TestCase, revision.case_id)
    version = db.get(RequirementVersion, body.requirement_version_id) if body.requirement_version_id else latest_version(db, case.requirement_id)
    if not version or version.requirement_id != case.requirement_id:
        raise HTTPException(409, '요구사항 버전과 케이스가 일치하지 않습니다')
    # Direct runs cannot use an old requirement to bypass a pending current review.
    result = readiness(db, [version.id])
    blocked(result)
    match = next((x for x in result['items'] if x['revision_id'] == revision.id), None)
    if not match:
        raise HTTPException(409, '현재 요구사항 버전에 명시적으로 승인된 시나리오만 실행할 수 있습니다')
    return context_evidence(match)


def plan_items(db, plan_id):
    return list(db.scalars(select(PlanItem).where(PlanItem.plan_id == plan_id).order_by(PlanItem.id)))


def plan_item_data(item):
    return {**data(item), **context_evidence(data(item))}


def validate_batch_context(db, plan, members):
    items = {i.revision_id: i for i in plan_items(db, plan.id)}
    if set(items) != set(json.loads(plan.revision_ids)):
        return False
    for member in members:
        item = items.get(member.revision_id)
        run = evidence_data(db.get(Run, member.run_id))
        if not item or run['requirement_version_id'] != item.requirement_version_id or run['change_review_id'] != item.change_review_id or run['scenario_version_id'] != item.revision_id or run['scenario_link_id'] != item.scenario_link_id:
            return False
    return True


class VersionInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=10000)
    change_reason: str = Field(min_length=1, max_length=2000)
    previous_version_id: int


class TrackInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=150)


class ApplicabilityInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    scenario_id: int
    revision_id: int
    decision: str = Field(pattern='^(기존 시나리오 재사용|시나리오 수정)$')
    reason: str = Field(min_length=1, max_length=2000)


def difference(previous, current):
    return {key: {'before': getattr(previous, key) if previous else None, 'after': getattr(current, key),
                  'changed': previous is None or getattr(previous, key) != getattr(current, key)}
            for key in ['title', 'description']}


def install(app, Session):
    from .workflow import actor, columns, lock, required, Ticket

    @app.get('/api/requirements/{req_id}/versions')
    def versions(req_id: str):
        with Session() as db:
            required(db, Requirement, req_id)
            rows = list(db.scalars(select(RequirementVersion).where(RequirementVersion.requirement_id == req_id).order_by(RequirementVersion.version)))
            return [dict(data(v), diff=difference(rows[n-1] if n else None, v)) for n, v in enumerate(rows)]

    @app.post('/api/requirements/{req_id}/versions', status_code=201)
    def change(req_id: str, body: VersionInput, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            req = required(db, Requirement, req_id)
            previous = latest_version(db, req_id)
            if previous.id != body.previous_version_id:
                raise HTTPException(409, '요구사항이 먼저 변경되었습니다. 최신 버전을 다시 확인하세요')
            if (previous.title, previous.description) == (body.title, body.description):
                raise HTTPException(422, '제목 또는 본문 변경이 필요합니다')
            version = RequirementVersion(requirement_id=req.id, version=previous.version+1,
                title=body.title, description=body.description, change_reason=body.change_reason,
                actor=user, created_at=now(), origin='change')
            db.add(version)
            db.flush()
            links = active_links(db, previous.id)
            previous_impacts = {i.track_id: i for i in db.scalars(select(ChangeImpact).where(ChangeImpact.requirement_version_id == previous.id))}
            for track in db.scalars(select(ScenarioTrack).where(ScenarioTrack.requirement_id == req.id)):
                source = links.get(track.id)
                carried = previous_impacts.get(track.id)
                db.add(ChangeImpact(requirement_version_id=version.id, previous_version_id=previous.id,
                    track_id=track.id, source_revision_id=source.revision_id if source else carried.source_revision_id if carried else None, created_at=now()))
            req.title, req.description = body.title, body.description  # Compatibility projection only.
            return dict(data(version), diff=difference(previous, version))

    @app.post('/api/requirements/{req_id}/scenarios', status_code=201)
    def new_track(req_id: str, body: TrackInput, user=Depends(actor)):
        with Session.begin() as db:
            lock(db)
            required(db, Requirement, req_id)
            item = ScenarioTrack(requirement_id=req_id, name=body.name)
            db.add(item)
            db.flush()
            return data(item)

    @app.get('/api/requirements/{req_id}/change-impacts')
    def impacts(req_id: str):
        with Session() as db:
            required(db, Requirement, req_id)
            versions = list(db.scalars(select(RequirementVersion).where(RequirementVersion.requirement_id == req_id).order_by(RequirementVersion.version)))
            tracks = list(db.scalars(select(ScenarioTrack).where(ScenarioTrack.requirement_id == req_id)))
            result = []
            for version in versions:
                links = active_links(db, version.id)
                for impact in db.scalars(select(ChangeImpact).where(ChangeImpact.requirement_version_id == version.id).order_by(ChangeImpact.id)):
                    rev = db.get(Revision, impact.source_revision_id) if impact.source_revision_id else None
                    reviews = list(db.scalars(select(ChangeReview).where(ChangeReview.requirement_version_id == version.id, ChangeReview.track_id == impact.track_id).order_by(ChangeReview.id)))
                    review = reviews[-1] if reviews else None
                    ctx_ids = list(db.scalars(select(DraftContext.revision_id).where(DraftContext.track_id == impact.track_id)))
                    latest = db.scalar(select(Run).where(Run.revision_id.in_(ctx_ids)).order_by(Run.id.desc())) if ctx_ids else None
                    tickets = list(db.scalars(select(Ticket).join(Run, Run.id == Ticket.original_run_id).where(Run.revision_id.in_(ctx_ids)))) if ctx_ids else []
                    previous = db.get(RequirementVersion, impact.previous_version_id)
                    result.append(dict(data(impact), status='검토 완료' if review else '재검토 필요',
                        requirement_version=data(version), previous_requirement_version=data(previous), diff=difference(previous, version),
                        scenario=data(rev) | {'scenario': json.loads(rev.scenario)} if rev else None,
                        latest_run=evidence_data(latest) if latest else None,
                        related_tickets=[columns(t) for t in tickets], review=data(review) if review else None, reviews=[data(r) for r in reviews],
                        approved_link=data(links[impact.track_id]) if impact.track_id in links else None))
            return {'current_version_id': versions[-1].id, 'scenarios': [data(t) for t in tracks], 'impacts': result,
                    'readiness': readiness(db, [versions[-1].id])}

    @app.post('/api/requirements/{req_id}/versions/{version_id}/reviews', status_code=201)
    def review(req_id: str, version_id: int, body: ApplicabilityInput, user=Depends(actor)):
        if user != 'reviewer':
            raise HTTPException(403, '검토자 데모 역할이 필요합니다 (운영 인증 아님)')
        with Session.begin() as db:
            lock(db)
            version = required(db, RequirementVersion, version_id)
            if version.requirement_id != req_id or latest_version(db, req_id).id != version.id:
                raise HTTPException(409, '현재 요구사항 버전에만 재검토 결정을 추가할 수 있습니다')
            track = ensure_track(db, req_id, body.scenario_id)
            revision = required(db, Revision, body.revision_id)
            ctx = db.get(DraftContext, revision.id)
            if not ctx or ctx.track_id != track.id or not revision.approved:
                raise HTTPException(409, '같은 시나리오의 승인된 버전을 선택하세요')
            impact = db.scalar(select(ChangeImpact).where(ChangeImpact.requirement_version_id == version.id, ChangeImpact.track_id == track.id))
            first_impact_decision = bool(impact) and not db.scalar(select(ChangeReview.id).where(ChangeReview.impact_id == impact.id))
            if body.decision == '기존 시나리오 재사용':
                if not impact or impact.source_revision_id != revision.id:
                    raise HTTPException(409, '변경 영향에 기록된 기존 시나리오 버전을 선택하세요')
            elif ctx.requirement_version_id != version.id or (impact and impact.source_revision_id == revision.id):
                raise HTTPException(409, '새 요구사항 버전에서 수정한 새 초안 버전을 승인하세요')
            if db.scalar(select(ScenarioLink.id).where(ScenarioLink.requirement_version_id == version.id, ScenarioLink.revision_id == revision.id)):
                raise HTTPException(409, '이미 승인된 연결입니다')
            # The impact's first resolution is unique; later corrections append a new decision.
            record = ChangeReview(impact_id=impact.id if first_impact_decision else None, requirement_version_id=version.id,
                track_id=track.id, revision_id=revision.id, decision=body.decision, reviewer=user, reason=body.reason, decided_at=now())
            db.add(record)
            db.flush()
            db.add(ScenarioLink(requirement_version_id=version.id, track_id=track.id, revision_id=revision.id,
                change_review_id=record.id, actor=user, reason=body.reason, created_at=record.decided_at))
            db.flush()
            return data(record)

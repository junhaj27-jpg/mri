from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Requirement(Base):
    __tablename__ = 'requirements'
    id: Mapped[str] = mapped_column(String, primary_key=True)
    title: Mapped[str]
    description: Mapped[str] = mapped_column(Text)


class TestCase(Base):
    __tablename__ = 'test_cases'
    id: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey('requirements.id'), unique=True)


class Revision(Base):
    __tablename__ = 'revisions'
    __table_args__ = (UniqueConstraint('case_id', 'version'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey('test_cases.id'))
    version: Mapped[int]
    scenario: Mapped[str] = mapped_column(Text)
    approved: Mapped[bool] = mapped_column(default=False)


class Run(Base):
    __tablename__ = 'runs'
    id: Mapped[int] = mapped_column(primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey('revisions.id'))
    target: Mapped[str]
    original_run_id: Mapped[int | None] = mapped_column(ForeignKey('runs.id'), nullable=True)
    executed_at: Mapped[str]
    verdict: Mapped[str]
    evidence: Mapped[str] = mapped_column(Text)


class Device(Base):
    __tablename__ = 'devices'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    serial_number: Mapped[str]

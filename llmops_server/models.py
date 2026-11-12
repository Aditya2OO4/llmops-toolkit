"""SQLAlchemy tables (ARCHITECTURE 5.8). Schema history lives in migrations/."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONType = JSON().with_variant(JSONB(), "postgresql")
# SQLite only autoincrements a plain INTEGER primary key.
IdType = Integer().with_variant(BigInteger(), "postgresql")
TS = DateTime(timezone=True)


class Base(DeclarativeBase):
    pass


class Span(Base):
    __tablename__ = "spans"
    trace_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    span_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(String(16))
    service: Mapped[str] = mapped_column(String(64))
    env: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))
    start_ts: Mapped[datetime] = mapped_column(TS)
    duration_ms: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(8))
    attrs: Mapped[dict] = mapped_column(JSONType)
    __table_args__ = (Index("ix_spans_service_start_ts", "service", "start_ts"),)


class LlmCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(IdType, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(32))
    span_id: Mapped[str] = mapped_column(String(16))
    service: Mapped[str] = mapped_column(String(64))
    env: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    latency_ms: Mapped[float] = mapped_column(Float)
    ttft_ms: Mapped[float | None] = mapped_column(Float)
    streaming: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(16))
    ts: Mapped[datetime] = mapped_column(TS)
    __table_args__ = (
        Index("ix_llm_calls_service_ts", "service", "ts"),
        Index("ix_llm_calls_trace_id", "trace_id"),
        # one LLM call per span: a resent event is ignored (review-1 F-011)
        Index("uq_llm_calls_span", "trace_id", "span_id", unique=True),
    )


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(IdType, primary_key=True, autoincrement=True)
    service: Mapped[str] = mapped_column(String(64))
    env: Mapped[str] = mapped_column(String(32))
    task: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(16))
    duration_ms: Mapped[float | None] = mapped_column(Float)
    retries: Mapped[int] = mapped_column(Integer)
    queue: Mapped[str | None] = mapped_column(String(200))
    trace_id: Mapped[str | None] = mapped_column(String(32))
    ts: Mapped[datetime] = mapped_column(TS)
    __table_args__ = (
        Index("ix_tasks_service_ts", "service", "ts"),
        Index("ix_tasks_trace_id", "trace_id"),
    )


class EvalRun(Base):
    __tablename__ = "eval_runs"
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    service: Mapped[str] = mapped_column(String(64))
    env: Mapped[str] = mapped_column(String(32))
    prompt_version: Mapped[str] = mapped_column(String(64))
    git_sha: Mapped[str | None] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(8))
    started_at: Mapped[datetime] = mapped_column(TS)
    __table_args__ = (Index("ix_eval_runs_service_started", "service", "started_at"),)


class EvalScore(Base):
    __tablename__ = "eval_scores"
    id: Mapped[int] = mapped_column(IdType, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64))
    case_id: Mapped[str] = mapped_column(String(128))
    evaluator: Mapped[str] = mapped_column(String(64))
    value: Mapped[float] = mapped_column(Float)
    raw: Mapped[float | None] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str | None] = mapped_column(String(1024))
    trace_id: Mapped[str | None] = mapped_column(String(32))
    ts: Mapped[datetime] = mapped_column(TS)
    __table_args__ = (
        UniqueConstraint("run_id", "case_id", "evaluator", name="uq_eval_scores_case"),
        Index("ix_eval_scores_trace_id", "trace_id"),
    )


TABLES = {t.__tablename__: t for t in (Span, LlmCall, Task, EvalRun, EvalScore)}

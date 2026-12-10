"""FastAPI surface: calculate and read rewards."""

from __future__ import annotations

import uuid
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from .db import ConversionRow, RewardItemRow
from .service import calculate_for_conversion
from .settings import Settings, load_settings


@lru_cache
def _engine_state() -> tuple[Settings, sessionmaker[Session]]:
    settings = load_settings()
    connect_args = {}
    if settings.schema:
        connect_args["options"] = f"-csearch_path={settings.schema}"
    engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
    return settings, sessionmaker(engine, expire_on_commit=False)


def get_session() -> Session:
    _settings, factory = _engine_state()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


app = FastAPI(title="Referral reward engine", version="0.1.0")


class CalculateIn(BaseModel):
    conversion_id: uuid.UUID
    rule_version: int = Field(..., ge=1)
    actor: str = Field(default="api", max_length=64)


class RewardOut(BaseModel):
    reward_item_id: uuid.UUID
    conversion_id: uuid.UUID
    payee_type: str
    payee_id: uuid.UUID
    report_id: uuid.UUID
    rule_version: int
    gross_fen: int
    points: int
    status: str
    created: bool
    calc_trace: dict


def _to_out(row_id: uuid.UUID, session: Session, created: bool) -> RewardOut:
    row = session.get(RewardItemRow, row_id)
    assert row is not None
    return RewardOut(
        reward_item_id=row.id,
        conversion_id=row.conversion_id,
        payee_type=row.payee_type,
        payee_id=row.payee_id,
        report_id=row.report_id,
        rule_version=row.rule_version,
        gross_fen=row.gross_fen,
        points=row.points,
        status=row.status,
        created=created,
        calc_trace=row.calc_trace,
    )


@app.post("/api/v1/rewards/calculate", response_model=RewardOut)
def calculate(payload: CalculateIn, session: Session = Depends(get_session)) -> RewardOut:
    try:
        result = calculate_for_conversion(
            session, payload.conversion_id, payload.rule_version, actor=payload.actor
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _to_out(result.row_id, session, result.created)


@app.get("/api/v1/rewards", response_model=list[RewardOut])
def list_rewards(
    status: str | None = None, limit: int = 100, session: Session = Depends(get_session)
) -> list[RewardOut]:
    stmt = select(RewardItemRow).where(RewardItemRow.deleted_at.is_(None))
    if status:
        stmt = stmt.where(RewardItemRow.status == status)
    stmt = stmt.order_by(RewardItemRow.created_at).limit(min(limit, 500))
    return [_to_out(row.id, session, False) for row in session.scalars(stmt)]


@app.get("/api/v1/conversions/{conversion_id}/reward", response_model=RewardOut)
def get_reward(conversion_id: uuid.UUID, session: Session = Depends(get_session)) -> RewardOut:
    row = session.scalar(select(RewardItemRow).where(RewardItemRow.conversion_id == conversion_id))
    if row is None:
        raise HTTPException(status_code=404, detail="reward not calculated yet")
    return _to_out(row.id, session, False)


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True}

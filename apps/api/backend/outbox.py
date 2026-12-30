"""Durable operations tables shared by the API, web worker and backup tools.

The outbox is intentionally independent of FastAPI request state. A job is
written in the same database transaction as the business change, then claimed
by one API process or worker using a short lease.
"""

import time
import uuid

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    delete,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

OPS_DB = MetaData()

outbox_events = Table(
    "outbox_events",
    OPS_DB,
    Column("id", String(36), primary_key=True),
    Column("vehicle_id", String(36), nullable=False, index=True),
    Column("kind", String(60), nullable=False, index=True),
    Column("dedupe_key", String(200), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("available_at", BigInteger, nullable=False, index=True),
    Column("attempts", Integer, nullable=False, default=0),
    Column("claimed_by", String(120), nullable=True),
    Column("claimed_at", BigInteger, nullable=True),
    Column("lease_until", BigInteger, nullable=True),
    Column("completed_at", BigInteger, nullable=True, index=True),
    Column("dead_at", BigInteger, nullable=True),
    Column("last_error", String(500), nullable=False, default=""),
    UniqueConstraint("vehicle_id", "dedupe_key", name="uq_outbox_vehicle_dedupe"),
)

worker_heartbeats = Table(
    "worker_heartbeats",
    OPS_DB,
    Column("worker_id", String(120), primary_key=True),
    Column("started_at", BigInteger, nullable=False),
    Column("heartbeat_at", BigInteger, nullable=False, index=True),
    Column("stopped_at", BigInteger, nullable=True),
    Column("last_error", String(500), nullable=False, default=""),
)

rate_limit_buckets = Table(
    "rate_limit_buckets",
    OPS_DB,
    Column("bucket", String(200), primary_key=True),
    Column("count", Integer, nullable=False),
    Column("updated_at", BigInteger, nullable=False, index=True),
)


def enqueue(conn, vehicle_id, kind, dedupe_key, payload, now=None):
    """Insert one durable job; a repeated dedupe key is a no-op."""
    event_id = str(uuid.uuid4())
    now = int(now or time.time())
    inserted = insert_ignore(
        conn,
        outbox_events,
        dict(
            id=event_id,
            vehicle_id=vehicle_id,
            kind=kind,
            dedupe_key=dedupe_key[:200],
            payload=payload,
            created_at=now,
            available_at=now,
            attempts=0,
            last_error="",
        ),
        ("vehicle_id", "dedupe_key"),
    )
    if inserted:
        return event_id
    return conn.scalar(
        select(outbox_events.c.id).where(
            outbox_events.c.vehicle_id == vehicle_id,
            outbox_events.c.dedupe_key == dedupe_key[:200],
        )
    )


def insert_ignore(conn, table, values, conflict_columns):
    """Dialect-aware INSERT ... ON CONFLICT DO NOTHING for one row."""
    dialect = conn.dialect.name
    if dialect == "postgresql":
        statement = (
            postgresql_insert(table)
            .values(**values)
            .on_conflict_do_nothing(index_elements=list(conflict_columns))
        )
        result = conn.execute(statement)
        return result.rowcount == 1
    if dialect == "sqlite":
        statement = (
            sqlite_insert(table)
            .values(**values)
            .on_conflict_do_nothing(index_elements=list(conflict_columns))
        )
        result = conn.execute(statement)
        return result.rowcount == 1
    # Generic fallback for other SQLAlchemy dialects; uniqueness still protects
    # correctness, and this path is only taken outside the supported databases.
    try:
        conn.execute(table.insert().values(**values))
        return True
    except Exception:
        return False


def claim(engine, worker_id, limit=1, lease_seconds=60, kind=None, keys=None):
    """Atomically lease jobs. Competing workers receive disjoint jobs."""
    now = int(time.time())
    conditions = [
        outbox_events.c.completed_at.is_(None),
        outbox_events.c.dead_at.is_(None),
        outbox_events.c.available_at <= now,
        or_(
            outbox_events.c.lease_until.is_(None),
            outbox_events.c.lease_until <= now,
        ),
    ]
    if kind is not None:
        conditions.append(outbox_events.c.kind == kind)
    if keys is not None:
        conditions.append(outbox_events.c.dedupe_key.in_(list(keys)))
        limit = max(limit, len(keys))
    with engine.begin() as conn:
        candidate_ids = (
            conn.execute(
                select(outbox_events.c.id)
                .where(*conditions)
                .order_by(outbox_events.c.available_at, outbox_events.c.created_at)
                .limit(limit * 3)
            )
            .scalars()
            .all()
        )
    claimed = []
    for event_id in candidate_ids:
        if len(claimed) >= limit:
            break
        with engine.begin() as conn:
            changed = conn.execute(
                update(outbox_events)
                .where(
                    outbox_events.c.id == event_id,
                    outbox_events.c.completed_at.is_(None),
                    outbox_events.c.dead_at.is_(None),
                    outbox_events.c.available_at <= now,
                    or_(
                        outbox_events.c.lease_until.is_(None),
                        outbox_events.c.lease_until <= now,
                    ),
                )
                .values(
                    claimed_by=worker_id,
                    claimed_at=now,
                    lease_until=now + lease_seconds,
                )
            )
            if changed.rowcount != 1:
                continue
            row = (
                conn.execute(
                    select(outbox_events).where(outbox_events.c.id == event_id)
                )
                .mappings()
                .first()
            )
            if row is not None:
                claimed.append(row)
    return claimed


def complete(engine, event_id, worker_id, now=None):
    now = int(now or time.time())
    with engine.begin() as conn:
        changed = conn.execute(
            update(outbox_events)
            .where(
                outbox_events.c.id == event_id,
                outbox_events.c.claimed_by == worker_id,
                outbox_events.c.completed_at.is_(None),
            )
            .values(
                completed_at=now,
                claimed_by=None,
                lease_until=None,
                last_error="",
            )
        )
    return changed.rowcount == 1


def fail(engine, event, worker_id, error, now=None, max_attempts=8):
    now = int(now or time.time())
    attempts = int(event.get("attempts") or 0) + 1
    delay = min(3600, 10 * (2 ** max(0, attempts - 1)))
    values = {
        "attempts": attempts,
        "last_error": str(error)[:500],
        "claimed_by": None,
        "lease_until": None,
        "available_at": now + delay,
    }
    if attempts >= max_attempts:
        values["dead_at"] = now
    with engine.begin() as conn:
        changed = conn.execute(
            update(outbox_events)
            .where(
                outbox_events.c.id == event["id"],
                outbox_events.c.claimed_by == worker_id,
                outbox_events.c.completed_at.is_(None),
            )
            .values(**values)
        )
    return changed.rowcount == 1


def heartbeat(engine, worker_id, started_at, stopped=False, error=""):
    now = int(time.time())
    with engine.begin() as conn:
        existing = conn.scalar(
            select(worker_heartbeats.c.worker_id).where(
                worker_heartbeats.c.worker_id == worker_id
            )
        )
        if existing is None:
            conn.execute(
                worker_heartbeats.insert().values(
                    worker_id=worker_id,
                    started_at=started_at,
                    heartbeat_at=now,
                    stopped_at=now if stopped else None,
                    last_error=str(error)[:500],
                )
            )
        else:
            conn.execute(
                update(worker_heartbeats)
                .where(worker_heartbeats.c.worker_id == worker_id)
                .values(
                    heartbeat_at=now,
                    stopped_at=now if stopped else None,
                    last_error=str(error)[:500],
                )
            )


def stats(engine):
    now = int(time.time())
    from sqlalchemy import func

    with engine.connect() as conn:
        backlog = int(
            conn.scalar(
                select(func.count()).select_from(outbox_events).where(
                    outbox_events.c.completed_at.is_(None),
                    outbox_events.c.dead_at.is_(None),
                )
            )
            or 0
        )
        dead = int(
            conn.scalar(
                select(func.count()).select_from(outbox_events).where(
                    outbox_events.c.dead_at.is_not(None)
                )
            )
            or 0
        )
        oldest = conn.scalar(
            select(func.min(outbox_events.c.created_at)).where(
                outbox_events.c.completed_at.is_(None),
                outbox_events.c.dead_at.is_(None),
            )
        )
        workers = int(
            conn.scalar(
                select(func.count()).select_from(worker_heartbeats).where(
                    worker_heartbeats.c.heartbeat_at >= now - 120,
                    worker_heartbeats.c.stopped_at.is_(None),
                )
            )
            or 0
        )
    return {
        "pending": backlog,
        "dead": dead,
        "oldestPendingAt": oldest,
        "activeWorkers": workers,
        "pendingOver60s": bool(oldest is not None and oldest < now - 60),
    }


def cleanup_rate_limits(engine, now=None):
    now = int(now or time.time())
    with engine.begin() as conn:
        conn.execute(
            delete(rate_limit_buckets).where(
                rate_limit_buckets.c.updated_at < now - 86400
            )
        )

#!/usr/bin/env python3
"""Durable background worker for the Cloud Touareg SaaS.

Run with the same DATABASE_URL and VAPID_* as the API. Jobs are claimed with a
lease in the database, so multiple worker/API instances never claim the same
job at the same time and a restart leaves unclaimed jobs in place.
"""

import argparse
import os
import signal
import socket
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API_ROOT = ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from sqlalchemy import create_engine, delete, select, update  # noqa: E402

from backend.main import TENANT_TABLE_NAMES, push_subscriptions  # noqa: E402
from backend.notifications import load_vapid, send_web_push  # noqa: E402
from backend.outbox import (  # noqa: E402
    OPS_DB,
    claim,
    cleanup_rate_limits,
    complete,
    fail,
    heartbeat,
)
from backend.tenancy import install_tenant_guard, request_scope  # noqa: E402

STOP = False


def stop(_signum, _frame):
    global STOP
    STOP = True


def deliver_push(engine, vapid, subject, event):
    payload = event["payload"]
    vehicle_id = event["vehicle_id"]
    now = int(time.time())
    with request_scope(None, vehicle_id):
        with engine.connect() as conn:
            subscriptions = (
                conn.execute(
                    select(push_subscriptions).where(
                        push_subscriptions.c.vehicle_id == vehicle_id
                    )
                )
                .mappings()
                .all()
            )
    failed = 0
    for subscription in subscriptions:
        info = {
            "endpoint": subscription["endpoint"],
            "keys": {
                "p256dh": subscription["p256dh"],
                "auth": subscription["auth"],
            },
        }
        try:
            send_web_push(vapid, subject, info, payload)
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):
                with request_scope(None, vehicle_id), engine.begin() as conn:
                    conn.execute(
                        delete(push_subscriptions).where(
                            push_subscriptions.c.vehicle_id == vehicle_id,
                            push_subscriptions.c.endpoint
                            == subscription["endpoint"],
                        )
                    )
                continue
            failed += 1
            with request_scope(None, vehicle_id), engine.begin() as conn:
                conn.execute(
                    update(push_subscriptions)
                    .where(
                        push_subscriptions.c.vehicle_id == vehicle_id,
                        push_subscriptions.c.endpoint
                        == subscription["endpoint"],
                    )
                    .values(
                        last_failure=now,
                        failures=push_subscriptions.c.failures + 1,
                    )
                )
        else:
            with request_scope(None, vehicle_id), engine.begin() as conn:
                conn.execute(
                    update(push_subscriptions)
                    .where(
                        push_subscriptions.c.vehicle_id == vehicle_id,
                        push_subscriptions.c.endpoint
                        == subscription["endpoint"],
                    )
                    .values(last_success=now, failures=0)
                )
    if failed:
        raise RuntimeError(f"{failed} push subscription delivery failure(s)")


def run_once(engine, worker_id, vapid, subject, limit=50, kind="push.dispatch"):
    handled = 0
    if vapid is None:
        return handled
    events = claim(engine, worker_id, limit=limit, lease_seconds=60, kind=kind)
    for event in events:
        try:
            deliver_push(engine, vapid, subject, event)
        except Exception as exc:
            fail(engine, event, worker_id, str(exc))
        else:
            complete(engine, event["id"], worker_id)
        handled += 1
    return handled


def main():
    parser = argparse.ArgumentParser(description="Cloud Touareg durable worker")
    parser.add_argument("--once", action="store_true", help="drain one batch and exit")
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--worker-id", default="")
    args = parser.parse_args()

    url = os.getenv("DATABASE_URL")
    if not url:
        url = "sqlite:///" + str(API_ROOT / "vehicle.db")
    engine = create_engine(url, pool_pre_ping=True)
    install_tenant_guard(engine, TENANT_TABLE_NAMES)
    OPS_DB.create_all(engine)
    cleanup_rate_limits(engine)
    worker_id = args.worker_id or (
        f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"
    )
    vapid_private_key = os.getenv("VAPID_PRIVATE_KEY", "")
    vapid = load_vapid(vapid_private_key) if vapid_private_key else None
    subject = os.getenv("VAPID_SUBJECT", "") or os.getenv("PUBLIC_ORIGIN", "")
    started = int(time.time())
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    heartbeat(engine, worker_id, started)
    error = ""
    try:
        while not STOP:
            handled = run_once(engine, worker_id, vapid, subject)
            heartbeat(engine, worker_id, started)
            if args.once:
                break
            if handled == 0:
                time.sleep(max(0.2, args.poll))
    except Exception as exc:  # keep the failure visible for monitoring
        error = str(exc)
        raise
    finally:
        heartbeat(engine, worker_id, started, stopped=True, error=error)
        engine.dispose()


if __name__ == "__main__":
    main()

"""Request tenant context and a fail-closed database scoping guard.

Vehicle data is stored in shared tables. Every access to a vehicle-scoped
table must run inside an explicit request context. The SQLAlchemy guard appends
the ``vehicle_id`` predicate to reads/updates/deletes and fills it on inserts,
and raises ``TenantScopeError`` when no context exists. This makes a forgotten
WHERE clause fail closed instead of returning another tenant's rows.
"""

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import secrets

from sqlalchemy import event
from sqlalchemy.sql.dml import Delete, Insert, Update
from sqlalchemy.sql.selectable import Select

CURRENT_ACCOUNT = ContextVar("cloud_account_id", default=None)
CURRENT_VEHICLE = ContextVar("cloud_vehicle_id", default=None)
CURRENT_TIMEZONE = ContextVar("cloud_vehicle_timezone", default="Asia/Shanghai")


class TenantScopeError(RuntimeError):
    """A vehicle-scoped query ran without an authenticated vehicle context."""


@contextmanager
def request_scope(account_id=None, vehicle_id=None, timezone=None):
    account_token = CURRENT_ACCOUNT.set(account_id)
    vehicle_token = CURRENT_VEHICLE.set(vehicle_id)
    timezone_token = CURRENT_TIMEZONE.set(timezone or CURRENT_TIMEZONE.get())
    try:
        yield
    finally:
        CURRENT_TIMEZONE.reset(timezone_token)
        CURRENT_VEHICLE.reset(vehicle_token)
        CURRENT_ACCOUNT.reset(account_token)


def hash_secret(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_token():
    return secrets.token_urlsafe(32)


def new_enrollment_code():
    # A 192-bit one-time code; only its SHA-256 hash is stored.
    return secrets.token_urlsafe(24)


def _vehicle_tables_in_froms(froms):
    for item in froms:
        if hasattr(item, "name") and hasattr(item, "c"):
            yield item
        elif hasattr(item, "left") and hasattr(item, "right"):
            yield from _vehicle_tables_in_froms([item.left, item.right])


def install_tenant_guard(engine, tenant_tables):
    """Install the guard on one Engine. ``tenant_tables`` is a set of names."""
    names = frozenset(tenant_tables)

    @event.listens_for(engine, "before_execute", retval=True)
    def scope_statement(conn, statement, multiparams, params, execution_options):
        vehicle_id = CURRENT_VEHICLE.get()

        if isinstance(statement, Insert):
            if statement.table.name not in names:
                return statement, multiparams, params
            if not vehicle_id:
                raise TenantScopeError(
                    f"insert into {statement.table.name} without a vehicle context"
                )
            if multiparams:
                scoped = []
                for row in multiparams:
                    item = dict(row)
                    existing = item.get("vehicle_id")
                    if existing is not None and existing != vehicle_id:
                        raise TenantScopeError(
                            f"insert into {statement.table.name} for another vehicle"
                        )
                    item["vehicle_id"] = vehicle_id
                    scoped.append(item)
                return statement, tuple(scoped), params
            if "vehicle_id" in statement._values:
                existing = statement._values["vehicle_id"]
                if isinstance(existing, str) and existing != vehicle_id:
                    raise TenantScopeError(
                        f"insert into {statement.table.name} for another vehicle"
                    )
                return statement, multiparams, params
            return (
                statement.values(vehicle_id=vehicle_id),
                multiparams,
                params,
            )

        if isinstance(statement, (Update, Delete)):
            table = statement.table
            if table.name not in names:
                return statement, multiparams, params
            if not vehicle_id:
                raise TenantScopeError(
                    f"{type(statement).__name__.lower()} on "
                    f"{table.name} without a vehicle context"
                )
            return (
                statement.where(table.c.vehicle_id == vehicle_id),
                multiparams,
                params,
            )

        if isinstance(statement, Select):
            scoped_tables = [
                table
                for table in _vehicle_tables_in_froms(statement.get_final_froms())
                if table.name in names
            ]
            if not scoped_tables:
                return statement, multiparams, params
            if not vehicle_id:
                names_text = ", ".join(sorted({t.name for t in scoped_tables}))
                raise TenantScopeError(
                    f"select from {names_text} without a vehicle context"
                )
            for table in scoped_tables:
                statement = statement.where(table.c.vehicle_id == vehicle_id)
            return statement, multiparams, params

        return statement, multiparams, params

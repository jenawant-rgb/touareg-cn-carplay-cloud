"""Administrator-only API: identity, RBAC, catalog, channels and packages.

Owner cookies are never accepted here. Administrator sessions are stored in a
separate table, issued with an independent cookie scoped to /api/admin, and
checked for both account activity and session expiry on every request.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import secrets
import time
import uuid
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from .admin_store import (
    admin_audit,
    admin_sessions,
    admin_users,
    build_artifacts,
    build_jobs,
    install_packages,
    release_channels,
    release_set_components,
    release_sets,
)
from .install_package import (
    COMPONENTS,
    build_install_zip,
    parse_public_keys,
    verify_signed_package,
)

ADMIN_EMAIL = "admin@selfhost.local"
ADMIN_ROLES = ("support", "release_manager", "release_approver", "super_admin")
ADMIN_SESSION_SECONDS = 8 * 3600
ADMIN_COOKIE = "admin_session"

PERMISSIONS = {
    "support": {
        "accounts.read",
        "accounts.write",
        "vehicles.read",
        "vehicles.write",
        "packages.read",
        "packages.write",
        "audit.read",
    },
    "release_manager": {
        "catalog.read",
        "catalog.write",
        "catalog.publish.beta",
        "builds.read",
        "builds.write",
        "packages.read",
        "packages.write",
        "vehicles.read",
        "audit.read",
    },
    "release_approver": {
        "catalog.read",
        "catalog.publish.stable",
        "catalog.yank",
        "builds.read",
        "packages.read",
        "vehicles.read",
        "audit.read",
    },
    "super_admin": {
        "accounts.read",
        "accounts.write",
        "vehicles.read",
        "vehicles.write",
        "catalog.read",
        "catalog.write",
        "catalog.publish.beta",
        "catalog.publish.stable",
        "catalog.yank",
        "builds.read",
        "builds.write",
        "packages.read",
        "packages.write",
        "admins.read",
        "admins.write",
        "audit.read",
    },
}


class AdminLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str | None = Field(default=None, min_length=1, max_length=256)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    password: str | None = Field(default=None, min_length=1, max_length=256)


class AdminAccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)
    vehicle_name: str = Field(default="", max_length=120)


class AdminVehicleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ownerAccountId: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=120)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)


class AdminPasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=8, max_length=256)


class AdminUserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["support", "release_manager", "release_approver", "super_admin"]


class ReleaseSetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(pattern=r"^\d+(\.\d+){1,3}$", max_length=80)
    title: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=2000)
    components: dict[str, str] = Field(min_length=2, max_length=2)


class ReleasePublish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Literal["beta", "stable"]


class InstallPackageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    releaseSetId: str | None = Field(default=None, max_length=36)
    expiresHours: int = Field(default=72, ge=1, le=168)


class BuildCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sourceRef: str = Field(min_length=1, max_length=160)
    version: str = Field(pattern=r"^\d+(\.\d+){1,3}$", max_length=64)
    title: str = Field(default="", max_length=200)


class BuildArtifactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    component: Literal["cloudtouareg-agent", "CloudTouaregSense.jar"]
    version: str = Field(pattern=r"^\d+(\.\d+){1,3}$", max_length=64)
    packageBase64: str = Field(min_length=4, max_length=8_500_000)


class BuildCallback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sourceSha: str = Field(pattern=r"^[0-9a-f]{40}$")
    components: list[BuildArtifactInput] = Field(min_length=2, max_length=2)


class BuildFailure(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error: str = Field(min_length=1, max_length=1000)


class GitHubPipelineError(RuntimeError):
    """Safe, token-free error raised for an administrator-facing GitHub failure."""


def resolve_github_ref(repo: str, token: str, ref: str) -> str:
    url = f"https://api.github.com/repos/{repo}/commits/{quote(ref, safe='')}"
    try:
        response = httpx.get(
            url,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=20,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise GitHubPipelineError("GitHub commit lookup failed") from exc
    if response.status_code in (404, 422):
        raise GitHubPipelineError("GitHub ref was not found")
    if response.status_code in (401, 403):
        raise GitHubPipelineError("GitHub authentication or permission was rejected")
    if response.status_code != 200:
        raise GitHubPipelineError(
            f"GitHub commit lookup failed (HTTP {response.status_code})"
        )
    try:
        sha = str(response.json()["sha"]).lower()
    except (ValueError, KeyError, TypeError) as exc:
        raise GitHubPipelineError("GitHub returned an invalid commit") from exc
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise GitHubPipelineError("GitHub returned an invalid commit SHA")
    return sha


def dispatch_github_workflow(
    repo: str,
    token: str,
    workflow: str,
    workflow_ref: str,
    inputs: dict[str, str],
) -> None:
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/"
        f"{quote(workflow, safe='')}/dispatches"
    )
    try:
        response = httpx.post(
            url,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            json={"ref": workflow_ref, "inputs": inputs},
            timeout=20,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise GitHubPipelineError("GitHub workflow dispatch failed") from exc
    if response.status_code in (401, 403):
        raise GitHubPipelineError("GitHub authentication or permission was rejected")
    if response.status_code == 404:
        raise GitHubPipelineError("GitHub workflow was not found")
    if response.status_code != 204:
        raise GitHubPipelineError(
            f"GitHub workflow dispatch failed (HTTP {response.status_code})"
        )


def install_admin_routes(
    app,
    engine,
    *,
    tables,
    encode_password,
    password_matches,
    hash_secret,
    new_token,
    new_enrollment_code,
    enforce_rate_limit,
    admin_key,
    ota_public_keys,
    install_origin,
    install_ca_file,
    demo=False,
):
    """Register the independent admin API and one-time package download."""
    admin_router = APIRouter(prefix="/api/admin")
    public_router = APIRouter()
    keys = parse_public_keys(ota_public_keys)
    accounts = tables["accounts"]
    viewer_sessions = tables["viewer_sessions"]
    vehicles = tables["vehicles"]
    vehicle_members = tables["vehicle_members"]
    devices = tables["devices"]
    passkeys = tables["passkeys"]
    firmware_releases = tables["firmware_releases"]
    device_component_versions = tables["device_component_versions"]
    ota_commands = tables["ota_commands"]
    enrollment_codes = tables["enrollment_codes"]

    def stamp():
        return int(time.time())

    def admin_view(row):
        role = row["role"]
        return {
            "id": row["id"],
            "email": row["email"],
            "role": role,
            "active": bool(row["active"]),
            "createdAt": row["created_at"],
            "lastLoginAt": row["last_login_at"],
            "permissions": sorted(PERMISSIONS.get(role, set())),
        }

    def permission_list(role):
        if role not in ADMIN_ROLES:
            raise HTTPException(503, "Unknown administrator role")
        return PERMISSIONS[role]

    def ensure_bootstrap_admin():
        if demo or not admin_key:
            return
        with engine.begin() as conn:
            count = conn.scalar(select(func.count()).select_from(admin_users))
            if count:
                return
            conn.execute(
                admin_users.insert().values(
                    id=str(uuid.uuid4()),
                    email=ADMIN_EMAIL,
                    password_hash=encode_password(admin_key),
                    role="super_admin",
                    active=True,
                    created_at=stamp(),
                )
            )

    def admin_audit_write(conn, admin, action, target_type="", target_id=None, req=None, detail=""):
        ip_hash = ""
        if req is not None:
            raw_ip = req.client.host if req.client else "unknown"
            ip_hash = hash_secret("admin-audit:" + raw_ip)
        conn.execute(
            admin_audit.insert().values(
                admin_id=admin["id"] if admin else None,
                action=action,
                target_type=target_type[:40],
                target_id=str(target_id)[:80] if target_id is not None else None,
                detail=str(detail or "")[:1000],
                ip_hash=ip_hash,
                created_at=stamp(),
            )
        )

    def admin_from_cookie(req):
        token = req.cookies.get(ADMIN_COOKIE)
        if not token:
            return None
        digest = hash_secret(token)
        now = stamp()
        with engine.connect() as conn:
            row = (
                conn.execute(
                    select(admin_sessions, admin_users)
                    .join(
                        admin_users,
                        admin_users.c.id == admin_sessions.c.admin_id,
                    )
                    .where(
                        admin_sessions.c.token_hash == digest,
                        admin_sessions.c.expires_at > now,
                        admin_users.c.active.is_(True),
                    )
                )
                .mappings()
                .first()
            )
        return row

    def admin_required(req: Request):
        row = admin_from_cookie(req)
        if row is None:
            raise HTTPException(401)
        permission_list(row["role"])
        return row

    def require(permission):
        def dependency(admin=Depends(admin_required)):
            if permission not in permission_list(admin["role"]):
                raise HTTPException(403, "Administrator permission denied")
            return admin

        return dependency

    def valid_email(value):
        email = value.strip().lower()
        if (
            len(email) < 3
            or "@" not in email
            or email.startswith("@")
            or email.endswith("@")
            or " " in email
        ):
            raise HTTPException(422, "Invalid email address")
        return email

    def set_admin_cookie(response, token):
        response.set_cookie(
            ADMIN_COOKIE,
            token,
            max_age=ADMIN_SESSION_SECONDS,
            path="/api/admin",
            secure=True,
            httponly=True,
            samesite="strict",
        )

    @admin_router.post("/session")
    def admin_login(data: AdminLogin, response: Response, req: Request):
        enforce_rate_limit(
            req,
            "admin-login",
            10,
            300,
            subject=(req.client.host if req.client else "unknown"),
        )
        with engine.connect() as conn:
            if data.key is not None:
                row = (
                    conn.execute(
                        select(admin_users)
                        .where(admin_users.c.email == ADMIN_EMAIL)
                        .limit(1)
                    )
                    .mappings()
                    .first()
                )
                candidate = data.key
            elif data.email is not None and data.password is not None:
                row = (
                    conn.execute(
                        select(admin_users).where(
                            admin_users.c.email == data.email.strip().lower()
                        )
                    )
                    .mappings()
                    .first()
                )
                candidate = data.password
            else:
                raise HTTPException(401)
        if (
            row is None
            or not row["active"]
            or not password_matches(row, candidate)
        ):
            raise HTTPException(401)
        now = stamp()
        token = new_token()
        with engine.begin() as conn:
            conn.execute(
                delete(admin_sessions).where(admin_sessions.c.expires_at <= now)
            )
            conn.execute(
                admin_sessions.insert().values(
                    token_hash=hash_secret(token),
                    admin_id=row["id"],
                    created_at=now,
                    expires_at=now + ADMIN_SESSION_SECONDS,
                )
            )
            conn.execute(
                update(admin_users)
                .where(admin_users.c.id == row["id"])
                .values(last_login_at=now)
            )
            admin_audit_write(
                conn,
                row,
                "admin.login",
                "admin",
                row["id"],
                req,
            )
        set_admin_cookie(response, token)
        current = dict(row)
        current["last_login_at"] = now
        return {"ok": True, "admin": admin_view(current)}

    @admin_router.get("/me")
    def admin_me(admin=Depends(admin_required)):
        return {"admin": admin_view(admin)}

    @admin_router.delete("/session")
    def admin_logout(req: Request, response: Response):
        token = req.cookies.get(ADMIN_COOKIE)
        if token:
            with engine.begin() as conn:
                conn.execute(
                    delete(admin_sessions).where(
                        admin_sessions.c.token_hash == hash_secret(token)
                    )
                )
        response.delete_cookie(
            ADMIN_COOKIE, path="/api/admin", secure=True, httponly=True, samesite="strict"
        )
        return {"ok": True}

    @admin_router.get("/overview")
    def admin_overview(admin=Depends(admin_required)):
        with engine.connect() as conn:
            views = {
                "accounts": accounts,
                "vehicles": vehicles,
                "devices": devices,
                "releases": firmware_releases,
                "releaseSets": release_sets,
                "packages": install_packages,
            }
            counts = {
                name: int(conn.scalar(select(func.count()).select_from(table)) or 0)
                for name, table in views.items()
            }
            counts["activeCommands"] = int(
                conn.scalar(
                    select(func.count()).select_from(ota_commands).where(
                        ota_commands.c.status.in_(("pending", "delivered"))
                    )
                )
                or 0
            )
            stable = conn.execute(
                select(release_channels, release_sets)
                .join(release_sets, release_sets.c.id == release_channels.c.release_set_id)
                .where(release_channels.c.channel == "stable")
            ).mappings().first()
        return {
            "overview": {
                **counts,
                "stableVersion": stable["version"] if stable else None,
                "configuredPublicOrigin": install_origin or None,
                "packageSigningConfigured": bool(keys),
                "packageCaConfigured": bool(install_ca_file),
            }
        }

    # ---- Owner account administration -----------------------------------

    def account_rows(query, limit=200):
        statement = select(accounts).order_by(accounts.c.created_at.desc()).limit(limit)
        if query:
            statement = statement.where(
                or_(accounts.c.email.ilike(f"%{query}%"), accounts.c.id == query)
            )
        with engine.connect() as conn:
            rows = conn.execute(statement).mappings().all()
            memberships = conn.execute(
                select(vehicle_members, vehicles)
                .join(vehicles, vehicles.c.id == vehicle_members.c.vehicle_id)
            ).mappings().all()
        by_account = {}
        for item in memberships:
            by_account.setdefault(item["account_id"], []).append(
                {
                    "vehicleId": item["vehicle_id"],
                    "vehicleName": item["name"],
                    "role": item["role"],
                }
            )
        return [
            {
                "id": row["id"],
                "email": row["email"],
                "active": row["disabled_at"] is None,
                "disabledAt": row["disabled_at"],
                "createdAt": row["created_at"],
                "vehicles": by_account.get(row["id"], []),
            }
            for row in rows
        ]

    @admin_router.get("/accounts")
    def admin_accounts(
        query: str = Query(default="", max_length=255),
        admin=Depends(require("accounts.read")),
    ):
        return {"accounts": account_rows(query.strip())}

    @admin_router.post("/accounts", status_code=201)
    def admin_create_account(
        payload: AdminAccountCreate,
        req: Request,
        admin=Depends(require("accounts.write")),
    ):
        email = valid_email(payload.email)
        now = stamp()
        account_id = str(uuid.uuid4())
        vehicle_id = str(uuid.uuid4()) if payload.vehicle_name.strip() else None
        try:
            with engine.begin() as conn:
                conn.execute(
                    accounts.insert().values(
                        id=account_id,
                        email=email,
                        password_hash=encode_password(payload.password),
                        is_bootstrap=False,
                        created_at=now,
                        disabled_at=None,
                    )
                )
                if vehicle_id:
                    conn.execute(
                        vehicles.insert().values(
                            id=vehicle_id,
                            name=payload.vehicle_name.strip(),
                            timezone="Asia/Shanghai",
                            created_at=now,
                        )
                    )
                    conn.execute(
                        vehicle_members.insert().values(
                            vehicle_id=vehicle_id,
                            account_id=account_id,
                            role="owner",
                            created_at=now,
                        )
                    )
                admin_audit_write(
                    conn,
                    admin,
                    "account.created",
                    "account",
                    account_id,
                    req,
                    "vehicle=" + (vehicle_id or "none"),
                )
        except IntegrityError:
            raise HTTPException(409, "Email already registered") from None
        return {"ok": True, "id": account_id, "vehicleId": vehicle_id}

    @admin_router.post("/accounts/{account_id}/disable")
    def admin_disable_account(
        account_id: str,
        req: Request,
        admin=Depends(require("accounts.write")),
    ):
        now = stamp()
        with engine.begin() as conn:
            changed = conn.execute(
                update(accounts)
                .where(accounts.c.id == account_id, accounts.c.disabled_at.is_(None))
                .values(disabled_at=now)
            )
            if changed.rowcount != 1:
                exists = conn.scalar(
                    select(accounts.c.id).where(accounts.c.id == account_id)
                )
                if not exists:
                    raise HTTPException(404)
                return {"ok": True, "alreadyDisabled": True}
            conn.execute(
                delete(viewer_sessions).where(viewer_sessions.c.account_id == account_id)
            )
            conn.execute(delete(passkeys).where(passkeys.c.account_id == account_id))
            admin_audit_write(conn, admin, "account.disabled", "account", account_id, req)
        return {"ok": True}

    @admin_router.post("/accounts/{account_id}/enable")
    def admin_enable_account(
        account_id: str,
        req: Request,
        admin=Depends(require("accounts.write")),
    ):
        with engine.begin() as conn:
            changed = conn.execute(
                update(accounts)
                .where(accounts.c.id == account_id, accounts.c.disabled_at.is_not(None))
                .values(disabled_at=None)
            )
            if changed.rowcount != 1:
                exists = conn.scalar(
                    select(accounts.c.id).where(accounts.c.id == account_id)
                )
                if not exists:
                    raise HTTPException(404)
                return {"ok": True, "alreadyEnabled": True}
            admin_audit_write(conn, admin, "account.enabled", "account", account_id, req)
        return {"ok": True}

    @admin_router.post("/accounts/{account_id}/reset-password")
    def admin_reset_password(
        account_id: str,
        payload: AdminPasswordReset,
        req: Request,
        admin=Depends(require("accounts.write")),
    ):
        with engine.begin() as conn:
            changed = conn.execute(
                update(accounts)
                .where(accounts.c.id == account_id)
                .values(password_hash=encode_password(payload.password))
            )
            if changed.rowcount != 1:
                raise HTTPException(404)
            conn.execute(
                delete(viewer_sessions).where(viewer_sessions.c.account_id == account_id)
            )
            admin_audit_write(
                conn, admin, "account.password_reset", "account", account_id, req
            )
        return {"ok": True}

    # ---- Vehicles, members, devices and short claim codes ----------------

    def vehicle_summary(conn, row):
        members = conn.execute(
            select(vehicle_members, accounts.c.email, accounts.c.disabled_at)
            .join(accounts, accounts.c.id == vehicle_members.c.account_id)
            .where(vehicle_members.c.vehicle_id == row["id"])
            .order_by(vehicle_members.c.created_at)
        ).mappings().all()
        device_rows = conn.execute(
            select(devices).where(devices.c.vehicle_id == row["id"])
        ).mappings().all()
        return {
            "id": row["id"],
            "name": row["name"],
            "timezone": row["timezone"],
            "createdAt": row["created_at"],
            "members": [
                {
                    "accountId": member["account_id"],
                    "email": member["email"],
                    "role": member["role"],
                    "active": member["disabled_at"] is None,
                }
                for member in members
            ],
            "deviceCount": sum(
                1 for device in device_rows if device["revoked_at"] is None
            ),
            "lastSeenAt": max(
                [
                    device["last_seen_at"]
                    for device in device_rows
                    if device["last_seen_at"]
                ],
                default=None,
            ),
        }

    @admin_router.get("/vehicles")
    def admin_vehicles(admin=Depends(require("vehicles.read"))):
        with engine.connect() as conn:
            rows = conn.execute(
                select(vehicles).order_by(vehicles.c.created_at.desc())
            ).mappings().all()
            result = [vehicle_summary(conn, row) for row in rows]
        return {"vehicles": result}

    @admin_router.post("/vehicles", status_code=201)
    def admin_create_vehicle(
        payload: AdminVehicleCreate,
        req: Request,
        admin=Depends(require("vehicles.write")),
    ):
        name = payload.name.strip()
        if not name:
            raise HTTPException(422, "Vehicle name is required")
        now = stamp()
        vehicle_id = str(uuid.uuid4())
        with engine.begin() as conn:
            if not conn.scalar(
                select(accounts.c.id).where(accounts.c.id == payload.ownerAccountId)
            ):
                raise HTTPException(404, "Owner account not found")
            conn.execute(
                vehicles.insert().values(
                    id=vehicle_id,
                    name=name,
                    timezone=payload.timezone,
                    created_at=now,
                )
            )
            conn.execute(
                vehicle_members.insert().values(
                    vehicle_id=vehicle_id,
                    account_id=payload.ownerAccountId,
                    role="owner",
                    created_at=now,
                )
            )
            admin_audit_write(
                conn, admin, "vehicle.created", "vehicle", vehicle_id, req
            )
        return {"ok": True, "id": vehicle_id}

    @admin_router.get("/vehicles/{vehicle_id}")
    def admin_vehicle_detail(
        vehicle_id: str,
        admin=Depends(require("vehicles.read")),
    ):
        with engine.connect() as conn:
            vehicle = (
                conn.execute(select(vehicles).where(vehicles.c.id == vehicle_id))
                .mappings()
                .first()
            )
            if vehicle is None:
                raise HTTPException(404)
            summary = vehicle_summary(conn, vehicle)
            device_rows = conn.execute(
                select(devices)
                .where(devices.c.vehicle_id == vehicle_id)
                .order_by(devices.c.created_at)
            ).mappings().all()
            device_ids = [device["id"] for device in device_rows]
            versions = (
                conn.execute(
                    select(device_component_versions).where(
                        device_component_versions.c.device_id.in_(device_ids)
                    )
                ).mappings().all()
                if device_ids
                else []
            )
            by_device = {}
            for item in versions:
                by_device.setdefault(item["device_id"], {})[item["component"]] = item[
                    "version"
                ]
            summary["devices"] = [
                {
                    "id": device["id"],
                    "name": device["name"],
                    "createdAt": device["created_at"],
                    "revokedAt": device["revoked_at"],
                    "lastSeenAt": device["last_seen_at"],
                    "agentVersion": device["agent_version"],
                    "components": by_device.get(device["id"], {}),
                }
                for device in device_rows
            ]
            claims = conn.execute(
                select(enrollment_codes)
                .where(enrollment_codes.c.vehicle_id == vehicle_id)
                .order_by(enrollment_codes.c.created_at.desc())
                .limit(30)
            ).mappings().all()
            summary["enrollmentCodes"] = [
                {
                    "createdAt": row["created_at"],
                    "expiresAt": row["expires_at"],
                    "consumedAt": row["consumed_at"],
                    "consumedName": row["consumed_name"],
                }
                for row in claims
            ]
            packages = conn.execute(
                select(install_packages)
                .where(install_packages.c.vehicle_id == vehicle_id)
                .order_by(install_packages.c.created_at.desc())
                .limit(30)
            ).mappings().all()
            summary["installPackages"] = [
                {
                    "id": row["id"],
                    "filename": row["filename"],
                    "sha256": row["sha256"],
                    "size": row["size"],
                    "createdAt": row["created_at"],
                    "expiresAt": row["expires_at"],
                    "downloadedAt": row["downloaded_at"],
                }
                for row in packages
            ]
        return {"vehicle": summary}

    @admin_router.post("/vehicles/{vehicle_id}/enrollment-codes", status_code=201)
    def admin_enrollment_code(
        vehicle_id: str,
        req: Request,
        admin=Depends(require("vehicles.write")),
    ):
        now = stamp()
        code = new_enrollment_code()
        with engine.begin() as conn:
            if not conn.scalar(select(vehicles.c.id).where(vehicles.c.id == vehicle_id)):
                raise HTTPException(404)
            owner_id = conn.scalar(
                select(vehicle_members.c.account_id).where(
                    vehicle_members.c.vehicle_id == vehicle_id,
                    vehicle_members.c.role == "owner",
                )
            )
            if not owner_id:
                raise HTTPException(409, "Vehicle has no owner account")
            conn.execute(
                enrollment_codes.insert().values(
                    code_hash=hash_secret(code),
                    vehicle_id=vehicle_id,
                    created_by_account_id=owner_id,
                    created_at=now,
                    expires_at=now + 600,
                )
            )
            admin_audit_write(
                conn,
                admin,
                "enrollment.created",
                "vehicle",
                vehicle_id,
                req,
                "short-lived add-device code",
            )
        return {"ok": True, "code": code, "expiresAt": now + 600}

    @admin_router.post("/vehicles/{vehicle_id}/devices/{device_id}/revoke")
    def admin_revoke_device(
        vehicle_id: str,
        device_id: str,
        req: Request,
        admin=Depends(require("vehicles.write")),
    ):
        now = stamp()
        with engine.begin() as conn:
            changed = conn.execute(
                update(devices)
                .where(
                    devices.c.id == device_id,
                    devices.c.vehicle_id == vehicle_id,
                    devices.c.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            if changed.rowcount != 1:
                raise HTTPException(404)
            conn.execute(
                update(ota_commands)
                .where(
                    ota_commands.c.device_id == device_id,
                    ota_commands.c.status.in_(("pending", "delivered")),
                )
                .values(status="expired", finished_at=now, reason="device revoked")
            )
            admin_audit_write(
                conn, admin, "device.revoked", "device", device_id, req
            )
        return {"ok": True}

    # ---- Signed firmware packages and release sets -----------------------

    def release_payload(row):
        return {
            "id": row["id"],
            "component": row["component"],
            "version": row["version"],
            "sha256": row["sha256"],
            "size": row["size"],
            "createdAt": row["created_at"],
        }

    @admin_router.get("/firmware-releases")
    def admin_firmware_releases(admin=Depends(require("catalog.read"))):
        with engine.connect() as conn:
            rows = conn.execute(
                select(
                    firmware_releases.c.id,
                    firmware_releases.c.component,
                    firmware_releases.c.version,
                    firmware_releases.c.sha256,
                    firmware_releases.c.size,
                    firmware_releases.c.created_at,
                ).order_by(
                    firmware_releases.c.component,
                    firmware_releases.c.created_at.desc(),
                )
            ).mappings().all()
        return {"releases": [release_payload(row) for row in rows]}

    @admin_router.post("/firmware-releases", status_code=201)
    async def admin_import_firmware_release(
        req: Request,
        component: str = Query(...),
        version: str = Query(...),
        admin=Depends(require("catalog.write")),
    ):
        if component not in COMPONENTS:
            raise HTTPException(422, "Unsupported OTA component")
        body = await req.body()
        if not keys:
            raise HTTPException(503, "OTA_PUBLIC_KEYS is not configured")
        try:
            verify_signed_package(body, component, version, keys)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        now = stamp()
        release_id = str(uuid.uuid4())
        digest = hashlib.sha256(body).hexdigest()
        try:
            with engine.begin() as conn:
                conn.execute(
                    firmware_releases.insert().values(
                        id=release_id,
                        component=component,
                        version=version,
                        sha256=digest,
                        size=len(body),
                        artifact=body,
                        created_by_account_id=admin["id"],
                        created_at=now,
                    )
                )
                admin_audit_write(
                    conn,
                    admin,
                    "firmware.imported",
                    "firmware_release",
                    release_id,
                    req,
                    f"{component}@{version} sha256={digest}",
                )
        except IntegrityError:
            raise HTTPException(409, "This component version already exists") from None
        return {
            "ok": True,
            "release": {
                "id": release_id,
                "component": component,
                "version": version,
                "sha256": digest,
                "size": len(body),
                "createdAt": now,
            },
        }

    def release_set_rows(conn, release_set_id=None):
        statement = select(release_sets).order_by(release_sets.c.created_at.desc())
        if release_set_id is not None:
            statement = statement.where(release_sets.c.id == release_set_id)
        sets = conn.execute(statement).mappings().all()
        if not sets:
            return []
        ids = [row["id"] for row in sets]
        component_rows = conn.execute(
            select(
                release_set_components.c.release_set_id,
                release_set_components.c.component,
                firmware_releases.c.id.label("release_id"),
                firmware_releases.c.version,
                firmware_releases.c.sha256,
                firmware_releases.c.size,
            )
            .join(
                firmware_releases,
                firmware_releases.c.id == release_set_components.c.firmware_release_id,
            )
            .where(release_set_components.c.release_set_id.in_(ids))
            .order_by(release_set_components.c.component)
        ).mappings().all()
        channels = conn.execute(select(release_channels)).mappings().all()
        by_set = {}
        for item in component_rows:
            by_set.setdefault(item["release_set_id"], []).append(
                {
                    "component": item["component"],
                    "releaseId": item["release_id"],
                    "version": item["version"],
                    "sha256": item["sha256"],
                    "size": item["size"],
                }
            )
        channels_by_set = {}
        for item in channels:
            channels_by_set.setdefault(item["release_set_id"], []).append(item["channel"])
        return [
            {
                "id": row["id"],
                "version": row["version"],
                "title": row["title"],
                "notes": row["notes"],
                "status": row["status"],
                "createdAt": row["created_at"],
                "publishedAt": row["published_at"],
                "components": by_set.get(row["id"], []),
                "channels": sorted(channels_by_set.get(row["id"], [])),
            }
            for row in sets
        ]

    @admin_router.get("/release-sets")
    def admin_release_sets(admin=Depends(require("catalog.read"))):
        with engine.connect() as conn:
            return {"releaseSets": release_set_rows(conn)}

    @admin_router.post("/release-sets", status_code=201)
    def admin_create_release_set(
        payload: ReleaseSetCreate,
        req: Request,
        admin=Depends(require("catalog.write")),
    ):
        if set(payload.components) != set(COMPONENTS):
            raise HTTPException(422, "A release set must select both OTA components")
        release_ids = list(payload.components.values())
        if len(set(release_ids)) != len(release_ids):
            raise HTTPException(422, "Component releases must be distinct")
        now = stamp()
        release_set_id = str(uuid.uuid4())
        try:
            with engine.begin() as conn:
                rows = conn.execute(
                    select(firmware_releases).where(
                        firmware_releases.c.id.in_(release_ids)
                    )
                ).mappings().all()
                by_id = {row["id"]: row for row in rows}
                if len(by_id) != len(release_ids):
                    raise HTTPException(404, "A selected component release was not found")
                for component, release_id in payload.components.items():
                    if by_id[release_id]["component"] != component:
                        raise HTTPException(422, "A component release is assigned to the wrong component")
                conn.execute(
                    release_sets.insert().values(
                        id=release_set_id,
                        version=payload.version,
                        title=payload.title.strip(),
                        notes=payload.notes.strip(),
                        status="draft",
                        created_by_admin_id=admin["id"],
                        created_at=now,
                    )
                )
                for component in COMPONENTS:
                    conn.execute(
                        release_set_components.insert().values(
                            release_set_id=release_set_id,
                            component=component,
                            firmware_release_id=payload.components[component],
                        )
                    )
                admin_audit_write(
                    conn,
                    admin,
                    "release_set.created",
                    "release_set",
                    release_set_id,
                    req,
                    f"version={payload.version}",
                )
        except IntegrityError:
            raise HTTPException(409, "This release set version already exists") from None
        with engine.connect() as conn:
            result = release_set_rows(conn, release_set_id)[0]
        return {"ok": True, "releaseSet": result}

    @admin_router.post("/release-sets/{release_set_id}/publish")
    def admin_publish_release_set(
        release_set_id: str,
        payload: ReleasePublish,
        req: Request,
        admin=Depends(admin_required),
    ):
        required = f"catalog.publish.{payload.channel}"
        if required not in permission_list(admin["role"]):
            raise HTTPException(403, "Administrator permission denied")
        now = stamp()
        with engine.begin() as conn:
            row = (
                conn.execute(
                    select(release_sets).where(release_sets.c.id == release_set_id)
                )
                .mappings()
                .first()
            )
            if row is None:
                raise HTTPException(404)
            if row["status"] == "yanked":
                raise HTTPException(409, "A yanked release set cannot be republished")
            if payload.channel == "stable" and row["status"] == "draft":
                raise HTTPException(409, "Publish a candidate to beta before stable approval")
            active = (
                conn.execute(
                    select(release_channels.c.channel).where(
                        release_channels.c.release_set_id == release_set_id
                    )
                )
                .scalars()
                .all()
            )
            if row["status"] in ("published", "draft") and len(active) < len(COMPONENTS):
                count = conn.scalar(
                    select(func.count())
                    .select_from(release_set_components)
                    .where(release_set_components.c.release_set_id == release_set_id)
                )
                if count != len(COMPONENTS):
                    raise HTTPException(409, "Release set is incomplete")
            conn.execute(
                delete(release_channels).where(release_channels.c.channel == payload.channel)
            )
            conn.execute(
                release_channels.insert().values(
                    channel=payload.channel,
                    release_set_id=release_set_id,
                    updated_by_admin_id=admin["id"],
                    updated_at=now,
                )
            )
            conn.execute(
                update(release_sets)
                .where(release_sets.c.id == release_set_id)
                .values(
                    status="published",
                    published_at=row["published_at"] or now,
                )
            )
            admin_audit_write(
                conn,
                admin,
                "release.channel.updated",
                "release_set",
                release_set_id,
                req,
                f"channel={payload.channel}",
            )
        with engine.connect() as conn:
            result = release_set_rows(conn, release_set_id)[0]
        return {"ok": True, "releaseSet": result}

    @admin_router.post("/release-sets/{release_set_id}/yank")
    def admin_yank_release_set(
        release_set_id: str,
        req: Request,
        admin=Depends(require("catalog.yank")),
    ):
        now = stamp()
        with engine.begin() as conn:
            row = (
                conn.execute(
                    select(release_sets).where(release_sets.c.id == release_set_id)
                )
                .mappings()
                .first()
            )
            if row is None:
                raise HTTPException(404)
            if row["status"] == "yanked":
                return {"ok": True, "alreadyYanked": True}
            release_ids = conn.execute(
                select(release_set_components.c.firmware_release_id).where(
                    release_set_components.c.release_set_id == release_set_id
                )
            ).scalars().all()
            conn.execute(
                update(release_sets)
                .where(release_sets.c.id == release_set_id)
                .values(status="yanked")
            )
            conn.execute(
                delete(release_channels).where(
                    release_channels.c.release_set_id == release_set_id
                )
            )
            conn.execute(
                delete(install_packages).where(
                    install_packages.c.release_set_id == release_set_id
                )
            )
            if release_ids:
                conn.execute(
                    update(ota_commands)
                    .where(
                        ota_commands.c.release_id.in_(release_ids),
                        ota_commands.c.status.in_(("pending", "delivered")),
                    )
                    .values(status="expired", finished_at=now, reason="release yanked")
                )
            admin_audit_write(
                conn,
                admin,
                "release_set.yanked",
                "release_set",
                release_set_id,
                req,
                f"version={row['version']}",
            )
        return {"ok": True}

    @admin_router.get("/channels")
    def admin_channels(admin=Depends(require("catalog.read"))):
        with engine.connect() as conn:
            channels = conn.execute(
                select(release_channels).order_by(release_channels.c.channel)
            ).mappings().all()
            sets = {row["id"]: row for row in release_set_rows(conn)}
        return {
            "channels": [
                {
                    "channel": row["channel"],
                    "releaseSetId": row["release_set_id"],
                    "updatedAt": row["updated_at"],
                    "releaseSet": sets.get(row["release_set_id"]),
                }
                for row in channels
            ]
        }

    # ---- Server-side installation packages ------------------------------

    def active_channel_release(conn, channel):
        return (
            conn.execute(
                select(release_sets)
                .join(
                    release_channels,
                    release_channels.c.release_set_id == release_sets.c.id,
                )
                .where(
                    release_channels.c.channel == channel,
                    release_sets.c.status == "published",
                )
            )
            .mappings()
            .first()
        )

    @admin_router.get("/install-packages")
    def admin_install_packages(admin=Depends(require("packages.read"))):
        with engine.connect() as conn:
            rows = conn.execute(
                select(
                    install_packages.c.id,
                    install_packages.c.vehicle_id,
                    install_packages.c.release_set_id,
                    install_packages.c.filename,
                    install_packages.c.sha256,
                    install_packages.c.size,
                    install_packages.c.created_at,
                    install_packages.c.expires_at,
                    install_packages.c.downloaded_at,
                    vehicles.c.name.label("vehicle_name"),
                    release_sets.c.version.label("release_version"),
                )
                .join(vehicles, vehicles.c.id == install_packages.c.vehicle_id)
                .join(
                    release_sets,
                    release_sets.c.id == install_packages.c.release_set_id,
                )
                .order_by(install_packages.c.created_at.desc())
                .limit(200)
            ).mappings().all()
        return {
            "packages": [
                {
                    "id": row["id"],
                    "vehicleId": row["vehicle_id"],
                    "vehicleName": row["vehicle_name"],
                    "releaseSetId": row["release_set_id"],
                    "releaseVersion": row["release_version"],
                    "filename": row["filename"],
                    "sha256": row["sha256"],
                    "size": row["size"],
                    "createdAt": row["created_at"],
                    "expiresAt": row["expires_at"],
                    "downloadedAt": row["downloaded_at"],
                }
                for row in rows
            ]
        }

    @admin_router.post("/vehicles/{vehicle_id}/install-packages", status_code=201)
    def admin_create_install_package(
        vehicle_id: str,
        payload: InstallPackageCreate,
        req: Request,
        admin=Depends(require("packages.write")),
    ):
        now = stamp()
        expires_at = now + payload.expiresHours * 3600
        release_set_id = payload.releaseSetId
        with engine.connect() as conn:
            vehicle = (
                conn.execute(select(vehicles).where(vehicles.c.id == vehicle_id))
                .mappings()
                .first()
            )
            if vehicle is None:
                raise HTTPException(404, "Vehicle not found")
            if release_set_id:
                selected = (
                    conn.execute(
                        select(release_sets).where(release_sets.c.id == release_set_id)
                    )
                    .mappings()
                    .first()
                )
                if selected is None:
                    raise HTTPException(404, "Release set not found")
                if selected["status"] != "published":
                    raise HTTPException(409, "Only a published release set can be packaged")
                channelled = conn.scalar(
                    select(release_channels.c.channel).where(
                        release_channels.c.release_set_id == release_set_id
                    )
                )
                if not channelled:
                    raise HTTPException(409, "Release set is not assigned to a channel")
            else:
                selected = active_channel_release(conn, "stable")
                if selected is None:
                    raise HTTPException(409, "No stable release is published")
                release_set_id = selected["id"]
            release_components = conn.execute(
                select(
                    release_set_components.c.component,
                    firmware_releases.c.version,
                    firmware_releases.c.artifact,
                )
                .join(
                    firmware_releases,
                    firmware_releases.c.id
                    == release_set_components.c.firmware_release_id,
                )
                .where(release_set_components.c.release_set_id == release_set_id)
            ).mappings().all()
            owner_id = conn.scalar(
                select(vehicle_members.c.account_id).where(
                    vehicle_members.c.vehicle_id == vehicle_id,
                    vehicle_members.c.role == "owner",
                )
            )
        if not owner_id:
            raise HTTPException(409, "Vehicle has no owner account")
        by_component = {row["component"]: row for row in release_components}
        if set(by_component) != set(COMPONENTS):
            raise HTTPException(409, "Release set does not contain both components")
        if not install_origin.startswith("https://"):
            raise HTTPException(
                409,
                "SERVER_PUBLIC_ORIGIN must be an HTTPS origin before generating a package for the vehicle agent",
            )
        claim_code = new_enrollment_code()
        try:
            archive = build_install_zip(
                origin=install_origin,
                claim_code=claim_code,
                device_name="CloudTouareg car agent",
                agent_package=by_component["cloudtouareg-agent"]["artifact"],
                agent_version=by_component["cloudtouareg-agent"]["version"],
                collector_package=by_component["CloudTouaregSense.jar"]["artifact"],
                collector_version=by_component["CloudTouaregSense.jar"]["version"],
                public_keys=keys,
                ca_file=install_ca_file or None,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        digest = hashlib.sha256(archive).hexdigest()
        download_token = new_token()
        package_id = str(uuid.uuid4())
        filename = f"cloudtouareg-install-{selected['version']}-{package_id[:8]}.zip"
        try:
            with engine.begin() as conn:
                conn.execute(
                    enrollment_codes.insert().values(
                        code_hash=hash_secret(claim_code),
                        vehicle_id=vehicle_id,
                        created_by_account_id=owner_id,
                        created_at=now,
                        expires_at=expires_at,
                    )
                )
                conn.execute(
                    install_packages.insert().values(
                        id=package_id,
                        vehicle_id=vehicle_id,
                        release_set_id=release_set_id,
                        claim_code_hash=hash_secret(claim_code),
                        download_token_hash=hash_secret(download_token),
                        filename=filename,
                        sha256=digest,
                        size=len(archive),
                        artifact=archive,
                        created_by_admin_id=admin["id"],
                        created_at=now,
                        expires_at=expires_at,
                    )
                )
                admin_audit_write(
                    conn,
                    admin,
                    "install_package.created",
                    "install_package",
                    package_id,
                    req,
                    f"vehicle={vehicle_id} release_set={release_set_id} sha256={digest}",
                )
        except IntegrityError:
            raise HTTPException(409, "Could not reserve this install package") from None
        return {
            "ok": True,
            "package": {
                "id": package_id,
                "vehicleId": vehicle_id,
                "releaseSetId": release_set_id,
                "releaseVersion": selected["version"],
                "filename": filename,
                "sha256": digest,
                "size": len(archive),
                "createdAt": now,
                "expiresAt": expires_at,
                "downloadPath": f"/api/install-packages/{download_token}",
            },
        }

    @public_router.get("/api/install-packages/{token}")
    def download_install_package(token: str):
        now = stamp()
        digest = hash_secret(token)
        with engine.begin() as conn:
            row = (
                conn.execute(
                    select(install_packages).where(
                        install_packages.c.download_token_hash == digest
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                raise HTTPException(404)
            if row["expires_at"] <= now or row["downloaded_at"] is not None:
                raise HTTPException(410, "Install package link has expired or was already used")
            changed = conn.execute(
                update(install_packages)
                .where(
                    install_packages.c.id == row["id"],
                    install_packages.c.downloaded_at.is_(None),
                    install_packages.c.expires_at > now,
                )
                .values(downloaded_at=now)
            )
            if changed.rowcount != 1:
                raise HTTPException(410, "Install package link was already used")
        return Response(
            content=row["artifact"],
            media_type="application/zip",
            headers={
                "X-Content-SHA256": row["sha256"],
                "Content-Disposition": f'attachment; filename="{row["filename"]}"',
                "Content-Length": str(row["size"]),
            },
        )

    # ---- Audit and administrator management ------------------------------

    @admin_router.get("/audit")
    def admin_audit_list(
        limit: int = Query(default=100, ge=1, le=200),
        admin=Depends(require("audit.read")),
    ):
        with engine.connect() as conn:
            rows = conn.execute(
                select(admin_audit, admin_users.c.email)
                .join(
                    admin_users,
                    admin_users.c.id == admin_audit.c.admin_id,
                    isouter=True,
                )
                .order_by(admin_audit.c.id.desc())
                .limit(limit)
            ).mappings().all()
        return {
            "events": [
                {
                    "id": row["id"],
                    "adminId": row["admin_id"],
                    "adminEmail": row["email"],
                    "action": row["action"],
                    "targetType": row["target_type"],
                    "targetId": row["target_id"],
                    "detail": row["detail"],
                    "createdAt": row["created_at"],
                }
                for row in rows
            ]
        }

    @admin_router.get("/admins")
    def admin_users_list(admin=Depends(require("admins.read"))):
        with engine.connect() as conn:
            rows = conn.execute(
                select(admin_users).order_by(admin_users.c.created_at)
            ).mappings().all()
        return {"admins": [admin_view(row) for row in rows]}

    @admin_router.post("/admins", status_code=201)
    def admin_users_create(
        payload: AdminUserCreate,
        req: Request,
        admin=Depends(require("admins.write")),
    ):
        email = valid_email(payload.email)
        now = stamp()
        admin_id = str(uuid.uuid4())
        try:
            with engine.begin() as conn:
                conn.execute(
                    admin_users.insert().values(
                        id=admin_id,
                        email=email,
                        password_hash=encode_password(payload.password),
                        role=payload.role,
                        active=True,
                        created_at=now,
                    )
                )
                admin_audit_write(
                    conn,
                    admin,
                    "admin.created",
                    "admin",
                    admin_id,
                    req,
                    f"role={payload.role}",
                )
        except IntegrityError:
            raise HTTPException(409, "Administrator email already exists") from None
        return {"ok": True, "id": admin_id, "role": payload.role}

    @admin_router.post("/admins/{admin_id}/disable")
    def admin_users_disable(
        admin_id: str,
        req: Request,
        admin=Depends(require("admins.write")),
    ):
        if admin_id == admin["id"]:
            raise HTTPException(409, "Cannot disable the current administrator")
        with engine.begin() as conn:
            changed = conn.execute(
                update(admin_users)
                .where(admin_users.c.id == admin_id, admin_users.c.active.is_(True))
                .values(active=False)
            )
            if changed.rowcount != 1:
                raise HTTPException(404)
            conn.execute(delete(admin_sessions).where(admin_sessions.c.admin_id == admin_id))
            admin_audit_write(conn, admin, "admin.disabled", "admin", admin_id, req)
        return {"ok": True}

    # ---- Optional self-hosted GitHub build pipeline ----------------------

    def github_settings():
        repo = os.getenv("GITHUB_REPOSITORY", "").strip()
        token = os.getenv("GITHUB_TOKEN", "").strip()
        workflow = os.getenv("GITHUB_WORKFLOW_FILE", "release-build.yml").strip()
        workflow_ref = os.getenv("GITHUB_WORKFLOW_REF", "main").strip()
        callback_token = os.getenv("BUILD_CALLBACK_TOKEN", "").strip()
        ready = bool(
            repo
            and "/" in repo
            and token
            and workflow
            and workflow_ref
            and len(callback_token) >= 32
        )
        return {
            "repo": repo,
            "token": token,
            "workflow": workflow,
            "workflow_ref": workflow_ref,
            "callback_ready": len(callback_token) >= 32,
            "ready": ready,
        }

    def build_view(row, artifacts):
        return {
            "id": row["id"],
            "sourceRepo": row["source_repo"],
            "sourceRef": row["source_ref"],
            "sourceSha": row["source_sha"],
            "workflow": row["workflow"],
            "version": row["release_version"],
            "title": row["release_title"],
            "status": row["status"],
            "error": row["error"],
            "requestedByAdminId": row["requested_by_admin_id"],
            "createdAt": row["created_at"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "artifacts": artifacts,
        }

    def build_rows(conn, build_id=None):
        statement = select(build_jobs).order_by(build_jobs.c.created_at.desc()).limit(50)
        if build_id is not None:
            statement = statement.where(build_jobs.c.id == build_id)
        jobs = conn.execute(statement).mappings().all()
        if not jobs:
            return []
        ids = [row["id"] for row in jobs]
        artifacts = conn.execute(
            select(
                build_artifacts.c.build_id,
                build_artifacts.c.component,
                build_artifacts.c.version,
                build_artifacts.c.sha256,
                build_artifacts.c.size,
                build_artifacts.c.created_at,
            )
            .where(build_artifacts.c.build_id.in_(ids))
            .order_by(build_artifacts.c.component)
        ).mappings().all()
        by_build = {}
        for item in artifacts:
            by_build.setdefault(item["build_id"], []).append(
                {
                    "component": item["component"],
                    "version": item["version"],
                    "sha256": item["sha256"],
                    "size": item["size"],
                    "createdAt": item["created_at"],
                }
            )
        return [build_view(row, by_build.get(row["id"], [])) for row in jobs]

    @admin_router.get("/builds")
    def admin_builds(admin=Depends(require("builds.read"))):
        configuration = github_settings()
        with engine.connect() as conn:
            builds = build_rows(conn)
        return {
            "builds": builds,
            "configuration": {
                "repository": configuration["repo"] or None,
                "workflow": configuration["workflow"],
                "workflowRef": configuration["workflow_ref"],
                "callbackReady": configuration["callback_ready"],
                "ready": configuration["ready"],
            },
        }

    @admin_router.post("/builds", status_code=201)
    def admin_create_build(
        payload: BuildCreate,
        req: Request,
        admin=Depends(require("builds.write")),
    ):
        configuration = github_settings()
        if not configuration["ready"]:
            raise HTTPException(
                503,
                "Configure GITHUB_REPOSITORY, GITHUB_TOKEN, workflow settings and BUILD_CALLBACK_TOKEN first",
            )
        source_ref = payload.sourceRef.strip()
        if (
            not source_ref
            or any(ord(ch) < 33 for ch in source_ref)
            or len(source_ref) > 160
        ):
            raise HTTPException(422, "Invalid source ref")
        now = stamp()
        build_id = str(uuid.uuid4())
        with engine.begin() as conn:
            conn.execute(
                build_jobs.insert().values(
                    id=build_id,
                    source_repo=configuration["repo"],
                    source_ref=source_ref,
                    source_sha=None,
                    workflow=configuration["workflow"],
                    release_version=payload.version,
                    release_title=payload.title.strip(),
                    status="queued",
                    requested_by_admin_id=admin["id"],
                    created_at=now,
                    error="",
                )
            )
            admin_audit_write(
                conn,
                admin,
                "build.requested",
                "build",
                build_id,
                req,
                f"version={payload.version} ref={source_ref}",
            )
        try:
            source_sha = resolve_github_ref(
                configuration["repo"], configuration["token"], source_ref
            )
            with engine.begin() as conn:
                conn.execute(
                    update(build_jobs)
                    .where(build_jobs.c.id == build_id)
                    .values(
                        source_sha=source_sha,
                        status="dispatched",
                        started_at=now,
                    )
                )
            dispatch_github_workflow(
                configuration["repo"],
                configuration["token"],
                configuration["workflow"],
                configuration["workflow_ref"],
                {
                    "build_id": build_id,
                    "source_sha": source_sha,
                    "version": payload.version,
                    "title": payload.title.strip(),
                },
            )
        except GitHubPipelineError as exc:
            with engine.begin() as conn:
                conn.execute(
                    update(build_jobs)
                    .where(build_jobs.c.id == build_id)
                    .values(
                        status="failed",
                        finished_at=stamp(),
                        error=str(exc)[:1000],
                    )
                )
                admin_audit_write(
                    conn,
                    admin,
                    "build.dispatch_failed",
                    "build",
                    build_id,
                    req,
                    str(exc),
                )
            code = 422 if "not found" in str(exc).lower() else 502
            raise HTTPException(code, str(exc)) from None
        with engine.begin() as conn:
            admin_audit_write(
                conn,
                admin,
                "build.dispatched",
                "build",
                build_id,
                req,
                f"source_sha={source_sha}",
            )
        with engine.connect() as conn:
            result = build_rows(conn, build_id)[0]
        return {"ok": True, "build": result}

    def require_build_callback_token(provided):
        expected = os.getenv("BUILD_CALLBACK_TOKEN", "").strip()
        if len(expected) < 32:
            raise HTTPException(503, "Build callback is not configured")
        if not provided or not secrets.compare_digest(provided, expected):
            raise HTTPException(401, "Invalid build callback token")

    @public_router.post("/api/build-callback/builds/{build_id}")
    async def complete_build(
        build_id: str,
        req: Request,
        x_build_token: str = Header(default="", alias="X-Build-Token"),
    ):
        require_build_callback_token(x_build_token)
        if not keys:
            raise HTTPException(503, "OTA_PUBLIC_KEYS is not configured")
        body = await req.body()
        if len(body) > 18 * 1024 * 1024:
            raise HTTPException(413, "Build callback is too large")
        try:
            payload = BuildCallback.model_validate_json(body)
        except ValidationError:
            raise HTTPException(422, "Invalid build callback payload") from None
        with engine.connect() as conn:
            job = (
                conn.execute(
                    select(build_jobs).where(build_jobs.c.id == build_id)
                )
                .mappings()
                .first()
            )
        if job is None:
            raise HTTPException(404)
        by_component = {item.component: item for item in payload.components}
        if set(by_component) != set(COMPONENTS):
            raise HTTPException(422, "Both OTA components are required")
        if payload.sourceSha != job["source_sha"]:
            raise HTTPException(422, "Build source SHA does not match the pinned commit")
        if any(item.version != job["release_version"] for item in payload.components):
            raise HTTPException(422, "Component version does not match the build")
        decoded = {}
        for component, item in by_component.items():
            try:
                package = base64.b64decode(item.packageBase64, validate=True)
                verify_signed_package(package, component, item.version, keys)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(422, f"Signed build artifact rejected: {exc}") from None
            decoded[component] = package
        with engine.connect() as conn:
            existing_artifacts = conn.execute(
                select(build_artifacts).where(build_artifacts.c.build_id == build_id)
            ).mappings().all()
            existing_releases = conn.execute(
                select(firmware_releases.c.id, firmware_releases.c.component).where(
                    firmware_releases.c.component.in_(COMPONENTS),
                    firmware_releases.c.version == job["release_version"],
                )
            ).mappings().all()
        if job["status"] == "succeeded":
            existing_hashes = {
                item["component"]: item["sha256"] for item in existing_artifacts
            }
            new_hashes = {
                component: hashlib.sha256(package).hexdigest()
                for component, package in decoded.items()
            }
            if existing_hashes == new_hashes:
                return {
                    "ok": True,
                    "idempotent": True,
                    "buildId": build_id,
                    "releaseIds": {
                        item["component"]: item["id"] for item in existing_releases
                    },
                }
            raise HTTPException(409, "Build already completed with different artifacts")
        if job["status"] not in ("dispatched", "running"):
            raise HTTPException(409, "Build is not accepting artifacts")
        now = stamp()
        try:
            with engine.begin() as conn:
                release_ids = {}
                for component in COMPONENTS:
                    package = decoded[component]
                    digest = hashlib.sha256(package).hexdigest()
                    artifact_id = str(uuid.uuid4())
                    release_id = str(uuid.uuid4())
                    conn.execute(
                        build_artifacts.insert().values(
                            id=artifact_id,
                            build_id=build_id,
                            component=component,
                            version=job["release_version"],
                            sha256=digest,
                            size=len(package),
                            artifact=package,
                            created_at=now,
                        )
                    )
                    conn.execute(
                        firmware_releases.insert().values(
                            id=release_id,
                            component=component,
                            version=job["release_version"],
                            sha256=digest,
                            size=len(package),
                            artifact=package,
                            created_by_account_id=job["requested_by_admin_id"],
                            created_at=now,
                        )
                    )
                    release_ids[component] = release_id
                conn.execute(
                    update(build_jobs)
                    .where(build_jobs.c.id == build_id)
                    .values(status="succeeded", finished_at=now, error="")
                )
                admin_audit_write(
                    conn,
                    {"id": job["requested_by_admin_id"]},
                    "build.completed",
                    "build",
                    build_id,
                    req,
                    "components=" + ",".join(COMPONENTS),
                )
        except IntegrityError:
            with engine.begin() as conn:
                conn.execute(
                    update(build_jobs)
                    .where(build_jobs.c.id == build_id)
                    .values(
                        status="failed",
                        finished_at=stamp(),
                        error="A component version already exists",
                    )
                )
            raise HTTPException(
                409, "A component version already exists; bump the build version"
            ) from None
        return {
            "ok": True,
            "buildId": build_id,
            "releaseIds": release_ids,
        }

    @public_router.post("/api/build-callback/builds/{build_id}/fail")
    async def fail_build(
        build_id: str,
        req: Request,
        x_build_token: str = Header(default="", alias="X-Build-Token"),
    ):
        require_build_callback_token(x_build_token)
        body = await req.body()
        if len(body) > 8192:
            raise HTTPException(413, "Build failure callback is too large")
        try:
            payload = BuildFailure.model_validate_json(body)
        except ValidationError:
            raise HTTPException(422, "Invalid build failure payload") from None
        now = stamp()
        with engine.begin() as conn:
            job = (
                conn.execute(
                    select(build_jobs).where(build_jobs.c.id == build_id)
                )
                .mappings()
                .first()
            )
            if job is None:
                raise HTTPException(404)
            if job["status"] == "succeeded":
                raise HTTPException(409, "A completed build cannot be failed")
            conn.execute(
                update(build_jobs)
                .where(build_jobs.c.id == build_id)
                .values(status="failed", finished_at=now, error=payload.error)
            )
            admin_audit_write(
                conn,
                {"id": job["requested_by_admin_id"]},
                "build.failed",
                "build",
                build_id,
                req,
                payload.error[:500],
            )
        return {"ok": True}

    app.include_router(admin_router)
    app.include_router(public_router)
    return {"ensure_bootstrap_admin": ensure_bootstrap_admin}

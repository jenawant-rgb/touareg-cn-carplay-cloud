"""Separate administrator identity, build/release catalog and install packages.

Admin authentication is deliberately independent from vehicle-owner sessions.
The private OTA signing key never lives in this database or in the API process.
"""

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    UniqueConstraint,
)

ADMIN_DB = MetaData()

admin_users = Table(
    "admin_users",
    ADMIN_DB,
    Column("id", String(36), primary_key=True),
    Column("email", String(255), nullable=False, unique=True, index=True),
    Column("password_hash", String(255), nullable=False),
    Column("role", String(30), nullable=False),
    Column("active", Boolean, nullable=False, default=True),
    Column("created_at", BigInteger, nullable=False),
    Column("last_login_at", BigInteger, nullable=True),
)

admin_sessions = Table(
    "admin_sessions",
    ADMIN_DB,
    Column("token_hash", String(64), primary_key=True),
    Column("admin_id", String(36), nullable=False, index=True),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
)

admin_audit = Table(
    "admin_audit",
    ADMIN_DB,
    Column("id", Integer, primary_key=True),
    Column("admin_id", String(36), nullable=True, index=True),
    Column("action", String(80), nullable=False),
    Column("target_type", String(40), nullable=False, default=""),
    Column("target_id", String(80), nullable=True),
    Column("detail", String(1000), nullable=False, default=""),
    Column("ip_hash", String(64), nullable=False, default=""),
    Column("created_at", BigInteger, nullable=False),
)

build_jobs = Table(
    "build_jobs",
    ADMIN_DB,
    Column("id", String(36), primary_key=True),
    Column("source_repo", String(160), nullable=False),
    Column("source_ref", String(160), nullable=False),
    Column("source_sha", String(64), nullable=True),
    Column("workflow", String(160), nullable=False, default=""),
    Column("release_version", String(64), nullable=False, default=""),
    Column("release_title", String(200), nullable=False, default=""),
    Column("status", String(20), nullable=False, default="queued"),
    Column("requested_by_admin_id", String(36), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("started_at", BigInteger, nullable=True),
    Column("finished_at", BigInteger, nullable=True),
    Column("error", String(1000), nullable=False, default=""),
)

build_artifacts = Table(
    "build_artifacts",
    ADMIN_DB,
    Column("id", String(36), primary_key=True),
    Column("build_id", String(36), nullable=False, index=True),
    Column("component", String(60), nullable=False),
    Column("version", String(64), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("size", Integer, nullable=False),
    Column("artifact", LargeBinary, nullable=False),
    Column("created_at", BigInteger, nullable=False),
    UniqueConstraint("build_id", "component", name="uq_build_artifact_component"),
)

release_sets = Table(
    "release_sets",
    ADMIN_DB,
    Column("id", String(36), primary_key=True),
    Column("version", String(80), nullable=False, unique=True),
    Column("title", String(200), nullable=False, default=""),
    Column("notes", String(2000), nullable=False, default=""),
    Column("status", String(20), nullable=False, default="draft"),
    Column("created_by_admin_id", String(36), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("published_at", BigInteger, nullable=True),
)

release_set_components = Table(
    "release_set_components",
    ADMIN_DB,
    Column("release_set_id", String(36), primary_key=True),
    Column("component", String(60), primary_key=True),
    Column("firmware_release_id", String(36), nullable=False),
)

release_channels = Table(
    "release_channels",
    ADMIN_DB,
    Column("channel", String(20), primary_key=True),
    Column("release_set_id", String(36), nullable=False),
    Column("updated_by_admin_id", String(36), nullable=False),
    Column("updated_at", BigInteger, nullable=False),
)

install_packages = Table(
    "install_packages",
    ADMIN_DB,
    Column("id", String(36), primary_key=True),
    Column("vehicle_id", String(36), nullable=False, index=True),
    Column("release_set_id", String(36), nullable=False),
    Column("claim_code_hash", String(64), nullable=False),
    Column("download_token_hash", String(64), nullable=False, unique=True),
    Column("filename", String(200), nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("size", Integer, nullable=False),
    Column("artifact", LargeBinary, nullable=False),
    Column("created_by_admin_id", String(36), nullable=False),
    Column("created_at", BigInteger, nullable=False),
    Column("expires_at", BigInteger, nullable=False),
    Column("downloaded_at", BigInteger, nullable=True),
)

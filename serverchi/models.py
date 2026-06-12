"""Control-plane database models: apps, their env vars, and deployments."""

import enum
from datetime import datetime, timezone

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class AppStatus(str, enum.Enum):
    new = "new"
    building = "building"
    running = "running"
    stopped = "stopped"
    crashed = "crashed"
    destroyed = "destroyed"


class DeploymentStatus(str, enum.Enum):
    queued = "queued"
    cloning = "cloning"
    detecting = "detecting"
    building = "building"
    starting = "starting"
    succeeded = "succeeded"
    failed = "failed"


class App(Base):
    __tablename__ = "apps"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(63), unique=True, index=True)
    repo_url: Mapped[str] = mapped_column(String(500))
    subdir: Mapped[str | None] = mapped_column(String(255), default=None)
    status: Mapped[AppStatus] = mapped_column(Enum(AppStatus), default=AppStatus.new)
    container_id: Mapped[str | None] = mapped_column(String(80), default=None)
    image_tag: Mapped[str | None] = mapped_column(String(255), default=None)
    # Managed-DB credentials, if serverchi provisioned one for this app.
    managed_db_name: Mapped[str | None] = mapped_column(String(80), default=None)
    managed_db_user: Mapped[str | None] = mapped_column(String(80), default=None)
    managed_db_password: Mapped[str | None] = mapped_column(String(120), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    env_vars: Mapped[list["EnvVar"]] = relationship(
        back_populates="app", cascade="all, delete-orphan"
    )
    deployments: Mapped[list["Deployment"]] = relationship(
        back_populates="app", cascade="all, delete-orphan", order_by="Deployment.id"
    )

    @property
    def url(self) -> str:
        from serverchi.config import settings

        scheme = "http" if settings.base_domain in ("localhost", "127.0.0.1") else "https"
        return f"{scheme}://{self.name}.{settings.base_domain}"


class EnvVar(Base):
    __tablename__ = "env_vars"
    __table_args__ = (UniqueConstraint("app_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id"))
    key: Mapped[str] = mapped_column(String(120))
    value: Mapped[str] = mapped_column(Text)

    app: Mapped[App] = relationship(back_populates="env_vars")


class Deployment(Base):
    __tablename__ = "deployments"

    id: Mapped[int] = mapped_column(primary_key=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id"))
    status: Mapped[DeploymentStatus] = mapped_column(
        Enum(DeploymentStatus), default=DeploymentStatus.queued
    )
    log: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    app: Mapped[App] = relationship(back_populates="deployments")

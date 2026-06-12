"""Pydantic schemas for the control-plane API."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from serverchi.models import AppStatus, DeploymentStatus

SENSITIVE_KEY_HINTS = ("SECRET", "PASSWORD", "TOKEN", "KEY", "DATABASE_URL", "DSN")


def mask_value(key: str, value: str) -> str:
    if any(hint in key.upper() for hint in SENSITIVE_KEY_HINTS):
        return value[:4] + "****" if len(value) > 8 else "****"
    return value


class DeployRequest(BaseModel):
    repo_url: str = Field(..., description="GitHub repository URL")
    name: str | None = Field(None, description="App name; derived from repo if omitted")
    subdir: str | None = Field(None, description="Project subdirectory inside the repo")
    env_vars: dict[str, str] = Field(default_factory=dict)
    use_managed_db: bool = Field(
        False, description="Provision an isolated database on serverchi's shared Postgres"
    )


class ConfigSetRequest(BaseModel):
    env_vars: dict[str, str]


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: DeploymentStatus
    log: str
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class AppOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    repo_url: str
    subdir: str | None
    status: AppStatus
    url: str
    created_at: datetime


class AppDetailOut(AppOut):
    latest_deployment: DeploymentOut | None = None
    env_vars: dict[str, str] = Field(default_factory=dict, description="Values are masked")

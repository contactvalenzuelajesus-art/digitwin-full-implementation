from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class Job(BaseModel):
    kind: Literal["task", "radar"]
    id: UUID
    user_id: UUID


class WakeRequest(BaseModel):
    jobs: list[Job] = Field(max_length=100)


class WakeResponse(BaseModel):
    accepted: int
    rejected: int
    failed: int = 0


class ReapResponse(BaseModel):
    requeued: int
    failed: int


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=8, max_length=256)
    display_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=512)


class AuthUser(BaseModel):
    id: str
    email: str
    display_name: str | None = None
    locale: str = "es-MX"
    timezone: str = "America/Mexico_City"
    plan: str = "free"


class AuthTokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: AuthUser


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    channel: Literal["android", "whatsapp", "web"] = "android"
    modality: Literal["text", "voice", "image", "pdf", "other"] = "text"


class ChatResponse(BaseModel):
    reply: str
    conversation_id: str
    task_id: str | None = None
    task_status: str | None = None


class AgentCreateRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    instructions: str = ""
    permissions: dict[str, Any] = Field(default_factory=dict)


class RadarCreateRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=64)
    target: dict[str, Any] = Field(default_factory=dict)
    trigger_rule: dict[str, Any] = Field(default_factory=dict)
    cadence_cron: str = Field(default="*/5 * * * *", min_length=9, max_length=100)

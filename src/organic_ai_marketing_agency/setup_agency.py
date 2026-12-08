#!/usr/bin/env python3
"""Part 1: Creates core backend, database, security, finance engine, 7 agents & scheduler."""
from pathlib import Path

FILES = {}

FILES["requirements.txt"] = r'''fastapi>=0.115.0
uvicorn>=0.32.0
sqlalchemy>=2.0.35
psycopg[binary]>=3.2.0
pydantic>=2.9.0
httpx>=0.27.2
pytest>=8.3.0
'''

FILES[".env.example"] = r'''# Database (SQLite default; swap to PostgreSQL URL in production)
DATABASE_URL=sqlite:///./data/agency.db

# Security (set COOKIE_SECURE=true when behind HTTPS)
COOKIE_SECURE=false
SESSION_TTL_HOURS=72

# Free AI Providers (leave blank to use offline deterministic fallback)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.2
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash

# Optional External Integrations (all require human approval before execution)
WEBHOOK_URL=
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASS=
SMTP_FROM=
'''

FILES[".gitignore"] = r'''__pycache__/
*.pyc
.env
data/
*.db
.pytest_cache/
.venv/
'''

FILES["app/__init__.py"] = r'''"""Organic AI Marketing Agency package."""
'''

FILES["app/config.py"] = r'''import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    cookie_secure: bool
    session_ttl_hours: int
    ollama_base_url: str
    ollama_model: str
    gemini_api_key: str
    gemini_model: str
    webhook_url: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_pass: str
    smtp_from: str


def get_settings() -> Settings:
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/agency.db"),
        cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        session_ttl_hours=int(os.getenv("SESSION_TTL_HOURS", "72")),
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip(),
        webhook_url=os.getenv("WEBHOOK_URL", "").strip(),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_pass=os.getenv("SMTP_PASS", "").strip(),
        smtp_from=os.getenv("SMTP_FROM", "").strip(),
    )
'''

FILES["app/db.py"] = r'''from datetime import datetime, timezone
from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

_engine = None
_SessionLocal = None


class Base(DeclarativeBase):
    pass


def now_utc() -> datetime:
    """Naive UTC timestamp for consistent SQLite/PostgreSQL comparisons."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_database_url(database_url: str) -> str:
    url = database_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def init_engine(database_url: str):
    global _engine, _SessionLocal
    normalized = normalize_database_url(database_url)
    if normalized.startswith("sqlite:///"):
        db_path = normalized.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(normalized, connect_args={"check_same_thread": False}, future=True)
    else:
        _engine = create_engine(normalized, pool_pre_ping=True, future=True)

    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def get_engine():
    if _engine is None:
        raise RuntimeError("Database engine is not initialized.")
    return _engine


def get_session_factory():
    if _SessionLocal is None:
        raise RuntimeError("Session factory is not initialized.")
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
'''

FILES["app/models.py"] = r'''from datetime import datetime
from typing import Optional
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base, now_utc


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="owner", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class Business(Base):
    __tablename__ = "businesses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    industry: Mapped[str] = mapped_column(String(120), default="General", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    target_audience: Mapped[str] = mapped_column(Text, default="", nullable=False)
    brand_voice: Mapped[str] = mapped_column(Text, default="Authentic, helpful, organic", nullable=False)
    competitors: Mapped[str] = mapped_column(Text, default="", nullable=False)
    strategy_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    channels: Mapped[str] = mapped_column(String(300), default="YouTube,Instagram,TikTok", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class UserBusinessAccess(Base):
    __tablename__ = "user_business_access"
    __table_args__ = (UniqueConstraint("user_id", "business_id", name="uq_user_business"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), default="manager", nullable=False)


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    unit_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    selling_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    variable_marketing_cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="planning", nullable=False)
    strategy_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    kpi_targets: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc, nullable=False)


class AgentTask(Base):
    __tablename__ = "agent_tasks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    input_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    output_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    provider_used: Mapped[str] = mapped_column(String(64), default="none", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ContentItem(Base):
    __tablename__ = "content_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    content_type: Mapped[str] = mapped_column(String(50), default="post", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    hashtags: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending_approval", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    content_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("content_items.id", ondelete="SET NULL"), nullable=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    recommended_time: Mapped[str] = mapped_column(String(64), nullable=False)
    community_target: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="proposed", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    integration_target: Mapped[str] = mapped_column(String(64), default="manual_export", nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    reviewer_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    execution_result: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AnalyticsRecord(Base):
    __tablename__ = "analytics_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    impressions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    engagements: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clicks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conversions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    revenue_attributed: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class FinancialReport(Base):
    __tablename__ = "financial_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    campaign_id: Mapped[Optional[int]] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[Optional[int]] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class MemoryEntry(Base):
    __tablename__ = "memory_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_agent: Mapped[str] = mapped_column(String(64), default="owner", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, onupdate=now_utc, nullable=False)


class ScheduledJob(Base):
    __tablename__ = "scheduled_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    interval_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
    last_status: Mapped[str] = mapped_column(String(40), default="scheduled", nullable=False)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[Optional[int]] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), nullable=True, index=True)
    level: Mapped[str] = mapped_column(String(20), default="info", nullable=False)
    message: Mapped[str] = mapped_column(String(300), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[str] = mapped_column(String(80), default="system", nullable=False)
    business_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now_utc, nullable=False)
'''

FILES["app/security.py"] = r'''import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Optional
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.config import get_settings
from app.db import get_db, now_utc
from app.models import AuditLog, User, UserBusinessAccess, UserSession

ROLE_LEVELS = {
    "viewer": 1,
    "analyst": 2,
    "manager": 3,
    "owner": 4,
}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, hash_hex = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user: User) -> str:
    settings = get_settings()
    raw_token = secrets.token_urlsafe(32)
    sess = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=now_utc() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(sess)
    db.commit()
    return raw_token


def write_audit_log(
    db: Session,
    action: str,
    detail: str = "",
    user: Optional[User] = None,
    business_id: Optional[int] = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else "system",
        business_id=business_id,
        action=action,
        detail=detail[:2000],
    )
    db.add(entry)
    db.commit()


def get_current_user(
    session_token: Optional[str] = Cookie(default=None, alias="agency_session"),
    db: Session = Depends(get_db),
) -> User:
    if not session_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")

    token_digest = hash_token(session_token)
    sess = db.query(UserSession).filter(UserSession.token_hash == token_digest).first()
    if not sess or sess.expires_at < now_utc():
        if sess:
            db.delete(sess)
            db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired or invalid.")

    user = db.query(User).filter(User.id == sess.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive.")
    return user


def require_role(user: User, min_role: str) -> None:
    if ROLE_LEVELS.get(user.role, 0) < ROLE_LEVELS.get(min_role, 99):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient global permissions.")


def get_accessible_business_ids(db: Session, user: User) -> Optional[list[int]]:
    if user.role == "owner":
        return None
    rows = db.query(UserBusinessAccess.business_id).filter(UserBusinessAccess.user_id == user.id).all()
    return [r[0] for r in rows]


def require_business_access(db: Session, user: User, business_id: int, min_role: str = "viewer") -> None:
    if user.role == "owner":
        return
    access = (
        db.query(UserBusinessAccess)
        .filter(UserBusinessAccess.user_id == user.id, UserBusinessAccess.business_id == business_id)
        .first()
    )
    if not access or ROLE_LEVELS.get(access.role, 0) < ROLE_LEVELS.get(min_role, 99):
        write_audit_log(
            db,
            action="unauthorized_business_access",
            detail=f"Blocked {user.username} from business_id={business_id} (required={min_role})",
            user=user,
            business_id=business_id,
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied for this business workspace.")
'''

FILES["app/finance.py"] = r'''from dataclasses import dataclass
from math import ceil
from typing import Dict


@dataclass
class FinancialInputs:
    selling_price: float
    unit_cost: float
    variable_marketing_cost: float = 0.0
    fixed_campaign_cost: float = 0.0
    expected_units: int = 0
    actual_units_sold: int = 0


def calculate_unit_and_campaign_economics(inp: FinancialInputs) -> Dict[str, object]:
    """Deterministic Python financial math. Never uses AI arithmetic."""
    price = max(0.0, float(inp.selling_price))
    cogs = max(0.0, float(inp.unit_cost))
    var_mkt = max(0.0, float(inp.variable_marketing_cost))
    fixed_cost = max(0.0, float(inp.fixed_campaign_cost))
    expected_units = max(0, int(inp.expected_units))
    actual_units = max(0, int(inp.actual_units_sold))

    gross_profit_per_unit = round(price - cogs, 2)
    gross_margin_pct = round((gross_profit_per_unit / price) * 100, 2) if price > 0 else 0.0

    contribution_margin_per_unit = round(price - cogs - var_mkt, 2)
    contribution_margin_ratio = round((contribution_margin_per_unit / price) * 100, 2) if price > 0 else 0.0

    if contribution_margin_per_unit > 0:
        break_even_units = ceil(fixed_cost / contribution_margin_per_unit) if fixed_cost > 0 else 0
        break_even_revenue = round(break_even_units * price, 2)
    else:
        break_even_units = None
        break_even_revenue = None

    projected_revenue = round(expected_units * price, 2)
    projected_net_profit = round((expected_units * contribution_margin_per_unit) - fixed_cost, 2)

    actual_revenue = round(actual_units * price, 2)
    actual_total_marketing_cost = round(fixed_cost + (actual_units * var_mkt), 2)
    actual_net_profit = round((actual_units * contribution_margin_per_unit) - fixed_cost, 2)

    if actual_total_marketing_cost > 0:
        roi_pct = round((actual_net_profit / actual_total_marketing_cost) * 100, 2)
        roas = round(actual_revenue / actual_total_marketing_cost, 2)
    else:
        roi_pct = None
        roas = None

    cac = round(actual_total_marketing_cost / actual_units, 2) if actual_units > 0 else None

    if contribution_margin_per_unit <= 0:
        viability = "inefficient_negative_unit_margin"
    elif gross_margin_pct < 20.0:
        viability = "low_margin_caution"
    elif actual_units > 0 and actual_net_profit < 0:
        viability = "below_break_even"
    else:
        viability = "viable_organic_economics"

    return {
        "selling_price": round(price, 2),
        "unit_cost": round(cogs, 2),
        "variable_marketing_cost": round(var_mkt, 2),
        "fixed_campaign_cost": round(fixed_cost, 2),
        "gross_profit_per_unit": gross_profit_per_unit,
        "gross_margin_pct": gross_margin_pct,
        "contribution_margin_per_unit": contribution_margin_per_unit,
        "contribution_margin_ratio_pct": contribution_margin_ratio,
        "break_even_units": break_even_units,
        "break_even_revenue": break_even_revenue,
        "projected_units": expected_units,
        "projected_revenue": projected_revenue,
        "projected_net_profit": projected_net_profit,
        "actual_units_sold": actual_units,
        "actual_revenue": actual_revenue,
        "actual_total_marketing_cost": actual_total_marketing_cost,
        "actual_net_profit": actual_net_profit,
        "roi_pct": roi_pct,
        "roas": roas,
        "customer_acquisition_cost": cac,
        "viability_status": viability,
    }
'''

FILES["app/llm.py"] = r'''import json
import re
from typing import Any, Dict, Tuple
import httpx
from app.config import get_settings


def _extract_json_block(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def get_provider_status() -> Dict[str, Any]:
    settings = get_settings()
    ollama_ok = False
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=1.5)
        ollama_ok = resp.status_code == 200
    except Exception:
        ollama_ok = False

    return {
        "ollama": {"configured_url": settings.ollama_base_url, "model": settings.ollama_model, "reachable": ollama_ok},
        "google_ai_studio": {"configured": bool(settings.gemini_api_key), "model": settings.gemini_model},
        "offline_fallback": {"available": True, "cost": "$0"},
    }


def generate_structured(system_prompt: str, user_prompt: str, fallback_data: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """Tries Ollama (local $0), then Google AI Studio (free tier if key set), else deterministic structured fallback."""
    settings = get_settings()
    combined_prompt = (
        f"{system_prompt}\n\n"
        "Respond strictly with valid JSON matching the requested schema. No prose outside JSON.\n\n"
        f"{user_prompt}"
    )

    try:
        resp = httpx.post(
            f"{settings.ollama_base_url}/api/chat",
            json={
                "model": settings.ollama_model,
                "messages": [
                    {"role": "system", "content": system_prompt + " Output valid JSON only."},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "format": "json",
            },
            timeout=25.0,
        )
        if resp.status_code == 200:
            content = resp.json().get("message", {}).get("content", "")
            parsed = _extract_json_block(content)
            return parsed, f"ollama:{settings.ollama_model}"
    except Exception:
        pass

    if settings.gemini_api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
            resp = httpx.post(
                url,
                params={"key": settings.gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": combined_prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=25.0,
            )
            if resp.status_code == 200:
                candidates = resp.json().get("candidates", [])
                if candidates:
                    text = candidates[0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_block(text)
                    return parsed, f"gemini:{settings.gemini_model}"
        except Exception:
            pass

    return fallback_data, "offline_fallback"
'''

FILES["app/integrations.py"] = r'''import json
import smtplib
from email.message import EmailMessage
from typing import Any, Dict, List
from urllib.parse import quote_plus
import httpx
from app.config import get_settings


def list_integrations() -> List[Dict[str, Any]]:
    settings = get_settings()
    return [
        {
            "id": "web_search",
            "name": "Public Search & Trends Research",
            "status": "ready",
            "requires_credentials": False,
            "notes": "Uses public DuckDuckGo Instant Answer API ($0, no API key required).",
        },
        {
            "id": "webhook",
            "name": "Generic Webhook Connector",
            "status": "ready" if settings.webhook_url else "requires_credentials",
            "requires_credentials": True,
            "notes": "Set WEBHOOK_URL to send approved payloads to n8n/Make/custom endpoints.",
        },
        {
            "id": "email_smtp",
            "name": "Email Marketing (SMTP)",
            "status": "ready" if (settings.smtp_host and settings.smtp_user and settings.smtp_pass) else "requires_credentials",
            "requires_credentials": True,
            "notes": "Set SMTP_HOST, SMTP_USER, SMTP_PASS, SMTP_FROM. Requires human approval per send.",
        },
        {
            "id": "youtube",
            "name": "YouTube",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "OAuth2 required for direct upload; generates ready-to-paste scripts, titles, and tags.",
        },
        {
            "id": "instagram",
            "name": "Instagram",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Meta Graph API requires approved Business App; generates ready-to-publish post bundles.",
        },
        {
            "id": "facebook",
            "name": "Facebook Pages",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Meta Page token required for direct API publish; manual export ready.",
        },
        {
            "id": "tiktok",
            "name": "TikTok",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "TikTok Content Posting API requires app review; video scripts & captions export ready.",
        },
        {
            "id": "pinterest",
            "name": "Pinterest",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "Pinterest OAuth token required; pin copy & keywords export ready.",
        },
        {
            "id": "linkedin",
            "name": "LinkedIn",
            "status": "manual_export_only",
            "requires_credentials": True,
            "notes": "LinkedIn OAuth2 Marketing API required; article/post drafts export ready.",
        },
    ]


def run_web_research(query: str) -> Dict[str, Any]:
    try:
        url = f"https://api.duckduckgo.com/?q={quote_plus(query)}&format=json&no_html=1&skip_disambig=1"
        resp = httpx.get(url, timeout=8.0)
        if resp.status_code == 200:
            data = resp.json()
            topics = [t.get("Text", "") for t in data.get("RelatedTopics", []) if isinstance(t, dict) and t.get("Text")][:5]
            return {
                "source": "duckduckgo_instant_answer",
                "abstract": data.get("AbstractText", ""),
                "related_topics": topics,
                "live_fetched": True,
            }
    except Exception as exc:
        return {"source": "offline", "abstract": "", "related_topics": [], "live_fetched": False, "error": str(exc)}
    return {"source": "offline", "abstract": "", "related_topics": [], "live_fetched": False}


def execute_approved_action(integration_target: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Executes ONLY after human approval has been persisted."""
    settings = get_settings()

    if integration_target == "webhook":
        if not settings.webhook_url:
            return {"executed": False, "status": "needs_credentials", "detail": "WEBHOOK_URL not configured. Payload ready for manual export."}
        resp = httpx.post(settings.webhook_url, json=payload, timeout=10.0)
        return {"executed": resp.status_code < 300, "status": f"http_{resp.status_code}", "detail": resp.text[:300]}

    if integration_target == "email_smtp":
        if not (settings.smtp_host and settings.smtp_user and settings.smtp_pass):
            return {"executed": False, "status": "needs_credentials", "detail": "SMTP credentials not configured. Email draft ready."}
        to_addr = payload.get("to_email", "")
        if not to_addr:
            return {"executed": False, "status": "invalid_payload", "detail": "Missing to_email in payload."}
        msg = EmailMessage()
        msg["Subject"] = payload.get("subject", "Organic Campaign Update")
        msg["From"] = settings.smtp_from or settings.smtp_user
        msg["To"] = to_addr
        msg.set_content(payload.get("body", ""))
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_pass)
            server.send_message(msg)
        return {"executed": True, "status": "sent", "detail": f"Email sent to {to_addr}"}

    return {
        "executed": False,
        "status": "approved_ready_for_manual_publish",
        "detail": f"Approved for {integration_target}. Connect OAuth credentials or Webhook to automate direct posting.",
        "export_bundle": json.dumps(payload),
    }
'''

FILES["app/agents.py"] = r'''from dataclasses import dataclass
from typing import Any, Dict, List, Tuple
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.integrations import run_web_research
from app.llm import generate_structured


@dataclass(frozen=True)
class AgentProfile:
    agent_id: str
    name: str
    title: str
    responsibilities: List[str]
    allowed_actions: List[str]
    forbidden_actions: List[str]


AGENTS: Dict[str, AgentProfile] = {
    "chief_strategist": AgentProfile(
        agent_id="chief_strategist",
        name="Agent 1 — Chief Marketing Strategist",
        title="Strategy & Coordination",
        responsibilities=["Understand business goals", "Develop organic strategies", "Define campaign priorities"],
        allowed_actions=["develop_strategy", "weekly_report"],
        forbidden_actions=["publish_external", "spend_budget", "grant_permissions"],
    ),
    "market_researcher": AgentProfile(
        agent_id="market_researcher",
        name="Agent 2 — Market Researcher",
        title="Audience & Competitor Intelligence",
        responsibilities=["Analyze target audiences", "Research competitors", "Identify search intent & trends"],
        allowed_actions=["conduct_research", "daily_research"],
        forbidden_actions=["publish_external", "spend_budget", "modify_financials"],
    ),
    "content_creator": AgentProfile(
        agent_id="content_creator",
        name="Agent 3 — Content Creator",
        title="Multi-Platform Organic Content",
        responsibilities=["Write posts & scripts", "Generate captions & hashtags", "Preserve brand voice"],
        allowed_actions=["create_content"],
        forbidden_actions=["publish_external", "spend_budget", "approve_requests"],
    ),
    "distribution_specialist": AgentProfile(
        agent_id="distribution_specialist",
        name="Agent 4 — Organic Distribution Specialist",
        title="Schedules & Channel Optimization",
        responsibilities=["Build posting schedules", "Select organic channels & communities", "Propose publish actions"],
        allowed_actions=["plan_distribution", "calendar_prep"],
        forbidden_actions=["publish_without_approval", "spend_budget"],
    ),
    "community_manager": AgentProfile(
        agent_id="community_manager",
        name="Agent 5 — Community & Engagement Manager",
        title="Audience Engagement & Feedback",
        responsibilities=["Draft comment replies", "Design community loops", "Monitor feedback"],
        allowed_actions=["plan_engagement"],
        forbidden_actions=["send_external_without_approval", "spend_budget"],
    ),
    "analytics_specialist": AgentProfile(
        agent_id="analytics_specialist",
        name="Agent 6 — Analytics & Optimization Specialist",
        title="Performance & Learning",
        responsibilities=["Evaluate campaign KPIs", "Identify winners/losers", "Recommend optimizations"],
        allowed_actions=["evaluate_analytics", "performance_review", "recurring_optimization"],
        forbidden_actions=["publish_external", "spend_budget"],
    ),
    "financial_analyst": AgentProfile(
        agent_id="financial_analyst",
        name="Agent 7 — Financial & Profitability Analyst",
        title="Deterministic Margin & ROI Modeling",
        responsibilities=["Calculate margins & break-even", "Evaluate campaign economics", "Flag inefficient offers"],
        allowed_actions=["analyze_financials"],
        forbidden_actions=["publish_external", "spend_budget", "ai_arithmetic"],
    ),
}


def get_agent_profile(agent_id: str) -> AgentProfile:
    if agent_id not in AGENTS:
        raise ValueError(f"Unknown agent_id: {agent_id}")
    return AGENTS[agent_id]


def check_agent_permission(agent_id: str, action: str) -> None:
    profile = get_agent_profile(agent_id)
    if action not in profile.allowed_actions:
        raise PermissionError(f"Agent '{agent_id}' is not permitted to execute action '{action}'.")


def run_agent_task(agent_id: str, action: str, context: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    check_agent_permission(agent_id, action)
    biz = context.get("business", {})
    biz_name = biz.get("name", "Business")
    voice = biz.get("brand_voice", "Authentic")
    audience = biz.get("target_audience", "Core customers")
    channels = [c.strip() for c in biz.get("channels", "YouTube,Instagram").split(",") if c.strip()]
    objective = context.get("objective", "Grow organic awareness and qualified leads")
    memories = context.get("memories", [])
    memory_snippet = "; ".join([f"{m['category']}: {m['title']}" for m in memories[:5]]) or "No prior history yet."

    if agent_id == "chief_strategist":
        fallback = {
            "strategy_summary": f"Organic pillar strategy for {biz_name}: educate {audience} around '{objective}' using proof-driven storytelling in a {voice} tone.",
            "pillars": ["Problem-aware educational hooks", "Behind-the-scenes authenticity", "Customer proof & Q&A"],
            "priorities": [f"Focus primary cadence on {', '.join(channels[:2]) or 'YouTube'}", "Repurpose long-form core assets into short clips", "Capture audience questions for next week"],
            "kpi_targets": "Reach +20%, engagement rate >= 4.0%, measurable click/lead tracking per CTA.",
        }
        return generate_structured(
            "You are Chief Marketing Strategist for an organic-only agency ($0 ad spend).",
            f"Business: {biz_name}\nIndustry: {biz.get('industry')}\nVoice: {voice}\nAudience: {audience}\nChannels: {channels}\nObjective: {objective}\nPast Memory: {memory_snippet}\nReturn JSON keys: strategy_summary, pillars (list), priorities (list), kpi_targets.",
            fallback,
        )

    if agent_id == "market_researcher":
        live_search = run_web_research(f"{biz_name} {biz.get('industry', '')} {objective}")
        fallback = {
            "audience_insights": f"{audience} respond strongest to clear tutorials, transparent pricing/value, and relatable real-world use cases.",
            "search_intent_themes": [f"How to choose {biz.get('industry', 'products')}", f"Best tips for {audience}", f"{biz_name} honest review & behind the scenes"],
            "competitor_gaps": f"Competitors ({biz.get('competitors') or 'category leaders'}) focus on promotional posts rather than helpful community answers.",
            "opportunities": ["Publish FAQ short-form series", "Answer niche community threads weekly"],
            "live_search_data": live_search,
        }
        output, provider = generate_structured(
            "You are Market Researcher for an organic marketing agency.",
            f"Business: {biz_name}\nAudience: {audience}\nCompetitors: {biz.get('competitors')}\nObjective: {objective}\nLive Web Context: {live_search}\nPast Memory: {memory_snippet}\nReturn JSON keys: audience_insights, search_intent_themes (list), competitor_gaps, opportunities (list).",
            fallback,
        )
        output["live_search_data"] = live_search
        return output, provider

    if agent_id == "content_creator":
        primary = channels[0] if channels else "Instagram"
        secondary = channels[1] if len(channels) > 1 else "YouTube"
        fallback = {
            "items": [
                {
                    "platform": primary,
                    "content_type": "short_video_script",
                    "title": f"{biz_name}: Why {objective[:40]} Matters",
                    "body": f"[HOOK 0-3s] Most people miss this about {biz.get('industry', 'our craft')}.\n[VALUE] Here is how {biz_name} solves it naturally in a {voice} way.\n[CTA] Comment your biggest question below for part 2!",
                    "hashtags": f"#{biz_name.replace(' ', '')} #OrganicGrowth #Tips",
                },
                {
                    "platform": secondary,
                    "content_type": "carousel_or_post",
                    "title": f"3 Mistakes {audience[:35]} Avoid",
                    "body": f"1) Guessing without data\n2) Ignoring community feedback\n3) Skipping consistent value.\nSave this post and explore {biz_name}!",
                    "hashtags": "#CommunityFirst #ValueDriven",
                },
            ]
        }
        return generate_structured(
            f"You are Content Creator. Maintain strict brand voice: {voice}.",
            f"Business: {biz_name}\nObjective: {objective}\nPlatforms: {channels[:3]}\nResearch: {context.get('research', {})}\nReturn JSON key: items (list of objects with platform, content_type, title, body, hashtags).",
            fallback,
        )

    if agent_id == "distribution_specialist":
        fallback = {
            "schedule": [
                {"platform": ch, "recommended_time": f"Day {idx + 1} 10:00 AM Local", "community_target": f"Organic {ch} niche followers & relevant hashtags"}
                for idx, ch in enumerate(channels[:3] or ["Instagram", "YouTube"])
            ],
            "distribution_notes": "Stagger native uploads across channels; avoid cross-posting identical watermarks.",
        }
        return generate_structured(
            "You are Organic Distribution Specialist ($0 paid spend).",
            f"Business: {biz_name}\nChannels: {channels}\nContent Count: {len(context.get('content_items', []))}\nReturn JSON keys: schedule (list of platform, recommended_time, community_target), distribution_notes.",
            fallback,
        )

    if agent_id == "community_manager":
        fallback = {
            "engagement_strategy": f"Reply to every comment within 4 hours using {voice} tone; ask a follow-up question to spark thread depth.",
            "reply_templates": [
                {"scenario": "Positive feedback", "draft_reply": f"Thank you so much! Really glad this resonated—what topic should {biz_name} cover next?"},
                {"scenario": "Product/price question", "draft_reply": "Great question! Let us break down the exact details for you right here so everything is transparent."},
            ],
            "community_opportunities": ["Pin top FAQ comment on every video", "Run weekly audience poll"],
        }
        return generate_structured(
            "You are Community and Engagement Manager.",
            f"Business: {biz_name}\nVoice: {voice}\nObjective: {objective}\nReturn JSON keys: engagement_strategy, reply_templates (list of scenario, draft_reply), community_opportunities (list).",
            fallback,
        )

    if agent_id == "analytics_specialist":
        hist = context.get("analytics_history", [])
        total_imp = sum(h.get("impressions", 0) for h in hist)
        total_eng = sum(h.get("engagements", 0) for h in hist)
        eng_rate = round((total_eng / total_imp) * 100, 2) if total_imp > 0 else 0.0
        fallback = {
            "historical_summary": f"Observed {len(hist)} records: {total_imp} impressions, {total_eng} engagements ({eng_rate}% engagement rate).",
            "winning_patterns": ["Educational hooks and direct question CTAs drive higher saves/comments."],
            "recommended_optimizations": ["Double down on top-engaging platform", "Retire low-retention intros", "Log conversions per link UTM."],
            "next_kpis": {"target_engagement_rate_pct": max(4.0, round(eng_rate + 1.0, 2)), "tracking_cadence": "weekly"},
        }
        return generate_structured(
            "You are Analytics and Optimization Specialist.",
            f"Business: {biz_name}\nObjective: {objective}\nHistorical Stats: total_impressions={total_imp}, total_engagements={total_eng}, avg_eng_rate={eng_rate}%\nMemory: {memory_snippet}\nReturn JSON keys: historical_summary, winning_patterns (list), recommended_optimizations (list), next_kpis (object).",
            fallback,
        )

    if agent_id == "financial_analyst":
        prod = context.get("product") or {}
        fin_inp = FinancialInputs(
            selling_price=float(prod.get("selling_price", context.get("selling_price", 49.0))),
            unit_cost=float(prod.get("unit_cost", context.get("unit_cost", 15.0))),
            variable_marketing_cost=float(prod.get("variable_marketing_cost", context.get("variable_marketing_cost", 0.0))),
            fixed_campaign_cost=float(context.get("fixed_campaign_cost", 0.0)),
            expected_units=int(context.get("expected_units", 25)),
            actual_units_sold=int(context.get("actual_units_sold", 0)),
        )
        deterministic_metrics = calculate_unit_and_campaign_economics(fin_inp)
        summary = (
            f"Deterministic Analysis: Gross margin {deterministic_metrics['gross_margin_pct']}% "
            f"(${deterministic_metrics['gross_profit_per_unit']}/unit), "
            f"Contribution margin ${deterministic_metrics['contribution_margin_per_unit']}/unit, "
            f"Break-even units: {deterministic_metrics['break_even_units']}, "
            f"Status: {deterministic_metrics['viability_status']}."
        )
        return {"metrics": deterministic_metrics, "summary": summary}, "deterministic_python"

    raise ValueError(f"Unhandled agent: {agent_id}")
'''

FILES["app/scheduler.py"] = r'''import asyncio
import json
from datetime import timedelta
from sqlalchemy.orm import Session
from app.db import get_session_factory, now_utc
from app.models import Business, MemoryEntry, Notification, ScheduledJob
from app.orchestrator import create_and_run_task

DEFAULT_SCHEDULES = [
    ("daily_research", 24),
    ("weekly_report", 168),
    ("calendar_prep", 168),
    ("performance_review", 72),
    ("recurring_optimization", 168),
]

JOB_TO_AGENT = {
    "daily_research": ("market_researcher", "daily_research"),
    "weekly_report": ("chief_strategist", "weekly_report"),
    "calendar_prep": ("distribution_specialist", "calendar_prep"),
    "performance_review": ("analytics_specialist", "performance_review"),
    "recurring_optimization": ("analytics_specialist", "recurring_optimization"),
}


def ensure_default_schedules(db: Session, business_id: int) -> None:
    existing = {j.job_type for j in db.query(ScheduledJob).filter(ScheduledJob.business_id == business_id).all()}
    for job_type, hours in DEFAULT_SCHEDULES:
        if job_type not in existing:
            db.add(ScheduledJob(
                business_id=business_id,
                job_type=job_type,
                interval_hours=hours,
                is_enabled=False,
                next_run_at=now_utc() + timedelta(hours=hours),
                last_status="paused_by_default",
            ))
    db.commit()


def run_due_schedules(db: Session) -> int:
    """Runs enabled scheduled jobs safely; never publishes without human approval."""
    now = now_utc()
    due_jobs = (
        db.query(ScheduledJob)
        .filter(ScheduledJob.is_enabled.is_(True), ScheduledJob.next_run_at <= now)
        .all()
    )
    executed = 0
    for job in due_jobs:
        business = db.query(Business).filter(Business.id == job.business_id, Business.is_active.is_(True)).first()
        if not business or job.job_type not in JOB_TO_AGENT:
            continue
        agent_id, action = JOB_TO_AGENT[job.job_type]
        task = create_and_run_task(
            db, business, agent_id, action,
            extra_context={"objective": f"Scheduled {job.job_type} cycle"}
        )
        job.last_run_at = now
        job.next_run_at = now + timedelta(hours=max(1, job.interval_hours))
        job.last_status = task.status
        if task.status == "completed":
            out = json.loads(task.output_json or "{}")
            db.add(MemoryEntry(
                business_id=business.id,
                category="scheduled_insight",
                title=f"Auto {job.job_type}",
                content=str(out)[:600],
                source_agent=agent_id,
            ))
            db.add(Notification(
                business_id=business.id,
                level="info",
                message=f"{business.name}: Scheduled '{job.job_type}' completed.",
            ))
        db.commit()
        executed += 1
    return executed


async def scheduler_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            factory = get_session_factory()
            db = factory()
            try:
                run_due_schedules(db)
            finally:
                db.close()
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            continue
'''

FILES["requirements.txt"] = r'''fastapi>=0.115.0
uvicorn>=0.32.0
sqlalchemy>=2.0.35
psycopg[binary]>=3.2.0
pydantic>=2.9.0
httpx>=0.27.2
pytest>=8.3.0
'''

FILES["app/db.py"] = r'''from datetime import datetime, timezone
from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

_engine = None
_SessionLocal = None


class Base(DeclarativeBase):
    pass


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_database_url(database_url: str) -> str:
    url = database_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def init_engine(database_url: str):
    global _engine, _SessionLocal
    normalized = normalize_database_url(database_url)
    if normalized.startswith("sqlite:///"):
        db_path = normalized.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(normalized, connect_args={"check_same_thread": False}, future=True)
    else:
        _engine = create_engine(normalized, pool_pre_ping=True, future=True)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def get_engine():
    if _engine is None:
        raise RuntimeError("Database engine is not initialized.")
    return _engine


def get_session_factory():
    if _SessionLocal is None:
        raise RuntimeError("Session factory is not initialized.")
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
'''

FILES["README.md"] = r'''# Organic AI Marketing Agency
Organic-first multi-business AI marketing agency.
'''


def main():
    for rel_path, content in FILES.items():
        target = Path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.lstrip("\n"), encoding="utf-8")
        print(f"Created {rel_path}")


if __name__ == "__main__":
    main()

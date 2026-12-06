#!/usr/bin/env python3
"""Applies bug fixes, completes missing workflows, adds Postgres/deploy support, and expands tests."""
from pathlib import Path

UPDATES = {}

UPDATES["requirements.txt"] = r'''fastapi>=0.115.0
uvicorn>=0.32.0
sqlalchemy>=2.0.35
psycopg[binary]>=3.2.0
pydantic>=2.9.0
httpx>=0.27.2
pytest>=8.3.0
'''

UPDATES["app/db.py"] = r'''from datetime import datetime, timezone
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
        connect_args = {"check_same_thread": False}
        _engine = create_engine(normalized, connect_args=connect_args, future=True)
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

UPDATES["app/orchestrator.py"] = r'''import json
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from app.agents import check_agent_permission, run_agent_task
from app.db import now_utc
from app.integrations import execute_approved_action
from app.models import (
    AgentTask,
    AnalyticsRecord,
    ApprovalRequest,
    Business,
    CalendarEvent,
    Campaign,
    ContentItem,
    FinancialReport,
    MemoryEntry,
    Notification,
    Product,
    User,
)
from app.security import write_audit_log


def _build_context(db: Session, business: Business, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    memories = (
        db.query(MemoryEntry)
        .filter(MemoryEntry.business_id == business.id)
        .order_by(MemoryEntry.created_at.desc())
        .limit(10)
        .all()
    )
    analytics = (
        db.query(AnalyticsRecord)
        .filter(AnalyticsRecord.business_id == business.id)
        .order_by(AnalyticsRecord.recorded_at.desc())
        .limit(20)
        .all()
    )
    ctx: Dict[str, Any] = {
        "business": {
            "id": business.id,
            "name": business.name,
            "industry": business.industry,
            "description": business.description,
            "target_audience": business.target_audience,
            "brand_voice": business.brand_voice,
            "competitors": business.competitors,
            "channels": business.channels,
        },
        "memories": [{"category": m.category, "title": m.title, "content": m.content} for m in memories],
        "analytics_history": [
            {
                "platform": a.platform,
                "impressions": a.impressions,
                "engagements": a.engagements,
                "clicks": a.clicks,
                "conversions": a.conversions,
            }
            for a in analytics
        ],
    }
    if extra:
        ctx.update(extra)
    return ctx


def create_and_run_task(
    db: Session,
    business: Business,
    agent_id: str,
    action: str,
    campaign_id: Optional[int] = None,
    extra_context: Optional[Dict[str, Any]] = None,
    user: Optional[User] = None,
) -> AgentTask:
    check_agent_permission(agent_id, action)
    ctx = _build_context(db, business, extra_context)
    task = AgentTask(
        business_id=business.id,
        campaign_id=campaign_id,
        agent_id=agent_id,
        action=action,
        status="running",
        input_json=json.dumps({"objective": ctx.get("objective", ""), "action": action}),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    try:
        output, provider = run_agent_task(agent_id, action, ctx)
        task.output_json = json.dumps(output)
        task.provider_used = provider
        task.status = "completed"
        task.completed_at = now_utc()
        db.commit()
        db.refresh(task)
        return task
    except Exception as exc:
        task.status = "failed"
        task.error_message = str(exc)
        db.commit()
        db.refresh(task)
        write_audit_log(db, "agent_task_failed", f"{agent_id}/{action}: {exc}", user=user, business_id=business.id)
        return task


def retry_failed_task(db: Session, task: AgentTask, user: Optional[User] = None) -> AgentTask:
    business = db.query(Business).filter(Business.id == task.business_id).first()
    if not business:
        raise ValueError("Business not found for task.")
    check_agent_permission(task.agent_id, task.action)
    inp = json.loads(task.input_json or "{}")
    ctx = _build_context(db, business, inp)
    task.retry_count += 1
    task.status = "running"
    task.error_message = ""
    db.commit()

    try:
        output, provider = run_agent_task(task.agent_id, task.action, ctx)
        task.output_json = json.dumps(output)
        task.provider_used = provider
        task.status = "completed"
        task.completed_at = now_utc()
        db.commit()
        db.refresh(task)
        write_audit_log(db, "agent_task_retried", f"Task #{task.id} succeeded on retry #{task.retry_count}", user=user, business_id=business.id)
        return task
    except Exception as exc:
        task.status = "failed"
        task.error_message = str(exc)
        db.commit()
        db.refresh(task)
        return task


def run_full_campaign_pipeline(
    db: Session,
    business: Business,
    campaign: Campaign,
    user: Optional[User] = None,
) -> Dict[str, Any]:
    """Coordinated 7-agent end-to-end workflow with human approval gate before any external action."""
    product_dict: Dict[str, Any] = {}
    if campaign.product_id:
        prod = db.query(Product).filter(Product.id == campaign.product_id, Product.business_id == business.id).first()
        if prod:
            product_dict = {
                "id": prod.id,
                "name": prod.name,
                "unit_cost": prod.unit_cost,
                "selling_price": prod.selling_price,
                "variable_marketing_cost": prod.variable_marketing_cost,
            }

    base_extra = {"objective": campaign.objective, "product": product_dict}

    # 1. Strategist
    t1 = create_and_run_task(db, business, "chief_strategist", "develop_strategy", campaign.id, base_extra, user)
    strat_out = json.loads(t1.output_json or "{}")
    campaign.strategy_notes = strat_out.get("strategy_summary", "")
    campaign.kpi_targets = str(strat_out.get("kpi_targets", ""))
    business.strategy_summary = campaign.strategy_notes or business.strategy_summary

    # 2. Researcher
    t2 = create_and_run_task(db, business, "market_researcher", "conduct_research", campaign.id, base_extra, user)
    research_out = json.loads(t2.output_json or "{}")
    db.add(MemoryEntry(
        business_id=business.id,
        category="research",
        title=f"Research: {campaign.title}",
        content=research_out.get("audience_insights", "") + " | Gaps: " + research_out.get("competitor_gaps", ""),
        source_agent="market_researcher",
    ))

    # 3. Content Creator
    t3 = create_and_run_task(
        db, business, "content_creator", "create_content", campaign.id,
        {**base_extra, "research": research_out}, user
    )
    content_out = json.loads(t3.output_json or "{}")
    created_items = []
    for item in content_out.get("items", []):
        ci = ContentItem(
            business_id=business.id,
            campaign_id=campaign.id,
            platform=item.get("platform", "Instagram"),
            content_type=item.get("content_type", "post"),
            title=item.get("title", f"{campaign.title} Draft"),
            body=item.get("body", ""),
            hashtags=item.get("hashtags", ""),
            status="pending_approval",
        )
        db.add(ci)
        db.flush()
        created_items.append(ci)
        db.add(ApprovalRequest(
            business_id=business.id,
            campaign_id=campaign.id,
            action_type="publish_content",
            integration_target=ci.platform.lower(),
            title=f"Publish {ci.platform}: {ci.title}",
            payload_json=json.dumps({"content_item_id": ci.id, "platform": ci.platform, "title": ci.title, "body": ci.body, "hashtags": ci.hashtags}),
            status="pending",
        ))

    # 4. Distribution Specialist
    t4 = create_and_run_task(
        db, business, "distribution_specialist", "plan_distribution", campaign.id,
        {**base_extra, "content_items": [{"title": c.title, "platform": c.platform} for c in created_items]}, user
    )
    dist_out = json.loads(t4.output_json or "{}")
    for idx, slot in enumerate(dist_out.get("schedule", [])):
        ci_id = created_items[idx].id if idx < len(created_items) else None
        db.add(CalendarEvent(
            business_id=business.id,
            campaign_id=campaign.id,
            content_item_id=ci_id,
            platform=slot.get("platform", "Instagram"),
            recommended_time=slot.get("recommended_time", "TBD"),
            community_target=slot.get("community_target", ""),
            status="proposed",
        ))

    # 5. Community Manager
    t5 = create_and_run_task(db, business, "community_manager", "plan_engagement", campaign.id, base_extra, user)
    comm_out = json.loads(t5.output_json or "{}")
    db.add(ApprovalRequest(
        business_id=business.id,
        campaign_id=campaign.id,
        action_type="external_engagement_plan",
        integration_target="manual_export",
        title=f"Engagement Plan: {campaign.title}",
        payload_json=json.dumps(comm_out),
        status="pending",
    ))

    # 6. Financial Analyst (deterministic Python)
    t7 = create_and_run_task(db, business, "financial_analyst", "analyze_financials", campaign.id, base_extra, user)
    fin_out = json.loads(t7.output_json or "{}")
    db.add(FinancialReport(
        business_id=business.id,
        campaign_id=campaign.id,
        product_id=campaign.product_id,
        metrics_json=json.dumps(fin_out.get("metrics", {})),
        summary=fin_out.get("summary", ""),
    ))

    # 7. Analytics Specialist
    t6 = create_and_run_task(db, business, "analytics_specialist", "evaluate_analytics", campaign.id, base_extra, user)
    ana_out = json.loads(t6.output_json or "{}")

    db.add(MemoryEntry(
        business_id=business.id,
        category="strategy",
        title=f"Campaign Plan: {campaign.title}",
        content=f"Strategy: {campaign.strategy_notes} | Analytics Baseline: {ana_out.get('historical_summary', '')}",
        source_agent="chief_strategist",
    ))

    campaign.status = "awaiting_approval"
    db.add(Notification(
        business_id=business.id,
        level="action_required",
        message=f"{business.name}: '{campaign.title}' ready in Approval Center ({len(created_items) + 1} pending items).",
    ))
    db.commit()
    write_audit_log(db, "campaign_pipeline_completed", f"Campaign #{campaign.id} generated 7-agent deliverables", user=user, business_id=business.id)
    return {
        "campaign_id": campaign.id,
        "status": campaign.status,
        "tasks_executed": [t1.id, t2.id, t3.id, t4.id, t5.id, t7.id, t6.id],
    }


def decide_approval(
    db: Session,
    approval: ApprovalRequest,
    decision: str,
    reviewer_note: str,
    user: User,
) -> ApprovalRequest:
    if decision not in {"approved", "rejected", "revision_requested"}:
        raise ValueError("Decision must be 'approved', 'rejected', or 'revision_requested'.")

    approval.status = decision
    approval.reviewer_note = reviewer_note
    approval.reviewed_by = user.username
    approval.reviewed_at = now_utc()
    db.flush()

    payload = json.loads(approval.payload_json or "{}")
    content_id = payload.get("content_item_id")
    if content_id:
        ci = db.query(ContentItem).filter(ContentItem.id == content_id, ContentItem.business_id == approval.business_id).first()
        if ci:
            ci.status = "approved" if decision == "approved" else ("rejected" if decision == "rejected" else "needs_revision")

    if decision == "approved":
        exec_res = execute_approved_action(approval.integration_target, payload)
        approval.execution_result = json.dumps(exec_res)
        if approval.campaign_id:
            camp = db.query(Campaign).filter(Campaign.id == approval.campaign_id).first()
            if camp:
                pending_left = db.query(ApprovalRequest).filter(
                    ApprovalRequest.campaign_id == camp.id, ApprovalRequest.status == "pending"
                ).count()
                if pending_left == 0:
                    camp.status = "active"
        db.add(MemoryEntry(
            business_id=approval.business_id,
            category="decision",
            title=f"Approved: {approval.title}",
            content=f"Approved by {user.username}. Note: {reviewer_note or 'None'}",
            source_agent="owner",
        ))
    else:
        approval.execution_result = json.dumps({"executed": False, "status": decision})
        db.add(MemoryEntry(
            business_id=approval.business_id,
            category="decision",
            title=f"{decision.replace('_', ' ').title()}: {approval.title}",
            content=f"Feedback from {user.username}: {reviewer_note or 'No feedback'}",
            source_agent="owner",
        ))

    db.commit()
    db.refresh(approval)
    write_audit_log(db, f"approval_{decision}", f"Approval #{approval.id}: {approval.title}", user=user, business_id=approval.business_id)
    return approval


def resubmit_content_for_approval(
    db: Session,
    content_item: ContentItem,
    user: User,
) -> ApprovalRequest:
    content_item.status = "pending_approval"
    req = ApprovalRequest(
        business_id=content_item.business_id,
        campaign_id=content_item.campaign_id,
        action_type="publish_content",
        integration_target=content_item.platform.lower(),
        title=f"Revised {content_item.platform}: {content_item.title}",
        payload_json=json.dumps({
            "content_item_id": content_item.id,
            "platform": content_item.platform,
            "title": content_item.title,
            "body": content_item.body,
            "hashtags": content_item.hashtags,
        }),
        status="pending",
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    write_audit_log(db, "content_resubmitted", f"ContentItem #{content_item.id} resubmitted as Approval #{req.id}", user=user, business_id=content_item.business_id)
    return req
'''

UPDATES["app/main.py"] = r'''import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import AGENTS
from app.config import get_settings
from app.db import Base, get_db, get_session_factory, init_engine, now_utc
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.integrations import list_integrations
from app.llm import get_provider_status
from app.models import (
    AgentTask,
    AnalyticsRecord,
    ApprovalRequest,
    AuditLog,
    Business,
    CalendarEvent,
    Campaign,
    ContentItem,
    FinancialReport,
    MemoryEntry,
    Notification,
    Product,
    ScheduledJob,
    User,
    UserBusinessAccess,
    UserSession,
)
from app.orchestrator import (
    create_and_run_task,
    decide_approval,
    resubmit_content_for_approval,
    retry_failed_task,
    run_full_campaign_pipeline,
)
from app.scheduler import ensure_default_schedules, run_due_schedules, scheduler_loop
from app.security import (
    ROLE_LEVELS,
    create_session,
    get_accessible_business_ids,
    get_current_user,
    hash_password,
    require_business_access,
    require_role,
    verify_password,
    write_audit_log,
)


STARTER_BUSINESSES = [
    {
        "name": "Shuebird's Channel Amazing",
        "industry": "Digital Media & YouTube Creator",
        "description": "Engaging creator channel focused on original storytelling, experiments, and community entertainment.",
        "target_audience": "Curious YouTube & short-form viewers seeking upbeat, authentic video content.",
        "brand_voice": "Energetic, creative, warm, authentic",
        "competitors": "Independent storytelling & commentary YouTubers",
        "channels": "YouTube,TikTok,Instagram",
    },
    {
        "name": "Cheers",
        "industry": "Hospitality & Social Brand",
        "description": "Welcoming community-centered brand built around memorable gatherings and hospitality.",
        "target_audience": "Local regulars, social planners, and gift/experience seekers.",
        "brand_voice": "Friendly, celebratory, inviting, upbeat",
        "competitors": "Local specialty hospitality & lifestyle brands",
        "channels": "Instagram,Facebook,Email",
    },
    {
        "name": "Vellum",
        "industry": "Craft Goods / Design & Stationery",
        "description": "Thoughtfully crafted tactile goods and design-forward products built for daily use.",
        "target_audience": "Design-conscious professionals, writers, and mindful gift buyers.",
        "brand_voice": "Refined, minimalist, artisan, thoughtful",
        "competitors": "Boutique stationery & craft design studios",
        "channels": "Instagram,Pinterest,LinkedIn",
    },
    {
        "name": "Lori's Mountain",
        "industry": "Outdoor, Nature & Artisanal Goods",
        "description": "Nature-inspired mountain lifestyle brand highlighting craftsmanship and outdoor living.",
        "target_audience": "Outdoor enthusiasts, hikers, cabin/homestead lovers, and eco-conscious buyers.",
        "brand_voice": "Grounded, inspiring, rugged, sincere",
        "competitors": "Regional outdoor apparel & artisanal mountain brands",
        "channels": "YouTube,Instagram,Pinterest",
    },
]


def seed_initial_businesses(db: Session) -> None:
    if db.query(Business).count() > 0:
        return
    for spec in STARTER_BUSINESSES:
        b = Business(**spec)
        db.add(b)
        db.flush()
        ensure_default_schedules(db, b.id)
    db.commit()


class BootstrapIn(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    username: str
    password: str


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    email: str = Field(min_length=5, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: str = "manager"
    business_ids: list[int] = []


class BusinessIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    industry: str = "General"
    description: Optional[str] = None
    target_audience: str = ""
    brand_voice: str = "Authentic, helpful, organic"
    competitors: str = ""
    strategy_summary: Optional[str] = None
    channels: str = "YouTube,Instagram,TikTok"


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=140)
    description: str = ""
    unit_cost: float = Field(ge=0)
    selling_price: float = Field(ge=0)
    variable_marketing_cost: float = Field(default=0.0, ge=0)


class CampaignCreateIn(BaseModel):
    title: str = Field(min_length=2, max_length=180)
    objective: str = Field(min_length=5)
    product_id: Optional[int] = None
    run_pipeline: bool = True


class ContentUpdateIn(BaseModel):
    platform: str = Field(min_length=2, max_length=50)
    title: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2)
    hashtags: str = ""
    resubmit_for_approval: bool = True


class AgentRunIn(BaseModel):
    business_id: int
    agent_id: str
    action: str
    objective: str = ""


class ApprovalDecisionIn(BaseModel):
    decision: str
    reviewer_note: str = ""


class AnalyticsIn(BaseModel):
    campaign_id: Optional[int] = None
    platform: str
    impressions: int = Field(ge=0)
    engagements: int = Field(ge=0)
    clicks: int = Field(default=0, ge=0)
    conversions: int = Field(default=0, ge=0)
    revenue_attributed: float = Field(default=0.0, ge=0)
    notes: str = ""


class FinanceCalcIn(BaseModel):
    product_id: Optional[int] = None
    campaign_id: Optional[int] = None
    selling_price: float = Field(ge=0)
    unit_cost: float = Field(ge=0)
    variable_marketing_cost: float = Field(default=0.0, ge=0)
    fixed_campaign_cost: float = Field(default=0.0, ge=0)
    expected_units: int = Field(default=0, ge=0)
    actual_units_sold: int = Field(default=0, ge=0)
    save_report: bool = True


class MemoryIn(BaseModel):
    category: str = Field(min_length=2, max_length=64)
    title: str = Field(min_length=2, max_length=180)
    content: str = Field(min_length=2)


class ScheduleToggleIn(BaseModel):
    is_enabled: bool
    interval_hours: Optional[int] = Field(default=None, ge=1, le=720)


def create_app(database_url: Optional[str] = None, enable_scheduler: bool = True) -> FastAPI:
    settings = get_settings()
    db_url = database_url or settings.database_url

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = init_engine(db_url)
        Base.metadata.create_all(bind=engine)
        db = get_session_factory()()
        try:
            seed_initial_businesses(db)
        finally:
            db.close()

        stop_event = asyncio.Event()
        bg_task = None
        if enable_scheduler:
            bg_task = asyncio.create_task(scheduler_loop(stop_event))
        try:
            yield
        finally:
            stop_event.set()
            if bg_task:
                bg_task.cancel()

    app = FastAPI(title="Organic AI Marketing Agency", version="1.0.0", lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard():
        html_path = Path(__file__).parent / "static" / "index.html"
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health():
        return {"status": "ok", "providers": get_provider_status()}

    @app.get("/api/auth/status")
    def auth_status(db: Session = Depends(get_db)):
        return {"needs_bootstrap": db.query(User).count() == 0}

    @app.post("/api/auth/bootstrap", status_code=201)
    def bootstrap_owner(body: BootstrapIn, response: Response, db: Session = Depends(get_db)):
        if db.query(User).count() > 0:
            raise HTTPException(status_code=400, detail="Owner account already initialized.")
        owner = User(
            username=body.username.strip(),
            email=body.email.strip().lower(),
            password_hash=hash_password(body.password),
            role="owner",
        )
        db.add(owner)
        db.commit()
        db.refresh(owner)
        token = create_session(db, owner)
        response.set_cookie("agency_session", token, httponly=True, samesite="lax", secure=settings.cookie_secure)
        write_audit_log(db, "owner_bootstrapped", f"Initial owner '{owner.username}' created", user=owner)
        return {"id": owner.id, "username": owner.username, "role": owner.role}

    @app.post("/api/auth/login")
    d

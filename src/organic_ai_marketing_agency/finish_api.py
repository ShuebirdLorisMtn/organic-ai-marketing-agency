#!/usr/bin/env python3
"""Part 2B: Writes the FastAPI backend API & server entry point (app/main.py)."""
from pathlib import Path

MAIN_PY = r'''import asyncio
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
    def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
        user = db.query(User).filter(User.username == body.username.strip()).first()
        if not user or not user.is_active or not verify_password(body.password, user.password_hash):
            write_audit_log(db, "login_failed", f"Failed login attempt for '{body.username}'")
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        token = create_session(db, user)
        response.set_cookie("agency_session", token, httponly=True, samesite="lax", secure=settings.cookie_secure)
        write_audit_log(db, "login_success", f"User '{user.username}' signed in", user=user)
        return {"id": user.id, "username": user.username, "role": user.role}

    @app.post("/api/auth/logout")
    def logout(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        db.query(UserSession).filter(UserSession.user_id == user.id).delete()
        db.commit()
        response.delete_cookie("agency_session")
        write_audit_log(db, "logout", f"User '{user.username}' signed out", user=user)
        return {"status": "signed_out"}

    @app.get("/api/auth/me")
    def me(user: User = Depends(get_current_user)):
        return {"id": user.id, "username": user.username, "email": user.email, "role": user.role}

    @app.get("/api/users")
    def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_role(user, "owner")
        users = db.query(User).order_by(User.id.asc()).all()
        out = []
        for u in users:
            bids = [r[0] for r in db.query(UserBusinessAccess.business_id).filter(UserBusinessAccess.user_id == u.id).all()]
            out.append({"id": u.id, "username": u.username, "email": u.email, "role": u.role, "business_ids": bids})
        return out

    @app.post("/api/users", status_code=201)
    def create_user(body: UserCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_role(user, "owner")
        if body.role not in ROLE_LEVELS:
            raise HTTPException(status_code=400, detail="Invalid role.")
        if db.query(User).filter((User.username == body.username) | (User.email == body.email)).first():
            raise HTTPException(status_code=409, detail="Username or email already exists.")
        valid_bids = []
        if body.business_ids:
            existing_ids = {b[0] for b in db.query(Business.id).filter(Business.id.in_(body.business_ids)).all()}
            missing = set(body.business_ids) - existing_ids
            if missing:
                raise HTTPException(status_code=400, detail=f"Invalid business_ids: {sorted(missing)}")
            valid_bids = list(existing_ids)

        new_user = User(
            username=body.username.strip(),
            email=body.email.strip().lower(),
            password_hash=hash_password(body.password),
            role=body.role,
        )
        db.add(new_user)
        db.flush()
        for bid in valid_bids:
            db.add(UserBusinessAccess(user_id=new_user.id, business_id=bid, role=body.role))
        db.commit()
        write_audit_log(db, "user_created", f"Created user '{new_user.username}' role={new_user.role}", user=user)
        return {"id": new_user.id, "username": new_user.username, "role": new_user.role}

    @app.get("/api/overview")
    def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        allowed = get_accessible_business_ids(db, user)
        biz_q = db.query(Business)
        camp_q = db.query(Campaign)
        app_q = db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending")
        task_q = db.query(AgentTask)
        notif_q = db.query(Notification).filter(Notification.is_read.is_(False))
        if allowed is not None:
            biz_q = biz_q.filter(Business.id.in_(allowed or [-1]))
            camp_q = camp_q.filter(Campaign.business_id.in_(allowed or [-1]))
            app_q = app_q.filter(ApprovalRequest.business_id.in_(allowed or [-1]))
            task_q = task_q.filter(AgentTask.business_id.in_(allowed or [-1]))
            notif_q = notif_q.filter(Notification.business_id.in_(allowed or [-1]))

        businesses = biz_q.all()
        recent_tasks = task_q.order_by(AgentTask.created_at.desc()).limit(12).all()
        pending_approvals = app_q.order_by(ApprovalRequest.created_at.desc()).all()
        active_campaigns = camp_q.order_by(Campaign.created_at.desc()).limit(10).all()
        notifications = notif_q.order_by(Notification.created_at.desc()).limit(10).all()

        recommendations = []
        if pending_approvals:
            recommendations.append(f"Review {len(pending_approvals)} pending item(s) in the Approval Center.")
        if not active_campaigns:
            recommendations.append("Launch your first 7-agent organic campaign inside a Business Workspace.")
        failed_count = task_q.filter(AgentTask.status == "failed").count()
        if failed_count:
            recommendations.append(f"Inspect {failed_count} failed agent task(s) in the Agent Control Center.")
        if not recommendations:
            recommendations.append("Log recent campaign analytics so Agent 6 & Agent 7 refine future campaigns.")

        return {
            "counts": {
                "businesses": len(businesses),
                "campaigns": camp_q.count(),
                "pending_approvals": len(pending_approvals),
                "completed_tasks": task_q.filter(AgentTask.status == "completed").count(),
                "failed_tasks": failed_count,
            },
            "recommendations": recommendations,
            "notifications": [{"id": n.id, "business_id": n.business_id, "level": n.level, "message": n.message} for n in notifications],
            "recent_tasks": [
                {"id": t.id, "business_id": t.business_id, "agent_id": t.agent_id, "action": t.action, "status": t.status, "provider_used": t.provider_used, "created_at": t.created_at.isoformat()}
                for t in recent_tasks
            ],
            "providers": get_provider_status(),
        }

    @app.get("/api/businesses")
    def list_businesses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        allowed = get_accessible_business_ids(db, user)
        q = db.query(Business)
        if allowed is not None:
            q = q.filter(Business.id.in_(allowed or [-1]))
        return [
            {
                "id": b.id, "name": b.name, "industry": b.industry, "description": b.description,
                "target_audience": b.target_audience, "brand_voice": b.brand_voice,
                "competitors": b.competitors, "strategy_summary": b.strategy_summary, "channels": b.channels,
            }
            for b in q.order_by(Business.id.asc()).all()
        ]

    @app.post("/api/businesses", status_code=201)
    def create_business(body: BusinessIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_role(user, "manager")
        if db.query(Business).filter(Business.name == body.name.strip()).first():
            raise HTTPException(status_code=409, detail="A business with that name already exists.")
        data = body.model_dump()
        data["description"] = data["description"] or ""
        data["strategy_summary"] = data["strategy_summary"] or ""
        b = Business(**data)
        db.add(b)
        db.commit()
        db.refresh(b)
        if user.role != "owner":
            db.add(UserBusinessAccess(user_id=user.id, business_id=b.id, role="manager"))
            db.commit()
        ensure_default_schedules(db, b.id)
        write_audit_log(db, "business_created", f"Created workspace '{b.name}'", user=user, business_id=b.id)
        return {"id": b.id, "name": b.name}

    @app.get("/api/businesses/{business_id}")
    def get_business_workspace(business_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "viewer")
        b = db.query(Business).filter(Business.id == business_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Business not found.")
        products = db.query(Product).filter(Product.business_id == business_id).all()
        campaigns = db.query(Campaign).filter(Campaign.business_id == business_id).order_by(Campaign.created_at.desc()).all()
        content = db.query(ContentItem).filter(ContentItem.business_id == business_id).order_by(ContentItem.created_at.desc()).all()
        calendar = db.query(CalendarEvent).filter(CalendarEvent.business_id == business_id).order_by(CalendarEvent.id.desc()).all()
        memories = db.query(MemoryEntry).filter(MemoryEntry.business_id == business_id).order_by(MemoryEntry.created_at.desc()).all()
        analytics = db.query(AnalyticsRecord).filter(AnalyticsRecord.business_id == business_id).order_by(AnalyticsRecord.recorded_at.desc()).all()
        fin_reports = db.query(FinancialReport).filter(FinancialReport.business_id == business_id).order_by(FinancialReport.created_at.desc()).all()
        schedules = db.query(ScheduledJob).filter(ScheduledJob.business_id == business_id).all()
        research_tasks = (
            db.query(AgentTask)
            .filter(AgentTask.business_id == business_id, AgentTask.agent_id == "market_researcher", AgentTask.status == "completed")
            .order_by(AgentTask.created_at.desc())
            .limit(10)
            .all()
        )

        return {
            "business": {
                "id": b.id, "name": b.name, "industry": b.industry, "description": b.description,
                "target_audience": b.target_audience, "brand_voice": b.brand_voice,
                "competitors": b.competitors, "strategy_summary": b.strategy_summary, "channels": b.channels,
            },
            "products": [{"id": p.id, "name": p.name, "description": p.description, "unit_cost": p.unit_cost, "selling_price": p.selling_price, "variable_marketing_cost": p.variable_marketing_cost} for p in products],
            "research_reports": [{"id": rt.id, "action": rt.action, "output": json.loads(rt.output_json or "{}"), "provider_used": rt.provider_used, "created_at": rt.created_at.isoformat()} for rt in research_tasks],
            "campaigns": [{"id": c.id, "title": c.title, "objective": c.objective, "status": c.status, "strategy_notes": c.strategy_notes, "kpi_targets": c.kpi_targets, "created_at": c.created_at.isoformat()} for c in campaigns],
            "content_library": [{"id": ci.id, "campaign_id": ci.campaign_id, "platform": ci.platform, "content_type": ci.content_type, "title": ci.title, "body": ci.body, "hashtags": ci.hashtags, "status": ci.status} for ci in content],
            "calendar": [{"id": ev.id, "platform": ev.platform, "recommended_time": ev.recommended_time, "community_target": ev.community_target, "status": ev.status} for ev in calendar],
            "memories": [{"id": m.id, "category": m.category, "title": m.title, "content": m.content, "source_agent": m.source_agent, "created_at": m.created_at.isoformat()} for m in memories],
            "analytics": [{"id": a.id, "campaign_id": a.campaign_id, "platform": a.platform, "impressions": a.impressions, "engagements": a.engagements, "clicks": a.clicks, "conversions": a.conversions, "revenue_attributed": a.revenue_attributed, "notes": a.notes, "recorded_at": a.recorded_at.isoformat()} for a in analytics],
            "financial_reports": [{"id": f.id, "campaign_id": f.campaign_id, "metrics": json.loads(f.metrics_json), "summary": f.summary, "created_at": f.created_at.isoformat()} for f in fin_reports],
            "schedules": [{"id": s.id, "job_type": s.job_type, "interval_hours": s.interval_hours, "is_enabled": s.is_enabled, "last_status": s.last_status, "next_run_at": s.next_run_at.isoformat()} for s in schedules],
        }

    @app.put("/api/businesses/{business_id}")
    def update_business(business_id: int, body: BusinessIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "manager")
        b = db.query(Business).filter(Business.id == business_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Business not found.")
        for k, v in body.model_dump().items():
            if v is not None:
                setattr(b, k, v)
        db.commit()
        write_audit_log(db, "business_updated", f"Updated '{b.name}'", user=user, business_id=b.id)
        return {"status": "updated"}

    @app.post("/api/businesses/{business_id}/products", status_code=201)
    def add_product(business_id: int, body: ProductIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "manager")
        p = Product(business_id=business_id, **body.model_dump())
        db.add(p)
        db.commit()
        db.refresh(p)
        return {"id": p.id, "name": p.name}

    @app.post("/api/businesses/{business_id}/campaigns", status_code=201)
    def launch_campaign(business_id: int, body: CampaignCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "manager")
        b = db.query(Business).filter(Business.id == business_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Business not found.")
        camp = Campaign(business_id=business_id, product_id=body.product_id, title=body.title, objective=body.objective, status="planning")
        db.add(camp)
        db.commit()
        db.refresh(camp)
        if body.run_pipeline:
            return run_full_campaign_pipeline(db, b, camp, user=user)
        return {"campaign_id": camp.id, "status": camp.status}

    @app.put("/api/content/{content_id}")
    def update_content_item(content_id: int, body: ContentUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        ci = db.query(ContentItem).filter(ContentItem.id == content_id).first()
        if not ci:
            raise HTTPException(status_code=404, detail="Content item not found.")
        require_business_access(db, user, ci.business_id, "manager")
        ci.platform = body.platform
        ci.title = body.title
        ci.body = body.body
        ci.hashtags = body.hashtags
        approval_id = None
        if body.resubmit_for_approval:
            req = resubmit_content_for_approval(db, ci, user)
            approval_id = req.id
        else:
            db.commit()
        return {"id": ci.id, "status": ci.status, "approval_id": approval_id}

    @app.get("/api/agents")
    def list_agents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        allowed = get_accessible_business_ids(db, user)
        task_q = db.query(AgentTask)
        if allowed is not None:
            task_q = task_q.filter(AgentTask.business_id.in_(allowed or [-1]))
        all_tasks = task_q.order_by(AgentTask.created_at.desc()).limit(50).all()

        profiles = []
        for aid, p in AGENTS.items():
            agent_tasks = [t for t in all_tasks if t.agent_id == aid]
            profiles.append({
                "agent_id": p.agent_id,
                "name": p.name,
                "title": p.title,
                "responsibilities": p.responsibilities,
                "allowed_actions": p.allowed_actions,
                "forbidden_actions": p.forbidden_actions,
                "stats": {
                    "completed": sum(1 for t in agent_tasks if t.status == "completed"),
                    "failed": sum(1 for t in agent_tasks if t.status == "failed"),
                },
            })
        return {
            "agents": profiles,
            "recent_tasks": [
                {
                    "id": t.id, "business_id": t.business_id, "campaign_id": t.campaign_id, "agent_id": t.agent_id,
                    "action": t.action, "status": t.status, "provider_used": t.provider_used,
                    "error_message": t.error_message, "retry_count": t.retry_count,
                    "output": json.loads(t.output_json or "{}"), "created_at": t.created_at.isoformat(),
                }
                for t in all_tasks
            ],
        }

    @app.post("/api/agents/run")
    def run_single_agent(body: AgentRunIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, body.business_id, "analyst")
        b = db.query(Business).filter(Business.id == body.business_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Business not found.")
        try:
            task = create_and_run_task(db, b, body.agent_id, body.action, extra_context={"objective": body.objective}, user=user)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        return {"id": task.id, "status": task.status, "provider_used": task.provider_used, "output": json.loads(task.output_json or "{}")}

    @app.post("/api/tasks/{task_id}/retry")
    def retry_task_endpoint(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        task = db.query(AgentTask).filter(AgentTask.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")
        require_business_access(db, user, task.business_id, "manager")
        updated = retry_failed_task(db, task, user=user)
        return {"id": updated.id, "status": updated.status, "retry_count": updated.retry_count}

    @app.get("/api/approvals")
    def list_approvals(status_filter: Optional[str] = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        allowed = get_accessible_business_ids(db, user)
        q = db.query(ApprovalRequest)
        if allowed is not None:
            q = q.filter(ApprovalRequest.business_id.in_(allowed or [-1]))
        if status_filter:
            q = q.filter(ApprovalRequest.status == status_filter)
        rows = q.order_by(ApprovalRequest.created_at.desc()).limit(100).all()
        return [
            {
                "id": r.id, "business_id": r.business_id, "campaign_id": r.campaign_id,
                "action_type": r.action_type, "integration_target": r.integration_target,
                "title": r.title, "payload": json.loads(r.payload_json or "{}"),
                "status": r.status, "reviewer_note": r.reviewer_note, "reviewed_by": r.reviewed_by,
                "execution_result": r.execution_result, "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]

    @app.post("/api/approvals/{approval_id}/decide")
    def decide_approval_endpoint(approval_id: int, body: ApprovalDecisionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        req = db.query(ApprovalRequest).filter(ApprovalRequest.id == approval_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Approval request not found.")
        require_business_access(db, user, req.business_id, "manager")
        try:
            updated = decide_approval(db, req, body.decision, body.reviewer_note, user)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"id": updated.id, "status": updated.status, "execution_result": json.loads(updated.execution_result or "{}")}

    @app.post("/api/businesses/{business_id}/analytics", status_code=201)
    def log_analytics(business_id: int, body: AnalyticsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "analyst")
        rec = AnalyticsRecord(business_id=business_id, **body.model_dump())
        db.add(rec)
        db.commit()
        db.refresh(rec)
        eng_rate = round((rec.engagements / rec.impressions) * 100, 2) if rec.impressions > 0 else 0.0
        db.add(MemoryEntry(
            business_id=business_id,
            category="performance",
            title=f"{rec.platform} Result ({eng_rate}% eng)",
            content=f"Impressions={rec.impressions}, Engagements={rec.engagements}, Clicks={rec.clicks}, Conversions={rec.conversions}, Notes={rec.notes}",
            source_agent="analytics_specialist",
        ))
        db.commit()
        return {"id": rec.id, "engagement_rate_pct": eng_rate}

    @app.post("/api/businesses/{business_id}/finance/calculate")
    def calculate_finance(business_id: int, body: FinanceCalcIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "analyst")
        metrics = calculate_unit_and_campaign_economics(FinancialInputs(
            selling_price=body.selling_price,
            unit_cost=body.unit_cost,
            variable_marketing_cost=body.variable_marketing_cost,
            fixed_campaign_cost=body.fixed_campaign_cost,
            expected_units=body.expected_units,
            actual_units_sold=body.actual_units_sold,
        ))
        summary = f"Margin {metrics['gross_margin_pct']}% | Break-even: {metrics['break_even_units']} units | Status: {metrics['viability_status']}"
        if body.save_report:
            db.add(FinancialReport(
                business_id=business_id,
                campaign_id=body.campaign_id,
                product_id=body.product_id,
                metrics_json=json.dumps(metrics),
                summary=summary,
            ))
            db.commit()
        return {"metrics": metrics, "summary": summary}

    @app.post("/api/businesses/{business_id}/memory", status_code=201)
    def add_memory(business_id: int, body: MemoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_business_access(db, user, business_id, "manager")
        m = MemoryEntry(business_id=business_id, category=body.category, title=body.title, content=body.content, source_agent=user.username)
        db.add(m)
        db.commit()
        db.refresh(m)
        return {"id": m.id}

    @app.put("/api/memory/{memory_id}")
    def update_memory(memory_id: int, body: MemoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        m = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id).first()
        if not m:
            raise HTTPException(status_code=404, detail="Memory entry not found.")
        require_business_access(db, user, m.business_id, "manager")
        m.category, m.title, m.content = body.category, body.title, body.content
        db.commit()
        return {"status": "updated"}

    @app.delete("/api/memory/{memory_id}")
    def delete_memory(memory_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        m = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id).first()
        if not m:
            raise HTTPException(status_code=404, detail="Memory entry not found.")
        require_business_access(db, user, m.business_id, "manager")
        db.delete(m)
        db.commit()
        return {"status": "deleted"}

    @app.post("/api/schedules/{schedule_id}/toggle")
    def toggle_schedule(schedule_id: int, body: ScheduleToggleIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        job = db.query(ScheduledJob).filter(ScheduledJob.id == schedule_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Schedule not found.")
        require_business_access(db, user, job.business_id, "manager")
        job.is_enabled = body.is_enabled
        if body.interval_hours:
            job.interval_hours = body.interval_hours
        if body.is_enabled:
            job.next_run_at = now_utc()
        db.commit()
        return {"id": job.id, "is_enabled": job.is_enabled}

    @app.post("/api/schedules/run-due")
    def trigger_due_schedules(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_role(user, "manager")
        count = run_due_schedules(db)
        return {"executed_jobs": count}

    @app.post("/api/notifications/{notif_id}/read")
    def mark_notification_read(notif_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        n = db.query(Notification).filter(Notification.id == notif_id).first()
        if n:
            if n.business_id:
                require_business_access(db, user, n.business_id, "viewer")
            n.is_read = True
            db.commit()
        return {"status": "ok"}

    @app.get("/api/integrations")
    def integrations_status(user: User = Depends(get_current_user)):
        return list_integrations()

    @app.get("/api/audit")
    def audit_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        require_role(user, "owner")
        logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100).all()
        return [
            {"id": l.id, "username": l.username, "business_id": l.business_id, "action": l.action, "detail": l.detail, "created_at": l.created_at.isoformat()}
            for l in logs
        ]

    return app


app = create_app()


def main():
    target = Path("app/main.py")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(MAIN_PY.lstrip("\n"), encoding="utf-8")
    print("Created app/main.py")


if __name__ == "__main__":
    main()
'''

#!/usr/bin/env python3
"""Creates app/routes_ops.py and app/main.py."""
from pathlib import Path

FILES = {}

FILES["app/routes_ops.py"] = r'''import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import AGENTS
from app.db import get_db, now_utc
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.integrations import list_integrations
from app.models import (
    AgentTask, AnalyticsRecord, ApprovalRequest, AuditLog, Business,
    ContentItem, FinancialReport, MemoryEntry, Notification, ScheduledJob, User,
)
from app.orchestrator import create_and_run_task, decide_approval, resubmit_content_for_approval, retry_failed_task
from app.scheduler import run_due_schedules
from app.security import get_accessible_business_ids, get_current_user, require_business_access, require_role

router = APIRouter(prefix="/api")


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


@router.put("/content/{content_id}")
def update_content_item(content_id: int, body: ContentUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ci = db.query(ContentItem).filter(ContentItem.id == content_id).first()
    if not ci:
        raise HTTPException(status_code=404, detail="Content item not found.")
    require_business_access(db, user, ci.business_id, "manager")
    ci.platform, ci.title, ci.body, ci.hashtags = body.platform, body.title, body.body, body.hashtags
    approval_id = None
    if body.resubmit_for_approval:
        approval_id = resubmit_content_for_approval(db, ci, user).id
    else:
        db.commit()
    return {"id": ci.id, "status": ci.status, "approval_id": approval_id}


@router.get("/agents")
def list_agents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    allowed = get_accessible_business_ids(db, user)
    task_q = db.query(AgentTask)
    if allowed is not None:
        task_q = task_q.filter(AgentTask.business_id.in_(allowed or [-1]))
    all_tasks = task_q.order_by(AgentTask.created_at.desc()).limit(50).all()
    profiles = []
    for aid, p in AGENTS.items():
        at = [t for t in all_tasks if t.agent_id == aid]
        profiles.append({
            "agent_id": p.agent_id, "name": p.name, "title": p.title,
            "responsibilities": p.responsibilities, "allowed_actions": p.allowed_actions, "forbidden_actions": p.forbidden_actions,
            "stats": {"completed": sum(1 for t in at if t.status == "completed"), "failed": sum(1 for t in at if t.status == "failed")},
        })
    return {
        "agents": profiles,
        "recent_tasks": [
            {"id": t.id, "business_id": t.business_id, "campaign_id": t.campaign_id, "agent_id": t.agent_id, "action": t.action, "status": t.status, "provider_used": t.provider_used, "error_message": t.error_message, "retry_count": t.retry_count, "output": json.loads(t.output_json or "{}"), "created_at": t.created_at.isoformat()}
            for t in all_tasks
        ],
    }


@router.post("/agents/run")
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


@router.post("/tasks/{task_id}/retry")
def retry_task_endpoint(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = db.query(AgentTask).filter(AgentTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")
    require_business_access(db, user, task.business_id, "manager")
    updated = retry_failed_task(db, task, user=user)
    return {"id": updated.id, "status": updated.status, "retry_count": updated.retry_count}


@router.get("/approvals")
def list_approvals(status_filter: Optional[str] = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    allowed = get_accessible_business_ids(db, user)
    q = db.query(ApprovalRequest)
    if allowed is not None:
        q = q.filter(ApprovalRequest.business_id.in_(allowed or [-1]))
    if status_filter:
        q = q.filter(ApprovalRequest.status == status_filter)
    return [
        {"id": r.id, "business_id": r.business_id, "campaign_id": r.campaign_id, "action_type": r.action_type, "integration_target": r.integration_target, "title": r.title, "payload": json.loads(r.payload_json or "{}"), "status": r.status, "reviewer_note": r.reviewer_note, "reviewed_by": r.reviewed_by, "execution_result": r.execution_result, "created_at": r.created_at.isoformat()}
        for r in q.order_by(ApprovalRequest.created_at.desc()).limit(100).all()
    ]


@router.post("/approvals/{approval_id}/decide")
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


@router.post("/businesses/{business_id}/analytics", status_code=201)
def log_analytics(business_id: int, body: AnalyticsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "analyst")
    rec = AnalyticsRecord(business_id=business_id, **body.model_dump())
    db.add(rec)
    db.commit()
    db.refresh(rec)
    eng_rate = round((rec.engagements / rec.impressions) * 100, 2) if rec.impressions > 0 else 0.0
    db.add(MemoryEntry(
        business_id=business_id, category="performance", title=f"{rec.platform} Result ({eng_rate}% eng)",
        content=f"Impressions={rec.impressions}, Engagements={rec.engagements}, Clicks={rec.clicks}, Conversions={rec.conversions}, Notes={rec.notes}",
        source_agent="analytics_specialist",
    ))
    db.commit()
    return {"id": rec.id, "engagement_rate_pct": eng_rate}


@router.post("/businesses/{business_id}/finance/calculate")
def calculate_finance(business_id: int, body: FinanceCalcIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "analyst")
    metrics = calculate_unit_and_campaign_economics(FinancialInputs(
        selling_price=body.selling_price, unit_cost=body.unit_cost, variable_marketing_cost=body.variable_marketing_cost,
        fixed_campaign_cost=body.fixed_campaign_cost, expected_units=body.expected_units, actual_units_sold=body.actual_units_sold,
    ))
    summary = f"Margin {metrics['gross_margin_pct']}% | Break-even: {metrics['break_even_units']} units | Status: {metrics['viability_status']}"
    if body.save_report:
        db.add(FinancialReport(business_id=business_id, campaign_id=body.campaign_id, product_id=body.product_id, metrics_json=json.dumps(metrics), summary=summary))
        db.commit()
    return {"metrics": metrics, "summary": summary}


@router.post("/businesses/{business_id}/memory", status_code=201)
def add_memory(business_id: int, body: MemoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "manager")
    m = MemoryEntry(business_id=business_id, category=body.category, title=body.title, content=body.content, source_agent=user.username)
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": m.id}


@router.put("/memory/{memory_id}")
def update_memory(memory_id: int, body: MemoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Memory entry not found.")
    require_business_access(db, user, m.business_id, "manager")
    m.category, m.title, m.content = body.category, body.title, body.content
    db.commit()
    return {"status": "updated"}


@router.delete("/memory/{memory_id}")
def delete_memory(memory_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.query(MemoryEntry).filter(MemoryEntry.id == memory_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Memory entry not found.")
    require_business_access(db, user, m.business_id, "manager")
    db.delete(m)
    db.commit()
    return {"status": "deleted"}


@router.post("/schedules/{schedule_id}/toggle")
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


@router.post("/schedules/run-due")
def trigger_due_schedules(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, "manager")
    return {"executed_jobs": run_due_schedules(db)}


@router.post("/notifications/{notif_id}/read")
def mark_notification_read(notif_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter(Notification.id == notif_id).first()
    if n:
        if n.business_id:
            require_business_access(db, user, n.business_id, "viewer")
        n.is_read = True
        db.commit()
    return {"status": "ok"}


@router.get("/integrations")
def integrations_status(user: User = Depends(get_current_user)):
    return list_integrations()


@router.get("/audit")
def audit_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, "owner")
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(100).all()
    return [{"id": l.id, "username": l.username, "business_id": l.business_id, "action": l.action, "detail": l.detail, "created_at": l.created_at.isoformat()} for l in logs]
'''

FILES["app/main.py"] = r'''import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import Base, get_session_factory, init_engine
from app.llm import get_provider_status
from app.models import Business
from app.routes_core import router as core_router
from app.routes_ops import router as ops_router
from app.scheduler import ensure_default_schedules, scheduler_loop

STARTER_BUSINESSES = [
    {"name": "Shuebird's Channel Amazing", "industry": "Digital Media & YouTube Creator", "description": "Engaging creator channel focused on original storytelling, experiments, and community entertainment.", "target_audience": "Curious YouTube & short-form viewers seeking upbeat, authentic video content.", "brand_voice": "Energetic, creative, warm, authentic", "competitors": "Independent storytelling & commentary YouTubers", "channels": "YouTube,TikTok,Instagram"},
    {"name": "Cheers", "industry": "Hospitality & Social Brand", "description": "Welcoming community-centered brand built around memorable gatherings and hospitality.", "target_audience": "Local regulars, social planners, and gift/experience seekers.", "brand_voice": "Friendly, celebratory, inviting, upbeat", "competitors": "Local specialty hospitality & lifestyle brands", "channels": "Instagram,Facebook,Email"},
    {"name": "Vellum", "industry": "Craft Goods / Design & Stationery", "description": "Thoughtfully crafted tactile goods and design-forward products built for daily use.", "target_audience": "Design-conscious professionals, writers, and mindful gift buyers.", "brand_voice": "Refined, minimalist, artisan, thoughtful", "competitors": "Boutique stationery & craft design studios", "channels": "Instagram,Pinterest,LinkedIn"},
    {"name": "Lori's Mountain", "industry": "Outdoor, Nature & Artisanal Goods", "description": "Nature-inspired mountain lifestyle brand highlighting craftsmanship and outdoor living.", "target_audience": "Outdoor enthusiasts, hikers, cabin/homestead lovers, and eco-conscious buyers.", "brand_voice": "Grounded, inspiring, rugged, sincere", "competitors": "Regional outdoor apparel & artisanal mountain brands", "channels": "YouTube,Instagram,Pinterest"},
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
        bg_task = asyncio.create_task(scheduler_loop(stop_event)) if enable_scheduler else None
        try:
            yield
        finally:
            stop_event.set()
            if bg_task:
                bg_task.cancel()

    app = FastAPI(title="Organic AI Marketing Agency", version="1.0.0", lifespan=lifespan)
    app.include_router(core_router)
    app.include_router(ops_router)

    static_dir = Path(__file__).parent / "static"

    @app.get("/", response_class=HTMLResponse)
    def serve_dashboard():
        return HTMLResponse(content=(static_dir / "index.html").read_text(encoding="utf-8"))

    @app.get("/static/app.js")
    def serve_app_js():
        return Response(content=(static_dir / "app.js").read_text(encoding="utf-8"), media_type="application/javascript")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "providers": get_provider_status()}

    return app


app = create_app()
'''


def main():
    for rel, content in FILES.items():
        p = Path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content.lstrip("\n"), encoding="utf-8")
        print(f"Created {rel}")


if __name__ == "__main__":
    main()

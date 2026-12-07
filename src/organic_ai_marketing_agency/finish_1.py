#!/usr/bin/env python3
"""Creates app/routes_core.py (auth, users, overview, businesses, products, campaigns)."""
from pathlib import Path

CODE = r'''import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.llm import get_provider_status
from app.models import (
    AgentTask, AnalyticsRecord, ApprovalRequest, Business, CalendarEvent,
    Campaign, ContentItem, FinancialReport, MemoryEntry, Notification,
    Product, ScheduledJob, User, UserBusinessAccess, UserSession,
)
from app.orchestrator import run_full_campaign_pipeline
from app.scheduler import ensure_default_schedules
from app.security import (
    ROLE_LEVELS, create_session, get_accessible_business_ids, get_current_user,
    hash_password, require_business_access, require_role, verify_password, write_audit_log,
)

router = APIRouter(prefix="/api")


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


@router.get("/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {"needs_bootstrap": db.query(User).count() == 0}


@router.post("/auth/bootstrap", status_code=201)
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
    response.set_cookie("agency_session", token, httponly=True, samesite="lax", secure=get_settings().cookie_secure)
    write_audit_log(db, "owner_bootstrapped", f"Initial owner '{owner.username}' created", user=owner)
    return {"id": owner.id, "username": owner.username, "role": owner.role}


@router.post("/auth/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username.strip()).first()
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        write_audit_log(db, "login_failed", f"Failed login attempt for '{body.username}'")
        raise HTTPException(status_code=401, detail="Invalid username or password.")
    token = create_session(db, user)
    response.set_cookie("agency_session", token, httponly=True, samesite="lax", secure=get_settings().cookie_secure)
    write_audit_log(db, "login_success", f"User '{user.username}' signed in", user=user)
    return {"id": user.id, "username": user.username, "role": user.role}


@router.post("/auth/logout")
def logout(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(UserSession).filter(UserSession.user_id == user.id).delete()
    db.commit()
    response.delete_cookie("agency_session")
    write_audit_log(db, "logout", f"User '{user.username}' signed out", user=user)
    return {"status": "signed_out"}


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role}


@router.get("/users")
def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, "owner")
    out = []
    for u in db.query(User).order_by(User.id.asc()).all():
        bids = [r[0] for r in db.query(UserBusinessAccess.business_id).filter(UserBusinessAccess.user_id == u.id).all()]
        out.append({"id": u.id, "username": u.username, "email": u.email, "role": u.role, "business_ids": bids})
    return out


@router.post("/users", status_code=201)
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


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    allowed = get_accessible_business_ids(db, user)
    biz_q, camp_q = db.query(Business), db.query(Campaign)
    app_q = db.query(ApprovalRequest).filter(ApprovalRequest.status == "pending")
    task_q = db.query(AgentTask)
    notif_q = db.query(Notification).filter(Notification.is_read.is_(False))
    if allowed is not None:
        ids = allowed or [-1]
        biz_q = biz_q.filter(Business.id.in_(ids))
        camp_q = camp_q.filter(Campaign.business_id.in_(ids))
        app_q = app_q.filter(ApprovalRequest.business_id.in_(ids))
        task_q = task_q.filter(AgentTask.business_id.in_(ids))
        notif_q = notif_q.filter(Notification.business_id.in_(ids))

    businesses = biz_q.all()
    recent_tasks = task_q.order_by(AgentTask.created_at.desc()).limit(12).all()
    pending = app_q.order_by(ApprovalRequest.created_at.desc()).all()
    notifications = notif_q.order_by(Notification.created_at.desc()).limit(10).all()
    failed_count = task_q.filter(AgentTask.status == "failed").count()

    recs = []
    if pending:
        recs.append(f"Review {len(pending)} pending item(s) in the Approval Center.")
    if not camp_q.count():
        recs.append("Launch your first 7-agent organic campaign inside a Business Workspace.")
    if failed_count:
        recs.append(f"Inspect {failed_count} failed agent task(s) in the Agent Control Center.")
    if not recs:
        recs.append("Log recent campaign analytics so Agent 6 & Agent 7 refine future campaigns.")

    return {
        "counts": {
            "businesses": len(businesses),
            "campaigns": camp_q.count(),
            "pending_approvals": len(pending),
            "completed_tasks": task_q.filter(AgentTask.status == "completed").count(),
            "failed_tasks": failed_count,
        },
        "recommendations": recs,
        "notifications": [{"id": n.id, "business_id": n.business_id, "level": n.level, "message": n.message} for n in notifications],
        "recent_tasks": [
            {"id": t.id, "business_id": t.business_id, "agent_id": t.agent_id, "action": t.action, "status": t.status, "provider_used": t.provider_used, "created_at": t.created_at.isoformat()}
            for t in recent_tasks
        ],
        "providers": get_provider_status(),
    }


@router.get("/businesses")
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


@router.post("/businesses", status_code=201)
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


@router.get("/businesses/{business_id}")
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
        .order_by(AgentTask.created_at.desc()).limit(10).all()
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


@router.put("/businesses/{business_id}")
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


@router.post("/businesses/{business_id}/products", status_code=201)
def add_product(business_id: int, body: ProductIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "manager")
    p = Product(business_id=business_id, **body.model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": p.id, "name": p.name}


@router.post("/businesses/{business_id}/campaigns", status_code=201)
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
'''


def main():
    p = Path("app/routes_core.py")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(CODE.lstrip("\n"), encoding="utf-8")
    print("Created app/routes_core.py")


if __name__ == "__main__":
    main()

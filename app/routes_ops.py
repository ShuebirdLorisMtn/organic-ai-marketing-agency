import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents import AGENTS
from app.db import get_db, now_utc
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.integrations import list_integrations
from app.models import (
    AgentTask, AnalyticsRecord, ApprovalRequest, AuditLog, Business, Campaign,
    ContentItem, FinancialReport, MediaAsset, MemoryEntry, Notification, ScheduledJob, User,
)
from app.orchestrator import create_and_run_task, decide_approval, resubmit_content_for_approval, retry_failed_task
from app.scheduler import run_due_schedules
from app.media_studio import MediaProviderError, generate_image, generate_video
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


class MediaGenerateIn(BaseModel):
    media_type: str = Field(pattern="^(image|video)$")
    title: str = Field(min_length=2, max_length=200)
    prompt: str = Field(min_length=10, max_length=12000)
    campaign_id: Optional[int] = None
    aspect_ratio: str = Field(default="9:16", pattern="^(1:1|4:5|9:16|16:9)$")
    image_size: str = Field(default="1K", pattern="^(1K|2K|4K)$")
    duration: str = Field(default="6s", pattern="^(5s|6s|8s)$")
    resolution: str = Field(default="720p", pattern="^(360p|720p|1080p)$")


@router.get("/businesses/{business_id}/media")
def list_media_assets(business_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "viewer")
    assets = db.query(MediaAsset).filter(MediaAsset.business_id == business_id).order_by(MediaAsset.created_at.desc()).limit(100).all()
    return [{
        "id": a.id, "campaign_id": a.campaign_id, "media_type": a.media_type,
        "title": a.title, "prompt": a.prompt, "provider": a.provider, "model": a.model,
        "mime_type": a.mime_type, "status": a.status, "created_at": a.created_at.isoformat(),
        "download_url": f"/api/media/{a.id}/download",
    } for a in assets]


@router.post("/businesses/{business_id}/media/generate", status_code=201)
def generate_media_asset(business_id: int, body: MediaGenerateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_business_access(db, user, business_id, "manager")
    if body.campaign_id is not None:
        campaign = db.query(Campaign).filter(Campaign.id == body.campaign_id, Campaign.business_id == business_id).first()
        if not campaign:
            raise HTTPException(status_code=404, detail="Campaign not found in this business workspace.")
    try:
        if body.media_type == "image":
            generated = generate_image(body.prompt, body.aspect_ratio, body.image_size)
        else:
            generated = generate_video(body.prompt, body.aspect_ratio, body.duration, body.resolution)
    except MediaProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    asset = MediaAsset(
        business_id=business_id, campaign_id=body.campaign_id, media_type=body.media_type,
        title=body.title, prompt=body.prompt, provider=generated["provider"], model=generated["model"],
        mime_type=generated.get("mime_type", ""), media_data=generated.get("data", ""),
        media_uri=generated.get("uri", ""), status="generated_pending_review",
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return {
        "id": asset.id, "media_type": asset.media_type, "title": asset.title,
        "provider": asset.provider, "model": asset.model, "mime_type": asset.mime_type,
        "status": asset.status, "download_url": f"/api/media/{asset.id}/download",
    }


@router.get("/media/{asset_id}/download")
def download_media_asset(asset_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from fastapi.responses import Response
    asset = db.query(MediaAsset).filter(MediaAsset.id == asset_id).first()
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    require_business_access(db, user, asset.business_id, "viewer")
    if asset.media_data:
        import base64
        try:
            data = base64.b64decode(asset.media_data, validate=True)
        except ValueError as exc:
            raise HTTPException(status_code=502, detail="Stored media data is invalid.") from exc
        suffix = "mp4" if asset.media_type == "video" else "png"
        return Response(content=data, media_type=asset.mime_type or ("video/mp4" if suffix == "mp4" else "image/png"), headers={"Content-Disposition": f'attachment; filename="agency-media-{asset.id}.{suffix}"'})
    if asset.media_uri:
        return {"status": "provider_uri", "url": asset.media_uri}
    raise HTTPException(status_code=404, detail="No downloadable media is stored for this asset.")

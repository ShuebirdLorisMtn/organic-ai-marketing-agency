import asyncio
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

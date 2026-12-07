#!/usr/bin/env python3
"""Part 2A: Writes orchestrator, pytest suite, Dockerfile & render.yaml."""
from pathlib import Path

UPDATES = {}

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

    t1 = create_and_run_task(db, business, "chief_strategist", "develop_strategy", campaign.id, base_extra, user)
    strat_out = json.loads(t1.output_json or "{}")
    campaign.strategy_notes = strat_out.get("strategy_summary", "")
    campaign.kpi_targets = str(strat_out.get("kpi_targets", ""))
    business.strategy_summary = campaign.strategy_notes or business.strategy_summary

    t2 = create_and_run_task(db, business, "market_researcher", "conduct_research", campaign.id, base_extra, user)
    research_out = json.loads(t2.output_json or "{}")
    db.add(MemoryEntry(
        business_id=business.id,
        category="research",
        title=f"Research: {campaign.title}",
        content=research_out.get("audience_insights", "") + " | Gaps: " + research_out.get("competitor_gaps", ""),
        source_agent="market_researcher",
    ))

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

    t7 = create_and_run_task(db, business, "financial_analyst", "analyze_financials", campaign.id, base_extra, user)
    fin_out = json.loads(t7.output_json or "{}")
    db.add(FinancialReport(
        business_id=business.id,
        campaign_id=campaign.id,
        product_id=campaign.product_id,
        metrics_json=json.dumps(fin_out.get("metrics", {})),
        summary=fin_out.get("summary", ""),
    ))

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

UPDATES["tests/test_agency.py"] = r'''from fastapi.testclient import TestClient
from app.finance import FinancialInputs, calculate_unit_and_campaign_economics
from app.main import create_app


def test_deterministic_financial_math():
    metrics = calculate_unit_and_campaign_economics(
        FinancialInputs(
            selling_price=50.0,
            unit_cost=20.0,
            variable_marketing_cost=5.0,
            fixed_campaign_cost=250.0,
            expected_units=20,
            actual_units_sold=15,
        )
    )
    assert metrics["gross_profit_per_unit"] == 30.0
    assert metrics["gross_margin_pct"] == 60.0
    assert metrics["contribution_margin_per_unit"] == 25.0
    assert metrics["break_even_units"] == 10
    assert metrics["break_even_revenue"] == 500.0
    assert metrics["actual_net_profit"] == 125.0
    assert metrics["viability_status"] == "viable_organic_economics"


def test_auth_isolation_revisions_and_persistence(tmp_path):
    db_file = tmp_path / "test_agency.db"
    db_url = f"sqlite:///{db_file}"

    app = create_app(database_url=db_url, enable_scheduler=False)
    with TestClient(app) as client:
        assert client.get("/api/businesses").status_code == 401

        r = client.post("/api/auth/bootstrap", json={"username": "owner1", "email": "owner@example.com", "password": "StrongPassword123"})
        assert r.status_code == 201

        businesses = client.get("/api/businesses").json()
        names = [b["name"] for b in businesses]
        assert "Shuebird's Channel Amazing" in names
        assert "Cheers" in names
        assert "Vellum" in names
        assert "Lori's Mountain" in names
        biz1_id = businesses[0]["id"]
        biz2_id = businesses[1]["id"]

        upd = client.put(f"/api/businesses/{biz1_id}", json={"name": businesses[0]["name"], "industry": "Creator Media", "channels": "YouTube,TikTok"})
        assert upd.status_code == 200
        ws_after_upd = client.get(f"/api/businesses/{biz1_id}").json()
        assert "storytelling" in ws_after_upd["business"]["description"].lower()

        r = client.post(
            "/api/users",
            json={
                "username": "mgr_biz1",
                "email": "mgr@example.com",
                "password": "ManagerPassword123",
                "role": "manager",
                "business_ids": [biz1_id],
            },
        )
        assert r.status_code == 201

        camp = client.post(
            f"/api/businesses/{biz1_id}/campaigns",
            json={"title": "Q1 Organic Sprint", "objective": "Grow organic subscribers", "run_pipeline": True},
        )
        assert camp.status_code == 201
        assert len(camp.json()["tasks_executed"]) == 7

        approvals = client.get("/api/approvals?status_filter=pending").json()
        assert len(approvals) >= 2
        first_app = approvals[0]
        rev = client.post(f"/api/approvals/{first_app['id']}/decide", json={"decision": "revision_requested", "reviewer_note": "Tighten hook"})
        assert rev.status_code == 200

        content_id = first_app["payload"]["content_item_id"]
        resub = client.put(f"/api/content/{content_id}", json={
            "platform": "YouTube",
            "title": "Tighter Hook Title",
            "body": "Updated crisp hook and CTA",
            "hashtags": "#Organic",
            "resubmit_for_approval": True,
        })
        assert resub.status_code == 200
        new_app_id = resub.json()["approval_id"]
        assert client.post(f"/api/approvals/{new_app_id}/decide", json={"decision": "approved", "reviewer_note": "Approved"}).json()["status"] == "approved"

        perm_fail = client.post(
            "/api/agents/run",
            json={"business_id": biz1_id, "agent_id": "content_creator", "action": "publish_external"},
        )
        assert perm_fail.status_code == 403

        client.post("/api/auth/logout")
        client.post("/api/auth/login", json={"username": "mgr_biz1", "password": "ManagerPassword123"})
        assert client.get(f"/api/businesses/{biz1_id}").status_code == 200
        assert client.get(f"/api/businesses/{biz2_id}").status_code == 403

    app_restarted = create_app(database_url=db_url, enable_scheduler=False)
    with TestClient(app_restarted) as client2:
        client2.post("/api/auth/login", json={"username": "owner1", "password": "StrongPassword123"})
        ws = client2.get(f"/api/businesses/{biz1_id}").json()
        assert len(ws["campaigns"]) == 1
        assert len(ws["memories"]) >= 3
        assert len(ws["research_reports"]) >= 1
'''

UPDATES["Dockerfile"] = r'''FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
'''

UPDATES["render.yaml"] = r'''services:
  - type: web
    name: organic-ai-marketing-agency
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: uvicorn app.main:app --host 0.0.0.0 --port $PORT
    envVars:
      - key: DATABASE_URL
        sync: false
      - key: COOKIE_SECURE
        value: "true"
      - key: GEMINI_API_KEY
        sync: false
'''


def main():
    for rel_path, content in UPDATES.items():
        target = Path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.lstrip("\n"), encoding="utf-8")
        print(f"Created {rel_path}")
    print("\nPart 2A complete!")


if __name__ == "__main__":
    main()

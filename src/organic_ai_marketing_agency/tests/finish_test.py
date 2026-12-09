
#!/usr/bin/env python3
"""Writes the complete end-to-end pytest suite (tests/test_agency.py)."""
from pathlib import Path

TEST_CODE = r'''from fastapi.testclient import TestClient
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

    bad = calculate_unit_and_campaign_economics(
        FinancialInputs(selling_price=10.0, unit_cost=12.0)
    )
    assert bad["break_even_units"] is None
    assert bad["viability_status"] == "inefficient_negative_unit_margin"


def test_full_end_to_end_agency_workflow_and_isolation(tmp_path):
    db_file = tmp_path / "test_agency.db"
    db_url = f"sqlite:///{db_file}"

    app = create_app(database_url=db_url, enable_scheduler=False)
    with TestClient(app) as client:
        # 1. Static dashboard & health endpoints load
        assert client.get("/").status_code == 200
        assert client.get("/static/views.js").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/api/health").json()["status"] == "ok"

        # 2. Unauthenticated access blocked
        assert client.get("/api/businesses").status_code == 401

        # 3. Bootstrap owner & verify starter businesses + create another
        assert client.get("/api/auth/status").json()["needs_bootstrap"] is True
        r = client.post(
            "/api/auth/bootstrap",
            json={
                "username": "owner1",
                "email": "owner@example.com",
                "password": "StrongPassword123",
            },
        )
        assert r.status_code == 201
        assert client.get("/api/auth/status").json()["needs_bootstrap"] is False

        businesses = client.get("/api/businesses").json()
        names = [b["name"] for b in businesses]
        for expected in [
            "Shuebird's Channel Amazing",
            "Cheers",
            "Vellum",
            "Lori's Mountain",
        ]:
            assert expected in names

        new_biz = client.post(
            "/api/businesses",
            json={"name": "Extra Test Brand", "industry": "Crafts"},
        )
        assert new_biz.status_code == 201
        biz1_id, biz2_id = businesses[0]["id"], businesses[1]["id"]

        # 4. Partial update preserves existing description
        upd = client.put(
            f"/api/businesses/{biz1_id}",
            json={
                "name": businesses[0]["name"],
                "industry": "Creator Media",
                "channels": "YouTube,TikTok",
            },
        )
        assert upd.status_code == 200
        assert "storytelling" in client.get(
            f"/api/businesses/{biz1_id}"
        ).json()["business"]["description"].lower()

        # 5. Add product & launch full 7-agent campaign
        prod = client.post(
            f"/api/businesses/{biz1_id}/products",
            json={
                "name": "Creator Guide",
                "unit_cost": 10.0,
                "selling_price": 40.0,
            },
        )
        assert prod.status_code == 201

        camp = client.post(
            f"/api/businesses/{biz1_id}/campaigns",
            json={
                "title": "Q1 Organic Sprint",
                "objective": "Grow organic subscribers",
                "product_id": prod.json()["id"],
                "run_pipeline": True,
            },
        )
        assert camp.status_code == 201
        assert len(camp.json()["tasks_executed"]) == 7

        # 6. Revision -> edit -> resubmit -> approve all -> campaign becomes active
        pending = client.get(
            "/api/approvals?status_filter=pending"
        ).json()
        assert len(pending) >= 2

        first_app = next(
            (
                item
                for item in pending
                if item.get("payload", {}).get("content_item_id") is not None
            ),
            None,
        )
        assert first_app is not None, "No pending content approval was found."

        assert client.post(
            f"/api/approvals/{first_app['id']}/decide",
            json={
                "decision": "revision_requested",
                "reviewer_note": "Tighten hook",
            },
        ).status_code == 200

        resub = client.put(
            f"/api/content/{first_app['payload']['content_item_id']}",
            json={
                "platform": "YouTube",
                "title": "Tighter Hook Title",
                "body": "Crisp updated script",
                "hashtags": "#Organic",
                "resubmit_for_approval": True,
            },
        )
        assert resub.status_code == 200

        for item in client.get(
            "/api/approvals?status_filter=pending"
        ).json():
            res = client.post(
                f"/api/approvals/{item['id']}/decide",
                json={
                    "decision": "approved",
                    "reviewer_note": "Approved",
                },
            )
            assert res.status_code == 200

        assert client.get(
            f"/api/businesses/{biz1_id}"
        ).json()["campaigns"][0]["status"] == "active"

        # 7. Analytics, deterministic finance endpoint, memory CRUD & scheduler
        assert client.post(
            f"/api/businesses/{biz1_id}/analytics",
            json={
                "platform": "YouTube",
                "impressions": 1000,
                "engagements": 60,
                "clicks": 25,
                "conversions": 3,
                "revenue_attributed": 120.0,
            },
        ).status_code == 201

        fin = client.post(
            f"/api/businesses/{biz1_id}/finance/calculate",
            json={
                "selling_price": 40.0,
                "unit_cost": 10.0,
                "fixed_campaign_cost": 90.0,
                "expected_units": 10,
                "actual_units_sold": 5,
                "save_report": True,
            },
        )
        assert fin.status_code == 200
        assert fin.json()["metrics"]["break_even_units"] == 3

        mem = client.post(
            f"/api/businesses/{biz1_id}/memory",
            json={
                "category": "brand_preference",
                "title": "Tone Rule",
                "content": "Keep hooks under 3s",
            },
        )
        assert mem.status_code == 201
        mid = mem.json()["id"]

        assert client.put(
            f"/api/memory/{mid}",
            json={
                "category": "brand_preference",
                "title": "Tone Rule",
                "content": "Keep hooks under 2s",
            },
        ).status_code == 200
        assert client.delete(f"/api/memory/{mid}").status_code == 200

        sched_id = client.get(
            f"/api/businesses/{biz1_id}"
        ).json()["schedules"][0]["id"]

        assert client.post(
            f"/api/schedules/{sched_id}/toggle",
            json={"is_enabled": True},
        ).status_code == 200
        assert client.post(
            "/api/schedules/run-due"
        ).json()["executed_jobs"] >= 1

        # 8. Agent permission boundary blocks unauthorized action
        assert client.post(
            "/api/agents/run",
            json={
                "business_id": biz1_id,
                "agent_id": "content_creator",
                "action": "publish_external",
            },
        ).status_code == 403

        # 9. Restricted user strict business isolation + audit log
        assert client.post(
            "/api/users",
            json={
                "username": "mgr_biz1",
                "email": "mgr@example.com",
                "password": "ManagerPassword123",
                "role": "manager",
                "business_ids": [biz1_id],
            },
        ).status_code == 201

        client.post("/api/auth/logout")
        client.post(
            "/api/auth/login",
            json={
                "username": "mgr_biz1",
                "password": "ManagerPassword123",
            },
        )

        assert client.get(
            f"/api/businesses/{biz1_id}"
        ).status_code == 200
        assert client.get(
            f"/api/businesses/{biz2_id}"
        ).status_code == 403

        client.post("/api/auth/logout")
        client.post(
            "/api/auth/login",
            json={
                "username": "owner1",
                "password": "StrongPassword123",
            },
        )

        audit_actions = [
            a["action"] for a in client.get("/api/audit").json()
        ]
        assert "unauthorized_business_access" in audit_actions

    # 10. App restart preserves all saved state
    app_restarted = create_app(
        database_url=db_url,
        enable_scheduler=False,
    )
    with TestClient(app_restarted) as client2:
        client2.post(
            "/api/auth/login",
            json={
                "username": "owner1",
                "password": "StrongPassword123",
            },
        )

        ws = client2.get(f"/api/businesses/{biz1_id}").json()
        assert ws["campaigns"][0]["status"] == "active"
        assert len(ws["analytics"]) == 1
        assert len(ws["financial_reports"]) >= 2
        assert len(ws["memories"]) >= 3
'''


def main():
    p = Path("tests/test_agency.py")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(TEST_CODE.lstrip("\n"), encoding="utf-8")
    print("Created tests/test_agency.py")


if __name__ == "__main__":
    main()

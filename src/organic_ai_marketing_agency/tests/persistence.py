
"""Tests for durable product-isolated operations storage."""

import sqlite3
from datetime import datetime, timezone

import pytest

from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.persistence import (
    InvalidOperationTransitionError,
    PersistenceError,
    ProductOperationsStore,
)
from organic_ai_marketing_agency.storage import AgencyStorage


@pytest.fixture
def storage(tmp_path):
    agency = AgencyStorage(tmp_path / "agency_test")
    agency.create_workspace(
        ProductProject(
            product_id="product-alpha",
            product_name="Product Alpha",
            store_name="Example Store",
        )
    )
    agency.create_workspace(
        ProductProject(
            product_id="product-beta",
            product_name="Product Beta",
            store_name="Example Store",
        )
    )
    return agency


def make_task(product_id="product-alpha", task_id="task-001"):
    now = datetime.now(timezone.utc).isoformat()
    return {
        "task_id": task_id,
        "product_id": product_id,
        "status": "queued",
        "created_at": now,
        "updated_at": now,
        "created_by": "chief-architect",
        "assigned_actor_id": f"{product_id}-content-agent",
        "objective": "Prepare an organic content calendar.",
    }


def make_approval(product_id="product-alpha", approval_id="approval-001"):
    now = datetime.now(timezone.utc).isoformat()
    return {
        "approval_id": approval_id,
        "product_id": product_id,
        "status": "pending",
        "created_at": now,
        "requester_id": f"{product_id}-distribution-agent",
        "action": "publish_content",
        "summary": "Publish approved content.",
        "reason": "Human approval is required.",
        "reviewed_by": None,
        "reviewed_at": None,
    }


def make_store(storage, product_id="product-alpha"):
    return ProductOperationsStore(storage.root_dir, product_id)


def test_task_survives_store_restart(storage):
    first_store = make_store(storage)
    task = make_task()

    first_store.create_task(task)

    restarted_store = make_store(storage)
    tasks = restarted_store.get_tasks()

    assert len(tasks) == 1
    assert tasks[0]["task_id"] == "task-001"
    assert tasks[0]["objective"] == task["objective"]


def test_task_transition_is_persisted(storage):
    store = make_store(storage)
    task = make_task()
    store.create_task(task)

    updated = dict(task)
    updated["status"] = "claimed"
    updated["updated_at"] = datetime.now(timezone.utc).isoformat()

    store.transition_task(
        updated,
        expected_status="queued",
        event_type="task_claimed",
        actor_id="product-alpha-content-agent",
    )

    restarted_store = make_store(storage)

    assert restarted_store.get_tasks()[0]["status"] == "claimed"


def test_approval_survives_store_restart(storage):
    store = make_store(storage)
    approval = make_approval()

    store.create_approval(approval)

    restarted_store = make_store(storage)
    approvals = restarted_store.get_approvals()

    assert len(approvals) == 1
    assert approvals[0]["approval_id"] == "approval-001"
    assert approvals[0]["status"] == "pending"


def test_approval_review_is_persisted(storage):
    store = make_store(storage)
    approval = make_approval()
    store.create_approval(approval)

    reviewed = dict(approval)
    reviewed["status"] = "approved"
    reviewed["reviewed_by"] = "human-operator"
    reviewed["reviewed_at"] = datetime.now(timezone.utc).isoformat()

    store.transition_approval(
        reviewed,
        expected_status="pending",
        event_type="approval_approved",
        actor_id="human-operator",
    )

    restarted_store = make_store(storage)
    saved = restarted_store.get_approvals()[0]

    assert saved["status"] == "approved"
    assert saved["reviewed_by"] == "human-operator"


def test_products_cannot_read_each_others_tasks(storage):
    alpha = make_store(storage, "product-alpha")
    beta = make_store(storage, "product-beta")

    alpha.create_task(make_task("product-alpha"))

    assert len(alpha.get_tasks()) == 1
    assert beta.get_tasks() == []


def test_cross_product_task_write_is_rejected(storage):
    beta = make_store(storage, "product-beta")

    with pytest.raises(PersistenceError, match="ownership"):
        beta.create_task(make_task("product-alpha"))


def test_products_have_separate_operation_event_history(storage):
    alpha = make_store(storage, "product-alpha")
    beta = make_store(storage, "product-beta")

    alpha.create_task(make_task("product-alpha"))
    beta.create_task(make_task("product-beta"))

    assert len(alpha.get_events()) == 1
    assert len(beta.get_events()) == 1

    assert alpha.get_events()[0]["product_id"] == "product-alpha"
    assert beta.get_events()[0]["product_id"] == "product-beta"


def test_task_events_record_creation_and_transition(storage):
    store = make_store(storage)
    task = make_task()
    store.create_task(task)

    updated = dict(task)
    updated["status"] = "claimed"
    updated["updated_at"] = datetime.now(timezone.utc).isoformat()

    store.transition_task(
        updated,
        expected_status="queued",
        event_type="task_claimed",
        actor_id="product-alpha-content-agent",
    )

    events = store.get_events("task", "task-001")

    assert len(events) == 2
    assert events[0]["event_type"] == "task_created"
    assert events[1]["event_type"] == "task_claimed"
    assert events[1]["previous_status"] == "queued"
    assert events[1]["new_status"] == "claimed"


def test_stale_task_transition_is_rejected(storage):
    store = make_store(storage)
    task = make_task()
    store.create_task(task)

    updated = dict(task)
    updated["status"] = "claimed"
    updated["updated_at"] = datetime.now(timezone.utc).isoformat()

    with pytest.raises(InvalidOperationTransitionError):
        store.transition_task(
            updated,
            expected_status="completed",
            event_type="invalid_transition",
            actor_id="test-agent",
        )


def test_operation_events_cannot_be_updated_or_deleted(storage):
    store = make_store(storage)
    store.create_task(make_task())

    with sqlite3.connect(store.database_path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE operation_events SET event_type = 'changed' "
                "WHERE event_id = 1"
            )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM operation_events WHERE event_id = 1"
            )


def test_status_counts_show_only_product_task_counts(storage):
    alpha = make_store(storage, "product-alpha")
    beta = make_store(storage, "product-beta")

    alpha.create_task(make_task("product-alpha", "alpha-task-1"))
    alpha.create_task(make_task("product-alpha", "alpha-task-2"))
    beta.create_task(make_task("product-beta", "beta-task-1"))

    assert alpha.status_counts()["total"] == 2
    assert beta.status_counts()["total"] == 1

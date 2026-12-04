
"""Tests for product isolation, performance history, and agency storage."""

import json
import sqlite3

import pytest

from organic_ai_marketing_agency.models import (
    AccessAuditEvent,
    AgencyKnowledgeEntry,
    PerformanceRecord,
    ProductProject,
)
from organic_ai_marketing_agency.storage import (
    AgencyStorage,
    RecordAlreadyExistsError,
    StorageError,
    WorkspaceAlreadyExistsError,
    WorkspaceNotFoundError,
)


@pytest.fixture
def storage(tmp_path):
    """Provide a fresh, isolated storage environment for each test."""
    return AgencyStorage(tmp_path / "agency_test")


def make_product(product_id: str) -> ProductProject:
    """Create a minimal valid product project."""
    return ProductProject(
        product_id=product_id,
        product_name=f"Product {product_id}",
        store_name="Example Store",
    )


def make_performance_record(
    product_id: str,
    record_id: str = "result-001",
    campaign_id: str = "campaign-001",
    visitors: int = 100,
) -> PerformanceRecord:
    """Create a valid historical performance snapshot."""
    return PerformanceRecord(
        record_id=record_id,
        product_id=product_id,
        campaign_id=campaign_id,
        metrics={"visitors": visitors, "conversions": 10},
        source="verified_test_data",
    )


def make_audit_event(
    event_id: str = "event-001",
    product_id: str | None = "product-alpha",
) -> AccessAuditEvent:
    """Create a valid access audit event."""
    return AccessAuditEvent(
        event_id=event_id,
        actor_id="agency-manager",
        actor_role="agency_manager",
        action="read_performance",
        resource_type="performance_records",
        product_id=product_id,
        access_scope="aggregate_metrics",
        reason="Routine performance oversight",
        outcome="allowed",
    )


def test_products_receive_separate_workspaces(storage):
    alpha = storage.create_workspace(make_product("product-alpha"))
    beta = storage.create_workspace(make_product("product-beta"))

    assert alpha.workspace_path != beta.workspace_path
    assert alpha.workspace_path.exists()
    assert beta.workspace_path.exists()
    assert alpha.workspace_path.parent == storage.workspaces_dir
    assert beta.workspace_path.parent == storage.workspaces_dir


def test_products_receive_separate_databases(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.create_workspace(make_product("product-beta"))

    alpha_database = storage._product_database("product-alpha")
    beta_database = storage._product_database("product-beta")

    assert alpha_database.exists()
    assert beta_database.exists()
    assert alpha_database != beta_database


def test_product_records_cannot_leak_between_workspaces(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.create_workspace(make_product("product-beta"))

    storage.save_product_record(
        "product-alpha",
        "campaign",
        "campaign-001",
        {"private_strategy": "alpha-only strategy"},
    )

    storage.save_product_record(
        "product-beta",
        "campaign",
        "campaign-001",
        {"private_strategy": "beta-only strategy"},
    )

    alpha_records = storage.get_product_records("product-alpha")
    beta_records = storage.get_product_records("product-beta")

    assert len(alpha_records) == 1
    assert len(beta_records) == 1
    assert alpha_records[0]["payload"]["private_strategy"] == "alpha-only strategy"
    assert beta_records[0]["payload"]["private_strategy"] == "beta-only strategy"
    assert "beta-only strategy" not in str(alpha_records)
    assert "alpha-only strategy" not in str(beta_records)


def test_product_data_is_saved_and_loaded_independently(storage):
    storage.create_workspace(make_product("product-alpha"))

    loaded = storage.load_product("product-alpha")

    assert loaded.product_id == "product-alpha"
    assert loaded.product_name == "Product product-alpha"


def test_product_identity_must_match_workspace(storage):
    storage.create_workspace(make_product("product-alpha"))

    product_file = (
        storage.workspaces_dir / "product-alpha" / "product.json"
    )

    data = json.loads(product_file.read_text(encoding="utf-8"))
    data["product_id"] = "product-beta"
    product_file.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(StorageError, match="identity"):
        storage.load_product("product-alpha")


def test_duplicate_workspace_creation_is_rejected(storage):
    storage.create_workspace(make_product("product-alpha"))

    with pytest.raises(WorkspaceAlreadyExistsError):
        storage.create_workspace(make_product("product-alpha"))


@pytest.mark.parametrize(
    "unsafe_id",
    [
        "../outside",
        "../../another-product",
        "Product-Alpha",
        "product/alpha",
        "",
        "product alpha",
    ],
)
def test_unsafe_product_ids_are_rejected(storage, unsafe_id):
    with pytest.raises(ValueError):
        storage.create_workspace(make_product(unsafe_id))


def test_missing_workspace_is_rejected(storage):
    with pytest.raises(WorkspaceNotFoundError):
        storage.load_product("does-not-exist")


def test_agency_knowledge_database_is_separate_from_products(storage):
    storage.create_workspace(make_product("product-alpha"))

    product_database = storage._product_database("product-alpha")

    assert storage.knowledge_db.exists()
    assert storage.knowledge_db != product_database
    assert storage.knowledge_db.parent == storage.agency_dir


def test_new_agency_knowledge_requires_human_review(storage):
    entry = AgencyKnowledgeEntry(
        entry_id="lesson-001",
        title="General content lesson",
        category="content",
        generalized_lesson="Clear headlines can improve readability.",
    )

    storage.add_knowledge_entry(entry)

    pending = storage.list_knowledge_entries("pending_review")

    assert len(pending) == 1
    assert pending[0].status == "pending_review"
    assert pending[0].human_review_required is True


def test_agency_knowledge_cannot_be_added_as_already_approved(storage):
    entry = AgencyKnowledgeEntry(
        entry_id="lesson-002",
        title="Unreviewed lesson",
        category="content",
        generalized_lesson="A proposed generalized lesson.",
        status="approved",
        reviewed_by="human-reviewer",
        reviewed_at="2026-01-01T00:00:00Z",
    )

    with pytest.raises(ValueError):
        storage.add_knowledge_entry(entry)


def test_knowledge_review_requires_reviewer(storage):
    entry = AgencyKnowledgeEntry(
        entry_id="lesson-003",
        title="Review test",
        category="content",
        generalized_lesson="A generalized lesson for testing.",
    )

    storage.add_knowledge_entry(entry)

    with pytest.raises(ValueError):
        storage.review_knowledge_entry(
            entry_id="lesson-003",
            approved=True,
            reviewer="",
        )


def test_knowledge_approval_records_review(storage):
    entry = AgencyKnowledgeEntry(
        entry_id="lesson-004",
        title="Approved lesson",
        category="content",
        generalized_lesson="A reviewed generalized lesson.",
    )

    storage.add_knowledge_entry(entry)

    reviewed = storage.review_knowledge_entry(
        "lesson-004",
        approved=True,
        reviewer="human-reviewer",
    )

    assert reviewed.status == "approved"
    assert reviewed.reviewed_by == "human-reviewer"
    assert reviewed.reviewed_at is not None


def test_product_database_does_not_contain_agency_knowledge(storage):
    storage.create_workspace(make_product("product-alpha"))

    product_database = storage._product_database("product-alpha")

    with sqlite3.connect(product_database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

    assert "product_records" in tables
    assert "performance_records" in tables
    assert "agency_knowledge" not in tables


def test_performance_history_is_saved_per_product(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.create_workspace(make_product("product-beta"))

    storage.save_performance_record(
        "product-alpha",
        make_performance_record("product-alpha", visitors=100),
    )
    storage.save_performance_record(
        "product-beta",
        make_performance_record("product-beta", visitors=250),
    )

    alpha = storage.get_performance_records("product-alpha")
    beta = storage.get_performance_records("product-beta")

    assert len(alpha) == 1
    assert len(beta) == 1
    assert alpha[0].metrics["visitors"] == 100
    assert beta[0].metrics["visitors"] == 250
    assert alpha[0].product_id == "product-alpha"
    assert beta[0].product_id == "product-beta"


def test_performance_record_cannot_be_saved_to_wrong_product(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.create_workspace(make_product("product-beta"))

    record = make_performance_record("product-alpha")

    with pytest.raises(StorageError, match="owner"):
        storage.save_performance_record("product-beta", record)


def test_performance_history_appends_new_snapshots(storage):
    storage.create_workspace(make_product("product-alpha"))

    first = make_performance_record(
        "product-alpha",
        record_id="result-001",
        visitors=100,
    )
    second = make_performance_record(
        "product-alpha",
        record_id="result-002",
        visitors=200,
    )

    storage.save_performance_record("product-alpha", first)
    storage.save_performance_record("product-alpha", second)

    history = storage.get_performance_records("product-alpha")

    assert len(history) == 2
    assert {record.metrics["visitors"] for record in history} == {100, 200}


def test_duplicate_performance_record_cannot_overwrite_history(storage):
    storage.create_workspace(make_product("product-alpha"))

    first = make_performance_record(
        "product-alpha",
        record_id="result-001",
        visitors=100,
    )
    replacement = make_performance_record(
        "product-alpha",
        record_id="result-001",
        visitors=999,
    )

    storage.save_performance_record("product-alpha", first)

    with pytest.raises(RecordAlreadyExistsError):
        storage.save_performance_record("product-alpha", replacement)

    history = storage.get_performance_records("product-alpha")

    assert len(history) == 1
    assert history[0].metrics["visitors"] == 100


def test_performance_history_cannot_be_updated_or_deleted(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.save_performance_record(
        "product-alpha",
        make_performance_record("product-alpha"),
    )

    database = storage._product_database("product-alpha")

    with sqlite3.connect(database) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE performance_records SET payload = '{}' "
                "WHERE record_id = 'result-001'"
            )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM performance_records "
                "WHERE record_id = 'result-001'"
            )


def test_performance_records_can_be_filtered_by_campaign(storage):
    storage.create_workspace(make_product("product-alpha"))

    storage.save_performance_record(
        "product-alpha",
        make_performance_record(
            "product-alpha",
            record_id="result-001",
            campaign_id="campaign-one",
        ),
    )
    storage.save_performance_record(
        "product-alpha",
        make_performance_record(
            "product-alpha",
            record_id="result-002",
            campaign_id="campaign-two",
        ),
    )

    results = storage.get_performance_records(
        "product-alpha",
        campaign_id="campaign-one",
    )

    assert len(results) == 1
    assert results[0].campaign_id == "campaign-one"


def test_access_audit_database_is_separate(storage):
    storage.create_workspace(make_product("product-alpha"))

    assert storage.audit_db.exists()
    assert storage.audit_db != storage.knowledge_db
    assert storage.audit_db.parent == storage.agency_dir


def test_access_audit_events_are_saved_and_retrieved(storage):
    event = make_audit_event()

    storage.save_access_audit_event(event)

    events = storage.list_access_audit_events()

    assert len(events) == 1
    assert events[0].event_id == event.event_id
    assert events[0].actor_role == "agency_manager"
    assert events[0].outcome == "allowed"


def test_access_audit_events_can_be_filtered_by_product(storage):
    storage.save_access_audit_event(make_audit_event("event-001", "product-alpha"))
    storage.save_access_audit_event(make_audit_event("event-002", "product-beta"))

    alpha_events = storage.list_access_audit_events("product-alpha")

    assert len(alpha_events) == 1
    assert alpha_events[0].product_id == "product-alpha"


def test_duplicate_audit_event_is_rejected(storage):
    event = make_audit_event()

    storage.save_access_audit_event(event)

    with pytest.raises(RecordAlreadyExistsError):
        storage.save_access_audit_event(event)


def test_audit_history_cannot_be_updated_or_deleted(storage):
    storage.save_access_audit_event(make_audit_event())

    with sqlite3.connect(storage.audit_db) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE access_audit SET reason = 'changed' "
                "WHERE event_id = 'event-001'"
            )

        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "DELETE FROM access_audit WHERE event_id = 'event-001'"
            )


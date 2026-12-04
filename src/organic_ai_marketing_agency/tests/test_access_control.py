
"""Tests for application-level role permissions and access auditing."""

from decimal import Decimal

import pytest

from organic_ai_marketing_agency.models import (
    PerformanceRecord,
    ProductProject,
)
from organic_ai_marketing_agency.security import (
    AccessController,
    AccessDeniedError,
    Principal,
)
from organic_ai_marketing_agency.storage import AgencyStorage


@pytest.fixture
def storage(tmp_path):
    """Create fresh isolated storage for each test."""
    return AgencyStorage(tmp_path / "agency_test")


@pytest.fixture
def controller(storage):
    return AccessController(storage)


def create_product(storage, product_id):
    """Create one test product workspace."""
    storage.create_workspace(
        ProductProject(
            product_id=product_id,
            product_name=f"Product {product_id}",
            store_name="Test Store",
        )
    )


def create_performance(
    product_id,
    record_id,
    metrics,
    evidence_reference=None,
):
    """Create a performance snapshot with test metrics."""
    return PerformanceRecord(
        record_id=record_id,
        product_id=product_id,
        campaign_id=f"campaign-{record_id}",
        metrics={
            name: Decimal(str(value))
            for name, value in metrics.items()
        },
        source="verified_test_data",
        evidence_reference=evidence_reference,
    )


def test_product_agent_can_read_own_product(controller, storage):
    create_product(storage, "product-alpha")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    project = controller.load_product(
        agent,
        "product-alpha",
        reason="Assigned product research",
    )

    assert project.product_id == "product-alpha"


def test_product_agent_cannot_read_another_product(controller, storage):
    create_product(storage, "product-alpha")
    create_product(storage, "product-beta")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.load_product(
            agent,
            "product-beta",
            reason="Attempted cross-product access",
        )

    events = storage.list_access_audit_events("product-beta")
    assert len(events) == 1
    assert events[0].outcome == "denied"
    assert events[0].actor_id == "alpha-agent"


def test_product_agent_can_write_only_to_own_workspace(controller, storage):
    create_product(storage, "product-alpha")
    create_product(storage, "product-beta")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    controller.save_product_record(
        agent,
        "product-alpha",
        "research",
        "research-001",
        {"finding": "Alpha-only finding"},
        reason="Save assigned product research",
    )

    with pytest.raises(AccessDeniedError):
        controller.save_product_record(
            agent,
            "product-beta",
            "research",
            "research-002",
            {"finding": "Must not be written"},
            reason="Attempted cross-product write",
        )

    assert len(storage.get_product_records("product-alpha")) == 1
    assert storage.get_product_records("product-beta") == []


def test_product_agent_can_read_own_performance(controller, storage):
    create_product(storage, "product-alpha")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )
    record = create_performance(
        "product-alpha",
        "result-001",
        {"views": 100},
    )
    storage.save_performance_record("product-alpha", record)

    results = controller.get_performance_records(
        agent,
        "product-alpha",
        reason="Review assigned product results",
    )

    assert len(results) == 1
    assert results[0].metrics["views"] == Decimal("100")


def test_product_agent_cannot_read_another_products_performance(
    controller,
    storage,
):
    create_product(storage, "product-alpha")
    create_product(storage, "product-beta")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_performance_records(
            agent,
            "product-beta",
            reason="Attempted cross-product performance access",
        )


def test_manager_can_read_aggregate_performance(controller, storage):
    create_product(storage, "product-alpha")
    create_product(storage, "product-beta")

    storage.save_performance_record(
        "product-alpha",
        create_performance(
            "product-alpha",
            "alpha-001",
            {"views": 100, "clicks": 10, "cost": 50},
        ),
    )
    storage.save_performance_record(
        "product-alpha",
        create_performance(
            "product-alpha",
            "alpha-002",
            {"views": 200, "clicks": 20, "cost": 75},
        ),
    )
    storage.save_performance_record(
        "product-beta",
        create_performance(
            "product-beta",
            "beta-001",
            {"views": 300, "conversions": 15},
        ),
    )

    manager = Principal(
        actor_id="agency-manager",
        role="agency_manager",
    )

    result = controller.get_aggregate_performance(
        manager,
        reason="Routine cross-product performance comparison",
    )

    assert result["product-alpha"]["record_count"] == 2
    assert result["product-alpha"]["metrics"]["views"] == "300"
    assert result["product-alpha"]["metrics"]["clicks"] == "30"
    assert "cost" not in result["product-alpha"]["metrics"]
    assert result["product-beta"]["metrics"]["views"] == "300"
    assert result["product-beta"]["metrics"]["conversions"] == "15"


def test_manager_cannot_read_private_product_details(controller, storage):
    create_product(storage, "product-alpha")
    manager = Principal(
        actor_id="agency-manager",
        role="agency_manager",
    )

    with pytest.raises(AccessDeniedError):
        controller.load_product(
            manager,
            "product-alpha",
            reason="Attempted access to private product details",
        )

    events = storage.list_access_audit_events("product-alpha")
    assert events[-1].outcome == "denied"


def test_manager_cannot_read_individual_performance_records(
    controller,
    storage,
):
    create_product(storage, "product-alpha")
    manager = Principal(
        actor_id="agency-manager",
        role="agency_manager",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_performance_records(
            manager,
            "product-alpha",
            reason="Attempted access to detailed performance history",
        )


def test_manager_aggregate_does_not_expose_evidence_references(
    controller,
    storage,
):
    create_product(storage, "product-alpha")
    storage.save_performance_record(
        "product-alpha",
        create_performance(
            "product-alpha",
            "alpha-001",
            {"views": 100},
            evidence_reference="private-evidence-location",
        ),
    )
    manager = Principal(
        actor_id="agency-manager",
        role="agency_manager",
    )

    result = controller.get_aggregate_performance(
        manager,
        reason="Approved aggregate reporting",
    )

    assert "private-evidence-location" not in str(result)
    assert "campaign-alpha-001" not in str(result)
    assert result["product-alpha"]["metrics"]["views"] == "100"


def test_chief_architect_can_read_system_metadata(controller, storage):
    create_product(storage, "product-alpha")
    architect = Principal(
        actor_id="chief-architect",
        role="chief_architect",
    )

    metadata = controller.get_system_metadata(
        architect,
        reason="Architecture health review",
    )

    assert metadata["workspace_count"] == 1
    assert metadata["agency_knowledge_entry_count"] == 0


def test_chief_architect_cannot_read_private_product_data(
    controller,
    storage,
):
    create_product(storage, "product-alpha")
    architect = Principal(
        actor_id="chief-architect",
        role="chief_architect",
    )

    with pytest.raises(AccessDeniedError):
        controller.load_product(
            architect,
            "product-alpha",
            reason="Attempted private product access",
        )


def test_human_operator_can_access_authorized_product(controller, storage):
    create_product(storage, "product-alpha")
    human = Principal(
        actor_id="human-operator",
        role="human_operator",
    )

    project = controller.load_product(
        human,
        "product-alpha",
        reason="Human operator authorized product review",
    )

    assert project.product_id == "product-alpha"

    events = storage.list_access_audit_events("product-alpha")
    assert events[-1].outcome == "allowed"
    assert events[-1].access_scope == "human_authorized"


def test_human_operator_can_read_aggregate_performance(controller, storage):
    create_product(storage, "product-alpha")
    human = Principal(
        actor_id="human-operator",
        role="human_operator",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_aggregate_performance(
            human,
            reason="Manager-only aggregate endpoint",
        )


def test_unauthorized_role_cannot_read_system_metadata(controller, storage):
    agent = Principal(
        actor_id="product-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_system_metadata(
            agent,
            reason="Attempted system metadata access",
        )


def test_product_agent_must_have_product_assignment():
    with pytest.raises(ValueError):
        Principal(
            actor_id="unassigned-agent",
            role="product_agent",
        )


def test_non_product_roles_cannot_claim_product_assignment():
    with pytest.raises(ValueError):
        Principal(
            actor_id="manager",
            role="agency_manager",
            product_id="product-alpha",
        )


def test_invalid_product_assignment_is_rejected():
    with pytest.raises(ValueError):
        Principal(
            actor_id="agent",
            role="product_agent",
            product_id="../outside",
        )


def test_allowed_access_is_audited(controller, storage):
    create_product(storage, "product-alpha")
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    controller.load_product(
        agent,
        "product-alpha",
        reason="Read assigned product",
    )

    events = storage.list_access_audit_events("product-alpha")

    assert len(events) == 1
    assert events[0].outcome == "allowed"
    assert events[0].actor_role == "product_agent"
    assert events[0].access_scope == "own_product"
    assert events[0].reason == "Read assigned product"


def test_manager_cross_product_access_is_audited(controller, storage):
    create_product(storage, "product-alpha")
    create_product(storage, "product-beta")
    manager = Principal(
        actor_id="agency-manager",
        role="agency_manager",
    )

    controller.get_aggregate_performance(
        manager,
        reason="Monthly performance comparison",
    )

    alpha_events = storage.list_access_audit_events("product-alpha")
    beta_events = storage.list_access_audit_events("product-beta")

    assert len(alpha_events) == 1
    assert len(beta_events) == 1
    assert alpha_events[0].access_scope == "aggregate_metrics"
    assert beta_events[0].access_scope == "aggregate_metrics"
    assert alpha_events[0].outcome == "allowed"
    assert beta_events[0].outcome == "allowed"


def test_system_role_is_denied_by_default(controller, storage):
    create_product(storage, "product-alpha")
    system_actor = Principal(
        actor_id="background-system",
        role="system",
    )

    with pytest.raises(AccessDeniedError):
        controller.load_product(
            system_actor,
            "product-alpha",
            reason="No system product access policy exists",
        )

    events = storage.list_access_audit_events("product-alpha")
    assert events[-1].outcome == "denied"

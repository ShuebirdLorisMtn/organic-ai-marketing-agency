
"""Security tests for product research access and audit controls."""

import pytest

from organic_ai_marketing_agency.research import ResearchFinding
from organic_ai_marketing_agency.security import (
    AccessController,
    AccessDeniedError,
    Principal,
)
from organic_ai_marketing_agency.storage import AgencyStorage
from organic_ai_marketing_agency.models import ProductProject


@pytest.fixture
def setup_agency(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")
    storage.create_workspace(
        ProductProject(
            product_id="product-alpha",
            product_name="Product Alpha",
            store_name="Test Store",
        )
    )
    storage.create_workspace(
        ProductProject(
            product_id="product-beta",
            product_name="Product Beta",
            store_name="Test Store",
        )
    )

    return storage, AccessController(storage)


def make_finding(product_id, finding_id="finding-001"):
    return ResearchFinding(
        finding_id=finding_id,
        product_id=product_id,
        category="market",
        topic="Market demand",
        finding="There is measurable interest in this product.",
        status="estimated",
    )


def test_product_agent_can_save_and_read_own_research(setup_agency):
    storage, controller = setup_agency
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )
    finding = make_finding("product-alpha")

    controller.save_research_finding(
        agent,
        "product-alpha",
        finding,
        reason="Save assigned product research",
    )

    findings = controller.get_research_findings(
        agent,
        "product-alpha",
        reason="Review assigned product research",
    )

    assert len(findings) == 1
    assert findings[0].finding_id == "finding-001"


def test_product_agent_cannot_save_research_to_another_product(
    setup_agency,
):
    storage, controller = setup_agency
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.save_research_finding(
            agent,
            "product-beta",
            make_finding("product-beta"),
            reason="Attempted cross-product research write",
        )

    assert storage.get_product_records(
        "product-beta",
        "research_finding",
    ) == []


def test_product_agent_cannot_read_another_products_research(
    setup_agency,
):
    storage, controller = setup_agency
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_research_findings(
            agent,
            "product-beta",
            reason="Attempted cross-product research read",
        )


def test_denied_research_access_is_audited(setup_agency):
    storage, controller = setup_agency
    agent = Principal(
        actor_id="alpha-agent",
        role="product_agent",
        product_id="product-alpha",
    )

    with pytest.raises(AccessDeniedError):
        controller.get_research_findings(
            agent,
            "product-beta",
            reason="Attempted unauthorized research access",
        )

    events = storage.list_access_audit_events("product-beta")
    assert len(events) == 1
    assert events[0].outcome == "denied"
    assert events[0].actor_id == "alpha-agent"


"""Tests for product-isolated research persistence."""

from datetime import datetime, timezone

import pytest

from organic_ai_marketing_agency.research import (
    ProductResearchNotebook,
    ResearchFinding,
)
from organic_ai_marketing_agency.research_store import ResearchStore
from organic_ai_marketing_agency.models import (
    ProductIdentity,
    ProductProject,
    TargetAudience,
)
from organic_ai_marketing_agency.storage import (
    AgencyStorage,
    StorageError,
)


@pytest.fixture
def storage(tmp_path):
    agency_storage = AgencyStorage(tmp_path / "agency")

    for product_id in ("product-alpha", "product-beta"):
        agency_storage.create_workspace(
            ProductProject(
                product_id=product_id,
                product_name=f"Product {product_id}",
                store_name=f"Store {product_id}",
                product_identity=ProductIdentity(
                    description="Test product",
                ),
                target_audience=TargetAudience(
                    description="Test audience",
                ),
            )
        )

    return agency_storage


def make_finding(
    product_id="product-alpha",
    finding_id="finding-001",
):
    return ResearchFinding(
        finding_id=finding_id,
        product_id=product_id,
        category="market",
        topic="Market demand",
        finding="Customers show interest in this product.",
        status="verified",
        source_name="Example Research",
        source_url="https://example.com/research",
        source_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )


def test_research_store_requires_existing_workspace(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")

    with pytest.raises(Exception):
        ResearchStore(storage, "product-missing")


def test_save_and_retrieve_research_finding(storage):
    store = ResearchStore(storage, "product-alpha")
    finding = make_finding()

    store.save_finding(finding)
    retrieved = store.get_finding("finding-001")

    assert retrieved.finding_id == finding.finding_id
    assert retrieved.product_id == "product-alpha"
    assert retrieved.finding == finding.finding


def test_list_findings_returns_saved_findings(storage):
    store = ResearchStore(storage, "product-alpha")

    store.save_finding(make_finding())
    store.save_finding(
        make_finding(finding_id="finding-002")
    )

    findings = store.list_findings()

    assert len(findings) == 2
    assert {item.finding_id for item in findings} == {
        "finding-001",
        "finding-002",
    }


def test_store_rejects_another_products_finding(storage):
    store = ResearchStore(storage, "product-alpha")

    with pytest.raises(StorageError):
        store.save_finding(
            make_finding(product_id="product-beta")
        )


def test_products_cannot_read_each_others_research(storage):
    alpha = ResearchStore(storage, "product-alpha")
    beta = ResearchStore(storage, "product-beta")

    alpha.save_finding(make_finding())

    with pytest.raises(LookupError):
        beta.get_finding("finding-001")

    assert beta.list_findings() == []


def test_duplicate_finding_is_rejected(storage):
    store = ResearchStore(storage, "product-alpha")
    finding = make_finding()

    store.save_finding(finding)

    with pytest.raises(Exception):
        store.save_finding(finding)


def test_research_survives_store_recreation(storage):
    first_store = ResearchStore(storage, "product-alpha")
    first_store.save_finding(make_finding())

    second_store = ResearchStore(storage, "product-alpha")
    findings = second_store.list_findings()

    assert len(findings) == 1
    assert findings[0].finding_id == "finding-001"


def test_notebook_can_be_saved_and_reloaded(storage):
    store = ResearchStore(storage, "product-alpha")
    notebook = ProductResearchNotebook(
        product_id="product-alpha",
        findings=[make_finding()],
    )

    store.save_notebook(notebook)
    retrieved = store.get_notebook()

    assert retrieved.product_id == "product-alpha"
    assert len(retrieved.findings) == 1
    assert retrieved.findings[0].finding_id == "finding-001"

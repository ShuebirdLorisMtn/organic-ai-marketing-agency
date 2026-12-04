
"""Tests for research services connected to the agency runtime."""

import pytest

from organic_ai_marketing_agency.research import ResearchFinding
from organic_ai_marketing_agency.runtime import AgencyRuntime
from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.storage import AgencyStorage, StorageError


def prepare_runtime(root_dir):
    """Create two active products and load them into the runtime."""
    storage = AgencyStorage(root_dir)

    for product_id in ("product-alpha", "product-beta"):
        storage.create_workspace(
            ProductProject(
                product_id=product_id,
                product_name=f"Product {product_id}",
                store_name="Example Store",
            )
        )

    return AgencyRuntime(
        root_dir,
        ["product-alpha", "product-beta"],
    )


def make_finding(product_id, finding_id):
    """Build a verified research finding for one product."""
    return ResearchFinding(
        finding_id=finding_id,
        product_id=product_id,
        category="market",
        topic="Customer demand",
        finding="Customers show interest in this product.",
        status="verified",
        source_name="Example Research",
        source_url="https://example.com/research",
        source_date="2026-12-01",
    )


def test_runtime_provides_separate_research_stores(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    assert alpha.research is not beta.research
    assert alpha.research.product_id == "product-alpha"
    assert beta.research.product_id == "product-beta"


def test_runtime_research_is_isolated_between_products(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    alpha.research.save_finding(
        make_finding("product-alpha", "alpha-research-001")
    )

    assert len(alpha.research.list_findings()) == 1
    assert beta.research.list_findings() == []

    with pytest.raises(LookupError):
        beta.research.get_finding("alpha-research-001")


def test_runtime_rejects_research_for_another_product(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")

    with pytest.raises(StorageError):
        alpha.research.save_finding(
            make_finding("product-beta", "beta-research-001")
        )

    assert alpha.research.list_findings() == []


def test_research_survives_runtime_restart(tmp_path):
    root_dir = tmp_path / "agency"
    runtime = prepare_runtime(root_dir)

    runtime.get_product("product-alpha").research.save_finding(
        make_finding("product-alpha", "alpha-research-001")
    )

    restarted_runtime = AgencyRuntime(
        root_dir,
        ["product-alpha", "product-beta"],
    )

    findings = (
        restarted_runtime
        .get_product("product-alpha")
        .research
        .list_findings()
    )

    assert len(findings) == 1
    assert findings[0].finding_id == "alpha-research-001"

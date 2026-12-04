
"""Tests for product-specific research and evidence validation."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from organic_ai_marketing_agency.research import (
    ProductResearchNotebook,
    ResearchFinding,
)


def make_finding(**overrides):
    data = {
        "product_id": "product-alpha",
        "category": "market",
        "topic": "Market demand",
        "finding": "Customers show interest in the product.",
        "status": "estimated",
    }
    data.update(overrides)
    return ResearchFinding(**data)


def test_verified_finding_requires_source_evidence():
    with pytest.raises(ValidationError):
        make_finding(status="verified")


def test_verified_finding_accepts_complete_source_evidence():
    finding = make_finding(
        status="verified",
        source_name="Example Research",
        source_url="https://example.com/research",
        source_date=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )

    assert finding.status == "verified"
    assert finding.source_name == "Example Research"


def test_source_url_must_use_http_or_https():
    with pytest.raises(ValidationError):
        make_finding(source_url="ftp://example.com/research")


def test_notebook_rejects_another_products_finding():
    finding = make_finding(product_id="product-beta")

    with pytest.raises(ValidationError):
        ProductResearchNotebook(
            product_id="product-alpha",
            findings=[finding],
        )


def test_notebook_rejects_duplicate_finding_ids():
    first = make_finding(finding_id="finding-1")
    second = make_finding(finding_id="finding-1")

    with pytest.raises(ValidationError):
        ProductResearchNotebook(
            product_id="product-alpha",
            findings=[first, second],
        )


def test_notebook_adds_valid_finding():
    notebook = ProductResearchNotebook(
        product_id="product-alpha"
    )
    finding = make_finding()

    notebook.add_finding(finding)

    assert len(notebook.findings) == 1
    assert notebook.findings[0].finding_id == finding.finding_id


def test_notebook_rejects_finding_from_another_product():
    notebook = ProductResearchNotebook(
        product_id="product-alpha"
    )
    finding = make_finding(product_id="product-beta")

    with pytest.raises(ValueError):
        notebook.add_finding(finding)


def test_notebook_rejects_duplicate_added_finding():
    notebook = ProductResearchNotebook(
        product_id="product-alpha"
    )
    finding = make_finding(finding_id="finding-duplicate")

    notebook.add_finding(finding)

    with pytest.raises(ValueError):
        notebook.add_finding(finding)

"""Tests for product-isolated performance storage."""

import pytest

from organic_ai_marketing_agency.campaigns import Campaign
from organic_ai_marketing_agency.campaign_store import CampaignStore
from organic_ai_marketing_agency.models import (
    PerformanceRecord,
    ProductIdentity,
    ProductProject,
    TargetAudience,
)
from organic_ai_marketing_agency.performance_store import PerformanceStore
from organic_ai_marketing_agency.storage import AgencyStorage, StorageError


def make_project(product_id):
    return ProductProject(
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


@pytest.fixture
def setup_stores(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")

    for product_id in ("product-alpha", "product-beta"):
        storage.create_workspace(make_project(product_id))

    alpha_campaigns = CampaignStore(storage, "product-alpha")
    beta_campaigns = CampaignStore(storage, "product-beta")

    alpha_campaigns.save_campaign(
        Campaign(
            campaign_id="campaign-alpha",
            product_id="product-alpha",
            name="Alpha Campaign",
            objective="Test alpha",
        )
    )

    beta_campaigns.save_campaign(
        Campaign(
            campaign_id="campaign-beta",
            product_id="product-beta",
            name="Beta Campaign",
            objective="Test beta",
        )
    )

    alpha = PerformanceStore(
        storage,
        "product-alpha",
        alpha_campaigns,
    )

    beta = PerformanceStore(
        storage,
        "product-beta",
        beta_campaigns,
    )

    return storage, alpha, beta


def make_record(
    product_id="product-alpha",
    campaign_id="campaign-alpha",
    record_id="performance-001",
):
    return PerformanceRecord(
        record_id=record_id,
        product_id=product_id,
        campaign_id=campaign_id,
        metric_name="impressions",
        metric_value=1250,
        source="manual",
    )


def test_performance_store_accepts_matching_product_services(setup_stores):
    _, alpha, _ = setup_stores

    assert alpha.product_id == "product-alpha"


def test_performance_store_rejects_another_products_campaign_store(
    setup_stores,
):
    storage, _, beta = setup_stores

    with pytest.raises(StorageError):
        PerformanceStore(
            storage,
            "product-alpha",
            beta.campaigns,
        )


def test_performance_record_can_be_saved_and_retrieved(setup_stores):
    _, alpha, _ = setup_stores

    record = make_record()
    alpha.save_record(record)

    results = alpha.list_records()

    assert len(results) == 1
    assert results[0].record_id == record.record_id
    assert results[0].product_id == "product-alpha"
    assert results[0].metric_value == 1250


def test_performance_store_rejects_record_owned_by_another_product(
    setup_stores,
):
    _, alpha, _ = setup_stores

    with pytest.raises(StorageError):
        alpha.save_record(
            make_record(product_id="product-beta")
        )


def test_performance_store_rejects_record_for_unknown_campaign(
    setup_stores,
):
    _, alpha, _ = setup_stores

    with pytest.raises(LookupError):
        alpha.save_record(
            make_record(campaign_id="missing-campaign")
        )


def test_performance_records_are_isolated_between_products(setup_stores):
    _, alpha, beta = setup_stores

    alpha.save_record(make_record())

    assert len(alpha.list_records()) == 1
    assert beta.list_records() == []


def test_performance_records_can_be_filtered_by_campaign(setup_stores):
    _, alpha, _ = setup_stores

    alpha.save_record(make_record())

    assert len(alpha.list_records("campaign-alpha")) == 1
    assert alpha.list_records("missing-campaign") == []


def test_performance_history_preserves_multiple_snapshots(setup_stores):
    _, alpha, _ = setup_stores

    alpha.save_record(
        make_record(record_id="performance-001")
    )
    alpha.save_record(
        make_record(record_id="performance-002")
    )

    results = alpha.list_records()

    assert len(results) == 2
    assert {item.record_id for item in results} == {
        "performance-001",
        "performance-002",
    }


def test_duplicate_performance_snapshot_is_rejected(setup_stores):
    _, alpha, _ = setup_stores

    record = make_record()
    alpha.save_record(record)

    with pytest.raises(Exception):
        alpha.save_record(record)
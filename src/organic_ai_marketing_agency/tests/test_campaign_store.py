"""Tests for product-isolated campaign and content persistence."""

from datetime import datetime

import pytest

from organic_ai_marketing_agency.campaigns import Campaign, ContentAsset
from organic_ai_marketing_agency.campaign_store import CampaignStore
from organic_ai_marketing_agency.models import (
    BusinessInformation,
    ProductIdentity,
    ProductProject,
    TargetAudience,
)
from organic_ai_marketing_agency.storage import (
    AgencyStorage,
    StorageError,
)


def make_project(product_id: str) -> ProductProject:
    return ProductProject(
        identity=ProductIdentity(
            product_id=product_id,
            name=f"Product {product_id}",
            description="A test product",
        ),
        business=BusinessInformation(
            business_name=f"Business {product_id}",
        ),
        target_audience=TargetAudience(
            description="Test audience",
        ),
    )


@pytest.fixture
def storage(tmp_path):
    agency_storage = AgencyStorage(tmp_path / "agency")
    agency_storage.create_workspace(make_project("product-alpha"))
    agency_storage.create_workspace(make_project("product-beta"))
    return agency_storage


def make_campaign(product_id="product-alpha", campaign_id="campaign-001"):
    return Campaign(
        campaign_id=campaign_id,
        product_id=product_id,
        name="Holiday Campaign",
        objective="Increase awareness",
    )


def make_content(
    product_id="product-alpha",
    campaign_id="campaign-001",
    content_id="content-001",
):
    return ContentAsset(
        content_id=content_id,
        campaign_id=campaign_id,
        product_id=product_id,
        content_type="short_video",
        channel="instagram",
        title="Holiday Introduction",
    )


def test_campaign_store_requires_existing_workspace(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")

    with pytest.raises(Exception):
        CampaignStore(storage, "product-missing")


def test_campaign_save_and_retrieve(storage):
    store = CampaignStore(storage, "product-alpha")
    campaign = make_campaign()

    store.save_campaign(campaign)
    retrieved = store.get_campaign("campaign-001")

    assert retrieved.campaign_id == campaign.campaign_id
    assert retrieved.product_id == "product-alpha"
    assert retrieved.name == campaign.name


def test_campaign_list_returns_only_saved_campaigns(storage):
    store = CampaignStore(storage, "product-alpha")

    store.save_campaign(make_campaign())
    store.save_campaign(
        make_campaign(campaign_id="campaign-002")
    )

    campaigns = store.list_campaigns()

    assert len(campaigns) == 2
    assert {item.campaign_id for item in campaigns} == {
        "campaign-001",
        "campaign-002",
    }


def test_campaign_store_rejects_campaign_owned_by_another_product(storage):
    store = CampaignStore(storage, "product-alpha")

    with pytest.raises(StorageError):
        store.save_campaign(
            make_campaign(product_id="product-beta")
        )


def test_products_cannot_read_each_others_campaigns(storage):
    alpha = CampaignStore(storage, "product-alpha")
    beta = CampaignStore(storage, "product-beta")

    alpha.save_campaign(make_campaign())

    with pytest.raises(LookupError):
        beta.get_campaign("campaign-001")

    assert beta.list_campaigns() == []


def test_content_requires_existing_parent_campaign(storage):
    store = CampaignStore(storage, "product-alpha")

    with pytest.raises(LookupError):
        store.save_content(make_content())


def test_content_save_and_retrieve(storage):
    store = CampaignStore(storage, "product-alpha")
    store.save_campaign(make_campaign())

    content = make_content()
    store.save_content(content)

    retrieved = store.get_content("content-001")

    assert retrieved.content_id == content.content_id
    assert retrieved.product_id == "product-alpha"
    assert retrieved.campaign_id == "campaign-001"


def test_content_cannot_be_saved_under_another_products_store(storage):
    alpha = CampaignStore(storage, "product-alpha")
    beta = CampaignStore(storage, "product-beta")

    alpha.save_campaign(make_campaign())

    with pytest.raises(StorageError):
        beta.save_content(make_content())


def test_content_cannot_reference_another_products_campaign(storage):
    alpha = CampaignStore(storage, "product-alpha")
    beta = CampaignStore(storage, "product-beta")

    beta.save_campaign(
        make_campaign(
            product_id="product-beta",
            campaign_id="beta-campaign",
        )
    )

    with pytest.raises(LookupError):
        alpha.save_content(
            make_content(campaign_id="beta-campaign")
        )


def test_content_list_can_filter_by_campaign(storage):
    store = CampaignStore(storage, "product-alpha")

    store.save_campaign(make_campaign())
    store.save_campaign(
        make_campaign(campaign_id="campaign-002")
    )

    store.save_content(make_content())
    store.save_content(
        make_content(
            campaign_id="campaign-002",
            content_id="content-002",
        )
    )

    results = store.list_content("campaign-002")

    assert len(results) == 1
    assert results[0].content_id == "content-002"


def test_content_lists_are_product_isolated(storage):
    alpha = CampaignStore(storage, "product-alpha")
    beta = CampaignStore(storage, "product-beta")

    alpha.save_campaign(make_campaign())
    alpha.save_content(make_content())

    beta.save_campaign(
        make_campaign(
            product_id="product-beta",
            campaign_id="beta-campaign",
        )
    )

    assert len(alpha.list_content()) == 1
    assert beta.list_content() == []


def test_missing_campaign_raises_lookup_error(storage):
    store = CampaignStore(storage, "product-alpha")

    with pytest.raises(LookupError):
        store.get_campaign("missing-campaign")


def test_missing_content_raises_lookup_error(storage):
    store = CampaignStore(storage, "product-alpha")

    with pytest.raises(LookupError):
        store.get_content("missing-content")

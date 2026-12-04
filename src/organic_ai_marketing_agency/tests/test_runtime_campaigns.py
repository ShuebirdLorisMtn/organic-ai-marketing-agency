
"""Tests for campaign services connected to the agency runtime."""

import pytest

from organic_ai_marketing_agency.campaigns import Campaign
from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.runtime import AgencyRuntime
from organic_ai_marketing_agency.storage import AgencyStorage, StorageError


def prepare_runtime(root_dir):
    """Create two active products and load them into the runtime."""
    storage = AgencyStorage(root_dir)

    storage.create_workspace(
        ProductProject(
            product_id="product-alpha",
            product_name="Product Alpha",
            store_name="Example Store",
        )
    )

    storage.create_workspace(
        ProductProject(
            product_id="product-beta",
            product_name="Product Beta",
            store_name="Example Store",
        )
    )

    return AgencyRuntime(
        root_dir,
        ["product-alpha", "product-beta"],
    )


def make_campaign(product_id, campaign_id, name):
    """Build a valid campaign for one product."""
    return Campaign(
        campaign_id=campaign_id,
        product_id=product_id,
        name=name,
        objective="Build organic awareness",
        primary_channel="Instagram",
    )


def test_runtime_provides_campaign_store_for_each_product(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    assert alpha.campaigns is not beta.campaigns
    assert alpha.campaigns.product_id == "product-alpha"
    assert beta.campaigns.product_id == "product-beta"


def test_runtime_campaigns_are_isolated_between_products(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    campaign = make_campaign(
        "product-alpha",
        "alpha-launch",
        "Alpha Launch",
    )

    alpha.campaigns.save_campaign(campaign)

    assert len(alpha.campaigns.list_campaigns()) == 1
    assert alpha.campaigns.list_campaigns()[0].campaign_id == "alpha-launch"
    assert beta.campaigns.list_campaigns() == []

    with pytest.raises(LookupError):
        beta.campaigns.get_campaign("alpha-launch")


def test_runtime_rejects_campaign_for_another_product(tmp_path):
    runtime = prepare_runtime(tmp_path / "agency")

    alpha = runtime.get_product("product-alpha")

    beta_campaign = make_campaign(
        "product-beta",
        "beta-launch",
        "Beta Launch",
    )

    with pytest.raises(StorageError):
        alpha.campaigns.save_campaign(beta_campaign)

    assert alpha.campaigns.list_campaigns() == []


def test_campaigns_survive_runtime_restart(tmp_path):
    root_dir = tmp_path / "agency"
    runtime = prepare_runtime(root_dir)

    runtime.get_product("product-alpha").campaigns.save_campaign(
        make_campaign(
            "product-alpha",
            "alpha-launch",
            "Alpha Launch",
        )
    )

    restarted_runtime = AgencyRuntime(
        root_dir,
        ["product-alpha", "product-beta"],
    )

    campaigns = (
        restarted_runtime
        .get_product("product-alpha")
        .campaigns
        .list_campaigns()
    )

    assert len(campaigns) == 1
    assert campaigns[0].campaign_id == "alpha-launch"


"""Tests for trusted agency startup and product runtime isolation."""

import pytest

from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.runtime import AgencyRuntime
from organic_ai_marketing_agency.storage import AgencyStorage


def prepare_workspaces(root_dir):
    """Create two independent active product workspaces."""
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

    return storage


def test_runtime_loads_only_explicitly_configured_products(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-alpha"],
    )

    assert runtime.product_ids() == ("product-alpha",)
    assert runtime.get_product("product-alpha").product.product_id == (
        "product-alpha"
    )

    with pytest.raises(LookupError):
        runtime.get_product("product-beta")


def test_runtime_creates_all_specialists_for_each_product(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-alpha", "product-beta"],
    )

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    assert len(alpha.agents) == 8
    assert len(beta.agents) == 8

    assert all(
        agent.product_id == "product-alpha"
        for agent in alpha.agents.values()
    )

    assert all(
        agent.product_id == "product-beta"
        for agent in beta.agents.values()
    )


def test_products_receive_distinct_agent_identities(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-alpha", "product-beta"],
    )

    alpha_ids = {
        agent.actor_id
        for agent in runtime.get_product("product-alpha").agents.values()
    }

    beta_ids = {
        agent.actor_id
        for agent in runtime.get_product("product-beta").agents.values()
    }

    assert alpha_ids.isdisjoint(beta_ids)


def test_products_receive_separate_persistent_services(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-alpha", "product-beta"],
    )

    alpha = runtime.get_product("product-alpha")
    beta = runtime.get_product("product-beta")

    assert alpha.tasks is not beta.tasks
    assert alpha.approvals is not beta.approvals

    assert alpha.tasks.store.product_id == "product-alpha"
    assert beta.tasks.store.product_id == "product-beta"

    assert alpha.approvals.store.product_id == "product-alpha"
    assert beta.approvals.store.product_id == "product-beta"


def test_runtime_registers_trusted_leadership_identities(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-alpha"],
    )

    assert runtime.chief_architect.role == "chief_architect"
    assert runtime.agency_manager.role == "agency_manager"
    assert runtime.human_operator.role == "human_operator"

    assert runtime.directory.is_registered_leader(
        runtime.chief_architect
    )
    assert runtime.directory.is_registered_leader(
        runtime.agency_manager
    )
    assert runtime.directory.is_registered_leader(
        runtime.human_operator
    )


def test_runtime_rejects_duplicate_product_ids(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    with pytest.raises(ValueError, match="Duplicate"):
        AgencyRuntime(
            tmp_path / "agency",
            ["product-alpha", "product-alpha"],
        )


def test_runtime_rejects_a_single_string_as_product_list(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    with pytest.raises(ValueError, match="sequence"):
        AgencyRuntime(
            tmp_path / "agency",
            "product-alpha",
        )


def test_runtime_rejects_empty_product_configuration(tmp_path):
    with pytest.raises(ValueError, match="At least one"):
        AgencyRuntime(tmp_path / "agency", [])


def test_runtime_rejects_inactive_product(tmp_path):
    root_dir = tmp_path / "agency"
    storage = AgencyStorage(root_dir)

    storage.create_workspace(
        ProductProject(
            product_id="product-paused",
            product_name="Paused Product",
            store_name="Example Store",
            workspace_status="paused",
        )
    )

    with pytest.raises(ValueError, match="not active"):
        AgencyRuntime(root_dir, ["product-paused"])


def test_runtime_returns_sorted_product_ids(tmp_path):
    prepare_workspaces(tmp_path / "agency")

    runtime = AgencyRuntime(
        tmp_path / "agency",
        ["product-beta", "product-alpha"],
    )

    assert runtime.product_ids() == (
        "product-alpha",
        "product-beta",
    )

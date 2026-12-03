
"""Tests for product workspace isolation and agency storage."""

import sqlite3

import pytest

from organic_ai_marketing_agency.models import (
    AgencyKnowledgeEntry,
    ProductProject,
)
from organic_ai_marketing_agency.storage import (
    AgencyStorage,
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

    alpha_database = (
        storage.workspaces_dir / "product-alpha" / "product.sqlite3"
    )
    beta_database = (
        storage.workspaces_dir / "product-beta" / "product.sqlite3"
    )

    assert alpha_database.exists()
    assert beta_database.exists()
    assert alpha_database != beta_database


def test_product_records_cannot_leak_between_workspaces(storage):
    storage.create_workspace(make_product("product-alpha"))
    storage.create_workspace(make_product("product-beta"))

    storage.save_product_record(
        product_id="product-alpha",
        record_type="campaign",
        record_id="campaign-001",
        payload={"private_strategy": "alpha-only strategy"},
    )

    storage.save_product_record(
        product_id="product-beta",
        record_type="campaign",
        record_id="campaign-001",
        payload={"private_strategy": "beta-only strategy"},
    )

    alpha_records = storage.get_product_records("product-alpha")
    beta_records = storage.get_product_records("product-beta")

    assert len(alpha_records) == 1
    assert len(beta_records) == 1

    assert (
        alpha_records[0]["payload"]["private_strategy"]
        == "alpha-only strategy"
    )
    assert (
        beta_records[0]["payload"]["private_strategy"]
        == "beta-only strategy"
    )

    assert "beta-only strategy" not in str(alpha_records)
    assert "alpha-only strategy" not in str(beta_records)


def test_product_data_is_saved_and_loaded_independently(storage):
    original = make_product("product-alpha")
    storage.create_workspace(original)

    loaded = storage.load_product("product-alpha")

    assert loaded.product_id == "product-alpha"
    assert loaded.product_name == "Product product-alpha"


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

    assert storage.knowledge_db.exists()

    product_database = (
        storage.workspaces_dir / "product-alpha" / "product.sqlite3"
    )

    assert storage.knowledge_db != product_database
    assert storage.knowledge_db.parent == storage.agency_dir


def test_new_agency_knowledge_requires_human_review(storage):
    entry = AgencyKnowledgeEntry(
        entry_id="lesson-001",
        title="General content lesson",
        category="content",
        generalized_lesson="Clear headlines can improve content readability.",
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
        entry_id="lesson-004",
        approved=True,
        reviewer="human-reviewer",
    )

    assert reviewed.status == "approved"
    assert reviewed.reviewed_by == "human-reviewer"
    assert reviewed.reviewed_at is not None


def test_product_database_does_not_contain_agency_knowledge(storage):
    storage.create_workspace(make_product("product-alpha"))

    product_database = (
        storage.workspaces_dir / "product-alpha" / "product.sqlite3"
    )

    with sqlite3.connect(product_database) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }

    assert "product_records" in tables
    assert "agency_knowledge" not in tables

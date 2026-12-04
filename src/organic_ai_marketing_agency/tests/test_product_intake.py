
"""Tests for validated product intake and workspace creation."""

import pytest
from pydantic import ValidationError

from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.product_intake import ProductIntake
from organic_ai_marketing_agency.storage import (
    AgencyStorage,
    WorkspaceAlreadyExistsError,
)


@pytest.fixture
def storage(tmp_path):
    return AgencyStorage(tmp_path / "agency")


@pytest.fixture
def intake(storage):
    return ProductIntake(storage)


def make_submission(product_id="product-alpha"):
    return {
        "product_id": product_id,
        "product_name": "Example Product",
        "store_name": "Example Store",
        "product_identity": {
            "description": "A test product",
            "category": "Accessories",
        },
        "business_information": {
            "currency": "USD",
            "selling_price": "29.99",
            "cost_of_goods": "8.50",
        },
    }


def test_valid_submission_creates_product_workspace(intake, storage):
    product = intake.create_product(make_submission())

    assert product.product_id == "product-alpha"
    assert product.product_name == "Example Product"
    assert product.store_name == "Example Store"

    workspace = storage.get_workspace("product-alpha")

    assert workspace.workspace_path.exists()
    assert (workspace.workspace_path / "product.json").is_file()
    assert (workspace.workspace_path / "product.sqlite3").is_file()


def test_created_product_can_be_loaded_from_storage(intake, storage):
    intake.create_product(make_submission())

    loaded = storage.load_product("product-alpha")

    assert loaded.product_id == "product-alpha"
    assert loaded.product_identity.description == "A test product"
    assert str(loaded.business_information.selling_price) == "29.99"


def test_product_intake_sets_creation_timestamps(intake):
    product = intake.create_product(make_submission())

    assert product.created_at is not None
    assert product.updated_at is not None


def test_product_intake_accepts_product_project(intake):
    project = ProductProject.model_validate(make_submission())

    created = intake.create_product(project)

    assert created.product_id == project.product_id
    assert created.product_name == project.product_name


def test_validation_does_not_create_workspace(intake, storage):
    validated = intake.validate_submission(make_submission())

    assert validated.product_id == "product-alpha"

    with pytest.raises(Exception):
        storage.load_product("product-alpha")


def test_missing_product_name_is_rejected(intake, storage):
    submission = make_submission()
    del submission["product_name"]

    with pytest.raises(ValidationError):
        intake.create_product(submission)

    assert not (storage.workspaces_dir / "product-alpha").exists()


def test_missing_store_name_is_rejected(intake, storage):
    submission = make_submission()
    del submission["store_name"]

    with pytest.raises(ValidationError):
        intake.create_product(submission)

    assert not (storage.workspaces_dir / "product-alpha").exists()


def test_invalid_product_id_is_rejected_before_workspace_creation(
    intake,
    storage,
):
    submission = make_submission("../outside")

    with pytest.raises(ValidationError):
        intake.create_product(submission)

    assert not (storage.workspaces_dir / "outside").exists()


def test_private_workspace_rules_cannot_be_disabled(intake, storage):
    submission = make_submission()
    submission["workspace_permissions"] = {
        "isolated_from_other_products": False,
        "shared_private_data": False,
        "shared_knowledge_requires_human_approval": True,
    }

    with pytest.raises(ValidationError):
        intake.create_product(submission)

    assert not (storage.workspaces_dir / "product-alpha").exists()


def test_duplicate_product_intake_never_overwrites_existing_workspace(
    intake,
    storage,
):
    intake.create_product(make_submission())

    replacement = make_submission()
    replacement["product_name"] = "Replacement Product"

    with pytest.raises(WorkspaceAlreadyExistsError):
        intake.create_product(replacement)

    saved = storage.load_product("product-alpha")

    assert saved.product_name == "Example Product"


def test_two_products_receive_separate_workspaces(intake, storage):
    intake.create_product(make_submission("product-alpha"))
    intake.create_product(make_submission("product-beta"))

    alpha = storage.get_workspace("product-alpha")
    beta = storage.get_workspace("product-beta")

    assert alpha.workspace_path != beta.workspace_path
    assert alpha.workspace_path.parent == storage.workspaces_dir
    assert beta.workspace_path.parent == storage.workspaces_dir


def test_invalid_submission_type_is_rejected(intake):
    with pytest.raises(TypeError):
        intake.create_product("not a product submission")

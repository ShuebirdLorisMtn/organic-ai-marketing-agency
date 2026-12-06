import pytest

from organic_ai_marketing_agency.auth import (
    AuthenticatedUser,
    AuthenticationError,
    SessionManager,
)
from organic_ai_marketing_agency.auth_adapter import SessionPrincipalResolver
from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.security import (
    AccessController,
    AccessDeniedError,
)
from organic_ai_marketing_agency.storage import AgencyStorage


@pytest.fixture
def setup_agency(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")

    for product_id in ("product-alpha", "product-beta"):
        storage.create_workspace(
            ProductProject(
                product_id=product_id,
                product_name=product_id,
                store_name="Test Store",
            )
        )

    sessions = SessionManager()
    resolver = SessionPrincipalResolver(
        sessions,
        {
            "agent-alpha": ("product_agent", "product-alpha"),
            "human-1": ("human_operator", None),
        },
    )
    access = AccessController(storage)

    return storage, sessions, resolver, access


def test_authenticated_agent_can_access_own_product(setup_agency):
    storage, sessions, resolver, access = setup_agency

    token = sessions.create_session(
        AuthenticatedUser("agent-alpha", "product_agent")
    )
    principal = resolver.resolve(token)

    project = access.load_product(
        principal,
        "product-alpha",
        reason="Read assigned product",
    )

    assert project.product_id == "product-alpha"


def test_authenticated_agent_cannot_access_another_product(setup_agency):
    storage, sessions, resolver, access = setup_agency

    token = sessions.create_session(
        AuthenticatedUser("agent-alpha", "product_agent")
    )
    principal = resolver.resolve(token)

    with pytest.raises(AccessDeniedError):
        access.load_product(
            principal,
            "product-beta",
            reason="Attempted cross-product access",
        )

    events = storage.list_access_audit_events("product-beta")
    assert events[-1].outcome == "denied"
    assert events[-1].actor_id == "agent-alpha"


def test_revoked_session_cannot_create_principal(setup_agency):
    storage, sessions, resolver, access = setup_agency

    token = sessions.create_session(
        AuthenticatedUser("agent-alpha", "product_agent")
    )
    sessions.revoke_session(token)

    with pytest.raises(AuthenticationError):
        resolver.resolve(token)


def test_authenticated_human_operator_can_access_products(setup_agency):
    storage, sessions, resolver, access = setup_agency

    token = sessions.create_session(
        AuthenticatedUser("human-1", "human_operator")
    )
    principal = resolver.resolve(token)

    project = access.load_product(
        principal,
        "product-beta",
        reason="Human-authorized product review",
    )

    assert project.product_id == "product-beta"

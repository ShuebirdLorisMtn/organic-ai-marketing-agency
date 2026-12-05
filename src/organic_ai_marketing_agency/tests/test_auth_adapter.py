import pytest

from organic_ai_marketing_agency.auth import (
    AuthenticatedUser,
    AuthenticationError,
    SessionManager,
)
from organic_ai_marketing_agency.auth_adapter import SessionPrincipalResolver


def test_resolve_human_operator_session():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("user-1", "human_operator")
    )

    principal = SessionPrincipalResolver(sessions).resolve(token)

    assert principal.actor_id == "user-1"
    assert principal.role == "human_operator"
    assert principal.product_id is None


def test_resolve_product_agent_with_product_assignment():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("agent-1", "product_agent")
    )

    principal = SessionPrincipalResolver(sessions).resolve(
        token,
        product_id="product-one",
    )

    assert principal.actor_id == "agent-1"
    assert principal.role == "product_agent"
    assert principal.product_id == "product-one"


def test_invalid_role_is_rejected():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("user-1", "operator")
    )

    with pytest.raises(AuthenticationError):
        SessionPrincipalResolver(sessions).resolve(token)


def test_product_agent_without_assignment_is_rejected():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("agent-1", "product_agent")
    )

    with pytest.raises(AuthenticationError):
        SessionPrincipalResolver(sessions).resolve(token)


def test_non_product_role_cannot_receive_product_assignment():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("user-1", "human_operator")
    )

    with pytest.raises(AuthenticationError):
        SessionPrincipalResolver(sessions).resolve(
            token,
            product_id="product-one",
        )


def test_invalid_session_is_rejected():
    sessions = SessionManager()

    with pytest.raises(AuthenticationError):
        SessionPrincipalResolver(sessions).resolve("invalid-token")

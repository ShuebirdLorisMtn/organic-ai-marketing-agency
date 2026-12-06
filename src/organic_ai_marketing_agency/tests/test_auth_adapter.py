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

    resolver = SessionPrincipalResolver(
        sessions,
        {"user-1": ("human_operator", None)},
    )
    principal = resolver.resolve(token)

    assert principal.actor_id == "user-1"
    assert principal.role == "human_operator"
    assert principal.product_id is None


def test_resolve_product_agent_with_trusted_assignment():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("agent-1", "product_agent")
    )

    resolver = SessionPrincipalResolver(
        sessions,
        {"agent-1": ("product_agent", "product-one")},
    )
    principal = resolver.resolve(token)

    assert principal.actor_id == "agent-1"
    assert principal.role == "product_agent"
    assert principal.product_id == "product-one"


def test_unknown_user_assignment_is_rejected():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("unknown-user", "human_operator")
    )

    resolver = SessionPrincipalResolver(sessions, {})

    with pytest.raises(AuthenticationError):
        resolver.resolve(token)


def test_session_role_must_match_trusted_assignment():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("user-1", "product_agent")
    )

    resolver = SessionPrincipalResolver(
        sessions,
        {"user-1": ("human_operator", None)},
    )

    with pytest.raises(AuthenticationError):
        resolver.resolve(token)


def test_invalid_trusted_assignment_is_rejected():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("user-1", "human_operator")
    )

    resolver = SessionPrincipalResolver(
        sessions,
        {"user-1": ("human_operator", "product-one")},
    )

    with pytest.raises(AuthenticationError):
        resolver.resolve(token)


def test_caller_cannot_select_product_assignment():
    sessions = SessionManager()
    token = sessions.create_session(
        AuthenticatedUser("agent-1", "product_agent")
    )

    resolver = SessionPrincipalResolver(
        sessions,
        {"agent-1": ("product_agent", "product-one")},
    )

    with pytest.raises(TypeError):
        resolver.resolve(token, product_id="product-two")


def test_invalid_session_is_rejected():
    sessions = SessionManager()
    resolver = SessionPrincipalResolver(sessions, {})

    with pytest.raises(AuthenticationError):
        resolver.resolve("invalid-token")

import pytest

from organic_ai_marketing_agency.auth import (
    AuthenticatedUser,
    AuthenticationError,
    SessionManager,
)


def test_create_and_authenticate_session():
    manager = SessionManager()
    user = AuthenticatedUser("user-1", "operator")

    token = manager.create_session(user)

    assert manager.authenticate(token) == user


def test_revoke_session():
    manager = SessionManager()
    token = manager.create_session(
        AuthenticatedUser("user-1", "operator")
    )

    manager.revoke_session(token)

    with pytest.raises(AuthenticationError):
        manager.authenticate(token)


def test_invalid_token_is_rejected():
    manager = SessionManager()

    with pytest.raises(AuthenticationError):
        manager.authenticate("invalid-token")


def test_expired_session_is_rejected(monkeypatch):
    import organic_ai_marketing_agency.auth as auth

    current_time = 1000.0
    monkeypatch.setattr(auth.time, "time", lambda: current_time)

    manager = SessionManager(session_ttl_seconds=10)
    token = manager.create_session(
        AuthenticatedUser("user-1", "operator")
    )

    monkeypatch.setattr(auth.time, "time", lambda: 1011.0)

    with pytest.raises(AuthenticationError):
        manager.authenticate(token)


def test_cleanup_expired_sessions(monkeypatch):
    import organic_ai_marketing_agency.auth as auth

    current_time = 1000.0
    monkeypatch.setattr(auth.time, "time", lambda: current_time)

    manager = SessionManager(session_ttl_seconds=10)
    token = manager.create_session(
        AuthenticatedUser("user-1", "operator")
    )

    monkeypatch.setattr(auth.time, "time", lambda: 1011.0)

    assert manager.cleanup_expired() == 1

    with pytest.raises(AuthenticationError):
        manager.authenticate(token)


def test_invalid_session_lifetime_is_rejected():
    with pytest.raises(ValueError):
        SessionManager(session_ttl_seconds=0)

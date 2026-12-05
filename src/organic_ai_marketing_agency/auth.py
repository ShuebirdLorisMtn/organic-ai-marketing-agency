"""Authentication and session management for the agency."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from threading import RLock


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    role: str


@dataclass(frozen=True)
class Session:
    token_hash: str
    user: AuthenticatedUser
    expires_at: float


class AuthenticationError(Exception):
    """Raised when authentication fails."""


class SessionManager:
    """In-memory session manager.

    Production deployments must use persistent, securely stored sessions
    and an established identity provider.
    """

    def __init__(self, session_ttl_seconds: int = 3600) -> None:
        if session_ttl_seconds <= 0:
            raise ValueError("Session lifetime must be positive.")

        self._ttl = session_ttl_seconds
        self._sessions: dict[str, Session] = {}
        self._lock = RLock()

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_session(self, user: AuthenticatedUser) -> str:
        if not user.user_id.strip() or not user.role.strip():
            raise ValueError("A valid user ID and role are required.")

        token = secrets.token_urlsafe(32)
        token_hash = self._hash_token(token)

        session = Session(
            token_hash=token_hash,
            user=user,
            expires_at=time.time() + self._ttl,
        )

        with self._lock:
            self._sessions[token_hash] = session

        return token

    def authenticate(self, token: str) -> AuthenticatedUser:
        if not token:
            raise AuthenticationError("Invalid or expired session.")

        token_hash = self._hash_token(token)

        with self._lock:
            session = self._sessions.get(token_hash)

            if session is None or session.expires_at <= time.time():
                self._sessions.pop(token_hash, None)
                raise AuthenticationError("Invalid or expired session.")

            if not hmac.compare_digest(session.token_hash, token_hash):
                raise AuthenticationError("Invalid or expired session.")

            return session.user

    def revoke_session(self, token: str) -> None:
        if not token:
            return

        token_hash = self._hash_token(token)

        with self._lock:
            self._sessions.pop(token_hash, None)

    def cleanup_expired(self) -> int:
        now = time.time()

        with self._lock:
            expired = [
                key
                for key, session in self._sessions.items()
                if session.expires_at <= now
            ]

            for key in expired:
                del self._sessions[key]

        return len(expired)

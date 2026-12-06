"""Resolve authenticated sessions using trusted identity assignments."""

from __future__ import annotations

from typing import Mapping

from .auth import AuthenticationError, SessionManager
from .security import ActorRole, Principal


class SessionPrincipalResolver:
    """Create principals only from trusted, preconfigured assignments."""

    def __init__(
        self,
        sessions: SessionManager,
        trusted_assignments: Mapping[
            str, tuple[ActorRole, str | None]
        ],
    ) -> None:
        self._sessions = sessions
        self._trusted_assignments = dict(trusted_assignments)

    def resolve(self, token: str) -> Principal:
        """Resolve a session without accepting caller-selected permissions."""
        user = self._sessions.authenticate(token)
        assignment = self._trusted_assignments.get(user.user_id)

        if assignment is None:
            raise AuthenticationError(
                "This user has no trusted agency assignment."
            )

        role, product_id = assignment

        if user.role != role:
            raise AuthenticationError(
                "Session role does not match the trusted assignment."
            )

        try:
            return Principal(
                actor_id=user.user_id,
                role=role,
                product_id=product_id,
            )
        except ValueError as exc:
            raise AuthenticationError(
                "Trusted identity assignment is invalid."
            ) from exc

"""Bridge authenticated sessions to application access-control principals.

Session creation must happen only after an external identity provider
has verified the user's identity.
"""

from __future__ import annotations

from typing import cast

from .auth import AuthenticationError, SessionManager
from .security import ActorRole, Principal


class SessionPrincipalResolver:
    """Resolve a valid session into a permission-checked principal."""

    def __init__(self, sessions: SessionManager) -> None:
        self._sessions = sessions

    def resolve(
        self,
        token: str,
        *,
        product_id: str | None = None,
    ) -> Principal:
        """Authenticate a session and construct its application principal.

        Product assignments must come from trusted application configuration,
        never from user or agent supplied input.
        """
        user = self._sessions.authenticate(token)

        try:
            return Principal(
                actor_id=user.user_id,
                role=cast(ActorRole, user.role),
                product_id=product_id,
            )
        except ValueError as exc:
            raise AuthenticationError(
                "Session identity has an invalid role or product assignment."
            ) from exc

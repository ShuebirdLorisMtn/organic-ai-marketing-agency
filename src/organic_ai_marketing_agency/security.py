
"""Application-level access control for the Organic AI Marketing Agency.

Important:
- Principal objects must be created by the trusted application authentication
  layer after it verifies the actor's identity and role.
- Never accept a role or product assignment directly from an agent's prompt,
  tool arguments, or other untrusted input.
- This module enforces application permissions. It is not an OS-level sandbox.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from .models import (
    AccessAuditEvent,
    PerformanceRecord,
    ProductProject,
    validate_product_id,
)
from .research import ResearchFinding
from .research_store import ResearchStore
from .storage import AgencyStorage


ActorRole = Literal[
    "product_agent",
    "agency_manager",
    "chief_architect",
    "human_operator",
    "system",
]

AGGREGATE_METRICS = frozenset(
    {
        "reach",
        "impressions",
        "views",
        "visitors",
        "clicks",
        "likes",
        "comments",
        "shares",
        "saves",
        "engagements",
        "conversions",
        "followers_gained",
        "profile_visits",
        "watch_time_seconds",
    }
)


class AccessDeniedError(PermissionError):
    """Raised when an actor attempts an operation outside its permissions."""


@dataclass(frozen=True, slots=True)
class Principal:
    """Verified identity supplied by the trusted application authentication layer.

    Do not construct this object from agent-controlled values. The future
    authentication adapter must verify the session and assign the role and
    product scope before creating a Principal.
    """

    actor_id: str
    role: ActorRole
    product_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.actor_id, str) or not self.actor_id.strip():
            raise ValueError("A verified actor ID is required.")

        if self.role not in {
            "product_agent",
            "agency_manager",
            "chief_architect",
            "human_operator",
            "system",
        }:
            raise ValueError("Unknown actor role.")

        if self.role == "product_agent":
            if self.product_id is None:
                raise ValueError("A product agent must have an assigned product.")
            validate_product_id(self.product_id)

        elif self.product_id is not None:
            raise ValueError(
                "Only product agents may have a fixed product assignment."
            )

        object.__setattr__(self, "actor_id", self.actor_id.strip())


class AccessController:
    """Enforce role and product boundaries before using agency storage."""

    def __init__(self, storage: AgencyStorage):
        self.storage = storage

    def _record_access(
        self,
        principal: Principal,
        *,
        action: str,
        resource_type: str,
        product_id: str | None,
        access_scope: Literal[
            "own_product",
            "aggregate_metrics",
            "system_metadata",
            "human_authorized",
        ],
        outcome: Literal["allowed", "denied"],
        reason: str,
    ) -> None:
        """Write an audit event. A failed audit write stops the operation."""
        self.storage.save_access_audit_event(
            AccessAuditEvent(
                event_id=str(uuid4()),
                actor_id=principal.actor_id,
                actor_role=principal.role,
                action=action,
                resource_type=resource_type,
                product_id=product_id,
                access_scope=access_scope,
                reason=reason,
                outcome=outcome,
            )
        )

    def _deny(
        self,
        principal: Principal,
        *,
        action: str,
        resource_type: str,
        product_id: str | None,
        reason: str,
    ) -> None:
        """Audit a denied attempt, then raise an access error."""
        scope = (
            "own_product"
            if principal.role == "product_agent"
            else "human_authorized"
            if principal.role == "human_operator"
            else "system_metadata"
            if principal.role == "chief_architect"
            else "aggregate_metrics"
            if principal.role == "agency_manager"
            else "system_metadata"
        )
        self._record_access(
            principal,
            action=action,
            resource_type=resource_type,
            product_id=product_id,
            access_scope=scope,
            outcome="denied",
            reason=reason,
        )
        raise AccessDeniedError(reason)

    def _authorize_product(
        self,
        principal: Principal,
        *,
        action: str,
        resource_type: str,
        product_id: str,
        reason: str,
    ) -> None:
        """Authorize access to one product's private workspace."""
        validate_product_id(product_id)

        if principal.role == "human_operator":
            scope = "human_authorized"

        elif (
            principal.role == "product_agent"
            and principal.product_id == product_id
        ):
            scope = "own_product"

        else:
            self._deny(
                principal,
                action=action,
                resource_type=resource_type,
                product_id=product_id,
                reason=(
                    "This role is not authorized to access this product's "
                    "private workspace."
                ),
            )
            return

        self._record_access(
            principal,
            action=action,
            resource_type=resource_type,
            product_id=product_id,
            access_scope=scope,
            outcome="allowed",
            reason=reason,
        )

    def load_product(
        self,
        principal: Principal,
        product_id: str,
        *,
        reason: str,
    ) -> ProductProject:
        """Load private product details for its assigned agent or a human."""
        self._authorize_product(
            principal,
            action="read_product",
            resource_type="product_project",
            product_id=product_id,
            reason=reason,
        )
        return self.storage.load_product(product_id)

    def save_product_record(
        self,
        principal: Principal,
        product_id: str,
        record_type: str,
        record_id: str,
        payload: dict,
        *,
        reason: str,
    ) -> None:
        """Save a product-specific record within its owner's workspace."""
        self._authorize_product(
            principal,
            action="write_product_record",
            resource_type="product_record",
            product_id=product_id,
            reason=reason,
        )
        self.storage.save_product_record(
            product_id,
            record_type,
            record_id,
            payload,
        )

    def get_product_records(
        self,
        principal: Principal,
        product_id: str,
        *,
        record_type: str | None = None,
        reason: str,
    ) -> list[dict]:
        """Read product-specific records within the authorized workspace."""
        self._authorize_product(
            principal,
            action="read_product_records",
            resource_type="product_records",
            product_id=product_id,
            reason=reason,
        )
        return self.storage.get_product_records(product_id, record_type)

    def save_performance_record(
        self,
        principal: Principal,
        product_id: str,
        record: PerformanceRecord,
        *,
        reason: str,
    ) -> None:
        """Append a performance snapshot to the authorized product history."""
        self._authorize_product(
            principal,
            action="write_performance_record",
            resource_type="performance_records",
            product_id=product_id,
            reason=reason,
        )
        self.storage.save_performance_record(product_id, record)

    def get_performance_records(
        self,
        principal: Principal,
        product_id: str,
        *,
        campaign_id: str | None = None,
        reason: str,
    ) -> list[PerformanceRecord]:
        """Read detailed performance history for an assigned product or human."""
        self._authorize_product(
            principal,
            action="read_performance_records",
            resource_type="performance_records",
            product_id=product_id,
            reason=reason,
        )
        return self.storage.get_performance_records(product_id, campaign_id)

    def save_research_finding(
        self,
        principal: Principal,
        product_id: str,
        finding: ResearchFinding,
        *,
        reason: str,
    ) -> None:
        """Save research only inside the authorized product's workspace."""
        self._authorize_product(
            principal,
            action="write_research_finding",
            resource_type="research_finding",
            product_id=product_id,
            reason=reason,
        )

        if finding.product_id != product_id:
            raise ValueError(
                "Research finding owner does not match the authorized product."
            )

        ResearchStore(self.storage, product_id).save_finding(finding)

    def get_research_findings(
        self,
        principal: Principal,
        product_id: str,
        *,
        reason: str,
    ) -> list[ResearchFinding]:
        """Read research only from the authorized product's workspace."""
        self._authorize_product(
            principal,
            action="read_research_findings",
            resource_type="research_findings",
            product_id=product_id,
            reason=reason,
        )

        return ResearchStore(self.storage, product_id).list_findings()

    def get_aggregate_performance(
        self,
        principal: Principal,
        *,
        reason: str,
    ) -> dict[str, dict]:
        """Return approved aggregate metrics across products to the manager.

        The manager receives totals by product and metric only. This method
        does not return campaign IDs, evidence references, customer details,
        pricing, costs, supplier information, strategies, or raw records.
        """
        if principal.role != "agency_manager":
            self._deny(
                principal,
                action="read_aggregate_performance",
                resource_type="aggregate_performance",
                product_id=None,
                reason="Only the Agency Manager may read cross-product aggregates.",
            )

        product_ids = sorted(
            path.name
            for path in self.storage.workspaces_dir.iterdir()
            if path.is_dir()
            and not path.is_symlink()
            and (path / "product.json").is_file()
        )

        result: dict[str, dict] = {}

        for product_id in product_ids:
            validate_product_id(product_id)
            self._record_access(
                principal,
                action="read_aggregate_performance",
                resource_type="aggregate_performance",
                product_id=product_id,
                access_scope="aggregate_metrics",
                outcome="allowed",
                reason=reason,
            )

            records = self.storage.get_performance_records(product_id)
            totals: dict[str, Decimal] = {}

            for record in records:
                for metric_name, amount in record.metrics.items():
                    if metric_name in AGGREGATE_METRICS:
                        totals[metric_name] = (
                            totals.get(metric_name, Decimal("0")) + amount
                        )

            result[product_id] = {
                "record_count": len(records),
                "metrics": {
                    name: str(amount)
                    for name, amount in sorted(totals.items())
                },
            }

        return result

    def get_system_metadata(
        self,
        principal: Principal,
        *,
        reason: str,
    ) -> dict[str, int]:
        """Give the Chief Architect non-private system counts only."""
        if principal.role not in {"chief_architect", "human_operator"}:
            self._deny(
                principal,
                action="read_system_metadata",
                resource_type="system_metadata",
                product_id=None,
                reason="This role cannot read system metadata.",
            )

        scope = (
            "human_authorized"
            if principal.role == "human_operator"
            else "system_metadata"
        )
        self._record_access(
            principal,
            action="read_system_metadata",
            resource_type="system_metadata",
            product_id=None,
            access_scope=scope,
            outcome="allowed",
            reason=reason,
        )

        workspace_count = sum(
            1
            for path in self.storage.workspaces_dir.iterdir()
            if path.is_dir()
            and not path.is_symlink()
            and (path / "product.json").is_file()
        )
        knowledge_count = len(self.storage.list_knowledge_entries())

        return {
            "workspace_count": workspace_count,
            "agency_knowledge_entry_count": knowledge_count,
        }


"""Trusted startup runtime for the Organic AI Marketing Agency.

This module creates leadership identities, product-specific specialists,
and isolated persistent operational services.

Only trusted application startup code may construct this runtime.
Do not expose registration or runtime construction to agents.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .campaign_store import CampaignStore
from .leadership import (
    SPECIALISTS,
    AgentDirectory,
    Principal,
    SpecialistId,
)
from .models import ProductProject, validate_product_id
from .performance_store import PerformanceStore
from .research_store import ResearchStore
from .persistent_leadership import (
    PersistentHumanApprovalGate,
    PersistentTaskCoordinator,
)
from .security import AccessController
from .storage import AgencyStorage


@dataclass(slots=True)
class ProductRuntime:
    """All operational services belonging to one product."""

    product: ProductProject
    agents: dict[SpecialistId, Principal]
    tasks: PersistentTaskCoordinator
    approvals: PersistentHumanApprovalGate
    campaigns: CampaignStore
    research: ResearchStore
    performance: PerformanceStore


class AgencyRuntime:
    """Build trusted application services for explicitly selected products.

    Product IDs must be supplied by trusted application configuration.
    This runtime does not automatically discover or activate workspaces.

    Principal objects created here are application identities, not proof of
    authentication. A trusted authentication layer must verify real users
    and sessions before granting access to application operations.
    """

    def __init__(
        self,
        root_dir: str | Path,
        product_ids: Sequence[str],
    ) -> None:
        if isinstance(product_ids, (str, bytes)):
            raise ValueError(
                "Provide product IDs as a sequence, not one string."
            )

        if not product_ids:
            raise ValueError(
                "At least one product ID must be explicitly configured."
            )

        normalized_ids = [
            validate_product_id(product_id)
            for product_id in product_ids
        ]

        if len(normalized_ids) != len(set(normalized_ids)):
            raise ValueError("Duplicate product IDs are not permitted.")

        self.storage = AgencyStorage(root_dir)
        self.access = AccessController(self.storage)
        self.directory = AgentDirectory()

        self.chief_architect = (
            self.directory.register_leadership_actor(
                actor_id="agency:chief-architect",
                role="chief_architect",
            )
        )

        self.agency_manager = (
            self.directory.register_leadership_actor(
                actor_id="agency:manager",
                role="agency_manager",
            )
        )

        self.human_operator = (
            self.directory.register_leadership_actor(
                actor_id="agency:human-operator",
                role="human_operator",
            )
        )

        self.products: dict[str, ProductRuntime] = {}

        for product_id in normalized_ids:
            self._register_product(product_id)

    def _register_product(self, product_id: str) -> None:
        """Load one verified product and create its isolated services."""

        product = self.storage.load_product(product_id)

        if product.product_id != product_id:
            raise ValueError(
                "Loaded product identity does not match its workspace."
            )

        if product.workspace_status != "active":
            raise ValueError(
                f"Product '{product_id}' is not active and cannot be started."
            )

        agents: dict[SpecialistId, Principal] = {}

        for specialist in SPECIALISTS:
            specialist_id = specialist.specialist_id

            actor_id = f"agent:{product_id}:{specialist_id}"

            principal = self.directory.register_product_agent(
                actor_id=actor_id,
                specialist_id=specialist_id,
                product_id=product_id,
            )

            agents[specialist_id] = principal

        tasks = PersistentTaskCoordinator(
            self.directory,
            self.storage.root_dir,
            product_id,
        )

        approvals = PersistentHumanApprovalGate(
            self.directory,
            self.storage.root_dir,
            product_id,
        )

        campaigns = CampaignStore(
            self.storage,
            product_id,
        )

        research = ResearchStore(
            self.storage,
            product_id,
        )

        performance = PerformanceStore(
            self.storage,
            product_id,
            campaigns,
        )

        self.products[product_id] = ProductRuntime(
            product=product,
            agents=agents,
            tasks=tasks,
            approvals=approvals,
            campaigns=campaigns,
            research=research,
            performance=performance,
        )

    def get_product(self, product_id: str) -> ProductRuntime:
        """Return services only for a product explicitly loaded at startup."""

        product_id = validate_product_id(product_id)

        try:
            return self.products[product_id]
        except KeyError as exc:
            raise LookupError(
                "This product is not loaded in the agency runtime."
            ) from exc

    def product_ids(self) -> tuple[str, ...]:
        """Return the product IDs explicitly loaded into the agency runtime."""

        return tuple(sorted(self.products))



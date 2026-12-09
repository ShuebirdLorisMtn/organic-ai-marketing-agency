
"""Trusted startup runtime for the Organic AI Marketing Agency."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .campaign_store import CampaignStore
from .development_worker_controller import AgencyDevelopmentWorker
from .github_development_publisher import GitHubDevelopmentPublisher
from .leadership import SPECIALISTS, AgentDirectory, Principal, SpecialistId
from .models import ProductProject, validate_product_id
from .performance_store import PerformanceStore
from .persistent_leadership import (
    PersistentHumanApprovalGate,
    PersistentTaskCoordinator,
)
from .research_store import ResearchStore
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
    """Build trusted agency and product services at application startup.

    Principal objects are application identities, not proof of authentication.
    A trusted authentication layer must verify real users and sessions before
    granting access to development-worker operations.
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

        self.chief_architect = self.directory.register_leadership_actor(
            actor_id="agency:chief-architect",
            role="chief_architect",
        )

        self.agency_manager = self.directory.register_leadership_actor(
            actor_id="agency:manager",
            role="agency_manager",
        )

        self.human_operator = self.directory.register_leadership_actor(
            actor_id="agency:human-operator",
            role="human_operator",
        )

        self.development_worker = self._build_development_worker()

        self.products: dict[str, ProductRuntime] = {}

        for product_id in normalized_ids:
            self._register_product(product_id)

    def _build_development_worker(self) -> AgencyDevelopmentWorker | None:
        """Enable controlled development only when explicitly configured."""

        repository_root = os.getenv("AGENCY_REPOSITORY_ROOT", "").strip()

        if not repository_root:
            return None

        repository = os.getenv("AGENCY_GITHUB_REPOSITORY", "").strip()
        token = (
            os.getenv("AGENCY_GITHUB_TOKEN")
            or os.getenv("GITHUB_TOKEN")
        )

        publisher = None

        if repository and token:
            publisher = GitHubDevelopmentPublisher(
                repository=repository,
                token=token,
            )

        workspace_parent = (
            self.storage.agency_dir / "development_workspaces"
        )

        return AgencyDevelopmentWorker(
            storage=self.storage,
            directory=self.directory,
            repository_root=repository_root,
            workspace_parent=workspace_parent,
            publisher=publisher,
        )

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

        campaigns = CampaignStore(self.storage, product_id)
        research = ResearchStore(self.storage, product_id)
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
        """Return the product IDs explicitly loaded at startup."""

        return tuple(sorted(self.products))

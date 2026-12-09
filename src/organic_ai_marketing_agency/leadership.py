
"""Leadership, specialist directory, task coordination, and human approvals.

This module defines the agency's operating framework without binding it to
CrewAI, LangGraph, or a paid orchestration service.

The directory and coordinator are application services. They must be created
by the trusted application startup layer and must not be exposed as tools to
untrusted agents. Their current task and approval queues are in memory; durable
queues and authenticated sessions are separate future integration work.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from .security import Principal
from .models import validate_product_id


SpecialistId = Literal[
    "product_intelligence",
    "cmo_profit_guardian",
    "audience_channel_scout",
    "content_strategist",
    "creative_producer",
    "organic_distribution",
    "engagement_community",
    "performance_analyst",
]

TaskStatus = Literal["queued", "claimed", "completed", "blocked"]
ApprovalAction = Literal[
    "publish_content",
    "schedule_content",
    "send_external_message",
    "spend_money",
    "purchase_service",
    "change_account_settings",
    "irreversible_external_change",
    "publish_development_pr",
    "promote_shared_knowledge",
]
ApprovalStatus = Literal["pending", "approved", "rejected", "consumed"]


@dataclass(frozen=True, slots=True)
class SpecialistDefinition:
    """The responsibilities and data boundaries of one specialist."""

    specialist_id: SpecialistId
    title: str
    mission: str
    responsibilities: tuple[str, ...]
    permitted_product_data: tuple[str, ...]
    prohibited_actions: tuple[str, ...]


SPECIALISTS: tuple[SpecialistDefinition, ...] = (
    SpecialistDefinition(
        specialist_id="product_intelligence",
        title="Product Intelligence",
        mission="Build an accurate, evidence-based understanding of the assigned product.",
        responsibilities=(
            "Organize product facts and verified source material.",
            "Identify missing information and distinguish facts from assumptions.",
            "Prepare product research for the assigned specialists.",
        ),
        permitted_product_data=(
            "product_identity",
            "business_information",
            "product_research",
            "competitor_research",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Invent product facts or research.",
            "Publish externally or spend money.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="cmo_profit_guardian",
        title="CMO / Profit Guardian",
        mission="Develop commercially responsible marketing direction for one product.",
        responsibilities=(
            "Recommend product marketing objectives and priorities.",
            "Use verified pricing and cost information for deterministic calculations.",
            "Flag financial assumptions, risks, and unknowns.",
        ),
        permitted_product_data=(
            "product_identity",
            "business_information",
            "target_audience",
            "marketing_preferences",
            "own_product_performance",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Invent costs, sales, profit, or conversion figures.",
            "Authorize spending or paid subscriptions.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="audience_channel_scout",
        title="Audience & Channel Scout",
        mission="Research audiences and suitable organic channels for one product.",
        responsibilities=(
            "Identify audience needs using traceable research.",
            "Evaluate relevant organic channels and their requirements.",
            "Record sources, dates, uncertainty, and research gaps.",
        ),
        permitted_product_data=(
            "product_identity",
            "target_audience",
            "competitor_research",
            "marketing_preferences",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Fabricate audience research or platform facts.",
            "Send messages or publish content.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="content_strategist",
        title="Content Strategist",
        mission="Turn approved product and audience insights into content plans.",
        responsibilities=(
            "Create content pillars, calendars, and campaign briefs.",
            "Match content ideas to the assigned product's audience.",
            "Define intended messages and measurable objectives.",
        ),
        permitted_product_data=(
            "product_identity",
            "target_audience",
            "marketing_preferences",
            "approved_product_research",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Invent testimonials or product claims.",
            "Publish or schedule content.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="creative_producer",
        title="Creative Producer",
        mission="Prepare creative assets and production instructions for one product.",
        responsibilities=(
            "Draft scripts, captions, visual concepts, and creative briefs.",
            "Maintain product voice and approved claims.",
            "Prepare assets for human review and distribution.",
        ),
        permitted_product_data=(
            "product_identity",
            "target_audience",
            "marketing_preferences",
            "approved_content_briefs",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Use unapproved claims or fabricated endorsements.",
            "Publish or send creative materials externally.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="organic_distribution",
        title="Organic Distribution Agent",
        mission="Prepare organic distribution plans for approved product content.",
        responsibilities=(
            "Recommend suitable organic channels and posting plans.",
            "Prepare platform-specific distribution instructions.",
            "Track approved publication status and supplied results.",
        ),
        permitted_product_data=(
            "product_identity",
            "marketing_preferences",
            "approved_content",
            "own_product_performance",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Publish, schedule, or change accounts without human approval.",
            "Purchase advertising or paid services.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="engagement_community",
        title="Engagement & Community Agent",
        mission="Prepare safe, brand-consistent community engagement for one product.",
        responsibilities=(
            "Draft responses for human review.",
            "Identify recurring audience questions and feedback themes.",
            "Escalate sensitive, uncertain, or potentially harmful interactions.",
        ),
        permitted_product_data=(
            "product_identity",
            "marketing_preferences",
            "approved_public_content",
            "authorized_community_context",
        ),
        prohibited_actions=(
            "Access another product workspace.",
            "Send external messages without human approval.",
            "Expose private customer information to other products.",
        ),
    ),
    SpecialistDefinition(
        specialist_id="performance_analyst",
        title="Performance Tracker & Analyst",
        mission="Measure and explain results for the assigned product using verified data.",
        responsibilities=(
            "Validate supplied platform metrics and their sources.",
            "Append new historical performance snapshots.",
            "Analyze changes without overwriting earlier results.",
        ),
        permitted_product_data=(
            "own_product_performance",
            "approved_campaign_metadata",
            "verified_metric_sources",
        ),
        prohibited_actions=(
            "Access another product's detailed performance records.",
            "Invent or alter reported metrics.",
            "Overwrite or delete historical performance snapshots.",
        ),
    ),
)


def get_specialist_definition(
    specialist_id: str,
) -> SpecialistDefinition:
    """Return one known specialist definition or fail closed."""
    for definition in SPECIALISTS:
        if definition.specialist_id == specialist_id:
            return definition
    raise ValueError(f"Unknown specialist: {specialist_id}")


@dataclass(frozen=True, slots=True)
class RegisteredAgent:
    """An application-registered specialist assigned to one product."""

    principal: Principal
    specialist_id: SpecialistId


class AgentDirectory:
    """Register product specialists and leadership identities.

    This directory is intended for trusted application startup and identity
    integration. Do not let an agent call registration methods or choose its
    own actor ID, role, specialist, or product assignment.
    """

    def __init__(self) -> None:
        self._agents: dict[tuple[str, str], RegisteredAgent] = {}
        self._leadership: dict[str, Principal] = {}

    def register_product_agent(
        self,
        *,
        actor_id: str,
        specialist_id: SpecialistId,
        product_id: str,
    ) -> Principal:
        """Register one specialist identity for one product."""
        definition = get_specialist_definition(specialist_id)
        validate_product_id(product_id)

        if not actor_id or not actor_id.strip():
            raise ValueError("An agent actor ID is required.")

        key = (product_id, definition.specialist_id)
        if key in self._agents:
            raise ValueError(
                "A specialist is already registered for this product."
            )

        if any(
            agent.principal.actor_id == actor_id.strip()
            for agent in self._agents.values()
        ):
            raise ValueError("Agent actor IDs must be unique.")

        principal = Principal(
            actor_id=actor_id.strip(),
            role="product_agent",
            product_id=product_id,
        )
        self._agents[key] = RegisteredAgent(
            principal=principal,
            specialist_id=definition.specialist_id,
        )
        return principal

    def get_product_agent(
        self,
        product_id: str,
        specialist_id: SpecialistId,
    ) -> RegisteredAgent:
        """Find the registered specialist for a product."""
        validate_product_id(product_id)
        get_specialist_definition(specialist_id)
        try:
            return self._agents[(product_id, specialist_id)]
        except KeyError as exc:
            raise LookupError(
                "No registered agent exists for this product and specialist."
            ) from exc

    def register_leadership_actor(
        self,
        *,
        actor_id: str,
        role: Literal[
            "chief_architect",
            "agency_manager",
            "human_operator",
        ],
    ) -> Principal:
        """Register a trusted leadership identity during application setup."""
        if role not in {
            "chief_architect",
            "agency_manager",
            "human_operator",
        }:
            raise ValueError("Unsupported leadership role.")

        if not actor_id or not actor_id.strip():
            raise ValueError("A leadership actor ID is required.")

        normalized_id = actor_id.strip()
        if normalized_id in self._leadership:
            raise ValueError("This leadership actor is already registered.")

        if any(
            agent.principal.actor_id == normalized_id
            for agent in self._agents.values()
        ):
            raise ValueError("Actor IDs must be unique.")

        principal = Principal(
            actor_id=normalized_id,
            role=role,
        )
        self._leadership[normalized_id] = principal
        return principal

    def is_registered_product_agent(
        self,
        principal: Principal,
        specialist_id: SpecialistId,
    ) -> bool:
        """Verify that the principal matches the registered specialist."""
        if principal.role != "product_agent" or principal.product_id is None:
            return False

        registered = self._agents.get(
            (principal.product_id, specialist_id)
        )
        return (
            registered is not None
            and registered.principal.actor_id == principal.actor_id
        )

    def is_registered_leader(self, principal: Principal) -> bool:
        """Verify a leadership principal against the application directory."""
        registered = self._leadership.get(principal.actor_id)
        return registered == principal


@dataclass(frozen=True, slots=True)
class AgencyTask:
    """A product-scoped task assigned to one registered specialist."""

    task_id: str
    product_id: str
    specialist_id: SpecialistId
    assigned_actor_id: str
    objective: str
    status: TaskStatus
    created_by: str
    created_at: datetime
    updated_at: datetime


class TaskCoordinator:
    """Coordinate product-scoped specialist tasks without agent-to-agent chat."""

    def __init__(self, directory: AgentDirectory) -> None:
        self.directory = directory
        self._tasks: dict[str, AgencyTask] = {}

    def create_task(
        self,
        requester: Principal,
        *,
        product_id: str,
        specialist_id: SpecialistId,
        objective: str,
    ) -> AgencyTask:
        """Create a task for the registered specialist assigned to a product."""
        if requester.role not in {"chief_architect", "human_operator"}:
            raise PermissionError(
                "Only the Chief Architect or human operator may assign tasks."
            )

        if requester.role == "chief_architect" and not (
            self.directory.is_registered_leader(requester)
        ):
            raise PermissionError("Chief Architect identity is not registered.")

        if requester.role == "human_operator" and not (
            self.directory.is_registered_leader(requester)
        ):
            raise PermissionError("Human operator identity is not registered.")

        validate_product_id(product_id)
        definition = get_specialist_definition(specialist_id)

        if not isinstance(objective, str) or not objective.strip():
            raise ValueError("A task objective is required.")

        agent = self.directory.get_product_agent(
            product_id,
            definition.specialist_id,
        )
        now = datetime.now(timezone.utc)

        task = AgencyTask(
            task_id=str(uuid4()),
            product_id=product_id,
            specialist_id=definition.specialist_id,
            assigned_actor_id=agent.principal.actor_id,
            objective=objective.strip(),
            status="queued",
            created_by=requester.actor_id,
            created_at=now,
            updated_at=now,
        )
        self._tasks[task.task_id] = task
        return task

    def claim_task(
        self,
        principal: Principal,
        task_id: str,
    ) -> AgencyTask:
        """Allow only the assigned specialist to claim its task."""
        task = self._get_task(task_id)
        if principal.actor_id != task.assigned_actor_id:
            raise PermissionError("This task is assigned to another agent.")

        if principal.product_id != task.product_id:
            raise PermissionError("Task product assignment does not match.")

        if not self.directory.is_registered_product_agent(
            principal,
            task.specialist_id,
        ):
            raise PermissionError("Agent identity is not registered for this task.")

        if task.status != "queued":
            raise ValueError("Only queued tasks can be claimed.")

        updated = replace(
            task,
            status="claimed",
            updated_at=datetime.now(timezone.utc),
        )
        self._tasks[task_id] = updated
        return updated

    def complete_task(
        self,
        principal: Principal,
        task_id: str,
    ) -> AgencyTask:
        """Mark a claimed task complete only by its assigned specialist."""
        task = self._get_task(task_id)
        if principal.actor_id != task.assigned_actor_id:
            raise PermissionError("Only the assigned agent may complete this task.")

        if principal.product_id != task.product_id:
            raise PermissionError("Task product assignment does not match.")

        if not self.directory.is_registered_product_agent(
            principal,
            task.specialist_id,
        ):
            raise PermissionError("Agent identity is not registered for this task.")

        if task.status != "claimed":
            raise ValueError("Only claimed tasks can be completed.")

        updated = replace(
            task,
            status="completed",
            updated_at=datetime.now(timezone.utc),
        )
        self._tasks[task_id] = updated
        return updated

    def get_task(
        self,
        principal: Principal,
        task_id: str,
    ) -> AgencyTask:
        """Return a task only to its assignee or registered Chief Architect."""
        task = self._get_task(task_id)

        is_assignee = (
            principal.role == "product_agent"
            and principal.actor_id == task.assigned_actor_id
            and principal.product_id == task.product_id
            and self.directory.is_registered_product_agent(
                principal,
                task.specialist_id,
            )
        )
        is_architect = (
            principal.role == "chief_architect"
            and self.directory.is_registered_leader(principal)
        )
        is_human = (
            principal.role == "human_operator"
            and self.directory.is_registered_leader(principal)
        )

        if not (is_assignee or is_architect or is_human):
            raise PermissionError("This identity cannot read this task.")

        return task

    def status_counts_for_manager(
        self,
        principal: Principal,
    ) -> dict[str, int]:
        """Return task counts only; never expose product task details."""
        if principal.role != "agency_manager":
            raise PermissionError("Only the Agency Manager may view task counts.")

        registered = self.directory._leadership.get(principal.actor_id)
        if registered != principal:
            raise PermissionError("Agency Manager identity is not registered.")

        counts = {
            "queued": 0,
            "claimed": 0,
            "completed": 0,
            "blocked": 0,
            "total": len(self._tasks),
        }
        for task in self._tasks.values():
            counts[task.status] += 1
        return counts

    def _get_task(self, task_id: str) -> AgencyTask:
        try:
            return self._tasks[task_id]
        except KeyError as exc:
            raise LookupError("Task was not found.") from exc


@dataclass(frozen=True, slots=True)
class ApprovalRequest:
    """A request for human authorization of a sensitive action."""

    approval_id: str
    requester_id: str
    product_id: str
    action: ApprovalAction
    summary: str
    reason: str
    status: ApprovalStatus
    created_at: datetime
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class HumanApprovalGate:
    """Require an explicit human decision before sensitive external actions.

    This gate records authorization state only. It does not publish, message,
    purchase, spend money, change account settings, or execute external actions.
    """

    def __init__(self, directory: AgentDirectory) -> None:
        self.directory = directory
        self._requests: dict[str, ApprovalRequest] = {}

    def request_approval(
        self,
        requester: Principal,
        *,
        product_id: str,
        action: ApprovalAction,
        summary: str,
        reason: str,
    ) -> ApprovalRequest:
        """Submit an approval request without executing the requested action."""
        validate_product_id(product_id)

        if requester.role == "product_agent":
            if requester.product_id != product_id:
                raise PermissionError(
                    "A product agent may request approval only for its own product."
                )
            if not any(
                agent.principal.actor_id == requester.actor_id
                and agent.principal.product_id == requester.product_id
                for agent in self.directory._agents.values()
            ):
                raise PermissionError("Product agent is not registered.")

        elif requester.role in {
            "chief_architect",
            "agency_manager",
            "human_operator",
        }:
            if not self.directory.is_registered_leader(requester):
                raise PermissionError("Requester identity is not registered.")

        else:
            raise PermissionError("This role cannot request human approval.")

        if not summary or not summary.strip():
            raise ValueError("An approval summary is required.")
        if not reason or not reason.strip():
            raise ValueError("An approval reason is required.")

        request = ApprovalRequest(
            approval_id=str(uuid4()),
            requester_id=requester.actor_id,
            product_id=product_id,
            action=action,
            summary=summary.strip(),
            reason=reason.strip(),
            status="pending",
            created_at=datetime.now(timezone.utc),
        )
        self._requests[request.approval_id] = request
        return request

    def review(
        self,
        reviewer: Principal,
        approval_id: str,
        *,
        approved: bool,
    ) -> ApprovalRequest:
        """Approve or reject a pending request by a registered human operator."""
        if reviewer.role != "human_operator":
            raise PermissionError("Only a human operator may review approvals.")

        if not self.directory.is_registered_leader(reviewer):
            raise PermissionError("Human reviewer identity is not registered.")

        if not isinstance(approved, bool):
            raise ValueError("A clear approval decision is required.")

        request = self._get_request(approval_id)
        if request.status != "pending":
            raise ValueError("Only pending requests can be reviewed.")

        updated = replace(
            request,
            status="approved" if approved else "rejected",
            reviewed_by=reviewer.actor_id,
            reviewed_at=datetime.now(timezone.utc),
        )
        self._requests[approval_id] = updated
        return updated

    def consume_approval(
        self,
        approval_id: str,
    ) -> ApprovalRequest:
        """Mark an approved request as consumed exactly once.

        The calling application must still perform the separately authorized
        external action and record its real result. Consuming approval does not
        itself perform that action.
        """
        request = self._get_request(approval_id)
        if request.status != "approved":
            raise PermissionError("A pending or rejected request cannot be used.")

        updated = replace(request, status="consumed")
        self._requests[approval_id] = updated
        return updated

    def get_request(
        self,
        principal: Principal,
        approval_id: str,
    ) -> ApprovalRequest:
        """Allow the requester or a registered human operator to inspect it."""
        request = self._get_request(approval_id)

        is_requester = principal.actor_id == request.requester_id
        is_human = (
            principal.role == "human_operator"
            and self.directory.is_registered_leader(principal)
        )
        if not (is_requester or is_human):
            raise PermissionError("This identity cannot view this approval request.")

        return request

    def _get_request(self, approval_id: str) -> ApprovalRequest:
        try:
            return self._requests[approval_id]
        except KeyError as exc:
            raise LookupError("Approval request was not found.") from exc

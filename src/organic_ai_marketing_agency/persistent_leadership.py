"""Durable, product-scoped task coordination and human approval queues."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .leadership import (
    AgencyTask,
    AgentDirectory,
    ApprovalAction,
    ApprovalRequest,
    HumanApprovalGate,
    SpecialistId,
    TaskCoordinator,
)
from .models import validate_product_id
from .persistence import ProductOperationsStore
from .security import Principal


def _task_to_record(task: AgencyTask) -> dict[str, Any]:
    record = asdict(task)
    record["created_at"] = task.created_at.isoformat()
    record["updated_at"] = task.updated_at.isoformat()
    return record


def _task_from_record(record: dict[str, Any]) -> AgencyTask:
    return AgencyTask(
        task_id=record["task_id"],
        product_id=record["product_id"],
        specialist_id=record["specialist_id"],
        assigned_actor_id=record["assigned_actor_id"],
        objective=record["objective"],
        status=record["status"],
        created_by=record["created_by"],
        created_at=datetime.fromisoformat(record["created_at"]),
        updated_at=datetime.fromisoformat(record["updated_at"]),
    )


def _approval_to_record(request: ApprovalRequest) -> dict[str, Any]:
    record = asdict(request)
    record["created_at"] = request.created_at.isoformat()
    record["reviewed_at"] = (
        request.reviewed_at.isoformat() if request.reviewed_at else None
    )
    return record


def _approval_from_record(record: dict[str, Any]) -> ApprovalRequest:
    return ApprovalRequest(
        approval_id=record["approval_id"],
        requester_id=record["requester_id"],
        product_id=record["product_id"],
        action=record["action"],
        summary=record["summary"],
        reason=record["reason"],
        status=record["status"],
        created_at=datetime.fromisoformat(record["created_at"]),
        reviewed_by=record.get("reviewed_by"),
        reviewed_at=(
            datetime.fromisoformat(record["reviewed_at"])
            if record.get("reviewed_at")
            else None
        ),
    )


class PersistentTaskCoordinator(TaskCoordinator):
    """A product-specific task coordinator whose records survive restarts."""

    def __init__(
        self,
        directory: AgentDirectory,
        root_dir: str | Path,
        product_id: str,
    ) -> None:
        super().__init__(directory)
        self.product_id = validate_product_id(product_id)
        self.store = ProductOperationsStore(root_dir, self.product_id)
        self._reload_tasks()

    def _reload_tasks(self) -> None:
        self._tasks.clear()

        for record in self.store.get_tasks():
            task = _task_from_record(record)

            if task.product_id != self.product_id:
                raise ValueError("Stored task product ownership mismatch.")

            self._tasks[task.task_id] = task

    def create_task(
        self,
        requester: Principal,
        *,
        product_id: str,
        specialist_id: SpecialistId,
        objective: str,
    ) -> AgencyTask:
        if product_id != self.product_id:
            raise PermissionError(
                "Coordinator cannot create tasks for another product."
            )

        task = super().create_task(
            requester,
            product_id=product_id,
            specialist_id=specialist_id,
            objective=objective,
        )

        try:
            self.store.create_task(_task_to_record(task))
        except Exception:
            self._tasks.pop(task.task_id, None)
            raise

        return task

    def claim_task(
        self,
        principal: Principal,
        task_id: str,
    ) -> AgencyTask:
        current = self._get_task(task_id)
        updated = super().claim_task(principal, task_id)

        try:
            self.store.transition_task(
                _task_to_record(updated),
                expected_status=current.status,
                event_type="task_claimed",
                actor_id=principal.actor_id,
            )
        except Exception:
            self._reload_tasks()
            raise

        return updated

    def complete_task(
        self,
        principal: Principal,
        task_id: str,
    ) -> AgencyTask:
        current = self._get_task(task_id)
        updated = super().complete_task(principal, task_id)

        try:
            self.store.transition_task(
                _task_to_record(updated),
                expected_status=current.status,
                event_type="task_completed",
                actor_id=principal.actor_id,
            )
        except Exception:
            self._reload_tasks()
            raise

        return updated


class PersistentHumanApprovalGate(HumanApprovalGate):
    """A product-specific approval gate with durable decisions."""

    def __init__(
        self,
        directory: AgentDirectory,
        root_dir: str | Path,
        product_id: str,
    ) -> None:
        super().__init__(directory)
        self.product_id = validate_product_id(product_id)
        self.store = ProductOperationsStore(root_dir, self.product_id)
        self._reload_requests()

    def _reload_requests(self) -> None:
        self._requests.clear()

        for record in self.store.get_approvals():
            request = _approval_from_record(record)

            if request.product_id != self.product_id:
                raise ValueError(
                    "Stored approval product ownership mismatch."
                )

            self._requests[request.approval_id] = request

    def request_approval(
        self,
        requester: Principal,
        *,
        product_id: str,
        action: ApprovalAction,
        summary: str,
        reason: str,
    ) -> ApprovalRequest:
        if product_id != self.product_id:
            raise PermissionError(
                "Approval gate cannot accept another product's request."
            )

        request = super().request_approval(
            requester,
            product_id=product_id,
            action=action,
            summary=summary,
            reason=reason,
        )

        try:
            self.store.create_approval(_approval_to_record(request))
        except Exception:
            self._requests.pop(request.approval_id, None)
            raise

        return request

    def review(
        self,
        reviewer: Principal,
        approval_id: str,
        *,
        approved: bool,
    ) -> ApprovalRequest:
        current = self._get_request(approval_id)

        updated = super().review(
            reviewer,
            approval_id,
            approved=approved,
        )

        event_type = (
            "approval_approved" if approved else "approval_rejected"
        )

        try:
            self.store.transition_approval(
                _approval_to_record(updated),
                expected_status=current.status,
                event_type=event_type,
                actor_id=reviewer.actor_id,
            )
        except Exception:
            self._reload_requests()
            raise

        return updated

    def consume_approval(
        self,
        approval_id: str,
        *,
        actor_id: str,
    ) -> ApprovalRequest:
        if not isinstance(actor_id, str) or not actor_id.strip():
            raise ValueError("A consuming application actor ID is required.")

        current = self._get_request(approval_id)
        updated = super().consume_approval(approval_id)

        try:
            self.store.transition_approval(
                _approval_to_record(updated),
                expected_status=current.status,
                event_type="approval_consumed",
                actor_id=actor_id.strip(),
            )
        except Exception:
            self._reload_requests()
            raise

        return updated

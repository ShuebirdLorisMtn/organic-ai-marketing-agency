"""Tests for durable product-scoped leadership operations."""

import pytest

from organic_ai_marketing_agency.leadership import AgentDirectory
from organic_ai_marketing_agency.models import ProductProject
from organic_ai_marketing_agency.persistent_leadership import (
    PersistentHumanApprovalGate,
    PersistentTaskCoordinator,
)
from organic_ai_marketing_agency.storage import AgencyStorage


@pytest.fixture
def environment(tmp_path):
    storage = AgencyStorage(tmp_path / "agency")

    for product_id, product_name in (
        ("product-alpha", "Product Alpha"),
        ("product-beta", "Product Beta"),
    ):
        storage.create_workspace(
            ProductProject(
                product_id=product_id,
                product_name=product_name,
                store_name="Example Store",
            )
        )

    directory = AgentDirectory()

    architect = directory.register_leadership_actor(
        actor_id="chief-architect",
        role="chief_architect",
    )

    human = directory.register_leadership_actor(
        actor_id="human-operator",
        role="human_operator",
    )

    alpha_content = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )

    alpha_distribution = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )

    return (
        storage,
        directory,
        architect,
        human,
        alpha_content,
        alpha_distribution,
    )


def test_task_survives_coordinator_restart(environment):
    storage, directory, architect, _, _, _ = environment

    coordinator = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare the first organic content calendar.",
    )

    restarted = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    restored = restarted.get_task(architect, task.task_id)

    assert restored.task_id == task.task_id
    assert restored.objective == task.objective
    assert restored.status == "queued"


def test_task_claim_and_completion_are_persisted(environment):
    storage, directory, architect, _, content_agent, _ = environment

    coordinator = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare a campaign brief.",
    )

    coordinator.claim_task(content_agent, task.task_id)
    coordinator.complete_task(content_agent, task.task_id)

    restarted = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    restored = restarted.get_task(architect, task.task_id)
    events = restarted.store.get_events("task", task.task_id)

    assert restored.status == "completed"

    assert [event["event_type"] for event in events] == [
        "task_created",
        "task_claimed",
        "task_completed",
    ]


def test_coordinator_rejects_cross_product_task_creation(environment):
    storage, directory, architect, _, _, _ = environment

    coordinator = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    with pytest.raises(PermissionError, match="another product"):
        coordinator.create_task(
            architect,
            product_id="product-beta",
            specialist_id="content_strategist",
            objective="This must remain isolated.",
        )


def test_coordinator_does_not_load_another_products_tasks(environment):
    storage, directory, architect, _, _, _ = environment

    alpha = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-alpha"
    )

    beta = PersistentTaskCoordinator(
        directory, storage.root_dir, "product-beta"
    )

    task = alpha.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Private Alpha task.",
    )

    with pytest.raises(LookupError):
        beta.get_task(architect, task.task_id)

    manager = directory.register_leadership_actor(
        actor_id="agency-manager",
        role="agency_manager",
    )

    assert beta.status_counts_for_manager(manager)["total"] == 0


def test_approval_survives_gate_restart(environment):
    storage, directory, _, _, _, distribution_agent = environment

    gate = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    request = gate.request_approval(
        distribution_agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish the approved launch post.",
        reason="External publishing requires human approval.",
    )

    restarted = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    restored = restarted.get_request(
        distribution_agent,
        request.approval_id,
    )

    assert restored.status == "pending"
    assert restored.summary == request.summary


def test_approval_review_and_consumption_are_persisted(environment):
    storage, directory, _, human, _, distribution_agent = environment

    gate = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    request = gate.request_approval(
        distribution_agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish the reviewed campaign.",
        reason="Human approval is mandatory.",
    )

    approved = gate.review(
        human,
        request.approval_id,
        approved=True,
    )

    assert approved.status == "approved"

    restarted = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    assert (
        restarted.get_request(human, request.approval_id).status
        == "approved"
    )

    consumed = restarted.consume_approval(
        request.approval_id,
        actor_id="trusted-publishing-service",
    )

    assert consumed.status == "consumed"

    final_gate = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    final_request = final_gate.get_request(
        human,
        request.approval_id,
    )

    events = final_gate.store.get_events(
        "approval",
        request.approval_id,
    )

    assert final_request.status == "consumed"

    assert [event["event_type"] for event in events] == [
        "approval_requested",
        "approval_approved",
        "approval_consumed",
    ]

    assert events[-1]["actor_id"] == "trusted-publishing-service"


def test_approval_gate_rejects_cross_product_request(environment):
    storage, directory, _, _, _, distribution_agent = environment

    gate = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    with pytest.raises(PermissionError, match="another product"):
        gate.request_approval(
            distribution_agent,
            product_id="product-beta",
            action="publish_content",
            summary="Cross-product attempt.",
            reason="This must be denied.",
        )


def test_rejected_approval_survives_restart(environment):
    storage, directory, _, human, _, distribution_agent = environment

    gate = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    request = gate.request_approval(
        distribution_agent,
        product_id="product-alpha",
        action="send_external_message",
        summary="Send a customer reply.",
        reason="A human must review the message.",
    )

    gate.review(
        human,
        request.approval_id,
        approved=False,
    )

    restarted = PersistentHumanApprovalGate(
        directory, storage.root_dir, "product-alpha"
    )

    restored = restarted.get_request(
        human,
        request.approval_id,
    )

    assert restored.status == "rejected"

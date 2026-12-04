
"""Tests for leadership, specialist assignments, task coordination, and approvals."""

import pytest

from organic_ai_marketing_agency.leadership import (
    AgentDirectory,
    HumanApprovalGate,
    SPECIALISTS,
    TaskCoordinator,
    get_specialist_definition,
)


@pytest.fixture
def directory():
    return AgentDirectory()


@pytest.fixture
def leadership(directory):
    architect = directory.register_leadership_actor(
        actor_id="chief-architect",
        role="chief_architect",
    )
    manager = directory.register_leadership_actor(
        actor_id="agency-manager",
        role="agency_manager",
    )
    human = directory.register_leadership_actor(
        actor_id="human-operator",
        role="human_operator",
    )
    return architect, manager, human


def test_all_eight_specialists_are_defined():
    expected = {
        "product_intelligence",
        "cmo_profit_guardian",
        "audience_channel_scout",
        "content_strategist",
        "creative_producer",
        "organic_distribution",
        "engagement_community",
        "performance_analyst",
    }

    assert len(SPECIALISTS) == 8
    assert {specialist.specialist_id for specialist in SPECIALISTS} == expected


def test_specialist_definitions_include_boundaries():
    for specialist in SPECIALISTS:
        assert specialist.title
        assert specialist.mission
        assert specialist.responsibilities
        assert specialist.permitted_product_data
        assert specialist.prohibited_actions


def test_unknown_specialist_is_rejected():
    with pytest.raises(ValueError, match="Unknown specialist"):
        get_specialist_definition("unapproved_specialist")


def test_product_agent_is_registered_to_one_product(directory):
    principal = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )

    assert principal.role == "product_agent"
    assert principal.product_id == "product-alpha"
    assert directory.is_registered_product_agent(
        principal,
        "content_strategist",
    )


def test_duplicate_specialist_assignment_is_rejected(directory):
    directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )

    with pytest.raises(ValueError, match="already registered"):
        directory.register_product_agent(
            actor_id="second-content-agent",
            specialist_id="content_strategist",
            product_id="product-alpha",
        )


def test_agent_actor_id_must_be_unique(directory):
    directory.register_product_agent(
        actor_id="same-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )

    with pytest.raises(ValueError, match="unique"):
        directory.register_product_agent(
            actor_id="same-agent",
            specialist_id="content_strategist",
            product_id="product-beta",
        )


def test_product_agents_are_separate_between_products(directory):
    alpha = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    beta = directory.register_product_agent(
        actor_id="beta-content-agent",
        specialist_id="content_strategist",
        product_id="product-beta",
    )

    assert alpha.actor_id != beta.actor_id
    assert alpha.product_id == "product-alpha"
    assert beta.product_id == "product-beta"


def test_invalid_product_id_is_rejected(directory):
    with pytest.raises(ValueError):
        directory.register_product_agent(
            actor_id="unsafe-agent",
            specialist_id="content_strategist",
            product_id="../outside",
        )


def test_leadership_roles_are_registered(directory, leadership):
    architect, manager, human = leadership

    assert directory.is_registered_leader(architect)
    assert directory.is_registered_leader(manager)
    assert directory.is_registered_leader(human)


def test_duplicate_leadership_actor_is_rejected(directory):
    directory.register_leadership_actor(
        actor_id="agency-manager",
        role="agency_manager",
    )

    with pytest.raises(ValueError, match="already registered"):
        directory.register_leadership_actor(
            actor_id="agency-manager",
            role="agency_manager",
        )


def test_only_leadership_can_create_specialist_tasks(
    directory,
    leadership,
):
    _, _, _ = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    coordinator = TaskCoordinator(directory)

    with pytest.raises(PermissionError):
        coordinator.create_task(
            agent,
            product_id="product-alpha",
            specialist_id="content_strategist",
            objective="Prepare a content calendar.",
        )


def test_chief_architect_can_assign_task_to_registered_specialist(
    directory,
    leadership,
):
    architect, _, _ = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    coordinator = TaskCoordinator(directory)

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare a content calendar.",
    )

    assert task.status == "queued"
    assert task.product_id == "product-alpha"
    assert task.assigned_actor_id == agent.actor_id
    assert task.specialist_id == "content_strategist"


def test_task_cannot_be_assigned_without_registered_specialist(
    directory,
    leadership,
):
    architect, _, _ = leadership
    coordinator = TaskCoordinator(directory)

    with pytest.raises(LookupError):
        coordinator.create_task(
            architect,
            product_id="product-alpha",
            specialist_id="content_strategist",
            objective="Prepare a content calendar.",
        )


def test_assigned_agent_can_claim_and_complete_task(
    directory,
    leadership,
):
    architect, _, _ = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    coordinator = TaskCoordinator(directory)

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare a content calendar.",
    )

    claimed = coordinator.claim_task(agent, task.task_id)
    completed = coordinator.complete_task(agent, task.task_id)

    assert claimed.status == "claimed"
    assert completed.status == "completed"


def test_wrong_product_agent_cannot_claim_task(
    directory,
    leadership,
):
    architect, _, _ = leadership
    directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    beta_agent = directory.register_product_agent(
        actor_id="beta-content-agent",
        specialist_id="content_strategist",
        product_id="product-beta",
    )
    coordinator = TaskCoordinator(directory)

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare a content calendar.",
    )

    with pytest.raises(PermissionError):
        coordinator.claim_task(beta_agent, task.task_id)


def test_unassigned_agent_cannot_complete_task(
    directory,
    leadership,
):
    architect, _, _ = leadership
    alpha_agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    beta_agent = directory.register_product_agent(
        actor_id="beta-content-agent",
        specialist_id="content_strategist",
        product_id="product-beta",
    )
    coordinator = TaskCoordinator(directory)

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Prepare a content calendar.",
    )
    coordinator.claim_task(alpha_agent, task.task_id)

    with pytest.raises(PermissionError):
        coordinator.complete_task(beta_agent, task.task_id)


def test_manager_sees_task_counts_not_task_details(
    directory,
    leadership,
):
    architect, manager, _ = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    coordinator = TaskCoordinator(directory)

    task = coordinator.create_task(
        architect,
        product_id="product-alpha",
        specialist_id="content_strategist",
        objective="Confidential product-specific campaign objective.",
    )
    coordinator.claim_task(agent, task.task_id)

    counts = coordinator.status_counts_for_manager(manager)

    assert counts == {
        "queued": 0,
        "claimed": 1,
        "completed": 0,
        "blocked": 0,
        "total": 1,
    }
    assert "Confidential" not in str(counts)
    assert task.objective not in str(counts)


def test_unregistered_manager_cannot_read_task_counts(directory):
    fake_manager = type(
        "FakePrincipal",
        (),
        {
            "actor_id": "not-registered",
            "role": "agency_manager",
        },
    )()
    coordinator = TaskCoordinator(directory)

    with pytest.raises(PermissionError):
        coordinator.status_counts_for_manager(fake_manager)


def test_product_agent_can_request_human_approval(directory):
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)

    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish the approved product announcement.",
        reason="The content is ready for human review.",
    )

    assert request.status == "pending"
    assert request.requester_id == agent.actor_id
    assert request.product_id == "product-alpha"


def test_product_agent_cannot_request_approval_for_another_product(
    directory,
):
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)

    with pytest.raises(PermissionError):
        gate.request_approval(
            agent,
            product_id="product-beta",
            action="publish_content",
            summary="Attempted cross-product publication.",
            reason="This must be denied.",
        )


def test_only_human_operator_can_approve(directory, leadership):
    _, _, human = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)
    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish approved content.",
        reason="Human review required.",
    )

    with pytest.raises(PermissionError):
        gate.review(agent, request.approval_id, approved=True)

    approved = gate.review(
        human,
        request.approval_id,
        approved=True,
    )

    assert approved.status == "approved"
    assert approved.reviewed_by == human.actor_id
    assert approved.reviewed_at is not None


def test_human_can_reject_approval(directory, leadership):
    _, _, human = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)
    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish draft.",
        reason="Awaiting review.",
    )

    rejected = gate.review(
        human,
        request.approval_id,
        approved=False,
    )

    assert rejected.status == "rejected"


def test_pending_approval_cannot_be_consumed(directory):
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)
    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish draft.",
        reason="Awaiting review.",
    )

    with pytest.raises(PermissionError):
        gate.consume_approval(request.approval_id)


def test_approved_request_can_be_consumed_only_once(
    directory,
    leadership,
):
    _, _, human = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)
    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="publish_content",
        summary="Publish approved content.",
        reason="Human review required.",
    )
    gate.review(human, request.approval_id, approved=True)

    consumed = gate.consume_approval(request.approval_id)

    assert consumed.status == "consumed"

    with pytest.raises(PermissionError):
        gate.consume_approval(request.approval_id)


def test_only_requester_or_human_can_read_approval(directory, leadership):
    _, _, human = leadership
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    other_agent = directory.register_product_agent(
        actor_id="alpha-content-agent",
        specialist_id="content_strategist",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)
    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="send_external_message",
        summary="Send a customer response.",
        reason="Human review required.",
    )

    with pytest.raises(PermissionError):
        gate.get_request(other_agent, request.approval_id)

    assert gate.get_request(agent, request.approval_id).status == "pending"
    assert gate.get_request(human, request.approval_id).status == "pending"


def test_approval_request_does_not_execute_external_action(
    directory,
    leadership,
):
    agent = directory.register_product_agent(
        actor_id="alpha-distribution-agent",
        specialist_id="organic_distribution",
        product_id="product-alpha",
    )
    gate = HumanApprovalGate(directory)

    request = gate.request_approval(
        agent,
        product_id="product-alpha",
        action="spend_money",
        summary="Request permission for a proposed purchase.",
        reason="Purchase requires explicit human approval.",
    )

    assert request.status == "pending"
    assert gate.get_request(agent, request.approval_id).status == "pending"

"""Tests for product-scoped campaigns and content assets."""

from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from organic_ai_marketing_agency.campaigns import Campaign, ContentAsset


def make_campaign(**overrides):
    data = {
        "campaign_id": "campaign-001",
        "product_id": "product-alpha",
        "name": "Holiday Launch",
        "objective": "Increase awareness and sales",
    }
    data.update(overrides)
    return Campaign(**data)


def make_content(**overrides):
    data = {
        "content_id": "content-001",
        "campaign_id": "campaign-001",
        "product_id": "product-alpha",
        "content_type": "short_video",
        "channel": "Instagram",
        "title": "Holiday Product Introduction",
    }
    data.update(overrides)
    return ContentAsset(**data)


def test_campaign_uses_safe_draft_defaults():
    campaign = make_campaign()

    assert campaign.status == "draft"
    assert campaign.budget_limit == 0
    assert campaign.supporting_channels == []
    assert campaign.product_id == "product-alpha"


def test_campaign_rejects_invalid_product_id():
    with pytest.raises(ValidationError):
        make_campaign(product_id="Invalid Product ID")


def test_campaign_rejects_empty_required_text():
    with pytest.raises(ValidationError):
        make_campaign(name="   ")


def test_campaign_normalizes_channels():
    campaign = make_campaign(
        primary_channel=" Instagram ",
        supporting_channels=[" Facebook ", "TikTok"],
    )

    assert campaign.primary_channel == "instagram"
    assert campaign.supporting_channels == ["facebook", "tiktok"]


def test_campaign_rejects_duplicate_supporting_channels():
    with pytest.raises(ValidationError):
        make_campaign(
            supporting_channels=["Instagram", " instagram "]
        )


def test_campaign_rejects_negative_budget():
    with pytest.raises(ValidationError):
        make_campaign(budget_limit=-1)


def test_campaign_rejects_end_date_before_start_date():
    start = datetime(2026, 12, 1)
    end = start - timedelta(days=1)

    with pytest.raises(ValidationError):
        make_campaign(start_at=start, end_at=end)


def test_content_uses_safe_draft_defaults():
    content = make_content()

    assert content.status == "draft"
    assert content.hashtags == []
    assert content.approval_id is None
    assert content.published_at is None


def test_content_normalizes_channel_and_hashtags():
    content = make_content(
        channel=" Instagram ",
        hashtags=["holiday", "#Marketing"],
    )

    assert content.channel == "instagram"
    assert content.hashtags == ["#holiday", "#Marketing"]


def test_content_rejects_duplicate_hashtags():
    with pytest.raises(ValidationError):
        make_content(hashtags=["holiday", "#holiday"])


def test_approved_content_requires_human_approval_reference():
    with pytest.raises(ValidationError):
        make_content(status="approved")


def test_approved_content_accepts_approval_reference():
    content = make_content(
        status="approved",
        approval_id="approval-001",
    )

    assert content.status == "approved"
    assert content.approval_id == "approval-001"


def test_scheduled_content_requires_approval_and_schedule_time():
    with pytest.raises(ValidationError):
        make_content(status="scheduled")

    with pytest.raises(ValidationError):
        make_content(
            status="scheduled",
            approval_id="approval-001",
        )


def test_scheduled_content_accepts_required_fields():
    scheduled = datetime(2026, 12, 15, 10, 0)

    content = make_content(
        status="scheduled",
        approval_id="approval-001",
        scheduled_at=scheduled,
    )

    assert content.status == "scheduled"
    assert content.scheduled_at == scheduled


def test_published_content_requires_approval_timestamp_and_reference():
    with pytest.raises(ValidationError):
        make_content(
            status="published",
            approval_id="approval-001",
        )

    with pytest.raises(ValidationError):
        make_content(
            status="published",
            approval_id="approval-001",
            published_at=datetime(2026, 12, 15, 10, 0),
        )


def test_published_content_accepts_all_required_fields():
    published = datetime(2026, 12, 15, 10, 0)

    content = make_content(
        status="published",
        approval_id="approval-001",
        published_at=published,
        external_reference="https://example.com/post/123",
    )

    assert content.status == "published"
    assert content.published_at == published
    assert content.external_reference.endswith("/123")


def test_unpublished_content_cannot_have_publication_timestamp():
    with pytest.raises(ValidationError):
        make_content(
            status="draft",
            published_at=datetime(2026, 12, 15, 10, 0),
        )


def test_content_rejects_empty_evidence_reference():
    with pytest.raises(ValidationError):
        make_content(source_evidence=["   "])


def test_content_rejects_invalid_product_id():
    with pytest.raises(ValidationError):
        make_content(product_id="Invalid Product ID")

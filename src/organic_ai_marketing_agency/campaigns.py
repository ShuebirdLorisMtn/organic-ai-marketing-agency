
"""Product-scoped campaign planning and content management models.

These models define campaign plans and their associated content.
They do not publish content, contact customers, spend money, or
execute external actions.

External publishing requires a separate trusted service and
documented human approval.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from .models import AgencyBaseModel, validate_product_id


CampaignStatus = Literal[
    "draft",
    "planned",
    "active",
    "paused",
    "completed",
    "cancelled",
]

ContentType = Literal[
    "short_video",
    "long_video",
    "image",
    "carousel",
    "text_post",
    "story",
    "blog_article",
]

ContentStatus = Literal[
    "draft",
    "needs_review",
    "approved",
    "scheduled",
    "published",
    "rejected",
]


class Campaign(AgencyBaseModel):
    """A marketing campaign owned by exactly one product workspace."""

    campaign_id: str
    product_id: str
    name: str
    objective: str
    strategy_summary: str = ""

    status: CampaignStatus = "draft"

    target_audience: str = ""
    primary_channel: str = ""
    supporting_channels: list[str] = Field(default_factory=list)

    start_at: datetime | None = None
    end_at: datetime | None = None

    budget_limit: float = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("product_id")
    @classmethod
    def validate_owner(cls, value: str) -> str:
        return validate_product_id(value)

    @field_validator(
        "campaign_id",
        "name",
        "objective",
    )
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()

    @field_validator("primary_channel")
    @classmethod
    def normalize_primary_channel(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("supporting_channels")
    @classmethod
    def normalize_supporting_channels(
        cls, value: list[str]
    ) -> list[str]:
        normalized = [channel.strip().lower() for channel in value]

        if any(not channel for channel in normalized):
            raise ValueError("Channel names cannot be empty.")

        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate supporting channels are not permitted.")

        return normalized

    @model_validator(mode="after")
    def validate_campaign_dates(self):
        if self.start_at and self.end_at:
            if self.end_at <= self.start_at:
                raise ValueError(
                    "Campaign end time must be after its start time."
                )

        return self


class ContentAsset(AgencyBaseModel):
    """One piece of marketing content belonging to one product campaign."""

    content_id: str
    campaign_id: str
    product_id: str

    content_type: ContentType
    channel: str

    title: str
    body: str = ""
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)

    status: ContentStatus = "draft"

    scheduled_at: datetime | None = None
    published_at: datetime | None = None

    approval_id: str | None = None

    external_reference: str | None = None
    source_evidence: list[str] = Field(default_factory=list)

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("product_id")
    @classmethod
    def validate_owner(cls, value: str) -> str:
        return validate_product_id(value)

    @field_validator(
        "content_id",
        "campaign_id",
        "channel",
        "title",
    )
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()

    @field_validator("channel")
    @classmethod
    def normalize_channel(cls, value: str) -> str:
        return value.lower()

    @field_validator("hashtags")
    @classmethod
    def normalize_hashtags(cls, value: list[str]) -> list[str]:
        normalized = []

        for hashtag in value:
            cleaned = hashtag.strip()

            if not cleaned:
                raise ValueError("Hashtags cannot be empty.")

            if not cleaned.startswith("#"):
                cleaned = f"#{cleaned}"

            normalized.append(cleaned)

        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate hashtags are not permitted.")

        return normalized

    @field_validator("source_evidence")
    @classmethod
    def validate_evidence(cls, value: list[str]) -> list[str]:
        normalized = [item.strip() for item in value]

        if any(not item for item in normalized):
            raise ValueError("Evidence references cannot be empty.")

        return normalized

    @model_validator(mode="after")
    def validate_content_workflow(self):
        if self.status in {"approved", "scheduled", "published"}:
            if not self.approval_id or not self.approval_id.strip():
                raise ValueError(
                    "Approved, scheduled, and published content "
                    "must reference a human approval."
                )

        if self.status == "scheduled" and self.scheduled_at is None:
            raise ValueError(
                "Scheduled content must have a scheduled date and time."
            )

        if self.status == "published":
            if self.published_at is None:
                raise ValueError(
                    "Published content must have a publication timestamp."
                )

            if not self.external_reference:
                raise ValueError(
                    "Published content must include an external reference."
                )

        if self.status != "published" and self.published_at is not None:
            raise ValueError(
                "Only published content may have a publication timestamp."
            )

        return self

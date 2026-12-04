
"""Data models for the Organic AI Marketing Agency."""

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import re
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


PRODUCT_ID_PATTERN = r"[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?"


def validate_product_id(value: str) -> str:
    """Validate a product identifier used for workspace ownership."""
    if not isinstance(value, str) or not re.fullmatch(
        PRODUCT_ID_PATTERN, value
    ):
        raise ValueError("Invalid product ID.")
    return value


class AgencyBaseModel(BaseModel):
    """Common validation rules for agency data."""

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
    )


class ProductIdentity(AgencyBaseModel):
    description: str = ""
    category: str = ""
    brand: str = ""
    website_url: str = ""
    primary_product_url: str = ""


class BusinessInformation(AgencyBaseModel):
    currency: str = "USD"
    selling_price: Decimal | None = Field(default=None, ge=0)
    cost_of_goods: Decimal | None = Field(default=None, ge=0)
    packaging_cost: Decimal | None = Field(default=None, ge=0)
    shipping_cost: Decimal | None = Field(default=None, ge=0)
    other_variable_costs: Decimal | None = Field(default=None, ge=0)
    target_profit_margin: Decimal | None = Field(
        default=None, ge=0, le=1
    )


class TargetAudience(AgencyBaseModel):
    description: str = ""
    primary_market: str = ""
    customer_needs: list[str] = Field(default_factory=list)
    customer_problems: list[str] = Field(default_factory=list)
    audience_research_status: Literal[
        "not_started", "in_progress", "completed", "needs_review"
    ] = "not_started"


class Competitor(AgencyBaseModel):
    name: str
    website_url: str = ""
    notes: str = ""


class CompetitorResearch(AgencyBaseModel):
    status: Literal[
        "not_started", "in_progress", "completed", "needs_review"
    ] = "not_started"
    competitors: list[Competitor] = Field(default_factory=list)


class MarketingPreferences(AgencyBaseModel):
    primary_objective: str = ""
    preferred_channels: list[str] = Field(default_factory=list)
    restricted_channels: list[str] = Field(default_factory=list)
    brand_voice: str = ""
    content_restrictions: list[str] = Field(default_factory=list)


class WorkspacePermissions(AgencyBaseModel):
    isolated_from_other_products: bool = True
    shared_private_data: bool = False
    shared_knowledge_requires_human_approval: bool = True


class ProductProject(AgencyBaseModel):
    """All business information belonging to one independent product."""

    schema_version: str = "1.0"
    product_id: str
    product_name: str
    store_name: str
    workspace_status: Literal[
        "active", "paused", "archived"
    ] = "active"
    created_at: datetime | None = None
    updated_at: datetime | None = None

    product_identity: ProductIdentity = Field(
        default_factory=ProductIdentity
    )
    business_information: BusinessInformation = Field(
        default_factory=BusinessInformation
    )
    target_audience: TargetAudience = Field(
        default_factory=TargetAudience
    )
    competitor_research: CompetitorResearch = Field(
        default_factory=CompetitorResearch
    )
    marketing_preferences: MarketingPreferences = Field(
        default_factory=MarketingPreferences
    )
    workspace_permissions: WorkspacePermissions = Field(
        default_factory=WorkspacePermissions
    )
    notes: list[str] = Field(default_factory=list)

    @field_validator("product_id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        return validate_product_id(value)

    @field_validator("product_name", "store_name")
    @classmethod
    def validate_required_names(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()

    @field_validator("workspace_permissions")
    @classmethod
    def enforce_workspace_protection(
        cls, value: WorkspacePermissions
    ) -> WorkspacePermissions:
        if not value.isolated_from_other_products:
            raise ValueError("Product workspace isolation cannot be disabled.")
        if value.shared_private_data:
            raise ValueError("Private product data cannot be shared.")
        if not value.shared_knowledge_requires_human_approval:
            raise ValueError("Human approval for shared knowledge is mandatory.")
        return value


class ProductWorkspace(AgencyBaseModel):
    """Reference to one product's isolated storage location."""

    product_id: str
    workspace_path: Path
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("product_id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        return validate_product_id(value)


class PerformanceRecord(BaseModel):
    """
    Immutable historical performance snapshot owned by one product.

    New results must be stored as new records. Existing records must
    never be silently overwritten.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    record_id: str
    product_id: str
    campaign_id: str
    recorded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    metrics: dict[str, Decimal]
    source: str
    evidence_reference: str | None = None

    @field_validator("product_id")
    @classmethod
    def validate_owner(cls, value: str) -> str:
        return validate_product_id(value)

    @field_validator("record_id", "campaign_id", "source")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()

    @field_validator("metrics")
    @classmethod
    def validate_metrics(
        cls, value: dict[str, Decimal]
    ) -> dict[str, Decimal]:
        if not value:
            raise ValueError("At least one performance metric is required.")

        for name, amount in value.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
                raise ValueError(f"Invalid performance metric name: {name}")
            if amount < 0:
                raise ValueError("Performance metrics cannot be negative.")

        return value


class AccessAuditEvent(AgencyBaseModel):
    """
    Audit record for access to agency or product information.

    Do not put private product payloads or customer records in audit events.
    """

    event_id: str
    actor_id: str
    actor_role: Literal[
        "product_agent",
        "agency_manager",
        "chief_architect",
        "human_operator",
        "system",
    ]
    action: str
    resource_type: str
    product_id: str | None = None
    access_scope: Literal[
        "own_product",
        "aggregate_metrics",
        "system_metadata",
        "human_authorized",
    ]
    reason: str
    outcome: Literal["allowed", "denied"]
    occurred_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("product_id")
    @classmethod
    def validate_optional_product_id(
        cls, value: str | None
    ) -> str | None:
        if value is not None:
            return validate_product_id(value)
        return value

    @field_validator(
        "event_id",
        "actor_id",
        "action",
        "resource_type",
        "reason",
    )
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()


class AgencyKnowledgeEntry(AgencyBaseModel):
    """A generalized lesson proposed for agency-wide knowledge."""

    entry_id: str
    title: str
    category: str
    generalized_lesson: str

    status: Literal[
        "pending_review", "approved", "rejected"
    ] = "pending_review"
    human_review_required: bool = True
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @model_validator(mode="after")
    def validate_knowledge_approval(self):
        """Require documented human review before approval."""
        if self.status == "approved":
            if self.human_review_required is not True:
                raise ValueError("Human review must remain mandatory.")
            if not self.reviewed_by or not self.reviewed_at:
                raise ValueError(
                    "Approved knowledge requires a human reviewer "
                    "and review timestamp."
                )

        return self

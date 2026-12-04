
"""Product-specific research records with source and verification tracking."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import Field, field_validator, model_validator

from .models import AgencyBaseModel, validate_product_id


ResearchStatus = Literal[
    "verified",
    "estimated",
    "assumption",
    "unknown",
]

ResearchCategory = Literal[
    "market",
    "audience",
    "competitor",
    "product",
    "channel",
    "pricing",
    "other",
]


class ResearchFinding(AgencyBaseModel):
    """One documented research finding belonging to one product."""

    finding_id: str = Field(
        default_factory=lambda: str(uuid4())
    )
    product_id: str
    category: ResearchCategory
    topic: str
    finding: str
    status: ResearchStatus

    source_name: str = ""
    source_url: str = ""
    source_date: datetime | None = None

    researched_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    limitations: str = ""

    @field_validator("product_id")
    @classmethod
    def validate_owner(cls, value: str) -> str:
        return validate_product_id(value)

    @field_validator("finding_id", "topic", "finding")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field cannot be empty.")
        return value.strip()

    @field_validator("source_name", "source_url", "limitations")
    @classmethod
    def normalize_optional_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Source URL must use HTTP or HTTPS.")
        return value

    @model_validator(mode="after")
    def validate_evidence(self) -> ResearchFinding:
        """Require traceable evidence for verified findings."""

        if self.status == "verified":
            if not self.source_name:
                raise ValueError(
                    "Verified findings require a source name."
                )
            if not self.source_url:
                raise ValueError(
                    "Verified findings require a source URL."
                )
            if self.source_date is None:
                raise ValueError(
                    "Verified findings require a source date."
                )

        return self


class ProductResearchNotebook(AgencyBaseModel):
    """Collection of research findings for one independent product."""

    product_id: str
    findings: list[ResearchFinding] = Field(default_factory=list)

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @field_validator("product_id")
    @classmethod
    def validate_owner(cls, value: str) -> str:
        return validate_product_id(value)

    @model_validator(mode="after")
    def validate_findings(self) -> ProductResearchNotebook:
        """Enforce unique finding IDs and strict product ownership."""

        finding_ids = [item.finding_id for item in self.findings]

        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError(
                "Duplicate research finding IDs are not allowed."
            )

        for finding in self.findings:
            if finding.product_id != self.product_id:
                raise ValueError(
                    "Research cannot belong to another product's notebook."
                )

        return self

    def add_finding(
        self,
        finding: ResearchFinding,
    ) -> None:
        """Add a finding only when it belongs to this product."""

        if finding.product_id != self.product_id:
            raise ValueError(
                "Research cannot be added to another product's notebook."
            )

        if any(
            item.finding_id == finding.finding_id
            for item in self.findings
        ):
            raise ValueError("This research finding already exists.")

        self.findings.append(finding)
        self.updated_at = datetime.now(timezone.utc)

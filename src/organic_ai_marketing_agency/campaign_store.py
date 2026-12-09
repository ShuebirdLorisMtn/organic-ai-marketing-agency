"""Product-isolated persistence for campaigns and content assets."""

from __future__ import annotations

from datetime import datetime, timezone

from .campaigns import Campaign, ContentAsset
from .storage import AgencyStorage, StorageError


class CampaignStore:
    """Save and retrieve campaigns and content within one product workspace."""

    CAMPAIGN_RECORD_TYPE = "campaign"
    CONTENT_RECORD_TYPE = "content_asset"

    def __init__(self, storage: AgencyStorage, product_id: str):
        if not isinstance(storage, AgencyStorage):
            raise TypeError("storage must be an AgencyStorage instance.")

        self.storage = storage
        self.product_id = product_id

        # Verify the workspace exists before accepting this store.
        self.storage.get_workspace(product_id)

    def save_campaign(self, campaign: Campaign) -> None:
        """Save a campaign only in its owning product workspace."""
        if campaign.product_id != self.product_id:
            raise StorageError(
                "Campaign owner does not match this product store."
            )

        self.storage.save_product_record(
            self.product_id,
            self.CAMPAIGN_RECORD_TYPE,
            campaign.campaign_id,
            campaign.model_dump(mode="json"),
        )

    def get_campaign(self, campaign_id: str) -> Campaign:
        """Retrieve one campaign from this product workspace."""
        records = self.storage.get_product_records(
            self.product_id,
            self.CAMPAIGN_RECORD_TYPE,
        )

        for record in records:
            if record["record_id"] == campaign_id:
                campaign = Campaign.model_validate(record["payload"])

                if campaign.product_id != self.product_id:
                    raise StorageError(
                        "Stored campaign ownership verification failed."
                    )

                return campaign

        raise LookupError(f"Campaign {campaign_id} was not found.")

    def list_campaigns(self) -> list[Campaign]:
        """List campaigns belonging only to this product."""
        records = self.storage.get_product_records(
            self.product_id,
            self.CAMPAIGN_RECORD_TYPE,
        )

        campaigns = [
            Campaign.model_validate(record["payload"])
            for record in records
        ]

        if any(
            campaign.product_id != self.product_id
            for campaign in campaigns
        ):
            raise StorageError(
                "Stored campaign ownership verification failed."
            )

        return campaigns

    def save_content(self, content: ContentAsset) -> None:
        """Save content only when its campaign belongs to this product."""
        if content.product_id != self.product_id:
            raise StorageError(
                "Content owner does not match this product store."
            )

        campaign = self.get_campaign(content.campaign_id)

        if campaign.product_id != content.product_id:
            raise StorageError(
                "Content and campaign owners do not match."
            )

        self.storage.save_product_record(
            self.product_id,
            self.CONTENT_RECORD_TYPE,
            content.content_id,
            content.model_dump(mode="json"),
        )

    def get_content(self, content_id: str) -> ContentAsset:
        """Retrieve one content asset from this product workspace."""
        records = self.storage.get_product_records(
            self.product_id,
            self.CONTENT_RECORD_TYPE,
        )

        for record in records:
            if record["record_id"] == content_id:
                content = ContentAsset.model_validate(record["payload"])

                if content.product_id != self.product_id:
                    raise StorageError(
                        "Stored content ownership verification failed."
                    )

                # Verify that its parent campaign still belongs here.
                self.get_campaign(content.campaign_id)

                return content

        raise LookupError(f"Content asset {content_id} was not found.")

    def list_content(self, campaign_id: str | None = None) -> list[ContentAsset]:
        """List this product's content, optionally for one campaign."""
        if campaign_id is not None:
            self.get_campaign(campaign_id)

        records = self.storage.get_product_records(
            self.product_id,
            self.CONTENT_RECORD_TYPE,
        )

        content_items = [
            ContentAsset.model_validate(record["payload"])
            for record in records
        ]

        if any(
            item.product_id != self.product_id
            for item in content_items
        ):
            raise StorageError(
                "Stored content ownership verification failed."
            )

        for item in content_items:
            self.get_campaign(item.campaign_id)

        if campaign_id is not None:
            content_items = [
                item for item in content_items
                if item.campaign_id == campaign_id
            ]

        return content_items

    @staticmethod
    def _calendar_time(content: ContentAsset) -> datetime:
        event_time = (
            content.published_at
            if content.status == "published"
            else content.scheduled_at
        )
        if event_time is None:
            raise ValueError("Calendar content must have an event time.")
        if event_time.tzinfo is None:
            return event_time.replace(tzinfo=timezone.utc)
        return event_time.astimezone(timezone.utc)

    def list_calendar(
        self,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
    ) -> list[ContentAsset]:
        """List scheduled or published content in a product-scoped time range.

        Range endpoints are inclusive. Naive datetimes are interpreted as UTC.
        Drafts and rejected content are excluded; published items are ordered
        and filtered by their actual publication time.
        """
        normalized_start = (
            self._normalize_calendar_bound(start_at)
            if start_at is not None
            else None
        )
        normalized_end = (
            self._normalize_calendar_bound(end_at)
            if end_at is not None
            else None
        )
        if (
            normalized_start is not None
            and normalized_end is not None
            and normalized_end < normalized_start
        ):
            raise ValueError("Calendar end time must not precede its start time.")

        entries: list[tuple[datetime, ContentAsset]] = []
        for content in self.list_content():
            if content.status not in {"approved", "scheduled", "published"}:
                continue
            if content.status == "published":
                if content.published_at is None:
                    continue
            elif content.scheduled_at is None:
                continue

            event_time = self._calendar_time(content)
            if normalized_start is not None and event_time < normalized_start:
                continue
            if normalized_end is not None and event_time > normalized_end:
                continue
            entries.append((event_time, content))

        return [
            content
            for _, content in sorted(
                entries,
                key=lambda entry: (entry[0], entry[1].content_id),
            )
        ]

    @staticmethod
    def _normalize_calendar_bound(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

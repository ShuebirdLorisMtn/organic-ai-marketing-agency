
"""Product-isolated, append-only campaign performance history."""

from __future__ import annotations

from .campaign_store import CampaignStore
from .models import PerformanceRecord
from .storage import AgencyStorage, StorageError


class PerformanceStore:
    """Manage performance history for exactly one product."""

    def __init__(
        self,
        storage: AgencyStorage,
        product_id: str,
        campaigns: CampaignStore,
    ) -> None:
        if not isinstance(storage, AgencyStorage):
            raise TypeError("storage must be an AgencyStorage instance.")

        if not isinstance(campaigns, CampaignStore):
            raise TypeError("campaigns must be a CampaignStore instance.")

        if campaigns.product_id != product_id:
            raise StorageError(
                "Campaign store does not belong to this product."
            )

        self.storage = storage
        self.product_id = product_id
        self.campaigns = campaigns

        self.storage.get_workspace(product_id)

    def save_record(self, record: PerformanceRecord) -> None:
        """Append a performance snapshot for one of this product's campaigns."""
        if record.product_id != self.product_id:
            raise StorageError(
                "Performance record owner does not match this product store."
            )

        self.campaigns.get_campaign(record.campaign_id)

        self.storage.save_performance_record(
            self.product_id,
            record,
        )

    def list_records(
        self,
        campaign_id: str | None = None,
    ) -> list[PerformanceRecord]:
        """List immutable performance history for this product."""
        if campaign_id is not None:
            self.campaigns.get_campaign(campaign_id)

        records = self.storage.get_performance_records(
            self.product_id,
            campaign_id,
        )

        for record in records:
            self.campaigns.get_campaign(record.campaign_id)

        return records

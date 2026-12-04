
"""Product-isolated persistence for research findings and notebooks."""

from pydantic import ValidationError

from .research import ResearchFinding, ProductResearchNotebook
from .storage import (
    AgencyStorage,
    RecordAlreadyExistsError,
    StorageError,
)


class ResearchStore:
    """Save and retrieve research belonging to one product workspace."""

    FINDING_RECORD_TYPE = "research_finding"
    NOTEBOOK_RECORD_TYPE = "research_notebook"

    def __init__(self, storage: AgencyStorage, product_id: str):
        if not isinstance(storage, AgencyStorage):
            raise TypeError("storage must be an AgencyStorage instance.")

        self.storage = storage
        self.product_id = product_id

        # Verify the workspace exists before accepting this store.
        self.storage.get_workspace(product_id)

    def save_finding(self, finding: ResearchFinding) -> None:
        """Save a finding only in its owning product workspace."""
        if finding.product_id != self.product_id:
            raise StorageError(
                "Research finding owner does not match this product store."
            )

        existing_ids = {
            item.finding_id for item in self.list_findings()
        }

        if finding.finding_id in existing_ids:
            raise RecordAlreadyExistsError(
                f"Research finding {finding.finding_id} already exists."
            )

        self.storage.save_product_record(
            self.product_id,
            self.FINDING_RECORD_TYPE,
            finding.finding_id,
            finding.model_dump(mode="json"),
        )

    def get_finding(self, finding_id: str) -> ResearchFinding:
        """Retrieve one finding from this product workspace."""
        records = self.storage.get_product_records(
            self.product_id,
            self.FINDING_RECORD_TYPE,
        )

        for record in records:
            if record["record_id"] == finding_id:
                finding = ResearchFinding.model_validate(
                    record["payload"]
                )

                if finding.product_id != self.product_id:
                    raise StorageError(
                        "Stored research ownership verification failed."
                    )

                return finding

        raise LookupError(
            f"Research finding {finding_id} was not found."
        )

    def list_findings(self) -> list[ResearchFinding]:
        """List research findings belonging only to this product."""
        records = self.storage.get_product_records(
            self.product_id,
            self.FINDING_RECORD_TYPE,
        )

        findings = [
            ResearchFinding.model_validate(record["payload"])
            for record in records
        ]

        if any(
            finding.product_id != self.product_id
            for finding in findings
        ):
            raise StorageError(
                "Stored research ownership verification failed."
            )

        return findings

    def save_notebook(
        self,
        notebook: ProductResearchNotebook,
    ) -> None:
        """Save a complete research notebook for its owning product."""
        if notebook.product_id != self.product_id:
            raise StorageError(
                "Research notebook owner does not match this product store."
            )

        self.storage.save_product_record(
            self.product_id,
            self.NOTEBOOK_RECORD_TYPE,
            self.product_id,
            notebook.model_dump(mode="json"),
        )

    def get_notebook(self) -> ProductResearchNotebook:
        """Retrieve this product's saved research notebook."""
        records = self.storage.get_product_records(
            self.product_id,
            self.NOTEBOOK_RECORD_TYPE,
        )

        for record in records:
            if record["record_id"] == self.product_id:
                notebook = ProductResearchNotebook.model_validate(
                    record["payload"]
                )

                if notebook.product_id != self.product_id:
                    raise StorageError(
                        "Stored research notebook ownership verification failed."
                    )

                return notebook

        raise LookupError(
            f"Research notebook for {self.product_id} was not found."
        )

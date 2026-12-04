
"""Validated product intake and isolated workspace creation."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from .models import ProductProject
from .storage import AgencyStorage


class ProductIntake:
    """Validate a product submission and create its independent workspace.

    This service must be called by trusted application code.
    It does not authenticate users or grant agents access.
    """

    def __init__(self, storage: AgencyStorage) -> None:
        self.storage = storage

    def validate_submission(
        self,
        submission: Mapping[str, Any] | ProductProject,
    ) -> ProductProject:
        """Validate submitted product information without saving it."""

        if isinstance(submission, ProductProject):
            raw_data = submission.model_dump(mode="python")
        elif isinstance(submission, Mapping):
            raw_data = dict(submission)
        else:
            raise TypeError(
                "Product submission must be a dictionary or ProductProject."
            )

        return ProductProject.model_validate(raw_data)

    def create_product(
        self,
        submission: Mapping[str, Any] | ProductProject,
    ) -> ProductProject:
        """Validate and create a new isolated product workspace.

        Existing workspaces are never overwritten. Validation errors and
        storage errors are allowed to propagate to the calling application.
        """

        project = self.validate_submission(submission)

        now = datetime.now(timezone.utc)

        if project.created_at is None:
            project.created_at = now

        if project.updated_at is None:
            project.updated_at = now

        self.storage.create_workspace(project)

        # Read the saved record back so the caller receives the persisted
        # product, not merely the original submission.
        return self.storage.load_product(project.product_id)

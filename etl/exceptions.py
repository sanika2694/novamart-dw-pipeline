from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ETLError(Exception):
    """Base exception for all NovaMart ETL failures."""

    def __init__(self, message: str, stage: str = "etl", context: dict[str, Any] | None = None):
        super().__init__(message)
        self.stage = stage
        self.context = context or {}


class DatabaseConnectionError(ETLError):
    """Connection pooling, auth, or transaction boundary failures."""


class ExtractionError(ETLError):
    """Source OLTP query or extraction failures."""


class TransformationError(ETLError):
    """Data cleaning, type coercion, or SCD2 logic failures."""


class ValidationError(TransformationError):
    """Schema, null, duplicate, range, or date-rule failures."""


class LoadError(ETLError):
    """Target DW insert, merge, or surrogate-key mapping failures."""


class ReconciliationError(ETLError):
    """Source-vs-target count or rejected-record threshold failures."""


@dataclass
class ValidationReport:
    valid_rows: list[dict[str, Any]] = field(default_factory=list)
    rejected_rows: list[dict[str, Any]] = field(default_factory=list)
    reasons: dict[str, int] = field(default_factory=dict)

    def reject(self, row: dict[str, Any], reason: str) -> None:
        self.rejected_rows.append({"row": row, "reason": reason})
        self.reasons[reason] = self.reasons.get(reason, 0) + 1
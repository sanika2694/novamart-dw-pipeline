from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from etl.db_manager import DatabaseManager
from etl.exceptions import (
    DatabaseConnectionError,
    ETLError,
    ExtractionError,
    LoadError,
    TransformationError,
)
from etl.validators import build_reconciliation


@dataclass
class JobMetrics:
    job_name: str
    status: str = "PENDING"
    extracted: int = 0
    cleaned: int = 0
    rejected: int = 0
    loaded: int = 0
    duration_sec: float = 0.0
    error: str | None = None
    reconciliation: dict[str, Any] = field(default_factory=dict)


class BaseETL(ABC):
    def __init__(self, oltp_db: DatabaseManager, dw_db: DatabaseManager, logger: logging.Logger | None = None):
        self.oltp_db = oltp_db
        self.dw_db = dw_db
        self.logger = logger or logging.getLogger(self.__class__.__name__)
        self.metrics: dict[str, int] = {"extracted": 0, "cleaned": 0, "rejected": 0, "loaded": 0}

    @property
    @abstractmethod
    def job_name(self) -> str: ...

    @abstractmethod
    def extract(self) -> Any: ...

    @abstractmethod
    def transform(self, rows: Any) -> tuple[Any, int]: ...

    @abstractmethod
    def load(self, rows: Any) -> int: ...

    def target_count(self) -> int:
        return 0

    def run(self) -> JobMetrics:
        start = time.perf_counter()
        self.metrics = {"extracted": 0, "cleaned": 0, "rejected": 0, "loaded": 0}
        metrics = JobMetrics(job_name=self.job_name, status="RUNNING")

        try:
            try:
                raw_rows = self.extract()
            except ETLError:
                raise
            except Exception as exc:
                raise ExtractionError(f"[{self.job_name}] Extraction failed: {exc}", stage="extract") from exc
            metrics.extracted = int(self.metrics.get("extracted") or (len(raw_rows) if hasattr(raw_rows, "__len__") else 0))

            try:
                cleaned_rows, rejected_count = self.transform(raw_rows)
            except ETLError:
                raise
            except Exception as exc:
                raise TransformationError(f"[{self.job_name}] Transformation failed: {exc}", stage="transform") from exc
            metrics.cleaned = int(self.metrics.get("cleaned") or (len(cleaned_rows) if hasattr(cleaned_rows, "__len__") else 0))
            metrics.rejected = int(rejected_count)

            try:
                with self.dw_db.transaction() as conn:
                    loaded = (
                        self.load_with_conn(conn, cleaned_rows)
                        if hasattr(self, "load_with_conn")
                        else self.load(cleaned_rows)
                    )
                metrics.loaded = int(loaded or 0)
                self.metrics["loaded"] = metrics.loaded
            except DatabaseConnectionError:
                raise
            except ETLError:
                raise
            except Exception as exc:
                raise LoadError(f"[{self.job_name}] Load failed (rolled back): {exc}", stage="load") from exc

            recon = build_reconciliation(
                job_name=self.job_name,
                source_count=metrics.extracted,
                target_count=self.target_count(),
                rejected_count=metrics.rejected,
            )
            metrics.reconciliation = recon
            metrics.status = "SUCCESS"
            self.logger.info(
                "JOB=%s status=%s extracted=%d cleaned=%d rejected=%d loaded=%d recon=%s",
                metrics.job_name,
                metrics.status,
                metrics.extracted,
                metrics.cleaned,
                metrics.rejected,
                metrics.loaded,
                recon["reconciliation_status"],
            )
        except ETLError as exc:
            metrics.status = "FAILED"
            metrics.error = f"{exc.__class__.__name__}({exc.stage}): {exc}"
            self.logger.exception("JOB=%s failed: %s", metrics.job_name, metrics.error)
        finally:
            metrics.duration_sec = round(time.perf_counter() - start, 3)

        return metrics
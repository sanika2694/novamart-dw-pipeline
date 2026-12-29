from abc import ABC, abstractmethod
import logging
import time
from typing import Any
from etl.db_manager import DatabaseManager, TransformationError


class BaseETL(ABC):
    def __init__(self, oltp_db: DatabaseManager, dw_db: DatabaseManager, logger: logging.Logger):
        self.oltp_db = oltp_db
        self.dw_db = dw_db
        self.logger = logger
        self.metrics = {
            "extracted": 0,
            "cleaned": 0,
            "loaded": 0,
            "errors": 0,
            "runtime_sec": 0.0,
        }

    @abstractmethod
    def extract(self) -> Any:
        pass

    @abstractmethod
    def transform(self, raw_data: Any) -> Any:
        pass

    @abstractmethod
    def load(self, transformed_data: Any) -> int:
        pass

    def run(self) -> dict:
        start = time.perf_counter()
        name = self.__class__.__name__
        try:
            raw = self.extract()
            cleaned = self.transform(raw)
            loaded = self.load(cleaned)
            self.metrics["loaded"] = loaded
        except TransformationError as exc:
            self.metrics["errors"] += 1
            self.logger.error("[%s] Transformation error: %s", name, exc)
            raise
        finally:
            self.metrics["runtime_sec"] = round(time.perf_counter() - start, 3)
            self.logger.info(
                "[%s] extracted=%s cleaned=%s loaded=%s errors=%s runtime_sec=%s",
                name,
                self.metrics["extracted"],
                self.metrics["cleaned"],
                self.metrics["loaded"],
                self.metrics["errors"],
                self.metrics["runtime_sec"],
            )
        return self.metrics
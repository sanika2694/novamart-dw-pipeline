from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from etl.db_manager import DatabaseManager
from etl.dimension_etl import CustomerETL, DateDimensionETL, ProductETL, StoreETL
from etl.exceptions import ETLError
from etl.fact_etl import SalesETL

load_dotenv()


def setup_logger() -> logging.Logger:
    log_path = Path(os.getenv("LOG_FILE", "logs/etl_pipeline.log"))
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("novamart_etl")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


def _normalize_metric(job_name: str, metrics: Any) -> dict[str, Any]:
    if is_dataclass(metrics):
        data = asdict(metrics)
    elif isinstance(metrics, dict):
        data = dict(metrics)
    else:
        data = {"status": "SUCCESS", "value": metrics}

    return {
        "job": data.get("job_name") or data.get("job") or job_name,
        "status": data.get("status", "SUCCESS"),
        "extracted": int(data.get("extracted", 0) or 0),
        "cleaned": int(data.get("cleaned", 0) or 0),
        "rejected": int(data.get("rejected", 0) or 0),
        "loaded": int(data.get("loaded", 0) or 0),
        "duration_sec": float(data.get("duration_sec", 0.0) or 0.0),
        "error": data.get("error"),
        "reconciliation": data.get("reconciliation", {}),
    }


def _build_db_managers() -> tuple[DatabaseManager, DatabaseManager]:

    oltp_db = DatabaseManager(
        database=os.getenv("OLTP_DB", "novamart_oltp")
    )

    dw_db = DatabaseManager(
        database=os.getenv("DW_DB", "novamart_dw")
    )

    return oltp_db, dw_db

def run_pipeline(fail_fast: bool = True) -> list[dict[str, Any]]:
    logger = setup_logger()
    oltp_db, dw_db = _build_db_managers()

    pipelines = [
        DateDimensionETL(oltp_db, dw_db, logger, start_date="2024-01-01", end_date="2027-12-31"),
        CustomerETL(oltp_db, dw_db, logger),
        ProductETL(oltp_db, dw_db, logger),
        StoreETL(oltp_db, dw_db, logger),
        SalesETL(oltp_db, dw_db, logger),
    ]

    pipeline_start = time.perf_counter()
    results: list[dict[str, Any]] = []

    for job in pipelines:
        job_name = job.__class__.__name__
        raw_metrics = job.run()
        entry = _normalize_metric(job_name, raw_metrics)
        results.append(entry)

        if entry["status"] == "FAILED" and fail_fast:
            logger.error("Fail-fast triggered at %s: %s", job_name, entry.get("error"))
            break

    total_duration = round(time.perf_counter() - pipeline_start, 3)
    overall_status = "SUCCESS" if all(r["status"] == "SUCCESS" for r in results) else "FAILED"

    summary = {
        "overall_status": overall_status,
        "total_duration_sec": total_duration,
        "jobs_executed": len(results),
        "total_extracted": sum(r["extracted"] for r in results),
        "total_cleaned": sum(r["cleaned"] for r in results),
        "total_rejected": sum(r["rejected"] for r in results),
        "total_loaded": sum(r["loaded"] for r in results),
        "jobs": results,
    }
    logger.info("PIPELINE_SUMMARY %s", json.dumps(summary))

    if overall_status == "FAILED":
        raise ETLError("Pipeline aborted due to failed job", stage="orchestrator", context=summary)

    return results


if __name__ == "__main__":
    run_pipeline()
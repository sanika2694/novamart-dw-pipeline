
from __future__ import annotations

import json
import logging
import os
import time
import traceback

from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from etl.db_manager import DatabaseManager
from etl.dimension_etl import (
    CustomerETL,
    DateDimensionETL,
    ProductETL,
    StoreETL
)
from etl.exceptions import ETLError
from etl.fact_etl import SalesETL


load_dotenv()


# --------------------------------------------------
# 1. LOGGER CONFIGURATION
# --------------------------------------------------

def setup_logger() -> logging.Logger:

    log_path = Path(
        os.getenv("LOG_FILE", "logs/etl_pipeline.log")
    )

    log_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    logger = logging.getLogger("novamart_etl")

    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # File logging
    file_handler = logging.FileHandler(
        log_path,
        encoding="utf-8"
    )

    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    # Console logging
    console_handler = logging.StreamHandler()

    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    logger.propagate = False

    return logger


# --------------------------------------------------
# 2. NORMALIZE METRICS
# --------------------------------------------------

def _normalize_metric(
    job_name: str,
    metrics: Any
) -> dict[str, Any]:

    if is_dataclass(metrics):
        data = asdict(metrics)

    elif isinstance(metrics, dict):
        data = dict(metrics)

    else:
        data = {
            "status": "SUCCESS",
            "value": metrics
        }

    return {
        "job": data.get("job_name")
                or data.get("job")
                or job_name,

        "status": data.get("status", "SUCCESS"),

        "extracted": int(
            data.get("extracted", 0) or 0
        ),

        "cleaned": int(
            data.get("cleaned", 0) or 0
        ),

        "rejected": int(
            data.get("rejected", 0) or 0
        ),

        "loaded": int(
            data.get("loaded", 0) or 0
        ),

        "duration_sec": float(
            data.get("duration_sec", 0.0) or 0.0
        ),

        "error": data.get("error"),

        "reconciliation": data.get(
            "reconciliation", {}
        ),
    }


# --------------------------------------------------
# 3. DATABASE MANAGER
# --------------------------------------------------

def _build_db_managers():

    logger = logging.getLogger("novamart_etl")

    logger.info("Initializing database connections")

    oltp_db = DatabaseManager(
        database=os.getenv(
            "OLTP_DB",
            "novamart_oltp"
        )
    )

    dw_db = DatabaseManager(
        database=os.getenv(
            "DW_DB",
            "novamart_dw"
        )
    )

    logger.info("Database managers initialized")

    return oltp_db, dw_db


# --------------------------------------------------
# 4. PIPELINE EXECUTION
# --------------------------------------------------

def run_pipeline(
    fail_fast: bool = True
) -> list[dict[str, Any]]:

    logger = setup_logger()

    pipeline_start = time.perf_counter()

    results: list[dict[str, Any]] = []

    logger.info("=" * 70)
    logger.info("NOVAMART ETL PIPELINE STARTED")
    logger.info("=" * 70)

    logger.info(
        "Configuration | fail_fast=%s",
        fail_fast
    )

    oltp_db = None
    dw_db = None

    try:

        # Database initialization
        oltp_db, dw_db = _build_db_managers()

        logger.info(
            "Preparing ETL jobs"
        )

        pipelines = [
            DateDimensionETL(
                oltp_db,
                dw_db,
                logger,
                start_date="2024-01-01",
                end_date="2027-12-31"
            ),

            CustomerETL(
                oltp_db,
                dw_db,
                logger
            ),

            ProductETL(
                oltp_db,
                dw_db,
                logger
            ),

            StoreETL(
                oltp_db,
                dw_db,
                logger
            ),

            SalesETL(
                oltp_db,
                dw_db,
                logger
            ),
        ]

        logger.info(
            "Total ETL jobs scheduled: %d",
            len(pipelines)
        )

        # Execute individual jobs
        for index, job in enumerate(
            pipelines,
            start=1
        ):

            job_name = job.__class__.__name__

            job_start = time.perf_counter()

            logger.info("-" * 60)

            logger.info(
                "JOB STARTED | %d/%d | %s",
                index,
                len(pipelines),
                job_name
            )

            try:

                raw_metrics = job.run()

                entry = _normalize_metric(
                    job_name,
                    raw_metrics
                )

                results.append(entry)

                actual_duration = round(
                    time.perf_counter() - job_start,
                    3
                )

                logger.info(
                    "JOB FINISHED | %s | Status=%s",
                    job_name,
                    entry["status"]
                )

                logger.info(
                    "JOB METRICS | %s | "
                    "Extracted=%d | Cleaned=%d | "
                    "Rejected=%d | Loaded=%d",
                    job_name,
                    entry["extracted"],
                    entry["cleaned"],
                    entry["rejected"],
                    entry["loaded"]
                )

                logger.info(
                    "JOB DURATION | %s | %.3f seconds",
                    job_name,
                    actual_duration
                )

                logger.info(
                    "JOB RECONCILIATION | %s | %s",
                    job_name,
                    json.dumps(
                        entry["reconciliation"],
                        default=str
                    )
                )

                if entry["status"] == "FAILED":

                    logger.error(
                        "JOB FAILED | %s | Error=%s",
                        job_name,
                        entry["error"]
                    )

                    if fail_fast:

                        logger.error(
                            "FAIL-FAST ACTIVATED | "
                            "Stopping remaining ETL jobs"
                        )

                        break

            except Exception as exc:

                actual_duration = round(
                    time.perf_counter() - job_start,
                    3
                )

                logger.exception(
                    "JOB EXCEPTION | %s | %s",
                    job_name,
                    str(exc)
                )

                entry = {
                    "job": job_name,
                    "status": "FAILED",
                    "extracted": 0,
                    "cleaned": 0,
                    "rejected": 0,
                    "loaded": 0,
                    "duration_sec": actual_duration,
                    "error": str(exc),
                    "reconciliation": {}
                }

                results.append(entry)

                if fail_fast:
                    logger.error(
                        "FAIL-FAST ACTIVATED | "
                        "Pipeline stopped at %s",
                        job_name
                    )
                    break

        # ------------------------------------------
        # 5. PIPELINE SUMMARY
        # ------------------------------------------

        total_duration = round(
            time.perf_counter() - pipeline_start,
            3
        )

        overall_status = (
            "SUCCESS"
            if (
                len(results) == len(pipelines)
                and all(
                    r["status"] == "SUCCESS"
                    for r in results
                )
            )
            else "FAILED"
        )

        summary = {

            "overall_status": overall_status,

            "total_duration_sec": total_duration,

            "jobs_scheduled": len(pipelines),

            "jobs_executed": len(results),

            "jobs_successful": sum(
                r["status"] == "SUCCESS"
                for r in results
            ),

            "jobs_failed": sum(
                r["status"] == "FAILED"
                for r in results
            ),

            "total_extracted": sum(
                r["extracted"] for r in results
            ),

            "total_cleaned": sum(
                r["cleaned"] for r in results
            ),

            "total_rejected": sum(
                r["rejected"] for r in results
            ),

            "total_loaded": sum(
                r["loaded"] for r in results
            ),

            "jobs": results
        }

        logger.info(
            "PIPELINE_SUMMARY %s",
            json.dumps(
                summary,
                default=str
            )
        )

        logger.info("=" * 70)

        logger.info(
            "NOVAMART PIPELINE STATUS: %s",
            overall_status
        )

        logger.info(
            "TOTAL EXECUTION TIME: %.3f seconds",
            total_duration
        )

        logger.info(
            "NOVAMART ETL PIPELINE FINISHED"
        )

        logger.info("=" * 70)

        if overall_status == "FAILED":

            raise ETLError(
                "Pipeline failed or one or more jobs were not executed",
                stage="orchestrator",
                context=summary
            )

        return results

    except Exception:

        logger.exception(
            "PIPELINE EXECUTION FAILED"
        )

        raise

    finally:

        # Database resource cleanup
        logger.info(
            "Starting database resource cleanup"
        )

        for name, db in [
            ("OLTP", oltp_db),
            ("DW", dw_db)
        ]:

            if db is not None:

                try:

                    close_method = getattr(
                        db,
                        "close",
                        None
                    )

                    if callable(close_method):
                        close_method()

                    logger.info(
                        "%s database cleanup completed",
                        name
                    )

                except Exception:

                    logger.exception(
                        "%s database cleanup failed",
                        name
                    )

        logger.info(
            "Pipeline execution lifecycle completed"
        )


# --------------------------------------------------
# 6. MAIN ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":

    try:

        run_pipeline()

    except Exception:

        logging.getLogger(
            "novamart_etl"
        ).exception(
            "Application terminated with an error"
        )

        raise

import logging
import os
from pathlib import Path
from dotenv import load_dotenv

from etl.db_manager import DatabaseManager
from etl.dimension_etl import CustomerETL, DateDimensionETL, ProductETL, StoreETL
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


def run_pipeline() -> list[dict]:
    logger = setup_logger()
    oltp_db = DatabaseManager(database=os.getenv("OLTP_DB", "novamart_oltp"))
    dw_db = DatabaseManager(database=os.getenv("DW_DB", "novamart_dw"))

    pipelines = [
        DateDimensionETL(oltp_db, dw_db, logger, start_date="2024-01-01", end_date="2027-12-31"),
        CustomerETL(oltp_db, dw_db, logger),
        ProductETL(oltp_db, dw_db, logger),
        StoreETL(oltp_db, dw_db, logger),
        SalesETL(oltp_db, dw_db, logger),
    ]

    results = []
    for job in pipelines:
        metrics = job.run()
        results.append({"job": job.__class__.__name__, **metrics})
    return results


if __name__ == "__main__":
    run_pipeline()
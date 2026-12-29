from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable

from etl.exceptions import ValidationReport


def parse_valid_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    return None


def validate_customer_rows(rows: Iterable[dict[str, Any]]) -> ValidationReport:
    report = ValidationReport()
    seen_keys: set[tuple[str, str]] = set()

    for raw in rows:
        row = dict(raw)
        name = str(row.get("full_name") or "").strip()
        email = str(row.get("email") or "").strip().lower()
        city = str(row.get("city") or "").strip()

        if not name:
            report.reject(row, "missing_full_name")
            continue
        if row.get("customer_id") is None:
            report.reject(row, "missing_customer_id")
            continue

        dedup_key = (name.lower(), email)
        if email and dedup_key in seen_keys:
            report.reject(row, "duplicate_customer_email_name")
            continue
        if email:
            seen_keys.add(dedup_key)

        row["full_name"] = " ".join(name.split()).title()
        row["email"] = email or "unknown@novamart.local"
        row["city"] = city.title() if city else "Unknown"
        report.valid_rows.append(row)

    return report


def validate_sales_rows(rows: Iterable[dict[str, Any]]) -> ValidationReport:
    report = ValidationReport()

    for raw in rows:
        row = dict(raw)
        try:
            qty = int(row["quantity_sold"])
            price = float(row["unit_price"])
            discount = float(row.get("discount_amount") or 0.0)
        except (KeyError, TypeError, ValueError):
            report.reject(row, "invalid_numeric_type")
            continue

        order_date = parse_valid_date(row.get("order_date"))
        if order_date is None:
            report.reject(row, "invalid_order_date")
            continue
        if qty <= 0:
            report.reject(row, "non_positive_quantity")
            continue
        if price < 0:
            report.reject(row, "negative_unit_price")
            continue
        if row.get("customer_id") is None or row.get("product_id") is None or row.get("store_id") is None:
            report.reject(row, "missing_foreign_key")
            continue

        row["quantity_sold"] = qty
        row["unit_price"] = price
        row["discount_amount"] = max(0.0, discount)
        row["total_revenue"] = round((qty * price) - row["discount_amount"], 2)
        row["order_date"] = order_date
        report.valid_rows.append(row)

    return report


def build_reconciliation(
    job_name: str,
    source_count: int,
    target_count: int,
    rejected_count: int,
    tolerance: int = 0,
) -> dict[str, Any]:
    variance = abs(source_count - (target_count + rejected_count))
    status = "MATCH" if variance <= tolerance else "MISMATCH"
    return {
        "job": job_name,
        "source_count": source_count,
        "target_count": target_count,
        "rejected_count": rejected_count,
        "variance": variance,
        "reconciliation_status": status,
    }
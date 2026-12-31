
import pandas as pd

from etl.base_etl import BaseETL
from etl.exceptions import TransformationError
from etl.validators import validate_sales_rows


class SalesETL(BaseETL):

    @property
    def job_name(self) -> str:
        return "sales_etl"

    # --------------------------------------------------
    # EXTRACT
    # --------------------------------------------------
    def extract(self):

        with self.oltp_db.get_cursor(dictionary=True) as cur:

            cur.execute(
                """
                SELECT
                    oi.order_item_id,
                    o.order_id,
                    o.customer_id,
                    c.full_name AS raw_full_name,
                    c.email AS raw_email,
                    o.store_id,
                    o.order_date,
                    oi.product_id,
                    oi.quantity,
                    oi.unit_price,
                    oi.discount_amount
                FROM order_items oi
                JOIN orders o
                    ON oi.order_id = o.order_id
                JOIN customers c
                    ON o.customer_id = c.customer_id
                WHERE o.order_status = 'Completed'
                """
            )

            rows = cur.fetchall()

        self.metrics["extracted"] = len(rows)

        self.logger.info(
            "[SalesETL] Extracted %d sales records",
            len(rows)
        )

        return pd.DataFrame(rows)

    # --------------------------------------------------
    # CUSTOMER SURROGATE KEY RESOLUTION
    # --------------------------------------------------
    @staticmethod
    def _resolve_customer_sk(
        row,
        nk_versions,
        identity_versions,
        current_nk_map,
        current_identity_map
    ):

        order_dt = row.order_date.date()
        nk = int(row.customer_id)

        identity = (
            row.clean_name.strip().lower(),
            row.clean_email.strip().lower()
        )

        versions = nk_versions.get(nk)

        if not versions:
            versions = identity_versions.get(identity)

        if versions:

            for version in versions:

                eff_from = version["effective_from"]

                eff_to = version["effective_to"]

                if hasattr(eff_from, "date"):
                    eff_from = eff_from.date()

                if eff_to is not None and hasattr(eff_to, "date"):
                    eff_to = eff_to.date()

                if (
                    eff_from <= order_dt
                    and (
                        eff_to is None
                        or order_dt < eff_to
                    )
                ):
                    return version["customer_sk"]

            earliest = versions[0]

            earliest_from = earliest["effective_from"]

            if hasattr(earliest_from, "date"):
                earliest_from = earliest_from.date()

            if order_dt < earliest_from:
                return earliest["customer_sk"]

            return versions[-1]["customer_sk"]

        return (
            current_nk_map.get(nk)
            or current_identity_map.get(identity)
        )

    # --------------------------------------------------
    # TRANSFORM
    # --------------------------------------------------
    def transform(self, raw_data: pd.DataFrame):

        if raw_data.empty:

            self.metrics["cleaned"] = 0

            return [], 0

        try:

            df = raw_data.copy()

            # Step 1: Validate sales records

            validation_df = df.rename(
                columns={
                    "quantity": "quantity_sold"
                }
            )

            report = validate_sales_rows(
                validation_df.to_dict("records")
            )

            rejected_count = len(report.rejected_rows)

            self.logger.info(
                "[SalesETL] Validation completed | Valid=%d | Rejected=%d",
                len(report.valid_rows),
                rejected_count
            )

            # Step 2: Keep valid records

            df = pd.DataFrame(report.valid_rows)

            if df.empty:

                self.metrics["cleaned"] = 0

                return [], rejected_count

            df = df.rename(
                columns={
                    "quantity_sold": "quantity"
                }
            )

            # Step 3: Clean customer details

            df["clean_name"] = (
                df["raw_full_name"]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.title()
            )

            df["clean_email"] = (
                df["raw_email"]
                .fillna("unknown@novamart.local")
                .astype(str)
                .str.strip()
                .str.lower()
                .replace(
                    "",
                    "unknown@novamart.local"
                )
            )

            # Step 4: Generate date key

            df["order_date"] = pd.to_datetime(
                df["order_date"],
                errors="raise"
            )

            df["date_key"] = (
                df["order_date"]
                .dt.strftime("%Y%m%d")
                .astype(int)
            )

            # Step 5: Calculate revenue

            df["quantity"] = pd.to_numeric(
                df["quantity"],
                errors="raise"
            )

            df["unit_price"] = pd.to_numeric(
                df["unit_price"],
                errors="raise"
            )

            df["discount_amount"] = pd.to_numeric(
                df["discount_amount"],
                errors="coerce"
            ).fillna(0)

            df["total_revenue"] = (
                df["quantity"] * df["unit_price"]
                - df["discount_amount"]
            ).clip(lower=0.0)

            # Step 6: Fetch dimension surrogate keys

            with self.dw_db.get_cursor(
                dictionary=True
            ) as cur:

                # Customer SCD Type 2 versions

                cur.execute(
                    """
                    SELECT
                        customer_sk,
                        customer_nk,
                        full_name,
                        email,
                        effective_from,
                        effective_to,
                        is_current
                    FROM dim_customer
                    ORDER BY customer_nk, effective_from
                    """
                )

                customer_rows = cur.fetchall()

                # Product dimension

                cur.execute(
                    """
                    SELECT product_nk, product_sk
                    FROM dim_product
                    """
                )

                product_rows = cur.fetchall()

                # Store dimension

                cur.execute(
                    """
                    SELECT store_nk, store_sk
                    FROM dim_store
                    """
                )

                store_rows = cur.fetchall()

            # Step 7: Build lookup dictionaries

            nk_versions = {}
            identity_versions = {}

            current_nk_map = {}
            current_identity_map = {}

            for version in customer_rows:

                nk = int(version["customer_nk"])

                customer_sk = int(version["customer_sk"])

                nk_versions.setdefault(
                    nk, []
                ).append(version)

                identity = (
                    str(version["full_name"] or "")
                    .strip()
                    .lower(),

                    str(version["email"] or "")
                    .strip()
                    .lower()
                )

                identity_versions.setdefault(
                    identity, []
                ).append(version)

                if version["is_current"]:

                    current_nk_map[nk] = customer_sk

                    current_identity_map[
                        identity
                    ] = customer_sk

            prod_map = {
                int(row["product_nk"]):
                int(row["product_sk"])
                for row in product_rows
            }

            store_map = {
                int(row["store_nk"]):
                int(row["store_sk"])
                for row in store_rows
            }

            # Step 8: Resolve surrogate keys and build fact rows

            transformed_data = []

            missing_keys = []

            for row in df.itertuples(index=False):

                customer_sk = self._resolve_customer_sk(
                    row,
                    nk_versions,
                    identity_versions,
                    current_nk_map,
                    current_identity_map
                )

                product_sk = prod_map.get(
                    int(row.product_id)
                )

                store_sk = store_map.get(
                    int(row.store_id)
                )

                if (
                    customer_sk is None
                    or product_sk is None
                    or store_sk is None
                ):

                    missing_keys.append(
                        {
                            "order_id": row.order_id,
                            "customer_id": row.customer_id,
                            "product_id": row.product_id,
                            "store_id": row.store_id
                        }
                    )

                    continue

                transformed_data.append(
                    (
                        int(row.order_id),
                        int(row.order_item_id),
                        int(row.date_key),
                        int(customer_sk),
                        int(product_sk),
                        int(store_sk),
                        int(row.quantity),
                        float(row.unit_price),
                        float(row.discount_amount),
                        float(row.total_revenue)
                    )
                )

            # Step 9: Check missing dimension keys

            if missing_keys:

                raise TransformationError(
                    "Missing dimension surrogate keys. "
                    f"Examples: {missing_keys[:5]}"
                )

            self.metrics["cleaned"] = len(transformed_data)

            self.logger.info(
                "[SalesETL] Transformation completed | "
                "Cleaned=%d | Rejected=%d",
                len(transformed_data),
                rejected_count
            )

            # IMPORTANT: Return both values

            return transformed_data, rejected_count

        except TransformationError:

            raise

        except Exception as exc:

            self.logger.exception(
                "[SalesETL] Transformation failed"
            )

            raise TransformationError(
                f"Sales transformation failed: {exc}",
                stage="transform"
            ) from exc

    # --------------------------------------------------
    # LOAD
    # --------------------------------------------------
    def _upsert_fact(self, cur, transformed_data) -> int:

        if not transformed_data:
            return 0

        sql = """
            INSERT INTO fact_sales (
                order_id,
                order_item_id,
                date_key,
                customer_sk,
                product_sk,
                store_sk,
                quantity_sold,
                unit_price,
                discount_amount,
                total_revenue
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            ON DUPLICATE KEY UPDATE
                date_key = VALUES(date_key),
                customer_sk = VALUES(customer_sk),
                product_sk = VALUES(product_sk),
                store_sk = VALUES(store_sk),
                quantity_sold = VALUES(quantity_sold),
                unit_price = VALUES(unit_price),
                discount_amount = VALUES(discount_amount),
                total_revenue = VALUES(total_revenue)
        """

        cur.executemany(
            sql,
            transformed_data
        )

        return cur.rowcount

    def load(self, transformed_data):

        if not transformed_data:
            return 0

        with self.dw_db.get_cursor() as cur:

            return self._upsert_fact(
                cur,
                transformed_data
            )

    def load_with_conn(self, conn, transformed_data):

        if not transformed_data:
            return 0

        cur = conn.cursor()

        try:

            return self._upsert_fact(
                cur,
                transformed_data
            )

        finally:

            cur.close()

    # --------------------------------------------------
    # TARGET COUNT
    # --------------------------------------------------
    def target_count(self) -> int:

        with self.dw_db.get_cursor(
            dictionary=True
        ) as cur:

            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM fact_sales
                """
            )

            row = cur.fetchone()

            return int(
                row["cnt"] if row else 0
            )

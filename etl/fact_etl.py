import pandas as pd

from etl.base_etl import BaseETL
from etl.exceptions import TransformationError

class SalesETL(BaseETL):
    @property
    def job_name(self) -> str:
        return "sales_etl"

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
                JOIN orders o ON oi.order_id = o.order_id
                JOIN customers c ON o.customer_id = c.customer_id
                WHERE o.order_status = 'Completed'
                """
            )
            rows = cur.fetchall()
        self.metrics["extracted"] = len(rows)
        return pd.DataFrame(rows)

    @staticmethod
    def _resolve_customer_sk(
        row,
        nk_versions: dict[int, list[dict]],
        identity_versions: dict[tuple[str, str], list[dict]],
        current_nk_map: dict[int, int],
        current_identity_map: dict[tuple[str, str], int],
    ):
        order_dt = row.order_date.date()
        nk = int(row.customer_id)
        identity = (row.clean_name, row.clean_email)

        versions = nk_versions.get(nk)
        if not versions and identity in identity_versions:
            versions = identity_versions[identity]

        if versions:
            for v in versions:
                eff_from = v["effective_from"].date() if hasattr(v["effective_from"], "date") else v["effective_from"]
                eff_to = v["effective_to"].date() if hasattr(v["effective_to"], "date") else v["effective_to"]
                if eff_from <= order_dt and (eff_to is None or order_dt < eff_to):
                    return v["customer_sk"]
            earliest = versions[0]
            earliest_from = (
                earliest["effective_from"].date()
                if hasattr(earliest["effective_from"], "date")
                else earliest["effective_from"]
            )
            if order_dt < earliest_from:
                return earliest["customer_sk"]
            return versions[-1]["customer_sk"]

        return current_nk_map.get(nk) or current_identity_map.get(identity)

    def transform(self, raw_data: pd.DataFrame):
        if raw_data.empty:
            self.metrics["cleaned"] = 0
            return [], 0
        try:
            df = raw_data.copy()
            df["order_date"] = pd.to_datetime(df["order_date"])
            df["date_key"] = df["order_date"].dt.strftime("%Y%m%d").astype(int)
            df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0).astype(int)
            df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce").fillna(0.0)
            df["discount_amount"] = pd.to_numeric(df["discount_amount"], errors="coerce").fillna(0.0)

            neg_count = int((df["discount_amount"] < 0).sum())
            if neg_count:
                self.logger.warning("[SalesETL] Clipped %d negative discounts to 0.00", neg_count)
            df["discount_amount"] = df["discount_amount"].clip(lower=0.0)
            df["total_revenue"] = ((df["quantity"] * df["unit_price"]) - df["discount_amount"]).clip(lower=0.0)

            df["clean_name"] = df["raw_full_name"].fillna("").str.strip().str.title()
            df["clean_email"] = (
                df["raw_email"]
                .fillna("unknown@novamart.local")
                .str.strip()
                .str.lower()
                .replace("", "unknown@novamart.local")
            )

            with self.dw_db.get_cursor(dictionary=True) as cur:
                cur.execute(
                    """
                    SELECT
                        customer_nk,
                        full_name,
                        email,
                        customer_sk,
                        effective_from,
                        effective_to,
                        is_current
                    FROM dim_customer
                    ORDER BY customer_nk, effective_from ASC, customer_sk ASC
                    """
                )
                dim_custs = cur.fetchall()

                nk_versions: dict[int, list[dict]] = {}
                identity_versions: dict[tuple[str, str], list[dict]] = {}
                current_nk_map: dict[int, int] = {}
                current_identity_map: dict[tuple[str, str], int] = {}

                for r in dim_custs:
                    nk = int(r["customer_nk"])
                    identity = (str(r["full_name"] or "").strip().title(), str(r["email"] or "").strip().lower())
                    nk_versions.setdefault(nk, []).append(r)
                    identity_versions.setdefault(identity, []).append(r)
                    if r.get("is_current"):
                        current_nk_map[nk] = r["customer_sk"]
                        current_identity_map[identity] = r["customer_sk"]

                cur.execute("SELECT product_nk, product_sk FROM dim_product")
                prod_map = {r["product_nk"]: r["product_sk"] for r in cur.fetchall()}

                cur.execute("SELECT store_nk, store_sk FROM dim_store")
                store_map = {r["store_nk"]: r["store_sk"] for r in cur.fetchall()}

            df["customer_sk"] = [
                self._resolve_customer_sk(
                    r,
                    nk_versions,
                    identity_versions,
                    current_nk_map,
                    current_identity_map,
                )
                for r in df.itertuples(index=False)
            ]

            df["product_sk"] = df["product_id"].map(prod_map)
            df["store_sk"] = df["store_id"].map(store_map)

            missing_keys = int(df[["customer_sk", "product_sk", "store_sk"]].isna().any(axis=1).sum())
            if missing_keys:
                raise TransformationError(f"{missing_keys} fact rows could not map to dimension surrogate keys")

            self.metrics["cleaned"] = len(df)
            rows = [
                (
                    int(r.order_id),
                    int(r.order_item_id),
                    int(r.date_key),
                    int(r.customer_sk),
                    int(r.product_sk),
                    int(r.store_sk),
                    int(r.quantity),
                    float(r.unit_price),
                    float(r.discount_amount),
                    float(r.total_revenue),
                )
                for r in df.itertuples(index=False)
            ]
            return rows, 0
        except TransformationError:
            raise
        except Exception as exc:
            raise TransformationError(f"Sales transformation failed: {exc}") from exc

    def _upsert_fact(self, cur, transformed_data) -> int:
        if not transformed_data:
            return 0
        sql = """
            INSERT INTO fact_sales (
                order_id, order_item_id, date_key, customer_sk, product_sk, store_sk,
                quantity_sold, unit_price, discount_amount, total_revenue
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
        cur.executemany(sql, transformed_data)
        return cur.rowcount

    def load(self, transformed_data):
        with self.dw_db.get_cursor() as cur:
            return self._upsert_fact(cur, transformed_data)

    def load_with_conn(self, conn, transformed_data):
        cur = conn.cursor()
        try:
            return self._upsert_fact(cur, transformed_data)
        finally:
            cur.close()

    def target_count(self) -> int:
        with self.dw_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM fact_sales")
            row = cur.fetchone()
            return int(row["cnt"] if row else 0)
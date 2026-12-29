import pandas as pd
from etl.base_etl import BaseETL
from etl.db_manager import TransformationError


class SalesETL(BaseETL):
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

    def transform(self, raw_data: pd.DataFrame):
        if raw_data.empty:
            return []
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
                    "SELECT customer_nk, full_name, email, customer_sk FROM dim_customer WHERE is_current = TRUE"
                )
                dim_custs = cur.fetchall()
                cust_nk_map = {r["customer_nk"]: r["customer_sk"] for r in dim_custs}
                cust_identity_map = {(r["full_name"], r["email"]): r["customer_sk"] for r in dim_custs}

                cur.execute("SELECT product_nk, product_sk FROM dim_product")
                prod_map = {r["product_nk"]: r["product_sk"] for r in cur.fetchall()}

                cur.execute("SELECT store_nk, store_sk FROM dim_store")
                store_map = {r["store_nk"]: r["store_sk"] for r in cur.fetchall()}

            df["customer_sk"] = df["customer_id"].map(cust_nk_map)
            unmapped_mask = df["customer_sk"].isna()
            if unmapped_mask.any():
                df.loc[unmapped_mask, "customer_sk"] = [
                    cust_identity_map.get((r.clean_name, r.clean_email))
                    for r in df.loc[unmapped_mask].itertuples(index=False)
                ]

            df["product_sk"] = df["product_id"].map(prod_map)
            df["store_sk"] = df["store_id"].map(store_map)

            missing_keys = df[["customer_sk", "product_sk", "store_sk"]].isna().any(axis=1).sum()
            if missing_keys:
                raise TransformationError(f"{missing_keys} fact rows could not map to dimension surrogate keys")

            self.metrics["cleaned"] = len(df)
            return [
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
        except TransformationError:
            raise
        except Exception as exc:
            raise TransformationError(f"Sales transformation failed: {exc}") from exc

    def load(self, transformed_data):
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
        with self.dw_db.get_cursor() as cur:
            cur.executemany(sql, transformed_data)
            return cur.rowcount
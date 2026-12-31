import hashlib
import pandas as pd

from etl.base_etl import BaseETL
from etl.exceptions import TransformationError
from etl.validators import validate_customer_rows

class DateDimensionETL(BaseETL):
    def __init__(self, oltp_db, dw_db, logger, start_date="2024-01-01", end_date="2027-12-31"):
        super().__init__(oltp_db, dw_db, logger)
        self.start_date = start_date
        self.end_date = end_date

    @property
    def job_name(self) -> str:
        return "date_dimension_etl"

    def extract(self):
        dates = pd.date_range(start=self.start_date, end=self.end_date, freq="D")
        self.metrics["extracted"] = len(dates)
        return dates

    def transform(self, raw_data):
        rows = []
        for dt in raw_data:
            rows.append(
                (
                    int(dt.strftime("%Y%m%d")),
                    dt.date(),
                    int(dt.day),
                    int(dt.month),
                    dt.strftime("%B"),
                    int(dt.quarter),
                    int(dt.year),
                    bool(dt.weekday() >= 5),
                )
            )
        self.metrics["cleaned"] = len(rows)
        return rows, 0

    def load(self, transformed_data):
        sql = """
            INSERT IGNORE INTO dim_date
            (date_key, full_date, day_of_month, month_num, month_name, quarter_num, year_num, is_weekend)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        with self.dw_db.get_cursor() as cur:
            cur.executemany(sql, transformed_data)
            return cur.rowcount

    def load_with_conn(self, conn, transformed_data):
        if not transformed_data:
            return 0
        sql = """
            INSERT IGNORE INTO dim_date
            (date_key, full_date, day_of_month, month_num, month_name, quarter_num, year_num, is_weekend)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        cur = conn.cursor()
        try:
            cur.executemany(sql, transformed_data)
            return cur.rowcount
        finally:
            cur.close()

    def target_count(self) -> int:
        with self.dw_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM dim_date")
            row = cur.fetchone()
            return int(row["cnt"] if row else 0)


class CustomerETL(BaseETL):
    @property
    def job_name(self) -> str:
        return "customer_etl"

    @staticmethod
    def _hash_row(name: str, email: str, city: str, tier: str) -> str:
        payload = f"{name}|{email}|{city}|{tier}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def extract(self):
        with self.oltp_db.get_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT customer_id, full_name, email, city, loyalty_tier, signup_date
                FROM customers
                ORDER BY customer_id
                """
            )
            rows = cur.fetchall()
        self.metrics["extracted"] = len(rows)
        return pd.DataFrame(rows)

 
    def transform(self, raw_data: pd.DataFrame):

        if raw_data.empty:
            self.metrics["cleaned"] = 0
            return [], 0

        try:
            # Step 1: DataFrame to dictionary records
            records = raw_data.to_dict("records")

            # Step 2: Apply validation
            report = validate_customer_rows(records)

            # Step 3: Log validation results
            self.logger.info(
                "[CustomerETL] Validation completed | "
                "Valid=%d | Rejected=%d | Reasons=%s",
                len(report.valid_rows),
                len(report.rejected_rows),
                report.reasons
            )

            # Step 4: Convert valid records back to DataFrame
            df = pd.DataFrame(report.valid_rows)

            if df.empty:
                self.metrics["cleaned"] = 0
                return [], len(report.rejected_rows)

            # Step 5: Standardize loyalty tier
            df["loyalty_tier"] = (
                df["loyalty_tier"]
                .fillna("Bronze")
                .str.strip()
                .str.title()
            )

            # Step 6: Generate hash for SCD Type 2
            df["row_hash"] = [
                self._hash_row(
                    r.full_name,
                    r.email,
                    r.city,
                    r.loyalty_tier
                )
                for r in df.itertuples(index=False)
            ]

            self.metrics["cleaned"] = len(df)

            return (
                df.to_dict("records"),
                len(report.rejected_rows)
            )

        except Exception as exc:
            raise TransformationError(
                f"Customer transformation failed: {exc}"
            ) from exc

    def _upsert_scd2(self, cur, transformed_data) -> int:
            loaded = 0
            cur.execute("SELECT customer_nk, row_hash FROM dim_customer WHERE is_current = TRUE")
            existing = {r["customer_nk"]: r["row_hash"] for r in cur.fetchall()}

            for row in transformed_data:
                nk = int(row["customer_id"])
                new_hash = row["row_hash"]
                if nk not in existing:
                    cur.execute(
                        """
                        INSERT INTO dim_customer
                        (customer_nk, full_name, email, city, loyalty_tier, signup_date, effective_from, is_current, row_hash)
                        VALUES (%s, %s, %s, %s, %s, %s, CURDATE(), TRUE, %s)
                        """,
                        (
                            nk,
                            row["full_name"],
                            row["email"],
                            row["city"],
                            row["loyalty_tier"],
                            row["signup_date"],
                            new_hash,
                        ),
                    )
                    loaded += 1
                elif existing[nk] != new_hash:
                    cur.execute(
                        """
                        UPDATE dim_customer
                        SET is_current = FALSE, effective_to = CURDATE()
                        WHERE customer_nk = %s AND is_current = TRUE
                        """,
                        (nk,),
                    )
                    cur.execute(
                        """
                        INSERT INTO dim_customer
                        (customer_nk, full_name, email, city, loyalty_tier, signup_date, effective_from, is_current, row_hash)
                        VALUES (%s, %s, %s, %s, %s, %s, CURDATE(), TRUE, %s)
                        """,
                        (
                            nk,
                            row["full_name"],
                            row["email"],
                            row["city"],
                            row["loyalty_tier"],
                            row["signup_date"],
                            new_hash,
                        ),
                    )
                    loaded += 1
            return loaded

    def load(self, transformed_data):
        if not transformed_data:
            return 0
        with self.dw_db.get_cursor(dictionary=True) as cur:
            return self._upsert_scd2(cur, transformed_data)

    def load_with_conn(self, conn, transformed_data):
        if not transformed_data:
            return 0
        cur = conn.cursor(dictionary=True)
        try:
            return self._upsert_scd2(cur, transformed_data)
        finally:
            cur.close()

    def target_count(self) -> int:
        with self.dw_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM dim_customer WHERE is_current = TRUE")
            row = cur.fetchone()
            return int(row["cnt"] if row else 0)


class ProductETL(BaseETL):
    GROUP_MAP = {
        "Electronics": "Consumer Tech",
        "Apparel": "Fashion & Lifestyle",
        "Home & Kitchen": "Home Living",
        "Groceries": "Everyday Essentials",
        "Sports": "Active & Outdoors",
        "Beauty": "Personal Care",
        "Footwear": "Fashion & Lifestyle",
        "Toys & Games": "Kids & Family",
        "Automotive": "Vehicle Care",
        "Books & Stationery": "Media & Office",
    }

    @property
    def job_name(self) -> str:
        return "product_etl"

    def extract(self):
        with self.oltp_db.get_cursor(dictionary=True) as cur:
            cur.execute(
                """
                SELECT p.product_id, p.sku, p.product_name, p.unit_price, c.category_name
                FROM products p
                JOIN categories c ON p.category_id = c.category_id
                """
            )
            rows = cur.fetchall()
        self.metrics["extracted"] = len(rows)
        return pd.DataFrame(rows)

    def transform(self, raw_data: pd.DataFrame):
        if raw_data.empty:
            return [], 0
        df = raw_data.copy()
        df["product_name"] = df["product_name"].fillna("").str.strip().str.title()
        df["category_name"] = df["category_name"].fillna("General").str.strip()
        df["category_group"] = df["category_name"].map(self.GROUP_MAP).fillna("General")
        df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce").clip(lower=0.0)
        self.metrics["cleaned"] = len(df)
        rows = [
            (
                int(r.product_id),
                r.sku,
                r.product_name,
                r.category_name,
                r.category_group,
                float(r.unit_price),
            )
            for r in df.itertuples(index=False)
        ]
        return rows, 0

    def load(self, transformed_data):
        if not transformed_data:
            return 0
        sql = """
            INSERT INTO dim_product (product_nk, sku, product_name, category_name, category_group, unit_price)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                product_name = VALUES(product_name),
                category_name = VALUES(category_name),
                category_group = VALUES(category_group),
                unit_price = VALUES(unit_price)
        """
        with self.dw_db.get_cursor() as cur:
            cur.executemany(sql, transformed_data)
            return cur.rowcount

    def load_with_conn(self, conn, transformed_data):
        if not transformed_data:
            return 0
        sql = """
            INSERT INTO dim_product (product_nk, sku, product_name, category_name, category_group, unit_price)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                product_name = VALUES(product_name),
                category_name = VALUES(category_name),
                category_group = VALUES(category_group),
                unit_price = VALUES(unit_price)
        """
        cur = conn.cursor()
        try:
            cur.executemany(sql, transformed_data)
            return cur.rowcount
        finally:
            cur.close()

    def target_count(self) -> int:
        with self.dw_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM dim_product")
            row = cur.fetchone()
            return int(row["cnt"] if row else 0)


class StoreETL(BaseETL):
    @property
    def job_name(self) -> str:
        return "store_etl"

    def extract(self):
        with self.oltp_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT store_id, store_name, city, region, store_type, manager_name FROM stores")
            rows = cur.fetchall()
        self.metrics["extracted"] = len(rows)
        return pd.DataFrame(rows)

    def transform(self, raw_data: pd.DataFrame):
        if raw_data.empty:
            return [], 0
        df = raw_data.copy()
        for col in ["store_name", "city", "region", "store_type", "manager_name"]:
            df[col] = df[col].fillna("").str.strip().str.title()
        self.metrics["cleaned"] = len(df)
        rows = [
            (int(r.store_id), r.store_name, r.city, r.region, r.store_type, r.manager_name)
            for r in df.itertuples(index=False)
        ]
        return rows, 0

    def load(self, transformed_data):
        if not transformed_data:
            return 0
        sql = """
            INSERT INTO dim_store (store_nk, store_name, city, region, store_type, manager_name)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                store_name = VALUES(store_name),
                city = VALUES(city),
                region = VALUES(region),
                store_type = VALUES(store_type),
                manager_name = VALUES(manager_name)
        """
        with self.dw_db.get_cursor() as cur:
            cur.executemany(sql, transformed_data)
            return cur.rowcount

    def load_with_conn(self, conn, transformed_data):
        if not transformed_data:
            return 0
        sql = """
            INSERT INTO dim_store (store_nk, store_name, city, region, store_type, manager_name)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                store_name = VALUES(store_name),
                city = VALUES(city),
                region = VALUES(region),
                store_type = VALUES(store_type),
                manager_name = VALUES(manager_name)
        """
        cur = conn.cursor()
        try:
            cur.executemany(sql, transformed_data)
            return cur.rowcount
        finally:
            cur.close()

    def target_count(self) -> int:
        with self.dw_db.get_cursor(dictionary=True) as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM dim_store")
            row = cur.fetchone()
            return int(row["cnt"] if row else 0)
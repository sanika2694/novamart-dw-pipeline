import os
import random
from datetime import datetime, timedelta
from faker import Faker
import mysql.connector
from dotenv import load_dotenv

load_dotenv()

SEED = 42
random.seed(SEED)
fake = Faker("en_IN")
Faker.seed(SEED)

CATEGORIES = [
    ("Electronics", "Consumer Tech"),
    ("Apparel", "Fashion & Lifestyle"),
    ("Home & Kitchen", "Home Living"),
    ("Groceries", "Everyday Essentials"),
    ("Sports", "Active & Outdoors"),
    ("Beauty", "Personal Care"),
    ("Footwear", "Fashion & Lifestyle"),
    ("Toys & Games", "Kids & Family"),
    ("Automotive", "Vehicle Care"),
    ("Books & Stationery", "Media & Office"),
]

REGIONS = ["North", "South", "East", "West"]
STORE_TYPES = ["Flagship", "Express", "Online"]
LOYALTY_TIERS = ["Bronze", "Silver", "Gold"]
CITIES = ["Mumbai", "Pune", "Bengaluru", "Delhi", "Hyderabad", "Chennai", "Kolkata", "Ahmedabad"]


def get_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("OLTP_DB", "novamart_oltp"),
    )


def seed_categories(cursor):
    rows = [(name, f"{group} catalog") for name, group in CATEGORIES]
    cursor.executemany(
        "INSERT IGNORE INTO categories (category_name, description) VALUES (%s, %s)",
        rows,
    )
    cursor.execute("SELECT category_id, category_name FROM categories")
    return cursor.fetchall()


def seed_products(cursor, categories, count=80):
    rows = []
    for i in range(1, count + 1):
        cat_id, cat_name = random.choice(categories)
        name = f"{cat_name} Item {i}"
        if random.random() < 0.10:
            name = f"  {name.lower()}  "
        sku = f"NM-SKU-{i:04d}"
        price = round(random.uniform(5.0, 1200.0), 2)
        rows.append((cat_id, sku, name, price))
    cursor.executemany(
        "INSERT IGNORE INTO products (category_id, sku, product_name, unit_price) VALUES (%s, %s, %s, %s)",
        rows,
    )
    cursor.execute("SELECT product_id, unit_price FROM products")
    return cursor.fetchall()


def seed_customers(cursor, count=260):
    cursor.execute("SELECT COUNT(*) FROM customers")
    existing_count = cursor.fetchone()[0]

    if existing_count == 0:
        customers = []
        for _ in range(count):
            name = fake.name()
            email = None if random.random() < 0.08 else fake.unique.email()
            if random.random() < 0.10:
                name = f" {name.upper()} "
            city = random.choice(CITIES)
            tier = random.choice(LOYALTY_TIERS)
            signup = fake.date_between(start_date="-3y", end_date="-6m")
            customers.append((name, email, city, tier, signup))

        dup_count = max(1, int(count * 0.03))
        customers.extend(random.sample(customers, dup_count))

        cursor.executemany(
            "INSERT INTO customers (full_name, email, city, loyalty_tier, signup_date) VALUES (%s, %s, %s, %s, %s)",
            customers,
        )

    cursor.execute("SELECT customer_id FROM customers ORDER BY customer_id")
    return [r[0] for r in cursor.fetchall()]


def seed_stores(cursor, count=12):
    cursor.execute("SELECT store_id, store_name FROM stores")
    existing_by_name = {name: sid for sid, name in cursor.fetchall()}

    rows = []
    for i in range(1, count + 1):
        region = REGIONS[i % len(REGIONS)]
        store_type = STORE_TYPES[i % len(STORE_TYPES)]
        city = random.choice(CITIES)
        store_name = f"NovaMart {city} #{i}"
        if store_name not in existing_by_name:
            rows.append((store_name, city, region, store_type, fake.name()))

    if rows:
        cursor.executemany(
            "INSERT INTO stores (store_name, city, region, store_type, manager_name) VALUES (%s, %s, %s, %s, %s)",
            rows,
        )

    cursor.execute("SELECT store_id FROM stores ORDER BY store_id")
    return [r[0] for r in cursor.fetchall()]


def seed_orders_and_items(cursor, customer_ids, store_ids, products, order_count=750):
    cursor.execute("SELECT COUNT(*) FROM orders")
    existing_orders = cursor.fetchone()[0]

    if existing_orders == 0:
        start_dt = datetime(2025, 1, 1, 9, 0, 0)
        span_days = 680

        order_rows = []
        for _ in range(order_count):
            cust_id = random.choice(customer_ids)
            store_id = random.choice(store_ids)
            dt = start_dt + timedelta(days=random.randint(0, span_days), hours=random.randint(0, 12))
            channel = random.choice(["Store", "Web", "App"])
            status = random.choices(["Completed", "Returned"], weights=[0.94, 0.06])[0]
            order_rows.append((cust_id, store_id, dt, channel, status))

        cursor.executemany(
            "INSERT INTO orders (customer_id, store_id, order_date, channel, order_status) VALUES (%s, %s, %s, %s, %s)",
            order_rows,
        )

        cursor.execute("SELECT order_id FROM orders ORDER BY order_id")
        order_ids = [r[0] for r in cursor.fetchall()]

        item_rows = []
        for oid in order_ids:
            for _ in range(random.randint(1, 4)):
                pid, price = random.choice(products)
                qty = random.randint(1, 8)
                gross = float(price) * qty
                discount = round(random.uniform(0.0, min(50.0, gross * 0.2)), 2)
                if random.random() < 0.02:
                    discount = -abs(round(random.uniform(1.0, 15.0), 2))
                item_rows.append((oid, pid, qty, price, discount))

        cursor.executemany(
            """
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, discount_amount)
            VALUES (%s, %s, %s, %s, %s)
            """,
            item_rows,
        )

    cursor.execute("SELECT COUNT(*) FROM orders")
    orders_n = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM order_items")
    items_n = cursor.fetchone()[0]
    return orders_n, items_n


def main():
    conn = get_connection()
    try:
        cursor = conn.cursor()
        categories = seed_categories(cursor)
        products = seed_products(cursor, categories)
        customer_ids = seed_customers(cursor)
        store_ids = seed_stores(cursor)
        orders_n, items_n = seed_orders_and_items(cursor, customer_ids, store_ids, products)
        conn.commit()
        print(f"Seeded/verified {orders_n} orders and {items_n} order_items in novamart_oltp.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
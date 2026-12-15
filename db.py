"""Database initialization, realistic synthetic seeding, and schema inspection."""

from __future__ import annotations

import random
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from guardrails import validate_read_only_sql

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "ecommerce.db"

SCHEMA_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    segment TEXT NOT NULL,
    signup_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL,
    cost_price REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    status TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    discount_pct REAL NOT NULL DEFAULT 0.0,
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    payment_method TEXT NOT NULL,
    amount REAL NOT NULL,
    paid_at TEXT NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders (order_id)
);
"""


def init_database(db_path: Path | str = DEFAULT_DB_PATH, reset: bool = False) -> Path:
    """Create and seed the sample 5-table e-commerce SQLite database if empty."""
    path = Path(db_path)
    if reset and path.exists():
        path.unlink()

    with closing(sqlite3.connect(path)) as conn:
        conn.executescript(SCHEMA_DDL)
        existing_customers = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        if existing_customers == 0:
            _seed_sample_data(conn)
        conn.commit()
    return path


def _seed_sample_data(conn: sqlite3.Connection) -> None:
    """Populate deterministic, realistic Indian e-commerce records (2025-2026)."""
    rng = random.Random(42)

    cities = [
        ("Chennai", "Tamil Nadu"),
        ("Bengaluru", "Karnataka"),
        ("Mumbai", "Maharashtra"),
        ("Hyderabad", "Telangana"),
        ("Pune", "Maharashtra"),
        ("Coimbatore", "Tamil Nadu"),
    ]
    city_weights = [28, 24, 18, 14, 10, 6]
    segments = ["Consumer", "SMB", "Enterprise"]
    first_names = [
        "Aravind", "Divya", "Karthik", "Priya", "Vikram", "Sneha",
        "Rohan", "Ananya", "Suresh", "Meera", "Nikhil", "Kavya",
        "Pranav", "Deepika", "Siddharth", "Nandini", "Rahul", "Shruti",
    ]
    last_names = [
        "Subramanian", "Krishnan", "Nair", "Sharma", "Patel", "Rao",
        "Iyer", "Menon", "Reddy", "Kulkarni", "Sundaram", "Verma",
    ]

    customers = []
    base_signup = date(2024, 6, 1)
    for cid in range(1, 61):
        fname = first_names[(cid - 1) % len(first_names)]
        lname = last_names[(cid * 3) % len(last_names)]
        city, state = rng.choices(cities, weights=city_weights, k=1)[0]
        segment = rng.choices(segments, weights=[55, 30, 15], k=1)[0]
        signup_dt = base_signup + timedelta(days=rng.randint(0, 400))
        customers.append(
            (cid, f"{fname} {lname}", f"{fname.lower()}.{lname.lower()}{cid}@example.com",
             city, state, segment, signup_dt.isoformat())
        )
    conn.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?)",
        customers,
    )

    products = [
        (1, "Mechanical Keyboard Pro", "Electronics", 4999.0, 2900.0),
        (2, "Ergonomic Wireless Mouse", "Electronics", 2499.0, 1300.0),
        (3, "27-inch 4K Monitor", "Electronics", 26999.0, 19500.0),
        (4, "USB-C Multiport Hub", "Accessories", 1899.0, 850.0),
        (5, "Noise Cancelling Headset", "Audio", 8999.0, 5200.0),
        (6, "Laptop Cooling Stand", "Accessories", 1499.0, 650.0),
        (7, "Standing Desk Converter", "Furniture", 11999.0, 7400.0),
        (8, "Mesh Office Chair", "Furniture", 14499.0, 9100.0),
        (9, "1TB NVMe Portable SSD", "Storage", 7499.0, 4800.0),
        (10, "Webcam Full HD 1080p", "Electronics", 3499.0, 1850.0),
    ]
    conn.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?)", products)
    product_price_map = {p[0]: p[3] for p in products}

    statuses = ["completed", "completed", "completed", "completed", "pending", "cancelled"]
    payment_methods = ["UPI", "Credit Card", "NetBanking", "Debit Card"]
    method_weights = [45, 30, 15, 10]

    start_date = date(2025, 10, 1)
    end_date = date(2026, 11, 30)
    total_days = (end_date - start_date).days

    orders = []
    order_items = []
    payments = []
    item_id = 1
    payment_id = 1

    for oid in range(1, 241):
        cid = rng.randint(1, 60)
        order_dt = start_date + timedelta(days=rng.randint(0, total_days))
        status = rng.choice(statuses)
        orders.append((oid, cid, order_dt.isoformat(), status))

        num_items = rng.randint(1, 3)
        chosen_products = rng.sample(range(1, 11), k=num_items)
        order_total = 0.0
        for pid in chosen_products:
            qty = rng.randint(1, 3)
            discount = rng.choice([0.0, 0.0, 5.0, 10.0, 15.0])
            line_total = product_price_map[pid] * qty * (1.0 - discount / 100.0)
            order_total += line_total
            order_items.append((item_id, oid, pid, qty, discount))
            item_id += 1

        if status != "cancelled":
            method = rng.choices(payment_methods, weights=method_weights, k=1)[0]
            payments.append((payment_id, oid, method, round(order_total, 2), order_dt.isoformat()))
            payment_id += 1

    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", orders)
    conn.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", order_items)
    conn.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?)", payments)


def get_schema_summary(db_path: Path | str = DEFAULT_DB_PATH) -> str:
    """Return a compact, LLM-friendly schema description with columns and foreign keys."""
    init_database(db_path)
    lines: list[str] = []
    with closing(sqlite3.connect(db_path)) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for (table_name,) in tables:
            cols = conn.execute(f"PRAGMA table_info('{table_name}')").fetchall()
            fks = conn.execute(f"PRAGMA foreign_key_list('{table_name}')").fetchall()
            col_desc = ", ".join(
                f"{col[1]} {col[2]}" + (" PK" if col[5] else "")
                for col in cols
            )
            fk_desc = ""
            if fks:
                fk_pairs = ", ".join(f"{fk[3]} -> {fk[2]}.{fk[4]}" for fk in fks)
                fk_desc = f" | FKs: [{fk_pairs}]"
            lines.append(f"- {table_name}({col_desc}){fk_desc}")
    return "\n".join(lines)


def get_table_row_counts(db_path: Path | str = DEFAULT_DB_PATH) -> dict[str, int]:
    """Return row counts for every table in the database."""
    init_database(db_path)
    counts: dict[str, int] = {}
    with closing(sqlite3.connect(db_path)) as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for (table_name,) in tables:
            counts[table_name] = conn.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
    return counts


def execute_select_query(db_path: Path | str, sql: str) -> tuple[str, pd.DataFrame]:
    """Validate SQL as a single read-only SELECT query and return results as a DataFrame."""
    safe_sql = validate_read_only_sql(sql)
    with closing(sqlite3.connect(f"file:{Path(db_path).resolve()}?mode=ro", uri=True)) as conn:
        df = pd.read_sql_query(safe_sql, conn)
    return safe_sql, df

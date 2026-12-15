"""Unit tests for database seeding, SQL guardrails, and NL-to-SQL pipeline."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from db import execute_select_query, get_schema_summary, init_database
from guardrails import validate_read_only_sql
from llm_agent import ask_database


class TestNLToSQLAssistant(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_ecommerce.db"
        init_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_schema_contains_all_tables(self) -> None:
        schema = get_schema_summary(self.db_path)
        for table in ("customers", "products", "orders", "order_items", "payments"):
            self.assertIn(table, schema)

    def test_guardrails_allow_select_and_cte(self) -> None:
        sql = "WITH t AS (SELECT customer_id, city FROM customers) SELECT city, COUNT(*) FROM t GROUP BY city;"
        validated = validate_read_only_sql(sql)
        self.assertIn("SELECT", validated.upper())

    def test_guardrails_block_mutating_and_stacked_queries(self) -> None:
        blocked_queries = [
            "DROP TABLE customers",
            "DELETE FROM orders",
            "UPDATE products SET unit_price = 1",
            "INSERT INTO customers VALUES (999, 'A', 'a@b.com', 'Chennai', 'TN', 'SMB', '2026-01-01')",
            "SELECT * FROM customers; DROP TABLE orders",
            "",
        ]
        for query in blocked_queries:
            with self.subTest(query=query):
                with self.assertRaises(ValueError):
                    validate_read_only_sql(query)

    def test_execute_select_query_returns_dataframe(self) -> None:
        _, df = execute_select_query(self.db_path, "SELECT city, COUNT(*) AS cnt FROM customers GROUP BY city")
        self.assertGreater(len(df), 0)
        self.assertIn("city", df.columns)

    def test_demo_pipeline_end_to_end(self) -> None:
        result = ask_database("Show top cities by completed revenue", db_path=self.db_path, provider="demo")
        self.assertGreater(len(result.dataframe), 0)
        self.assertIn("total_revenue", result.dataframe.columns)
        self.assertEqual(result.attempts, 1)


if __name__ == "__main__":
    unittest.main()

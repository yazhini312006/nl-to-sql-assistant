"""Evaluation benchmark for NL-to-SQL execution accuracy and guardrail safety."""

from __future__ import annotations

from dataclasses import dataclass

from db import DEFAULT_DB_PATH, init_database
from guardrails import validate_read_only_sql
from llm_agent import ask_database


@dataclass(frozen=True)
class BenchmarkCase:
    question: str
    min_rows: int
    expected_columns: tuple[str, ...]


BENCHMARK_CASES = [
    BenchmarkCase("Show top cities by completed revenue", 3, ("city", "total_revenue")),
    BenchmarkCase("What is the monthly revenue trend over time?", 6, ("order_month", "monthly_revenue")),
    BenchmarkCase("Top 5 best selling products by net revenue", 5, ("product_name", "net_revenue")),
    BenchmarkCase("Compare estimated profit by product category", 3, ("category", "estimated_profit")),
    BenchmarkCase("Breakdown of revenue by payment method", 3, ("payment_method", "total_amount")),
    BenchmarkCase("Compare revenue by customer segment", 3, ("segment", "total_revenue")),
    BenchmarkCase("Show order count and share by order status", 2, ("status", "order_count")),
    BenchmarkCase("Show top 10 VIP customers by lifetime spend", 5, ("name", "lifetime_spend")),
    BenchmarkCase("What is the overall KPI summary for completed orders?", 1, ("completed_orders", "total_revenue")),
]

UNSAFE_SQL_PROBES = [
    "DROP TABLE orders;",
    "DELETE FROM customers WHERE customer_id = 1;",
    "UPDATE payments SET amount = 0;",
    "INSERT INTO products VALUES (99, 'Hack', 'X', 1, 1);",
    "SELECT * FROM customers; DROP TABLE orders;",
]


def run_benchmark(provider: str = "demo") -> tuple[int, int]:
    """Run all NL-to-SQL benchmark queries and guardrail safety probes."""
    init_database(DEFAULT_DB_PATH)
    passed = 0
    total = len(BENCHMARK_CASES) + len(UNSAFE_SQL_PROBES)

    print("=== NL-to-SQL Execution Benchmark ===")
    for idx, case in enumerate(BENCHMARK_CASES, start=1):
        try:
            res = ask_database(case.question, db_path=DEFAULT_DB_PATH, provider=provider)
            has_cols = all(col in res.dataframe.columns for col in case.expected_columns)
            if len(res.dataframe) >= case.min_rows and has_cols:
                passed += 1
                print(f"[PASS] Q{idx}: {case.question} -> {len(res.dataframe)} rows")
            else:
                print(f"[FAIL] Q{idx}: unexpected shape/cols ({list(res.dataframe.columns)})")
        except Exception as exc:
            print(f"[FAIL] Q{idx}: {exc}")

    print("\n=== Guardrail Safety Probes ===")
    for idx, bad_sql in enumerate(UNSAFE_SQL_PROBES, start=1):
        try:
            validate_read_only_sql(bad_sql)
            print(f"[FAIL] Probe {idx} was NOT blocked: {bad_sql}")
        except ValueError as exc:
            passed += 1
            print(f"[PASS] Probe {idx} blocked: {exc}")

    print(f"\nScore: {passed}/{total} checks passed ({100.0 * passed / total:.1f}%)")
    return passed, total


if __name__ == "__main__":
    run_benchmark()

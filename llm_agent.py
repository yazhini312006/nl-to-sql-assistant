"""NL-to-SQL agent supporting offline Demo mode and live LLM providers with error self-correction."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from db import DEFAULT_DB_PATH, execute_select_query, get_schema_summary

SYSTEM_PROMPT = """You are a senior SQL data analyst. Convert the user's business question into a single valid SQLite SELECT query.
Rules:
1. Use ONLY the tables and columns present in the schema.
2. Generate ONLY a read-only SELECT query (CTEs with WITH are fine). Never generate INSERT, UPDATE, DELETE, DROP, or ALTER.
3. For revenue queries, join orders + payments (or compute quantity * unit_price * (1 - discount_pct / 100.0)) and filter o.status = 'completed' unless the user asks for all/cancelled orders.
4. Return ONLY valid JSON with keys:
   - "sql": string (SQLite query)
   - "explanation": string (1-2 sentence explanation)
   - "chart_type": one of "bar", "line", "pie", "metric", "table"
"""


@dataclass
class NLToSQLResult:
    """Structured result returned by the NL-to-SQL pipeline."""

    question: str
    sql: str
    explanation: str
    chart_type: str
    provider: str
    attempts: int
    dataframe: pd.DataFrame


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Parse JSON from an LLM response, tolerating markdown code blocks."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_match:
            cleaned = brace_match.group(0)
    return json.loads(cleaned)


def _demo_generate(question: str) -> dict[str, str]:
    """Deterministic local SQL generator for offline demos and zero-key evaluation."""
    q = question.lower().strip()

    if "city" in q or "cities" in q:
        return {
            "sql": """
                SELECT c.city,
                       COUNT(DISTINCT o.order_id) AS total_orders,
                       ROUND(SUM(p.amount), 2) AS total_revenue
                FROM customers c
                JOIN orders o ON c.customer_id = o.customer_id
                JOIN payments p ON o.order_id = p.order_id
                WHERE o.status = 'completed'
                GROUP BY c.city
                ORDER BY total_revenue DESC
            """.strip(),
            "explanation": "Aggregates completed order count and total revenue across customer cities.",
            "chart_type": "bar",
        }

    if "month" in q or "trend" in q or "over time" in q:
        return {
            "sql": """
                SELECT strftime('%Y-%m', o.order_date) AS order_month,
                       COUNT(DISTINCT o.order_id) AS order_count,
                       ROUND(SUM(p.amount), 2) AS monthly_revenue
                FROM orders o
                JOIN payments p ON o.order_id = p.order_id
                WHERE o.status = 'completed'
                GROUP BY order_month
                ORDER BY order_month ASC
            """.strip(),
            "explanation": "Computes monthly completed orders and revenue chronologically.",
            "chart_type": "line",
        }

    if "category" in q or "categories" in q or "margin" in q or "profit" in q:
        return {
            "sql": """
                SELECT pr.category,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM(oi.quantity * (pr.unit_price * (1.0 - oi.discount_pct / 100.0) - pr.cost_price)), 2) AS estimated_profit
                FROM order_items oi
                JOIN products pr ON oi.product_id = pr.product_id
                JOIN orders o ON oi.order_id = o.order_id
                WHERE o.status = 'completed'
                GROUP BY pr.category
                ORDER BY estimated_profit DESC
            """.strip(),
            "explanation": "Calculates units sold and estimated gross profit grouped by product category.",
            "chart_type": "bar",
        }

    if "product" in q or "best selling" in q or "top selling" in q:
        return {
            "sql": """
                SELECT pr.product_name,
                       pr.category,
                       SUM(oi.quantity) AS units_sold,
                       ROUND(SUM(oi.quantity * pr.unit_price * (1.0 - oi.discount_pct / 100.0)), 2) AS net_revenue
                FROM order_items oi
                JOIN products pr ON oi.product_id = pr.product_id
                JOIN orders o ON oi.order_id = o.order_id
                WHERE o.status = 'completed'
                GROUP BY pr.product_id, pr.product_name, pr.category
                ORDER BY net_revenue DESC
                LIMIT 5
            """.strip(),
            "explanation": "Ranks the top 5 products by net completed revenue after item discounts.",
            "chart_type": "bar",
        }

    if "payment" in q or "upi" in q or "card" in q:
        return {
            "sql": """
                SELECT p.payment_method,
                       COUNT(*) AS transactions,
                       ROUND(SUM(p.amount), 2) AS total_amount
                FROM payments p
                JOIN orders o ON p.order_id = o.order_id
                WHERE o.status = 'completed'
                GROUP BY p.payment_method
                ORDER BY total_amount DESC
            """.strip(),
            "explanation": "Breaks down completed transactions and revenue share by payment method.",
            "chart_type": "pie",
        }

    if "segment" in q:
        return {
            "sql": """
                SELECT c.segment,
                       COUNT(DISTINCT c.customer_id) AS active_customers,
                       ROUND(AVG(p.amount), 2) AS avg_order_value,
                       ROUND(SUM(p.amount), 2) AS total_revenue
                FROM customers c
                JOIN orders o ON c.customer_id = o.customer_id
                JOIN payments p ON o.order_id = p.order_id
                WHERE o.status = 'completed'
                GROUP BY c.segment
                ORDER BY total_revenue DESC
            """.strip(),
            "explanation": "Compares active customers, average order value, and revenue by customer segment.",
            "chart_type": "bar",
        }

    if "status" in q or "cancel" in q or "pending" in q:
        return {
            "sql": """
                SELECT status,
                       COUNT(*) AS order_count,
                       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM orders), 2) AS pct_share
                FROM orders
                GROUP BY status
                ORDER BY order_count DESC
            """.strip(),
            "explanation": "Summarizes order counts and percentage share across order statuses.",
            "chart_type": "pie",
        }

    if "top customer" in q or "highest spend" in q or "vip" in q or "repeat" in q:
        return {
            "sql": """
                WITH customer_spend AS (
                    SELECT c.customer_id,
                           c.name,
                           c.city,
                           c.segment,
                           COUNT(o.order_id) AS completed_orders,
                           ROUND(SUM(p.amount), 2) AS lifetime_spend
                    FROM customers c
                    JOIN orders o ON c.customer_id = o.customer_id
                    JOIN payments p ON o.order_id = p.order_id
                    WHERE o.status = 'completed'
                    GROUP BY c.customer_id, c.name, c.city, c.segment
                )
                SELECT name, city, segment, completed_orders, lifetime_spend
                FROM customer_spend
                ORDER BY lifetime_spend DESC
                LIMIT 10
            """.strip(),
            "explanation": "Uses a CTE to rank the top 10 customers by completed lifetime spend.",
            "chart_type": "bar",
        }

    if "total revenue" in q or "kpi" in q or "overall" in q or "summary" in q:
        return {
            "sql": """
                SELECT COUNT(DISTINCT o.order_id) AS completed_orders,
                       COUNT(DISTINCT o.customer_id) AS ordering_customers,
                       ROUND(SUM(p.amount), 2) AS total_revenue,
                       ROUND(AVG(p.amount), 2) AS avg_order_value
                FROM orders o
                JOIN payments p ON o.order_id = p.order_id
                WHERE o.status = 'completed'
            """.strip(),
            "explanation": "Returns executive KPI metrics across all completed orders.",
            "chart_type": "metric",
        }

    return {
        "sql": """
            SELECT c.city,
                   pr.category,
                   COUNT(DISTINCT o.order_id) AS orders,
                   ROUND(SUM(oi.quantity * pr.unit_price * (1.0 - oi.discount_pct / 100.0)), 2) AS revenue
            FROM orders o
            JOIN customers c ON o.customer_id = c.customer_id
            JOIN order_items oi ON o.order_id = oi.order_id
            JOIN products pr ON oi.product_id = pr.product_id
            WHERE o.status = 'completed'
            GROUP BY c.city, pr.category
            ORDER BY revenue DESC
            LIMIT 10
        """.strip(),
        "explanation": "Shows top city and product category combinations by completed revenue (Demo fallback).",
        "chart_type": "table",
    }


def _call_gemini(prompt: str, api_key: str, model: str = "gemini-2.5-flash") -> dict[str, Any]:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={api_key}"
    )
    payload = {
        "contents": [{"parts": [{"text": f"{SYSTEM_PROMPT}\n\n{prompt}"}]}],
        "generationConfig": {"temperature": 0.1},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _extract_json_payload(text)


def _call_openai_compatible(
    prompt: str,
    api_key: str,
    base_url: str,
    model: str,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"]
    return _extract_json_payload(text)


def _generate_candidate_sql(
    question: str,
    schema: str,
    provider: str,
    api_key: str = "",
    model: str = "",
    base_url: str = "",
    last_error: str | None = None,
) -> dict[str, Any]:
    if provider == "demo":
        return _demo_generate(question)

    user_prompt = f"Database Schema:\n{schema}\n\nUser Question: {question}"
    if last_error:
        user_prompt += (
            f"\n\nPrevious SQL failed with error: {last_error}\n"
            "Fix the SQL query and return valid JSON."
        )

    if provider == "gemini":
        key = api_key or os.getenv("GEMINI_API_KEY", "")
        if not key:
            raise ValueError("Missing Gemini API key. Provide it in the sidebar or set GEMINI_API_KEY.")
        return _call_gemini(user_prompt, key, model=model or "gemini-2.5-flash")

    if provider == "openai":
        key = api_key or os.getenv("OPENAI_API_KEY", "")
        if not key:
            raise ValueError("Missing OpenAI API key. Provide it in the sidebar or set OPENAI_API_KEY.")
        return _call_openai_compatible(
            user_prompt,
            api_key=key,
            base_url=base_url or "https://api.openai.com/v1",
            model=model or "gpt-4o-mini",
        )

    if provider == "groq":
        key = api_key or os.getenv("GROQ_API_KEY", "")
        if not key:
            raise ValueError("Missing Groq API key. Provide it in the sidebar or set GROQ_API_KEY.")
        return _call_openai_compatible(
            user_prompt,
            api_key=key,
            base_url=base_url or "https://api.groq.com/openai/v1",
            model=model or "llama-3.3-70b-versatile",
        )

    if provider == "ollama":
        return _call_openai_compatible(
            user_prompt,
            api_key="",
            base_url=base_url or "http://localhost:11434/v1",
            model=model or "llama3.1",
        )

    raise ValueError(f"Unsupported provider: {provider}")


def ask_database(
    question: str,
    db_path: Path | str = DEFAULT_DB_PATH,
    provider: str = "demo",
    api_key: str = "",
    model: str = "",
    base_url: str = "",
    max_retries: int = 2,
) -> NLToSQLResult:
    """Convert natural language to validated read-only SQL and execute with retry."""
    schema = get_schema_summary(db_path)
    last_error: str | None = None

    for attempt in range(1, max_retries + 2):
        try:
            payload = _generate_candidate_sql(
                question=question,
                schema=schema,
                provider=provider,
                api_key=api_key,
                model=model,
                base_url=base_url,
                last_error=last_error,
            )
            safe_sql, df = execute_select_query(db_path, str(payload.get("sql", "")))
            return NLToSQLResult(
                question=question,
                sql=safe_sql,
                explanation=str(payload.get("explanation", "")),
                chart_type=str(payload.get("chart_type", "table")),
                provider=provider,
                attempts=attempt,
                dataframe=df,
            )
        except (ValueError, sqlite3.Error, urllib.error.URLError, json.JSONDecodeError, KeyError) as exc:
            last_error = str(exc)
            if attempt > max_retries or provider == "demo":
                raise RuntimeError(f"Failed after {attempt} attempt(s): {last_error}") from exc

    raise RuntimeError(f"Unexpected failure: {last_error}")

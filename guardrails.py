"""AST-based SQL guardrails ensuring only a single read-only SELECT query executes."""

from __future__ import annotations

import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

BLOCKED_EXPRESSIONS = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Command,
    exp.Commit,
    exp.Rollback,
    exp.Transaction,
)

CODE_FENCE_RE = re.compile(r"^```(?:sql)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


def strip_sql_fences(raw_sql: str) -> str:
    """Remove surrounding markdown code fences and whitespace from LLM SQL output."""
    cleaned = CODE_FENCE_RE.sub("", raw_sql or "").strip()
    return cleaned.rstrip(";").strip()


def validate_read_only_sql(sql: str, dialect: str = "sqlite") -> str:
    """Parse SQL into an AST and allow only a single read-only SELECT/UNION query."""
    cleaned = strip_sql_fences(sql)
    if not cleaned:
        raise ValueError("Generated SQL is empty.")

    try:
        statements = sqlglot.parse(cleaned, read=dialect)
    except ParseError as exc:
        raise ValueError(f"Invalid SQL syntax: {exc}") from exc

    statements = [stmt for stmt in statements if stmt is not None]
    if len(statements) != 1:
        raise ValueError("Only a single SQL statement is allowed.")

    root = statements[0]
    if not isinstance(root, (exp.Select, exp.Union)):
        raise ValueError(f"Only SELECT queries are allowed (got {type(root).__name__}).")

    for blocked in BLOCKED_EXPRESSIONS:
        if root.find(blocked) is not None:
            raise ValueError(f"Blocked SQL operation detected: {blocked.__name__}")

    return root.sql(dialect=dialect)

"""Streamlit UI for the Natural Language-to-SQL Analytics Assistant."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from db import DEFAULT_DB_PATH, get_schema_summary, get_table_row_counts, init_database
from llm_agent import ask_database

SAMPLE_QUESTIONS = [
    "Show top cities by completed revenue",
    "What is the monthly revenue trend over time?",
    "Top 5 best selling products by net revenue",
    "Compare estimated profit by product category",
    "Breakdown of revenue by payment method",
    "Show top 10 VIP customers by lifetime spend",
    "What is the overall KPI summary for completed orders?",
    "Show order count and share by order status",
]

st.set_page_config(
    page_title="NL-to-SQL Analytics Assistant",
    page_icon="📊",
    layout="wide",
)


def render_chart(df: pd.DataFrame, chart_type: str) -> None:
    """Render an appropriate Plotly visualization or KPI row for query results."""
    if df.empty:
        st.info("Query returned 0 rows.")
        return

    if chart_type == "metric" and len(df) == 1:
        cols = st.columns(len(df.columns))
        for idx, col_name in enumerate(df.columns):
            val = df.iloc[0, idx]
            label = col_name.replace("_", " ").title()
            formatted = f"{val:,.2f}" if isinstance(val, float) else f"{val:,}" if isinstance(val, int) else str(val)
            cols[idx].metric(label, formatted)
        return

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    non_numeric_cols = [c for c in df.columns if c not in numeric_cols]

    if not numeric_cols or not non_numeric_cols:
        return

    x_col = non_numeric_cols[0]
    y_col = numeric_cols[-1]

    if chart_type == "line":
        fig = px.line(df, x=x_col, y=y_col, markers=True, title=f"{y_col.replace('_', ' ').title()} Over {x_col.replace('_', ' ').title()}")
        st.plotly_chart(fig, use_container_width=True)
    elif chart_type == "pie":
        fig = px.pie(df, names=x_col, values=y_col, hole=0.4, title=f"{y_col.replace('_', ' ').title()} by {x_col.replace('_', ' ').title()}")
        st.plotly_chart(fig, use_container_width=True)
    elif chart_type == "bar":
        fig = px.bar(df, x=x_col, y=y_col, color=x_col, title=f"{y_col.replace('_', ' ').title()} by {x_col.replace('_', ' ').title()}")
        fig.update_layout(showlegend=False)
        st.plotly_chart(fig, use_container_width=True)


def main() -> None:
    init_database(DEFAULT_DB_PATH)

    if "history" not in st.session_state:
        st.session_state.history = []
    if "question_input" not in st.session_state:
        st.session_state.question_input = SAMPLE_QUESTIONS[0]

    st.title("📊 Natural Language-to-SQL Analytics Assistant")
    st.caption("Ask business questions in plain English. Queries are AST-validated as read-only SELECT statements.")

    with st.sidebar:
        st.header("⚙️ Model Settings")
        provider = st.selectbox(
            "SQL Generator Provider",
            options=["demo", "gemini", "openai", "groq", "ollama"],
            format_func=lambda x: {
                "demo": "Demo Mode (Offline, No API Key)",
                "gemini": "Google Gemini API",
                "openai": "OpenAI API",
                "groq": "Groq API",
                "ollama": "Ollama (Local LLM)",
            }[x],
        )

        api_key = ""
        model = ""
        base_url = ""
        if provider in ("gemini", "openai", "groq"):
            api_key = st.text_input("API Key (or set env var)", type="password")
        if provider == "ollama":
            base_url = st.text_input("Ollama Base URL", value="http://localhost:11434/v1")
            model = st.text_input("Ollama Model", value="llama3.1")
        elif provider != "demo":
            model = st.text_input("Model Name (optional)")

        st.divider()
        st.header("🗄️ Connected Database")
        counts = get_table_row_counts(DEFAULT_DB_PATH)
        for table_name, count in counts.items():
            st.write(f"• `{table_name}` ({count} rows)")

        with st.expander("Inspect Schema"):
            st.code(get_schema_summary(DEFAULT_DB_PATH), language="text")

        st.divider()
        st.header("💡 Sample Questions")
        for sample in SAMPLE_QUESTIONS:
            if st.button(sample, use_container_width=True):
                st.session_state.question_input = sample

    question = st.text_input(
        "Ask a question about your e-commerce data:",
        key="question_input",
    )

    run_clicked = st.button("Run Analysis", type="primary")
    if run_clicked and question.strip():
        try:
            with st.spinner("Generating & validating SQL..."):
                result = ask_database(
                    question=question,
                    db_path=DEFAULT_DB_PATH,
                    provider=provider,
                    api_key=api_key,
                    model=model,
                    base_url=base_url,
                )
            st.session_state.history.insert(0, result)
        except Exception as exc:
            st.error(f"Could not process question: {exc}")

    if st.session_state.history:
        latest = st.session_state.history[0]
        st.success(f"Read-only SELECT verified • Provider: `{latest.provider}` • Attempts: {latest.attempts}")

        col_sql, col_info = st.columns([2, 1])
        with col_sql:
            with st.expander("Generated SQL Query", expanded=True):
                st.code(latest.sql, language="sql")
        with col_info:
            st.info(f"**Explanation:** {latest.explanation}")

        render_chart(latest.dataframe, latest.chart_type)

        st.subheader("Query Results")
        st.dataframe(latest.dataframe, use_container_width=True)

        csv_bytes = latest.dataframe.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download Results as CSV",
            data=csv_bytes,
            file_name="query_results.csv",
            mime="text/csv",
        )

        if len(st.session_state.history) > 1:
            with st.expander(f"Recent Query History ({len(st.session_state.history) - 1} older)"):
                for item in st.session_state.history[1:6]:
                    st.markdown(f"**Q:** {item.question} (`{len(item.dataframe)} rows`)")
                    st.code(item.sql, language="sql")


if __name__ == "__main__":
    main()

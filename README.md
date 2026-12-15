# Natural Language-to-SQL Analytics Assistant

An AI-powered analytics assistant that converts plain-English business questions into **AST-validated, read-only SQL queries**, executes them on a normalized 5-table e-commerce database, auto-retries on SQL errors, and visualizes results with interactive Plotly charts.

## Key Features
- **5-Table Normalized Relational Schema:** `customers`, `products`, `orders`, `order_items`, and `payments` (auto-seeded on first run).
- **AST-Based SQL Guardrails (`sqlglot`):** Strictly permits a single read-only `SELECT` / `WITH ... SELECT` query and blocks `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, and stacked `;` multi-statements.
- **Self-Correction Retry Loop:** Feeds SQLite execution/validation errors back to the LLM to auto-fix broken queries.
- **Works Offline & With Live LLMs:** Includes an offline **Demo Mode** (zero API key required) plus **Gemini, OpenAI, Groq, and local Ollama** support.
- **Automated Evaluation Benchmark:** Built-in benchmark verifying query execution accuracy and safety-probe blocking.

## Project Structure
```text
nl-to-sql-assistant/
├── app.py                  # Streamlit UI & Plotly visualizations
├── db.py                   # SQLite setup, synthetic data seeding & schema inspector
├── guardrails.py           # AST-based read-only SELECT validator
├── llm_agent.py            # Demo + LLM NL-to-SQL engine with retry loop
├── eval_benchmark.py       # Execution accuracy & guardrail benchmark
├── tests/
│   └── test_assistant.py   # Unit tests
└── requirements.txt
```

## Quick Start (Local)
```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run tests & benchmark
python -m unittest discover -s tests -v
python eval_benchmark.py

# 4. Launch the Streamlit app
streamlit run app.py
```

## Upload to GitHub
If this repo isn't connected to a GitHub remote yet, create a new empty repository on GitHub (without README/gitignore) and run:
```powershell
git branch -M main
git remote add origin https://github.com/<your-username>/nl-to-sql-assistant.git
git push -u origin main
```

# ⚡ Electricity Bill Tracker

A single-user Streamlit app for keeping a history of your electricity bills:
upload each bill PDF for bookkeeping, record consumption and prices, and
explore trends over time. Data is stored in SQLite; bill PDFs are stored as
files alongside it.

## Run with Docker (recommended)

```bash
docker compose up --build
```

Then open <http://localhost:8501>.

Your data lives in `./data/` on your machine (mounted into the container):

- `data/electricity.db` — the SQLite database
- `data/bills/` — uploaded bill PDFs, renamed to
  `YYYY-MM-DD_to_YYYY-MM-DD_<provider>_<id>.pdf`

Back up that folder and you have backed up everything. Stop the app with
`Ctrl+C`, or `docker compose down` (your data stays put).

## Run without Docker

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## What you can record per bill

- Energy provider (previous providers are suggested)
- Billing period start/end, plus optional issue and due dates
- Tariff type:
  - **Simples** — one kWh figure and one €/kWh price
  - **Bi-horário** — vazio + fora de vazio, each with its own price
  - **Tri-horário** — ponta + cheia + vazio, each with its own price
- Contracted power (kVA) and the power charge (€/day)
- Optional actual total paid (including taxes/fees). The app calculates the
  energy + power subtotal itself, so the difference shows taxes and other
  charges. If you don't enter the actual total, the calculated subtotal is
  used for cost trends.
- The bill PDF (stored for your records; no OCR) and optional notes

Bills can be edited or deleted from **History**, and each stored PDF can be
downloaded again from there.

## Visualisations

- Dashboard: totals, averages, latest bill, automatic insights, key charts
- Trends page (filterable by provider, tariff and date range):
  - Consumption per bill stacked by tariff period; kWh/day with a 3-bill
    rolling average; seasonality by calendar month; year × month heatmap;
    kWh/day compared across years; vazio share
  - Cost per bill split into energy / contracted power / taxes & other;
    €/day; effective €/kWh by provider; energy prices by tariff period;
    contracted power charge over time
  - Yearly totals; cumulative kWh and cost; consumption vs. cost scatter;
    overall cost breakdown
  - Monthly, yearly, provider and tariff summary tables

## Excel export

**Export** downloads an `.xlsx` workbook with:

- **Bills** — every record plus derived figures (days, totals, kWh/day,
  effective €/kWh, vazio share, …), formatted with filters and frozen headers
- **Monthly / Yearly / Provider / Tariff summaries** and **Seasonality**
- **Charts** — native Excel charts (consumption, kWh/day, cost, effective price)

A full CSV export is available on the same page.

## Demo data

On an empty dashboard you can load 24 months of demo bills to explore the
charts. They use the provider name *Sample Provider (demo)*, so they are easy
to delete from **History** afterwards.

## Project layout

| File | Purpose |
| --- | --- |
| `app.py` | Streamlit UI (dashboard, add, history, trends, export) |
| `db.py` | SQLite schema and CRUD, PDF storage |
| `calculations.py` | Derived figures, summaries, insights (pure pandas) |
| `charts.py` | Plotly charts |
| `excel_export.py` | Formatted `.xlsx` workbook with native charts |
| `sample_data.py` | Optional demo bills |
| `tests/` | Unit tests for calculations, storage and export |

Environment variables `DATA_DIR`, `DB_PATH` and `BILLS_DIR` override where
data is stored (Docker sets them under `/app/data`).

## Tests

```bash
pip install pytest
pytest
```

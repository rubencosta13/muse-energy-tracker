"""SQLite storage for the electricity bill tracker.

Single-user by design: one SQLite file, no accounts, no server database.
The database path and the bills directory can be overridden with the
DB_PATH / BILLS_DIR environment variables (Docker sets both under /app/data).
"""

from __future__ import annotations

import os
import re
import sqlite3
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("DB_PATH", DATA_DIR / "electricity.db"))
BILLS_DIR = Path(os.environ.get("BILLS_DIR", DATA_DIR / "bills"))

TARIFF_TYPES = ("Simples", "Bi-horário", "Tri-horário")

# Consumption / price columns for every tariff component. Columns that do not
# apply to a bill's tariff type are stored as NULL.
COMPONENTS = ("simples", "vazio", "fora_vazio", "ponta", "cheia")

COLUMNS = [
    "provider",
    "tariff_type",
    "period_start",
    "period_end",
    "issue_date",
    "due_date",
    "contracted_power_kva",
    "power_charge_eur_day",
    "kwh_simples",
    "price_simples",
    "kwh_vazio",
    "price_vazio",
    "kwh_fora_vazio",
    "price_fora_vazio",
    "kwh_ponta",
    "price_ponta",
    "kwh_cheia",
    "price_cheia",
    "actual_total_eur",
    "notes",
    "pdf_filename",
    "pdf_original_name",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    tariff_type TEXT NOT NULL CHECK (tariff_type IN ('Simples', 'Bi-horário', 'Tri-horário')),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    issue_date TEXT,
    due_date TEXT,
    contracted_power_kva REAL NOT NULL,
    power_charge_eur_day REAL NOT NULL,
    kwh_simples REAL,
    price_simples REAL,
    kwh_vazio REAL,
    price_vazio REAL,
    kwh_fora_vazio REAL,
    price_fora_vazio REAL,
    kwh_ponta REAL,
    price_ponta REAL,
    kwh_cheia REAL,
    price_cheia REAL,
    actual_total_eur REAL,
    notes TEXT DEFAULT '',
    pdf_filename TEXT,
    pdf_original_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bills_period ON bills (period_start, period_end);
CREATE INDEX IF NOT EXISTS idx_bills_provider ON bills (provider);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | str | None = None, bills_dir: Path | str | None = None) -> None:
    Path(bills_dir if bills_dir is not None else BILLS_DIR).mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


def _clean(bill: dict) -> dict:
    """Normalise dates to ISO strings and keep only known columns."""
    cleaned = {}
    for col in COLUMNS:
        value = bill.get(col)
        if isinstance(value, (date, datetime)):
            value = value.isoformat()[:10]
        if col == "provider" and isinstance(value, str):
            value = value.strip()
        cleaned[col] = value
    return cleaned


def insert_bill(bill: dict, db_path: Path | str | None = None) -> int:
    data = _clean(bill)
    now = _now()
    cols = COLUMNS + ["created_at", "updated_at"]
    placeholders = ", ".join("?" for _ in cols)
    with connect(db_path) as conn:
        cursor = conn.execute(
            f"INSERT INTO bills ({', '.join(cols)}) VALUES ({placeholders})",
            [data.get(c) for c in COLUMNS] + [now, now],
        )
        return int(cursor.lastrowid)


def update_bill(bill_id: int, bill: dict, db_path: Path | str | None = None) -> None:
    data = _clean(bill)
    assignments = ", ".join(f"{c} = ?" for c in COLUMNS)
    with connect(db_path) as conn:
        conn.execute(
            f"UPDATE bills SET {assignments}, updated_at = ? WHERE id = ?",
            [data.get(c) for c in COLUMNS] + [_now(), bill_id],
        )


def delete_bill(bill_id: int, db_path: Path | str | None = None) -> dict | None:
    """Delete a bill and return the deleted row (so callers can remove its PDF)."""
    existing = get_bill(bill_id, db_path)
    if existing is None:
        return None
    with connect(db_path) as conn:
        conn.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
    return existing


def get_bill(bill_id: int, db_path: Path | str | None = None) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
    return dict(row) if row else None


def list_bills(db_path: Path | str | None = None) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM bills ORDER BY period_start, period_end, id"
        ).fetchall()
    return [dict(r) for r in rows]


def list_providers(db_path: Path | str | None = None) -> list[str]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT provider FROM bills ORDER BY provider COLLATE NOCASE"
        ).fetchall()
    return [r[0] for r in rows]


def find_duplicate(
    provider: str,
    period_start: str,
    period_end: str,
    exclude_id: int | None = None,
    db_path: Path | str | None = None,
) -> dict | None:
    """A bill for the same provider covering exactly the same period."""
    query = (
        "SELECT * FROM bills WHERE provider = ? COLLATE NOCASE "
        "AND period_start = ? AND period_end = ?"
    )
    params: list = [provider.strip(), period_start, period_end]
    if exclude_id is not None:
        query += " AND id != ?"
        params.append(exclude_id)
    with connect(db_path) as conn:
        row = conn.execute(query, params).fetchone()
    return dict(row) if row else None


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return text or "provider"


def pdf_stored_name(bill_id: int, provider: str, period_start: str, period_end: str) -> str:
    return f"{period_start}_to_{period_end}_{slugify(provider)}_{bill_id}.pdf"


def save_pdf(
    bill_id: int,
    provider: str,
    period_start: str,
    period_end: str,
    content: bytes,
    bills_dir: Path | str | None = None,
) -> str:
    directory = Path(bills_dir if bills_dir is not None else BILLS_DIR)
    directory.mkdir(parents=True, exist_ok=True)
    filename = pdf_stored_name(bill_id, provider, period_start, period_end)
    (directory / filename).write_bytes(content)
    return filename


def remove_pdf(filename: str | None, bills_dir: Path | str | None = None) -> None:
    if not filename:
        return
    directory = Path(bills_dir if bills_dir is not None else BILLS_DIR)
    # Only ever delete a plain file inside the bills directory.
    target = directory / Path(filename).name
    target.unlink(missing_ok=True)

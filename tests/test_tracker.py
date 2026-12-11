import io
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import calculations
import db
import excel_export
import sample_data


def make_bill(**overrides):
    bill = {
        "provider": "Test Energy",
        "tariff_type": "Bi-horário",
        "period_start": date(2026, 1, 1),
        "period_end": date(2026, 1, 30),
        "contracted_power_kva": 6.9,
        "power_charge_eur_day": 0.35,
        "kwh_vazio": 100.0,
        "price_vazio": 0.10,
        "kwh_fora_vazio": 200.0,
        "price_fora_vazio": 0.20,
        "actual_total_eur": 80.0,
    }
    bill.update(overrides)
    return bill


def test_calculations_bi_horario():
    df = calculations.enrich(pd.DataFrame([make_bill()]))
    row = df.iloc[0]
    assert row["days"] == 30
    assert row["total_kwh"] == 300.0
    assert row["energy_cost_eur"] == pytest.approx(50.0)   # 100*.10 + 200*.20
    assert row["power_cost_eur"] == pytest.approx(10.5)    # 30 * 0.35
    assert row["calculated_subtotal_eur"] == pytest.approx(60.5)
    assert row["other_charges_eur"] == pytest.approx(19.5)
    assert row["total_cost_eur"] == 80.0
    assert row["kwh_per_day"] == pytest.approx(10.0)
    assert row["effective_eur_per_kwh"] == pytest.approx(80 / 300)
    assert row["vazio_share_pct"] == pytest.approx(100 / 300 * 100)


def test_calculations_simples_without_actual_total():
    bill = make_bill(
        tariff_type="Simples", kwh_vazio=None, price_vazio=None,
        kwh_fora_vazio=None, price_fora_vazio=None,
        kwh_simples=250.0, price_simples=0.16, actual_total_eur=None,
    )
    row = calculations.enrich(pd.DataFrame([bill])).iloc[0]
    assert row["total_kwh"] == 250.0
    assert row["total_cost_eur"] == pytest.approx(row["calculated_subtotal_eur"])
    assert pd.isna(row["other_charges_eur"])


def test_empty_frame_is_safe():
    df = calculations.empty_frame()
    assert df.empty
    assert calculations.insights(df) == []
    assert calculations.monthly_summary(df).empty


def test_db_round_trip_and_duplicate(tmp_path):
    db_path = tmp_path / "test.db"
    bills_dir = tmp_path / "bills"
    db.init_db(db_path, bills_dir)

    bill_id = db.insert_bill(make_bill(), db_path)
    stored = db.get_bill(bill_id, db_path)
    assert stored["provider"] == "Test Energy"
    assert stored["period_start"] == "2026-01-01"

    duplicate = db.find_duplicate(
        "test energy", "2026-01-01", "2026-01-30", db_path=db_path
    )
    assert duplicate["id"] == bill_id
    assert db.find_duplicate(
        "Test Energy", "2026-01-01", "2026-01-30",
        exclude_id=bill_id, db_path=db_path,
    ) is None

    filename = db.save_pdf(
        bill_id, "Test Energy", "2026-01-01", "2026-01-30",
        b"%PDF-1.4 fake", bills_dir,
    )
    assert (bills_dir / filename).read_bytes().startswith(b"%PDF")

    db.update_bill(bill_id, make_bill(provider="Other Energy"), db_path)
    assert db.list_providers(db_path) == ["Other Energy"]

    deleted = db.delete_bill(bill_id, db_path)
    assert deleted["id"] == bill_id
    assert db.list_bills(db_path) == []
    db.remove_pdf(filename, bills_dir)
    assert not (bills_dir / filename).exists()


def test_excel_export_has_expected_sheets():
    bills = sample_data.sample_bills(months=14)
    df = calculations.enrich(pd.DataFrame(bills))
    workbook = load_workbook(io.BytesIO(excel_export.build_workbook(df)))
    assert workbook.sheetnames == [
        "Bills", "Monthly summary", "Yearly summary", "Provider summary",
        "Tariff summary", "Seasonality", "Charts",
    ]
    bills_sheet = workbook["Bills"]
    assert bills_sheet.max_row == len(bills) + 1
    assert bills_sheet["A1"].value == "ID"


def test_sample_data_covers_simples_and_bi_horario():
    bills = sample_data.sample_bills(months=24)
    assert len(bills) == 24
    assert {b["tariff_type"] for b in bills} == {"Simples", "Bi-horário"}
    df = calculations.enrich(pd.DataFrame(bills))
    assert (df["total_kwh"] > 0).all()
    assert calculations.insights(df)

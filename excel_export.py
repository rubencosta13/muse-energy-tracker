"""Excel export: formatted data, summaries and native Excel charts."""

from __future__ import annotations

import io

import pandas as pd
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

import calculations

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)

# (column, heading, number format, width)
BILL_COLUMNS = [
    ("id", "ID", "0", 6),
    ("provider", "Provider", None, 22),
    ("tariff_type", "Tariff", None, 13),
    ("period_start", "Period start", "yyyy-mm-dd", 13),
    ("period_end", "Period end", "yyyy-mm-dd", 13),
    ("days", "Days", "0", 7),
    ("issue_date", "Issue date", "yyyy-mm-dd", 13),
    ("due_date", "Due date", "yyyy-mm-dd", 13),
    ("contracted_power_kva", "Contracted power (kVA)", "0.00", 14),
    ("power_charge_eur_day", "Power charge (€/day)", "0.0000", 14),
    ("kwh_simples", "Simples (kWh)", "0.00", 13),
    ("price_simples", "Simples (€/kWh)", "0.0000", 14),
    ("kwh_vazio", "Vazio (kWh)", "0.00", 13),
    ("price_vazio", "Vazio (€/kWh)", "0.0000", 14),
    ("kwh_fora_vazio", "Fora de vazio (kWh)", "0.00", 15),
    ("price_fora_vazio", "Fora de vazio (€/kWh)", "0.0000", 16),
    ("kwh_ponta", "Ponta (kWh)", "0.00", 13),
    ("price_ponta", "Ponta (€/kWh)", "0.0000", 14),
    ("kwh_cheia", "Cheia (kWh)", "0.00", 13),
    ("price_cheia", "Cheia (€/kWh)", "0.0000", 14),
    ("total_kwh", "Total (kWh)", "0.00", 12),
    ("kwh_per_day", "kWh/day", "0.00", 11),
    ("energy_cost_eur", "Energy cost (€)", "€#,##0.00", 14),
    ("power_cost_eur", "Power cost (€)", "€#,##0.00", 14),
    ("calculated_subtotal_eur", "Calculated subtotal (€)", "€#,##0.00", 17),
    ("other_charges_eur", "Taxes & other (€)", "€#,##0.00", 15),
    ("actual_total_eur", "Actual total paid (€)", "€#,##0.00", 16),
    ("total_cost_eur", "Total cost used (€)", "€#,##0.00", 16),
    ("effective_eur_per_kwh", "Effective (€/kWh)", "0.0000", 15),
    ("vazio_share_pct", "Vazio share (%)", "0.0", 13),
    ("pdf_original_name", "Bill PDF", None, 30),
    ("notes", "Notes", None, 34),
]

SUMMARY_FORMATS = {
    "bills": "0", "days": "0", "total_kwh": "0.00",
    "energy_cost_eur": "€#,##0.00", "power_cost_eur": "€#,##0.00",
    "other_charges_eur": "€#,##0.00", "total_cost_eur": "€#,##0.00",
    "kwh_per_day": "0.00", "cost_per_day_eur": "€#,##0.00",
    "effective_eur_per_kwh": "0.0000",
    "first_bill": "yyyy-mm-dd", "last_bill": "yyyy-mm-dd",
}


def _format_sheet(ws, widths: list[int], formats: list[str | None], n_rows: int) -> None:
    for idx, (width, fmt) in enumerate(zip(widths, formats), start=1):
        letter = get_column_letter(idx)
        ws.column_dimensions[letter].width = width
        header = ws.cell(row=1, column=idx)
        header.fill = HEADER_FILL
        header.font = HEADER_FONT
        if fmt:
            for row in range(2, n_rows + 2):
                ws.cell(row=row, column=idx).number_format = fmt
    ws.freeze_panes = "A2"
    if n_rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(widths))}{n_rows + 1}"


def _write_summary(writer, sheet: str, frame: pd.DataFrame) -> None:
    if frame.empty:
        pd.DataFrame({"No data": []}).to_excel(writer, sheet_name=sheet, index=False)
        return
    frame.to_excel(writer, sheet_name=sheet, index=False)
    ws = writer.sheets[sheet]
    widths = [max(14, len(str(c)) + 2) for c in frame.columns]
    formats = [SUMMARY_FORMATS.get(c) for c in frame.columns]
    _format_sheet(ws, widths, formats, len(frame))


def build_workbook(df: pd.DataFrame) -> bytes:
    """Return .xlsx bytes for an enriched bills frame."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        bills = pd.DataFrame({
            heading: df[col] if col in df.columns else None
            for col, heading, _, _ in BILL_COLUMNS
        })
        # Excel cannot store timezone-aware timestamps; dates are naive already,
        # but normalise defensively.
        for col in bills.columns:
            if pd.api.types.is_datetime64_any_dtype(bills[col]):
                bills[col] = bills[col].dt.tz_localize(None)
        bills.to_excel(writer, sheet_name="Bills", index=False)
        ws = writer.sheets["Bills"]
        _format_sheet(
            ws,
            [width for _, _, _, width in BILL_COLUMNS],
            [fmt for _, _, fmt, _ in BILL_COLUMNS],
            len(bills),
        )

        _write_summary(writer, "Monthly summary", calculations.monthly_summary(df))
        _write_summary(writer, "Yearly summary", calculations.yearly_summary(df))
        _write_summary(writer, "Provider summary", calculations.provider_summary(df))
        _write_summary(writer, "Tariff summary", calculations.tariff_summary(df))
        _write_summary(writer, "Seasonality", calculations.seasonality(df))

        if len(df) >= 2:
            _add_charts(writer, df)

    return buffer.getvalue()


def _add_charts(writer, df: pd.DataFrame) -> None:
    """Native Excel charts on their own sheet, fed by a small helper table."""
    chart_data = pd.DataFrame({
        "Period end": df["period_end"].dt.tz_localize(None),
        "Total kWh": df["total_kwh"],
        "kWh/day": df["kwh_per_day"],
        "Total cost (€)": df["total_cost_eur"],
        "Effective €/kWh": df["effective_eur_per_kwh"],
    })
    chart_data.to_excel(writer, sheet_name="Charts", index=False)
    ws = writer.sheets["Charts"]
    _format_sheet(ws, [14, 12, 11, 14, 16],
                  ["yyyy-mm-dd", "0.00", "0.00", "€#,##0.00", "0.0000"],
                  len(chart_data))
    n = len(chart_data)
    categories = Reference(ws, min_col=1, min_row=2, max_row=n + 1)

    consumption = BarChart()
    consumption.title = "Consumption per bill (kWh)"
    consumption.y_axis.title = "kWh"
    consumption.add_data(Reference(ws, min_col=2, min_row=1, max_row=n + 1),
                         titles_from_data=True)
    consumption.set_categories(categories)
    consumption.height, consumption.width = 8, 18
    ws.add_chart(consumption, "G2")

    daily = LineChart()
    daily.title = "Daily consumption (kWh/day)"
    daily.y_axis.title = "kWh/day"
    daily.add_data(Reference(ws, min_col=3, min_row=1, max_row=n + 1),
                   titles_from_data=True)
    daily.set_categories(categories)
    daily.height, daily.width = 8, 18
    ws.add_chart(daily, "G20")

    cost = BarChart()
    cost.title = "Cost per bill (€)"
    cost.y_axis.title = "€"
    cost.add_data(Reference(ws, min_col=4, min_row=1, max_row=n + 1),
                  titles_from_data=True)
    cost.set_categories(categories)
    cost.height, cost.width = 8, 18
    ws.add_chart(cost, "G38")

    price = LineChart()
    price.title = "Effective price (€/kWh)"
    price.y_axis.title = "€/kWh"
    price.add_data(Reference(ws, min_col=5, min_row=1, max_row=n + 1),
                   titles_from_data=True)
    price.set_categories(categories)
    price.height, price.width = 8, 18
    ws.add_chart(price, "G56")

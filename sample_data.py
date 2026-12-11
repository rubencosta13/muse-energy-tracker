"""Optional demo data so the charts can be explored before real bills exist.

Sample bills use the provider name "Sample Provider (demo)" and a note saying
they are demo data, so they are easy to find and delete in History.
"""

from __future__ import annotations

import calendar
import math
from datetime import date, timedelta

import db

SAMPLE_PROVIDER = "Sample Provider (demo)"


def sample_bills(months: int = 24) -> list[dict]:
    today = date.today()
    bills: list[dict] = []
    # Start `months` ago, aligned to the first of that month.
    year, month = today.year, today.month
    for _ in range(months):
        month -= 1
        if month == 0:
            month, year = 12, year - 1

    for i in range(months):
        last_day = calendar.monthrange(year, month)[1]
        start = date(year, month, 1)
        end = date(year, month, last_day)
        # Seasonal shape: heavier in winter, lighter in summer.
        seasonal = 1 + 0.45 * math.cos((month - 1) / 12 * 2 * math.pi)
        total_kwh = round(260 * seasonal * (1 + 0.03 * ((i % 5) - 2)), 1)

        if i < months // 2:
            tariff = "Simples"
            kwh = {"kwh_simples": total_kwh, "price_simples": 0.1580}
        else:
            tariff = "Bi-horário"
            vazio = round(total_kwh * 0.38, 1)
            kwh = {
                "kwh_vazio": vazio,
                "price_vazio": 0.0940,
                "kwh_fora_vazio": round(total_kwh - vazio, 1),
                "price_fora_vazio": 0.1850,
            }

        days = (end - start).days + 1
        power_charge = 0.35
        energy = sum(
            v * kwh[f"price_{k[4:]}"] for k, v in kwh.items() if k.startswith("kwh_")
        )
        subtotal = energy + days * power_charge
        actual = round(subtotal * 1.23 + 2.85, 2)  # IVA + audiovisual-style fee

        bills.append({
            "provider": SAMPLE_PROVIDER,
            "tariff_type": tariff,
            "period_start": start,
            "period_end": end,
            "issue_date": end + timedelta(days=5),
            "due_date": end + timedelta(days=20),
            "contracted_power_kva": 6.9,
            "power_charge_eur_day": power_charge,
            "actual_total_eur": actual,
            "notes": "Demo data — safe to delete.",
            **kwh,
        })

        month += 1
        if month == 13:
            month, year = 1, year + 1

    return bills


def load_sample_data() -> int:
    bills = sample_bills()
    for bill in bills:
        db.insert_bill(bill)
    return len(bills)

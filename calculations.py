"""Derived figures for electricity bills.

Everything here is pure pandas so it can be unit-tested without Streamlit.
Money is in euros, consumption in kWh, prices in EUR/kWh unless stated.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

COMPONENT_LABELS = {
    "simples": "Simples",
    "vazio": "Vazio",
    "fora_vazio": "Fora de vazio",
    "ponta": "Ponta",
    "cheia": "Cheia",
}

# Which consumption components belong to each tariff type.
TARIFF_COMPONENTS = {
    "Simples": ["simples"],
    "Bi-horário": ["vazio", "fora_vazio"],
    "Tri-horário": ["ponta", "cheia", "vazio"],
}

RAW_COLUMNS = [
    "id", "provider", "tariff_type", "period_start", "period_end",
    "issue_date", "due_date", "contracted_power_kva", "power_charge_eur_day",
    "kwh_simples", "price_simples", "kwh_vazio", "price_vazio",
    "kwh_fora_vazio", "price_fora_vazio", "kwh_ponta", "price_ponta",
    "kwh_cheia", "price_cheia", "actual_total_eur", "notes",
    "pdf_filename", "pdf_original_name",
]


def empty_frame() -> pd.DataFrame:
    return enrich(pd.DataFrame(columns=RAW_COLUMNS))


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Add derived columns to a raw bills frame (safe on an empty frame)."""
    df = df.copy()
    for col in RAW_COLUMNS:
        if col not in df.columns:
            df[col] = pd.Series(dtype="object")

    for col in ("period_start", "period_end", "issue_date", "due_date"):
        df[col] = pd.to_datetime(df[col], errors="coerce")

    numeric = [c for c in RAW_COLUMNS if c.startswith(("kwh_", "price_"))] + [
        "contracted_power_kva", "power_charge_eur_day", "actual_total_eur",
    ]
    for col in numeric:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Inclusive day count: a bill from 1 Jan to 30 Jan covers 30 days.
    df["days"] = (df["period_end"] - df["period_start"]).dt.days + 1

    for comp in COMPONENT_LABELS:
        df[f"cost_{comp}"] = df[f"kwh_{comp}"].fillna(0) * df[f"price_{comp}"].fillna(0)

    kwh_cols = [f"kwh_{c}" for c in COMPONENT_LABELS]
    cost_cols = [f"cost_{c}" for c in COMPONENT_LABELS]
    df["total_kwh"] = df[kwh_cols].fillna(0).sum(axis=1)
    df["energy_cost_eur"] = df[cost_cols].sum(axis=1)
    df["power_cost_eur"] = df["days"] * df["power_charge_eur_day"].fillna(0)

    # Energy + contracted power, before taxes and other fees.
    df["calculated_subtotal_eur"] = df["energy_cost_eur"] + df["power_cost_eur"]
    # Whatever the real bill added on top (IVA, taxes, audiovisual fee, ...).
    df["other_charges_eur"] = df["actual_total_eur"] - df["calculated_subtotal_eur"]
    # The amount used for cost trends: what was actually paid when known.
    df["total_cost_eur"] = df["actual_total_eur"].fillna(df["calculated_subtotal_eur"])

    df["kwh_per_day"] = df["total_kwh"] / df["days"]
    df["cost_per_day_eur"] = df["total_cost_eur"] / df["days"]
    df["effective_eur_per_kwh"] = np.where(
        df["total_kwh"] > 0, df["total_cost_eur"] / df["total_kwh"], np.nan
    )
    df["energy_eur_per_kwh"] = np.where(
        df["total_kwh"] > 0, df["energy_cost_eur"] / df["total_kwh"], np.nan
    )
    df["vazio_share_pct"] = np.where(
        df["total_kwh"] > 0, df["kwh_vazio"].fillna(0) / df["total_kwh"] * 100, np.nan
    )

    # A single representative date per bill for time-series charts.
    df["period_mid"] = df["period_start"] + (df["period_end"] - df["period_start"]) / 2
    df["year"] = df["period_end"].dt.year
    df["month"] = df["period_end"].dt.month
    df["month_label"] = df["period_end"].dt.strftime("%Y-%m")

    return df.sort_values(["period_start", "period_end", "id"]).reset_index(drop=True)


def _summary(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    grouped = df.groupby(keys, dropna=False).agg(
        bills=("id", "count"),
        days=("days", "sum"),
        total_kwh=("total_kwh", "sum"),
        energy_cost_eur=("energy_cost_eur", "sum"),
        power_cost_eur=("power_cost_eur", "sum"),
        other_charges_eur=("other_charges_eur", "sum"),
        total_cost_eur=("total_cost_eur", "sum"),
    ).reset_index()
    grouped["kwh_per_day"] = grouped["total_kwh"] / grouped["days"]
    grouped["cost_per_day_eur"] = grouped["total_cost_eur"] / grouped["days"]
    grouped["effective_eur_per_kwh"] = np.where(
        grouped["total_kwh"] > 0,
        grouped["total_cost_eur"] / grouped["total_kwh"],
        np.nan,
    )
    return grouped


def monthly_summary(df: pd.DataFrame) -> pd.DataFrame:
    return _summary(df, ["month_label"])


def yearly_summary(df: pd.DataFrame) -> pd.DataFrame:
    return _summary(df, ["year"])


def provider_summary(df: pd.DataFrame) -> pd.DataFrame:
    summary = _summary(df, ["provider"])
    if not summary.empty:
        first_last = df.groupby("provider").agg(
            first_bill=("period_start", "min"), last_bill=("period_end", "max")
        ).reset_index()
        summary = summary.merge(first_last, on="provider", how="left")
        summary = summary.sort_values("effective_eur_per_kwh").reset_index(drop=True)
    return summary


def tariff_summary(df: pd.DataFrame) -> pd.DataFrame:
    return _summary(df, ["tariff_type"])


def seasonality(df: pd.DataFrame) -> pd.DataFrame:
    """Average daily consumption for each calendar month."""
    if df.empty:
        return pd.DataFrame()
    result = df.groupby("month").agg(
        bills=("id", "count"),
        avg_kwh_per_day=("kwh_per_day", "mean"),
        avg_cost_per_day_eur=("cost_per_day_eur", "mean"),
        avg_effective_eur_per_kwh=("effective_eur_per_kwh", "mean"),
    ).reset_index()
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    result["month_name"] = result["month"].astype(int).map(
        lambda m: month_names[m - 1]
    )
    return result


def insights(df: pd.DataFrame) -> list[str]:
    """Short, factual observations for the dashboard."""
    if df.empty:
        return []
    notes: list[str] = []

    highest = df.loc[df["kwh_per_day"].idxmax()]
    notes.append(
        f"Highest daily consumption: {highest['kwh_per_day']:.1f} kWh/day "
        f"({highest['period_start']:%d %b %Y} – {highest['period_end']:%d %b %Y}, "
        f"{highest['provider']})."
    )

    priced = df.dropna(subset=["effective_eur_per_kwh"])
    if not priced.empty:
        cheapest = priced.loc[priced["effective_eur_per_kwh"].idxmin()]
        notes.append(
            f"Cheapest bill overall: {cheapest['effective_eur_per_kwh']:.4f} €/kWh effective "
            f"({cheapest['provider']}, ending {cheapest['period_end']:%d %b %Y})."
        )

    if len(df) >= 2:
        latest, previous = df.iloc[-1], df.iloc[-2]
        if previous["kwh_per_day"] > 0:
            change = (latest["kwh_per_day"] / previous["kwh_per_day"] - 1) * 100
            direction = "up" if change >= 0 else "down"
            notes.append(
                f"Latest bill is {abs(change):.1f}% {direction} on kWh/day "
                f"versus the previous bill ({latest['kwh_per_day']:.1f} vs "
                f"{previous['kwh_per_day']:.1f} kWh/day)."
            )

    # Year-on-year for the latest bill's calendar month, when available.
    latest = df.iloc[-1]
    same_month_last_year = df[
        (df["month"] == latest["month"]) & (df["year"] == latest["year"] - 1)
    ]
    if not same_month_last_year.empty:
        prior = same_month_last_year.iloc[-1]
        if prior["kwh_per_day"] > 0:
            change = (latest["kwh_per_day"] / prior["kwh_per_day"] - 1) * 100
            direction = "up" if change >= 0 else "down"
            notes.append(
                f"Versus the same month last year, daily consumption is "
                f"{abs(change):.1f}% {direction}."
            )

    bi_tri = df[df["tariff_type"].isin(["Bi-horário", "Tri-horário"])]
    if not bi_tri.empty and bi_tri["vazio_share_pct"].notna().any():
        notes.append(
            f"Average vazio share on bi/tri-horário bills: "
            f"{bi_tri['vazio_share_pct'].mean():.1f}% of consumption."
        )

    return notes

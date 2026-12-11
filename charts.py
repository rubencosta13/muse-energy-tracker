"""Plotly charts for the dashboard and trends page.

Every function takes an enriched frame (see calculations.enrich) and returns
a Plotly figure, or None when there is not enough data to draw it.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

import calculations

COMPONENT_COLOURS = {
    "Simples": "#4C78A8",
    "Vazio": "#54A24B",
    "Fora de vazio": "#F58518",
    "Ponta": "#E45756",
    "Cheia": "#B279A2",
}


def _layout(fig: go.Figure, y_title: str | None = None) -> go.Figure:
    fig.update_layout(
        margin=dict(l=10, r=10, t=40, b=10),
        legend_title_text="",
        hovermode="x unified",
    )
    if y_title:
        fig.update_yaxes(title_text=y_title)
    return fig


def consumption_stacked(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    frames = []
    for comp, label in calculations.COMPONENT_LABELS.items():
        part = df[df[f"kwh_{comp}"].fillna(0) > 0][["period_mid"]].copy()
        part["Component"] = label
        part["kWh"] = df.loc[part.index, f"kwh_{comp}"]
        frames.append(part)
    long = pd.concat(frames, ignore_index=True)
    if long.empty:
        return None
    fig = px.bar(
        long, x="period_mid", y="kWh", color="Component",
        color_discrete_map=COMPONENT_COLOURS, barmode="stack",
        title="Consumption per bill, by tariff period",
        labels={"period_mid": "Billing period"},
    )
    return _layout(fig, "kWh")


def cost_stacked(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    parts = pd.DataFrame({
        "period_mid": df["period_mid"],
        "Energy": df["energy_cost_eur"],
        "Contracted power": df["power_cost_eur"],
        "Taxes & other": df["other_charges_eur"].fillna(0).clip(lower=0),
    })
    long = parts.melt(id_vars="period_mid", var_name="Part", value_name="€")
    fig = px.bar(
        long, x="period_mid", y="€", color="Part", barmode="stack",
        title="Cost per bill, by part",
        labels={"period_mid": "Billing period"},
        color_discrete_map={
            "Energy": "#4C78A8", "Contracted power": "#F58518",
            "Taxes & other": "#BAB0AC",
        },
    )
    return _layout(fig, "€")


def daily_consumption(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = px.line(
        df, x="period_mid", y="kwh_per_day", markers=True,
        title="Daily consumption (normalised for bill length)",
        labels={"period_mid": "Billing period", "kwh_per_day": "kWh/day"},
    )
    if len(df) >= 3:
        rolling = df["kwh_per_day"].rolling(3, min_periods=1).mean()
        fig.add_scatter(
            x=df["period_mid"], y=rolling, mode="lines",
            name="3-bill rolling average", line=dict(dash="dash"),
        )
    return _layout(fig, "kWh/day")


def daily_cost(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = px.line(
        df, x="period_mid", y="cost_per_day_eur", markers=True,
        title="Daily cost",
        labels={"period_mid": "Billing period", "cost_per_day_eur": "€/day"},
    )
    if len(df) >= 3:
        rolling = df["cost_per_day_eur"].rolling(3, min_periods=1).mean()
        fig.add_scatter(
            x=df["period_mid"], y=rolling, mode="lines",
            name="3-bill rolling average", line=dict(dash="dash"),
        )
    return _layout(fig, "€/day")


def effective_price(df: pd.DataFrame) -> go.Figure | None:
    data = df.dropna(subset=["effective_eur_per_kwh"])
    if data.empty:
        return None
    fig = px.line(
        data, x="period_mid", y="effective_eur_per_kwh", color="provider",
        markers=True, title="Effective price (total cost ÷ kWh)",
        labels={"period_mid": "Billing period",
                "effective_eur_per_kwh": "€/kWh", "provider": "Provider"},
    )
    fig.add_scatter(
        x=data["period_mid"], y=data["energy_eur_per_kwh"], mode="lines+markers",
        name="Energy only (€/kWh)", line=dict(dash="dot", color="grey"),
    )
    return _layout(fig, "€/kWh")


def component_prices(df: pd.DataFrame) -> go.Figure | None:
    frames = []
    for comp, label in calculations.COMPONENT_LABELS.items():
        part = df[df[f"price_{comp}"].notna()][["period_mid"]].copy()
        part["Component"] = label
        part["€/kWh"] = df.loc[part.index, f"price_{comp}"]
        frames.append(part)
    long = pd.concat(frames, ignore_index=True)
    if long.empty:
        return None
    fig = px.line(
        long, x="period_mid", y="€/kWh", color="Component", markers=True,
        color_discrete_map=COMPONENT_COLOURS,
        title="Energy prices by tariff period",
        labels={"period_mid": "Billing period"},
    )
    return _layout(fig, "€/kWh")


def power_charge(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = px.line(
        df, x="period_mid", y="power_charge_eur_day", color="provider",
        markers=True, title="Contracted power charge",
        labels={"period_mid": "Billing period",
                "power_charge_eur_day": "€/day", "provider": "Provider"},
    )
    fig.update_traces(line_shape="hv")
    return _layout(fig, "€/day")


def vazio_share(df: pd.DataFrame) -> go.Figure | None:
    data = df[df["tariff_type"].isin(["Bi-horário", "Tri-horário"])].dropna(
        subset=["vazio_share_pct"]
    )
    if data.empty:
        return None
    fig = px.bar(
        data, x="period_mid", y="vazio_share_pct",
        title="Vazio share of consumption (bi/tri-horário)",
        labels={"period_mid": "Billing period", "vazio_share_pct": "% in vazio"},
        color_discrete_sequence=["#54A24B"],
    )
    return _layout(fig, "%")


def seasonality_chart(df: pd.DataFrame) -> go.Figure | None:
    data = calculations.seasonality(df)
    if data.empty:
        return None
    fig = px.bar(
        data, x="month_name", y="avg_kwh_per_day",
        title="Seasonality: average kWh/day by calendar month",
        labels={"month_name": "Month", "avg_kwh_per_day": "Avg kWh/day"},
        category_orders={"month_name": ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]},
    )
    return _layout(fig, "kWh/day")


def year_comparison(df: pd.DataFrame) -> go.Figure | None:
    if df.empty or df["year"].nunique() < 1:
        return None
    fig = px.line(
        df, x="month", y="kwh_per_day", color=df["year"].astype(str),
        markers=True, title="kWh/day by month, compared across years",
        labels={"month": "Month", "kwh_per_day": "kWh/day", "color": "Year"},
    )
    fig.update_xaxes(
        tickmode="array", tickvals=list(range(1, 13)),
        ticktext=["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    )
    return _layout(fig, "kWh/day")


def yearly_totals(df: pd.DataFrame) -> go.Figure | None:
    data = calculations.yearly_summary(df)
    if data.empty:
        return None
    fig = go.Figure()
    fig.add_bar(x=data["year"].astype(str), y=data["total_kwh"], name="kWh")
    fig.add_scatter(
        x=data["year"].astype(str), y=data["total_cost_eur"], name="Cost (€)",
        yaxis="y2", mode="lines+markers",
    )
    fig.update_layout(
        title="Yearly totals", margin=dict(l=10, r=10, t=40, b=10),
        yaxis=dict(title="kWh"),
        yaxis2=dict(title="€", overlaying="y", side="right"),
        legend_title_text="",
    )
    return fig


def provider_comparison(df: pd.DataFrame) -> go.Figure | None:
    data = calculations.provider_summary(df)
    if data.empty:
        return None
    fig = px.bar(
        data, x="provider", y="effective_eur_per_kwh",
        title="Effective €/kWh by provider (all bills combined)",
        labels={"provider": "Provider", "effective_eur_per_kwh": "€/kWh"},
        text_auto=".4f",
    )
    return _layout(fig, "€/kWh")


def cost_breakdown_donut(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    values = {
        "Energy": df["energy_cost_eur"].sum(),
        "Contracted power": df["power_cost_eur"].sum(),
        "Taxes & other": df["other_charges_eur"].fillna(0).clip(lower=0).sum(),
    }
    values = {k: v for k, v in values.items() if v > 0}
    if not values:
        return None
    fig = px.pie(
        names=list(values), values=list(values.values()), hole=0.45,
        title="Where the money went (all bills)",
        color=list(values),
        color_discrete_map={
            "Energy": "#4C78A8", "Contracted power": "#F58518",
            "Taxes & other": "#BAB0AC",
        },
    )
    fig.update_layout(margin=dict(l=10, r=10, t=40, b=10), legend_title_text="")
    return fig


def consumption_vs_cost(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    fig = px.scatter(
        df, x="total_kwh", y="total_cost_eur", color="provider",
        size="days", hover_data=["period_start", "period_end", "tariff_type"],
        title="Consumption vs. cost per bill (bubble = bill length)",
        labels={"total_kwh": "kWh", "total_cost_eur": "€", "provider": "Provider"},
    )
    return _layout(fig, "€")


def heatmap(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    pivot = df.pivot_table(
        index="year", columns="month", values="kwh_per_day", aggfunc="mean"
    )
    if pivot.empty:
        return None
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig = px.imshow(
        pivot, x=[month_names[m - 1] for m in pivot.columns],
        y=[str(y) for y in pivot.index], text_auto=".1f",
        color_continuous_scale="YlOrRd",
        title="kWh/day heatmap (year × month)",
        labels={"x": "Month", "y": "Year", "color": "kWh/day"},
        aspect="auto",
    )
    fig.update_layout(margin=dict(l=10, r=10, t=40, b=10))
    return fig


def cumulative(df: pd.DataFrame) -> go.Figure | None:
    if df.empty:
        return None
    data = df.copy()
    data["cumulative_kwh"] = data["total_kwh"].cumsum()
    data["cumulative_cost"] = data["total_cost_eur"].cumsum()
    fig = go.Figure()
    fig.add_scatter(x=data["period_mid"], y=data["cumulative_kwh"],
                    name="Cumulative kWh", mode="lines+markers")
    fig.add_scatter(x=data["period_mid"], y=data["cumulative_cost"],
                    name="Cumulative cost (€)", yaxis="y2", mode="lines+markers")
    fig.update_layout(
        title="Cumulative consumption and cost",
        margin=dict(l=10, r=10, t=40, b=10), legend_title_text="",
        yaxis=dict(title="kWh"),
        yaxis2=dict(title="€", overlaying="y", side="right"),
    )
    return fig

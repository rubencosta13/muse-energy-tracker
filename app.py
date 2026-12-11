"""Electricity Bill Tracker — Streamlit app.

Run locally:   streamlit run app.py
Run in Docker: docker compose up --build   (then http://localhost:8501)
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

import calculations
import charts
import db
import excel_export
import sample_data

st.set_page_config(page_title="Electricity Bill Tracker", page_icon="⚡", layout="wide")

db.init_db()

COMMON_KVA = [1.15, 2.3, 3.45, 4.6, 5.75, 6.9, 10.35, 13.8, 17.25, 20.7, 27.6, 34.5, 41.4]


# --------------------------------------------------------------------------- #
# Data helpers
# --------------------------------------------------------------------------- #
@st.cache_data(ttl=5)
def load_bills() -> pd.DataFrame:
    return calculations.enrich(pd.DataFrame(db.list_bills()))


def refresh() -> None:
    load_bills.clear()


def fmt_eur(value: float | None) -> str:
    return "—" if value is None or pd.isna(value) else f"€{value:,.2f}"


def show_chart(fig) -> None:
    if fig is not None:
        st.plotly_chart(fig, width="stretch")


def flash(message: str) -> None:
    st.session_state["flash"] = message


# --------------------------------------------------------------------------- #
# Bill form (add / edit)
# --------------------------------------------------------------------------- #
def bill_form(existing: dict | None = None) -> None:
    """Render the add/edit form and save on submit."""
    editing = existing is not None
    key_prefix = f"edit_{existing['id']}" if editing else "add"

    providers = db.list_providers()
    default_tariff = existing["tariff_type"] if editing else "Simples"
    tariff = st.selectbox(
        "Tariff type",
        db.TARIFF_TYPES,
        index=db.TARIFF_TYPES.index(default_tariff),
        key=f"{key_prefix}_tariff",
        help="Simples: one price. Bi-horário: vazio + fora de vazio. "
             "Tri-horário: ponta + cheia + vazio.",
    )
    components = calculations.TARIFF_COMPONENTS[tariff]

    with st.form(f"{key_prefix}_form"):
        st.subheader("Provider and period")
        col1, col2 = st.columns(2)
        with col1:
            if providers and not editing:
                choice = st.selectbox(
                    "Energy provider", ["(new provider)"] + providers,
                    key=f"{key_prefix}_provider_choice",
                )
                provider = (
                    st.text_input("New provider name", key=f"{key_prefix}_provider_new")
                    if choice == "(new provider)" else choice
                )
            else:
                provider = st.text_input(
                    "Energy provider",
                    value=existing["provider"] if editing else "",
                    placeholder="e.g. EDP, Endesa, Galp, Iberdrola…",
                    key=f"{key_prefix}_provider",
                )
            today = date.today()
            period_start = st.date_input(
                "Period start",
                value=pd.to_datetime(existing["period_start"]).date() if editing
                else today.replace(day=1) - timedelta(days=30),
                key=f"{key_prefix}_start",
            )
            period_end = st.date_input(
                "Period end",
                value=pd.to_datetime(existing["period_end"]).date() if editing
                else today.replace(day=1) - timedelta(days=1),
                key=f"{key_prefix}_end",
            )
        with col2:
            has_issue = st.checkbox(
                "Bill has an issue date",
                value=bool(editing and existing.get("issue_date")),
                key=f"{key_prefix}_has_issue",
            )
            issue_date = st.date_input(
                "Issue date",
                value=pd.to_datetime(existing["issue_date"]).date()
                if editing and existing.get("issue_date") else date.today(),
                disabled=not has_issue,
                key=f"{key_prefix}_issue",
            )
            has_due = st.checkbox(
                "Bill has a due date",
                value=bool(editing and existing.get("due_date")),
                key=f"{key_prefix}_has_due",
            )
            due_date = st.date_input(
                "Due date",
                value=pd.to_datetime(existing["due_date"]).date()
                if editing and existing.get("due_date") else date.today() + timedelta(days=15),
                disabled=not has_due,
                key=f"{key_prefix}_due",
            )

        st.subheader("Contracted power")
        col1, col2 = st.columns(2)
        with col1:
            default_kva = float(existing["contracted_power_kva"]) if editing else 6.9
            kva_options = sorted(set(COMMON_KVA + [default_kva]))
            contracted_kva = st.selectbox(
                "Contracted power (kVA)", kva_options,
                index=kva_options.index(default_kva),
                format_func=lambda v: f"{v:.2f} kVA",
                key=f"{key_prefix}_kva",
            )
        with col2:
            power_charge = st.number_input(
                "Power charge (€/day)",
                min_value=0.0, step=0.0001, format="%.4f",
                value=float(existing["power_charge_eur_day"]) if editing else 0.0,
                key=f"{key_prefix}_power_charge",
                help="The daily contracted-power charge shown on the bill.",
            )

        st.subheader(f"Consumption — {tariff}")
        values: dict[str, float] = {}
        cols = st.columns(len(components))
        for col, comp in zip(cols, components):
            label = calculations.COMPONENT_LABELS[comp]
            with col:
                values[f"kwh_{comp}"] = st.number_input(
                    f"{label} (kWh)", min_value=0.0, step=1.0, format="%.2f",
                    value=float(existing.get(f"kwh_{comp}") or 0) if editing else 0.0,
                    key=f"{key_prefix}_kwh_{comp}",
                )
                values[f"price_{comp}"] = st.number_input(
                    f"{label} price (€/kWh)", min_value=0.0, step=0.0001,
                    format="%.4f",
                    value=float(existing.get(f"price_{comp}") or 0) if editing else 0.0,
                    key=f"{key_prefix}_price_{comp}",
                )

        st.subheader("Total and bill PDF")
        col1, col2 = st.columns(2)
        with col1:
            has_actual = st.checkbox(
                "I know the actual total paid (incl. taxes/fees)",
                value=bool(editing and existing.get("actual_total_eur") is not None),
                key=f"{key_prefix}_has_actual",
            )
            actual_total = st.number_input(
                "Actual total paid (€)", min_value=0.0, step=0.01, format="%.2f",
                value=float(existing.get("actual_total_eur") or 0) if editing else 0.0,
                disabled=not has_actual,
                key=f"{key_prefix}_actual",
            )
            notes = st.text_area(
                "Notes (optional)",
                value=existing.get("notes") or "" if editing else "",
                key=f"{key_prefix}_notes",
            )
        with col2:
            uploaded = st.file_uploader(
                "Bill PDF (for your records)", type=["pdf"],
                key=f"{key_prefix}_pdf",
            )
            remove_pdf = False
            if editing and existing.get("pdf_filename"):
                st.caption(f"Current PDF: {existing.get('pdf_original_name') or existing['pdf_filename']}")
                remove_pdf = st.checkbox(
                    "Remove the stored PDF", key=f"{key_prefix}_remove_pdf"
                )
            allow_duplicate = st.checkbox(
                "Allow saving even if a bill for this provider and period already exists",
                key=f"{key_prefix}_allow_dup",
            )

        # Live preview of the calculated subtotal.
        days = (period_end - period_start).days + 1
        energy = sum(values[f"kwh_{c}"] * values[f"price_{c}"] for c in components)
        if days > 0:
            st.info(
                f"Preview: {days} days · energy {fmt_eur(energy)} · "
                f"contracted power {fmt_eur(days * power_charge)} · "
                f"calculated subtotal before taxes/fees "
                f"{fmt_eur(energy + days * power_charge)}"
            )

        submitted = st.form_submit_button(
            "Save changes" if editing else "Add bill", type="primary"
        )

    if not submitted:
        return

    # ---- validation ------------------------------------------------------- #
    errors = []
    if not provider or not provider.strip():
        errors.append("Please enter the energy provider.")
    if period_end < period_start:
        errors.append("Period end must be on or after period start.")
    if sum(values[f"kwh_{c}"] for c in components) <= 0:
        errors.append("Total consumption must be greater than 0 kWh.")
    pdf_bytes = None
    if uploaded is not None:
        pdf_bytes = uploaded.getvalue()
        if not pdf_bytes.startswith(b"%PDF"):
            errors.append("The uploaded file does not look like a PDF.")
    duplicate = None
    if not errors and not allow_duplicate:
        duplicate = db.find_duplicate(
            provider, period_start.isoformat(), period_end.isoformat(),
            exclude_id=existing["id"] if editing else None,
        )
        if duplicate:
            errors.append(
                f"A bill for {provider} covering {period_start} to {period_end} "
                "already exists. Tick the 'allow saving' box if this is intentional."
            )
    if errors:
        for error in errors:
            st.error(error)
        return

    # ---- save ------------------------------------------------------------- #
    bill = {
        "provider": provider.strip(),
        "tariff_type": tariff,
        "period_start": period_start,
        "period_end": period_end,
        "issue_date": issue_date if has_issue else None,
        "due_date": due_date if has_due else None,
        "contracted_power_kva": contracted_kva,
        "power_charge_eur_day": power_charge,
        "actual_total_eur": actual_total if has_actual else None,
        "notes": notes,
        "pdf_filename": existing.get("pdf_filename") if editing else None,
        "pdf_original_name": existing.get("pdf_original_name") if editing else None,
    }
    for comp in calculations.COMPONENT_LABELS:
        bill[f"kwh_{comp}"] = values.get(f"kwh_{comp}")
        bill[f"price_{comp}"] = values.get(f"price_{comp}")

    if editing:
        bill_id = existing["id"]
        if remove_pdf and not uploaded:
            db.remove_pdf(existing.get("pdf_filename"))
            bill["pdf_filename"] = None
            bill["pdf_original_name"] = None
        db.update_bill(bill_id, bill)
    else:
        bill_id = db.insert_bill(bill)

    if pdf_bytes is not None:
        if editing and existing.get("pdf_filename"):
            db.remove_pdf(existing["pdf_filename"])
        filename = db.save_pdf(
            bill_id, bill["provider"], period_start.isoformat(),
            period_end.isoformat(), pdf_bytes,
        )
        bill["pdf_filename"] = filename
        bill["pdf_original_name"] = uploaded.name
        db.update_bill(bill_id, bill)

    refresh()
    flash("Bill saved." if editing else "Bill added.")
    st.rerun()


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #
def page_dashboard(df: pd.DataFrame) -> None:
    st.title("⚡ Electricity Bill Tracker")
    if df.empty:
        st.info("No bills yet. Add your first bill from the sidebar, or load "
                "demo data to explore the charts first.")
        if st.button("Load 24 months of demo data"):
            count = sample_data.load_sample_data()
            refresh()
            flash(f"Loaded {count} demo bills. Delete them later from History.")
            st.rerun()
        return

    total_kwh = df["total_kwh"].sum()
    total_cost = df["total_cost_eur"].sum()
    latest = df.iloc[-1]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Bills recorded", len(df))
    col2.metric("Total consumption", f"{total_kwh:,.0f} kWh")
    col3.metric("Total cost", fmt_eur(total_cost))
    col4.metric(
        "Overall effective price",
        f"€{total_cost / total_kwh:.4f}/kWh" if total_kwh else "—",
    )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Average kWh/day", f"{df['kwh_per_day'].mean():.1f}")
    col2.metric("Average cost/day", fmt_eur(df["cost_per_day_eur"].mean()))
    col3.metric(
        "Latest bill",
        fmt_eur(latest["total_cost_eur"]),
        help=f"{latest['provider']}, {latest['period_start']:%d %b %Y} – "
             f"{latest['period_end']:%d %b %Y}",
    )
    col4.metric("Current provider", latest["provider"])

    notes = calculations.insights(df)
    if notes:
        st.subheader("Insights")
        for note in notes:
            st.markdown(f"- {note}")

    col1, col2 = st.columns(2)
    with col1:
        show_chart(charts.daily_consumption(df))
        show_chart(charts.consumption_stacked(df))
    with col2:
        show_chart(charts.effective_price(df))
        show_chart(charts.cost_stacked(df))


def page_history(df: pd.DataFrame) -> None:
    st.title("Bill history")
    if df.empty:
        st.info("No bills recorded yet.")
        return

    col1, col2, col3 = st.columns(3)
    providers = ["All providers"] + sorted(df["provider"].unique())
    provider = col1.selectbox("Provider", providers)
    tariffs = ["All tariffs"] + [t for t in db.TARIFF_TYPES if t in set(df["tariff_type"])]
    tariff = col2.selectbox("Tariff", tariffs)
    years = ["All years"] + [str(int(y)) for y in sorted(df["year"].dropna().unique(), reverse=True)]
    year = col3.selectbox("Year (period end)", years)

    filtered = df.copy()
    if provider != "All providers":
        filtered = filtered[filtered["provider"] == provider]
    if tariff != "All tariffs":
        filtered = filtered[filtered["tariff_type"] == tariff]
    if year != "All years":
        filtered = filtered[filtered["year"] == int(year)]

    display = pd.DataFrame({
        "ID": filtered["id"],
        "Provider": filtered["provider"],
        "Tariff": filtered["tariff_type"],
        "Period": filtered["period_start"].dt.strftime("%Y-%m-%d") + " → "
                  + filtered["period_end"].dt.strftime("%Y-%m-%d"),
        "Days": filtered["days"],
        "kVA": filtered["contracted_power_kva"],
        "Total kWh": filtered["total_kwh"].round(1),
        "kWh/day": filtered["kwh_per_day"].round(2),
        "Energy €": filtered["energy_cost_eur"].round(2),
        "Power €": filtered["power_cost_eur"].round(2),
        "Taxes & other €": filtered["other_charges_eur"].round(2),
        "Total €": filtered["total_cost_eur"].round(2),
        "Effective €/kWh": filtered["effective_eur_per_kwh"].round(4),
        "PDF": filtered["pdf_filename"].notna().map({True: "📄", False: "—"}),
    })
    st.dataframe(display, width="stretch", hide_index=True)
    st.caption(f"{len(filtered)} bill(s) · {filtered['total_kwh'].sum():,.0f} kWh · "
               f"{fmt_eur(filtered['total_cost_eur'].sum())}")

    st.subheader("View, download, edit or delete a bill")
    options = {
        f"#{int(row.id)} · {row.provider} · {row.period_start:%Y-%m-%d} → "
        f"{row.period_end:%Y-%m-%d} · {row.tariff_type}": int(row.id)
        for row in filtered.itertuples()
    }
    if not options:
        st.info("No bills match these filters.")
        return
    selected_label = st.selectbox("Select a bill", list(options))
    bill = db.get_bill(options[selected_label])
    if bill is None:
        st.warning("That bill no longer exists.")
        return

    row = df[df["id"] == bill["id"]].iloc[0]
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total consumption", f"{row['total_kwh']:,.1f} kWh")
    col2.metric("Calculated subtotal", fmt_eur(row["calculated_subtotal_eur"]))
    col3.metric("Actual total", fmt_eur(row["actual_total_eur"]))
    col4.metric("Effective price",
                f"€{row['effective_eur_per_kwh']:.4f}/kWh"
                if pd.notna(row["effective_eur_per_kwh"]) else "—")
    if bill.get("notes"):
        st.markdown(f"**Notes:** {bill['notes']}")

    if bill.get("pdf_filename"):
        pdf_path = db.BILLS_DIR / Path(bill["pdf_filename"]).name
        if pdf_path.exists():
            st.download_button(
                "⬇️ Download bill PDF",
                data=pdf_path.read_bytes(),
                file_name=bill.get("pdf_original_name") or pdf_path.name,
                mime="application/pdf",
            )
        else:
            st.warning("A PDF was recorded for this bill but the file is missing "
                       "from storage.")

    with st.expander("✏️ Edit this bill"):
        bill_form(existing=bill)

    with st.expander("🗑️ Delete this bill"):
        st.warning("This permanently deletes the record and its stored PDF.")
        confirm = st.checkbox("I understand — delete this bill",
                              key=f"confirm_delete_{bill['id']}")
        if st.button("Delete bill", disabled=not confirm, type="primary"):
            deleted = db.delete_bill(bill["id"])
            if deleted:
                db.remove_pdf(deleted.get("pdf_filename"))
            refresh()
            flash("Bill deleted.")
            st.rerun()


def page_trends(df: pd.DataFrame) -> None:
    st.title("Trends & visualisations")
    if df.empty:
        st.info("Add at least one bill to see trends. Two or more bills make "
                "the charts much more interesting.")
        return

    col1, col2, col3 = st.columns(3)
    providers = col1.multiselect(
        "Providers", sorted(df["provider"].unique()),
        default=sorted(df["provider"].unique()),
    )
    tariffs = col2.multiselect(
        "Tariffs", [t for t in db.TARIFF_TYPES if t in set(df["tariff_type"])],
        default=[t for t in db.TARIFF_TYPES if t in set(df["tariff_type"])],
    )
    min_date, max_date = df["period_start"].min().date(), df["period_end"].max().date()
    date_range = col3.date_input(
        "Period range", value=(min_date, max_date),
        min_value=min_date, max_value=max_date,
    )

    filtered = df[df["provider"].isin(providers) & df["tariff_type"].isin(tariffs)]
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start, end = date_range
        filtered = filtered[
            (filtered["period_end"].dt.date >= start)
            & (filtered["period_start"].dt.date <= end)
        ]
    if filtered.empty:
        st.warning("No bills match these filters.")
        return

    st.subheader("Consumption")
    col1, col2 = st.columns(2)
    with col1:
        show_chart(charts.consumption_stacked(filtered))
        show_chart(charts.seasonality_chart(filtered))
        show_chart(charts.heatmap(filtered))
    with col2:
        show_chart(charts.daily_consumption(filtered))
        show_chart(charts.year_comparison(filtered))
        show_chart(charts.vazio_share(filtered))

    st.subheader("Cost and prices")
    col1, col2 = st.columns(2)
    with col1:
        show_chart(charts.cost_stacked(filtered))
        show_chart(charts.component_prices(filtered))
        show_chart(charts.provider_comparison(filtered))
    with col2:
        show_chart(charts.daily_cost(filtered))
        show_chart(charts.effective_price(filtered))
        show_chart(charts.power_charge(filtered))

    st.subheader("Totals and relationships")
    col1, col2 = st.columns(2)
    with col1:
        show_chart(charts.yearly_totals(filtered))
        show_chart(charts.consumption_vs_cost(filtered))
    with col2:
        show_chart(charts.cumulative(filtered))
        show_chart(charts.cost_breakdown_donut(filtered))

    st.subheader("Summaries")
    tab_month, tab_year, tab_provider, tab_tariff = st.tabs(
        ["Monthly", "Yearly", "By provider", "By tariff"]
    )
    with tab_month:
        st.dataframe(calculations.monthly_summary(filtered),
                     width="stretch", hide_index=True)
    with tab_year:
        st.dataframe(calculations.yearly_summary(filtered),
                     width="stretch", hide_index=True)
    with tab_provider:
        st.dataframe(calculations.provider_summary(filtered),
                     width="stretch", hide_index=True)
    with tab_tariff:
        st.dataframe(calculations.tariff_summary(filtered),
                     width="stretch", hide_index=True)


def page_export(df: pd.DataFrame) -> None:
    st.title("Export")
    if df.empty:
        st.info("Nothing to export yet — add a bill first.")
        return

    st.markdown(
        "The Excel workbook contains: **Bills** (every record with derived "
        "figures), **Monthly / Yearly / Provider / Tariff summaries**, "
        "**Seasonality**, and a **Charts** sheet with native Excel charts."
    )
    workbook = excel_export.build_workbook(df)
    st.download_button(
        "⬇️ Download Excel workbook (.xlsx)",
        data=workbook,
        file_name=f"electricity-bills-{date.today():%Y-%m-%d}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
    )

    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button(
        "⬇️ Download CSV (all columns)",
        data=csv,
        file_name=f"electricity-bills-{date.today():%Y-%m-%d}.csv",
        mime="text/csv",
    )

    st.subheader("Preview")
    st.dataframe(
        df[["provider", "tariff_type", "period_start", "period_end", "days",
            "total_kwh", "total_cost_eur", "effective_eur_per_kwh"]],
        width="stretch", hide_index=True,
    )


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))

    df = load_bills()

    st.sidebar.title("⚡ Electricity Bills")
    page = st.sidebar.radio(
        "Go to",
        ["Dashboard", "Add bill", "History", "Trends & visualisations", "Export"],
    )
    st.sidebar.markdown("---")
    st.sidebar.caption(
        f"{len(df)} bill(s) recorded\n\n"
        f"Database: `{db.DB_PATH}`\n\n"
        f"Bill PDFs: `{db.BILLS_DIR}`"
    )

    if page == "Dashboard":
        page_dashboard(df)
    elif page == "Add bill":
        st.title("Add a bill")
        bill_form()
    elif page == "History":
        page_history(df)
    elif page == "Trends & visualisations":
        page_trends(df)
    elif page == "Export":
        page_export(df)


if __name__ == "__main__":
    main()

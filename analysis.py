"""Data cleaning and descriptive analytics for AGR-03 NPK Synergy Ratios.

The calculations are descriptive only. They do not estimate optimal fertilizer
rates or establish cause-and-effect relationships.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


ALIASES = {
    "N": {"n", "nitrogen", "nitrogen_content"},
    "P": {"p", "phosphorus", "phosphorous", "phosphorus_content"},
    "K": {"k", "potassium", "potassium_content"},
    "crop": {"crop", "label", "crop_class", "crop_group", "sample_group", "class", "crop_name"},
    "unit": {"unit", "units", "reported_unit", "reported_units", "measurement_unit"},
}


def _normalise_header(value: Any) -> str:
    return str(value).strip().lower().replace(" ", "_").replace("-", "_")


def load_dataset(path_or_buffer: Any, unit_override: str = "") -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load a CSV, map accepted column names, and clean invalid NPK rows."""
    raw = pd.read_csv(path_or_buffer)
    raw_count = int(len(raw))
    rename: dict[str, str] = {}
    normalized = {_normalise_header(c): c for c in raw.columns}

    for canonical, aliases in ALIASES.items():
        found = next((normalized[a] for a in aliases if a in normalized), None)
        if found is not None:
            rename[found] = canonical

    df = raw.rename(columns=rename).copy()
    missing = [col for col in ("N", "P", "K", "crop") if col not in df.columns]
    if missing:
        raise ValueError(
            "Missing required column(s): " + ", ".join(missing) +
            ". Include N, P, K and a crop/group column such as label or crop."
        )

    if "unit" not in df.columns:
        verified_unit = unit_override.strip() if unit_override else "Not stated in source"
        df["unit"] = verified_unit
    else:
        df["unit"] = df["unit"].fillna("").astype(str).str.strip()
        if unit_override.strip():
            df.loc[df["unit"].eq(""), "unit"] = unit_override.strip()
        df.loc[df["unit"].eq(""), "unit"] = "Not stated in source"

    df["crop"] = df["crop"].astype("string").str.strip()
    for col in ("N", "P", "K"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    missing_npk = df[["N", "P", "K"]].isna().any(axis=1)
    missing_crop = df["crop"].isna() | df["crop"].eq("")
    negative_npk = (df[["N", "P", "K"]] < 0).any(axis=1)
    bad = missing_npk | missing_crop | negative_npk
    removed = int(bad.sum())
    df = df.loc[~bad].copy()

    if df.empty:
        raise ValueError("No usable rows remain after cleaning. Check the N, P, K and crop values.")

    df["crop"] = df["crop"].astype(str)
    df["unit"] = df["unit"].astype(str)

    # A zero denominator is represented as NaN, never infinity or zero.
    df["N_to_P"] = df["N"].div(df["P"].replace(0, np.nan))
    df["N_to_K"] = df["N"].div(df["K"].replace(0, np.nan))
    df["P_to_K"] = df["P"].div(df["K"].replace(0, np.nan))

    total = df["N"] + df["P"] + df["K"]
    safe_total = total.replace(0, np.nan)
    df["N_share_pct"] = df["N"].div(safe_total) * 100
    df["P_share_pct"] = df["P"].div(safe_total) * 100
    df["K_share_pct"] = df["K"].div(safe_total) * 100

    meta = {
        "raw_rows": raw_count,
        "valid_rows": int(len(df)),
        "removed_rows": removed,
        "crop_count": int(df["crop"].nunique()),
        "units": sorted(df["unit"].dropna().unique().tolist()),
        "unit_in_source": "unit" in df.columns and "unit" in rename.values(),
    }
    return df, meta


def _safe_float(value: Any, digits: int = 3) -> str:
    if pd.isna(value) or not np.isfinite(value):
        return "Undefined"
    return f"{float(value):.{digits}f}"


def build_dashboard(df: pd.DataFrame, meta: dict[str, Any], selected_unit: str) -> dict[str, Any]:
    """Build descriptive tables and Plotly figures for one reported unit."""
    unit_df = df.loc[df["unit"] == selected_unit].copy()
    if unit_df.empty:
        unit_df = df.copy()
        selected_unit = "All available records"

    crops = (
        unit_df.groupby("crop", dropna=False)
        .agg(
            samples=("crop", "size"),
            N_mean=("N", "mean"), P_mean=("P", "mean"), K_mean=("K", "mean"),
            N_median=("N", "median"), P_median=("P", "median"), K_median=("K", "median"),
            N_to_P_mean=("N_to_P", "mean"), N_to_K_mean=("N_to_K", "mean"), P_to_K_mean=("P_to_K", "mean"),
        )
        .reset_index()
        .sort_values("crop")
    )

    # Distribution plot: three box plots using the currently selected unit.
    long_npk = unit_df.melt(id_vars=["crop"], value_vars=["N", "P", "K"],
                            var_name="Nutrient", value_name="Reported value")
    dist_fig = px.box(
        long_npk, x="Nutrient", y="Reported value", color="Nutrient",
        points="outliers", title="N, P and K distributions",
        hover_data=["crop"],
    )
    dist_fig.update_layout(margin=dict(l=20, r=20, t=55, b=20), showlegend=False)

    # Pearson heatmap; values may be blank when a column is constant or too short.
    corr = unit_df[["N", "P", "K"]].corr(method="pearson", min_periods=2)
    heat_fig = go.Figure(data=go.Heatmap(
        z=corr.values, x=corr.columns.tolist(), y=corr.index.tolist(),
        zmin=-1, zmax=1, colorscale="RdBu", reversescale=True,
        text=np.round(corr.values, 2), texttemplate="%{text}",
        hovertemplate="%{y} vs %{x}<br>Pearson r: %{z:.3f}<extra></extra>",
        colorbar=dict(title="r"),
    ))
    heat_fig.update_layout(title="NPK Pearson correlation heatmap",
                           margin=dict(l=30, r=20, t=55, b=25))

    # Animated crop comparison: each frame shows one crop group's average N, P and K.
    mean_long = crops.melt(id_vars=["crop"], value_vars=["N_mean", "P_mean", "K_mean"],
                           var_name="Nutrient", value_name="Mean reported value")
    mean_long["Nutrient"] = mean_long["Nutrient"].str.replace("_mean", "", regex=False)
    max_y = float(mean_long["Mean reported value"].max()) if len(mean_long) else 1.0
    anim_fig = px.bar(
        mean_long, x="Nutrient", y="Mean reported value", color="Nutrient",
        animation_frame="crop", range_y=[0, max_y * 1.15 if max_y > 0 else 1],
        title="Animated NPK mean comparison by crop group",
        category_orders={"Nutrient": ["N", "P", "K"]},
    )
    anim_fig.update_layout(margin=dict(l=20, r=20, t=55, b=20), showlegend=False)
    anim_fig.update_layout(transition_duration=450)

    # Ratio summary is a descriptive table, not a target or fertilizer recipe.
    ratio_table = crops[["crop", "samples", "N_to_P_mean", "N_to_K_mean", "P_to_K_mean"]].copy()
    ratio_table = ratio_table.rename(columns={
        "crop": "Crop group", "samples": "Samples", "N_to_P_mean": "Mean N:P",
        "N_to_K_mean": "Mean N:K", "P_to_K_mean": "Mean P:K",
    })
    for col in ["Mean N:P", "Mean N:K", "Mean P:K"]:
        ratio_table[col] = ratio_table[col].map(_safe_float)

    stat_rows = []
    for nutrient in ["N", "P", "K"]:
        stat_rows.append({
            "Nutrient": nutrient,
            "Mean": _safe_float(unit_df[nutrient].mean()),
            "Median": _safe_float(unit_df[nutrient].median()),
            "Minimum": _safe_float(unit_df[nutrient].min()),
            "Maximum": _safe_float(unit_df[nutrient].max()),
        })

    table_html = ratio_table.to_html(index=False, classes="table table-striped table-sm", border=0)
    stats_html = pd.DataFrame(stat_rows).to_html(index=False, classes="table table-striped table-sm", border=0)
    sample_html = unit_df[["crop", "unit", "N", "P", "K", "N_to_P", "N_to_K", "P_to_K"]].head(8).copy()
    sample_html = sample_html.rename(columns={"crop": "Crop group", "unit": "Reported unit",
                                              "N_to_P": "N:P", "N_to_K": "N:K", "P_to_K": "P:K"})
    for col in ["N:P", "N:K", "P:K"]:
        sample_html[col] = sample_html[col].map(_safe_float)
    sample_table_html = sample_html.to_html(index=False, classes="table table-striped table-sm", border=0)

    # Generate a cautious descriptive interpretation from the strongest
    # available pairwise Pearson correlation.
    correlation_pairs = []
    for left, right in [("N", "P"), ("N", "K"), ("P", "K")]:
        coefficient = corr.loc[left, right]
        if pd.notna(coefficient):
            correlation_pairs.append((left, right, float(coefficient)))
    if correlation_pairs:
        left, right, coefficient = max(correlation_pairs, key=lambda item: abs(item[2]))
        magnitude = abs(coefficient)
        strength = "stronger" if magnitude >= 0.7 else "moderate" if magnitude >= 0.4 else "weaker"
        direction = "positive" if coefficient > 0 else "negative" if coefficient < 0 else "near-zero"
        engineering_interpretation = (
            f"The largest absolute linear association in this unit-filtered dataset is between {left} and {right} "
            f"(Pearson r = {coefficient:.3f}), indicating a {strength} {direction} association in these records. "
            "This is descriptive only and does not show that one nutrient causes changes in another."
        )
    else:
        engineering_interpretation = (
            "A Pearson interpretation is not available because one or more nutrient columns may have too few "
            "valid observations or no variation."
        )

    return {
        "rows": int(len(unit_df)),
        "crop_count": int(unit_df["crop"].nunique()),
        "engineering_interpretation": engineering_interpretation,
        "selected_unit": selected_unit,
        "units": meta["units"],
        "raw_rows": meta["raw_rows"],
        "valid_rows": meta["valid_rows"],
        "removed_rows": meta["removed_rows"],
        "unit_warning": selected_unit == "Not stated in source",
        "distribution_chart": dist_fig.to_html(full_html=False, include_plotlyjs=False, div_id="distribution-chart"),
        "correlation_chart": heat_fig.to_html(full_html=False, include_plotlyjs=False, div_id="correlation-chart"),
        "animation_chart": anim_fig.to_html(full_html=False, include_plotlyjs=False, div_id="animation-chart"),
        "ratio_table": table_html,
        "stats_table": stats_html,
        "sample_table": sample_table_html,
    }


def build_analysis_view(
    df: pd.DataFrame,
    meta: dict[str, Any],
    selected_unit: str,
    selected_crop: str = "All crop groups",
) -> dict[str, Any]:
    """Prepare the authenticated cleaned-data and comparison page."""
    unit_df = df.loc[df["unit"] == selected_unit].copy()
    if unit_df.empty:
        unit_df = df.copy()
        selected_unit = "All available records"

    all_groups = (
        unit_df.groupby("crop", dropna=False)
        .agg(
            Samples=("crop", "size"),
            N_mean=("N", "mean"),
            P_mean=("P", "mean"),
            K_mean=("K", "mean"),
            N_to_P_mean=("N_to_P", "mean"),
            N_to_K_mean=("N_to_K", "mean"),
            P_to_K_mean=("P_to_K", "mean"),
        )
        .reset_index()
        .sort_values("crop")
    )

    filtered = unit_df.copy()
    if selected_crop != "All crop groups":
        filtered = filtered.loc[filtered["crop"] == selected_crop].copy()

    if filtered.empty:
        filtered = unit_df.copy()
        selected_crop = "All crop groups"

    # Cleaned-data preview. pandas escapes cell contents by default.
    preview_columns = [c for c in ["crop", "unit", "N", "P", "K", "N_to_P", "N_to_K", "P_to_K"] if c in filtered.columns]
    preview = filtered[preview_columns].head(25).copy()
    preview = preview.rename(columns={
        "crop": "Crop group", "unit": "Reported unit", "N_to_P": "N:P",
        "N_to_K": "N:K", "P_to_K": "P:K",
    })
    for col in ["N:P", "N:K", "P:K"]:
        if col in preview.columns:
            preview[col] = preview[col].map(_safe_float)

    # Numerical summary for the currently selected comparison group.
    numerical_rows = []
    for nutrient in ["N", "P", "K"]:
        values = filtered[nutrient]
        numerical_rows.append({
            "Nutrient": nutrient,
            "Count": int(values.count()),
            "Mean": _safe_float(values.mean()),
            "Median": _safe_float(values.median()),
            "Minimum": _safe_float(values.min()),
            "Maximum": _safe_float(values.max()),
            "Standard deviation": _safe_float(values.std()),
        })

    numerical_table = pd.DataFrame(numerical_rows).to_html(
        index=False, classes="table table-striped table-sm", border=0
    )

    # Crop-group comparison table, including descriptive average NPK values.
    comparison = all_groups.rename(columns={
        "crop": "Crop group",
        "N_mean": "Mean N",
        "P_mean": "Mean P",
        "K_mean": "Mean K",
        "N_to_P_mean": "Mean N:P",
        "N_to_K_mean": "Mean N:K",
        "P_to_K_mean": "Mean P:K",
    })
    for col in ["Mean N:P", "Mean N:K", "Mean P:K"]:
        comparison[col] = comparison[col].map(_safe_float)
    for col in ["Mean N", "Mean P", "Mean K"]:
        comparison[col] = comparison[col].map(_safe_float)
    comparison_table = comparison.to_html(
        index=False, classes="table table-striped table-sm", border=0
    )

    preview_table = preview.to_html(
        index=False, classes="table table-striped table-sm", border=0
    )

    zero_denominator_counts = {
        "N:P": int((filtered["P"] == 0).sum()),
        "N:K": int((filtered["K"] == 0).sum()),
        "P:K": int((filtered["K"] == 0).sum()),
    }
    zero_total_count = int(((filtered["N"] + filtered["P"] + filtered["K"]) == 0).sum())

    return {
        "selected_unit": selected_unit,
        "selected_crop": selected_crop,
        "rows": int(len(filtered)),
        "all_rows_for_unit": int(len(unit_df)),
        "crop_count": int(unit_df["crop"].nunique()),
        "raw_rows": int(meta.get("raw_rows", len(df))),
        "valid_rows": int(meta.get("valid_rows", len(df))),
        "removed_rows": int(meta.get("removed_rows", 0)),
        "source_name": meta.get("source_name", "Dataset"),
        "is_demo": bool(meta.get("is_demo", False)),
        "zero_denominator_counts": zero_denominator_counts,
        "zero_total_count": zero_total_count,
        "preview_table": preview_table,
        "numerical_table": numerical_table,
        "comparison_table": comparison_table,
    }

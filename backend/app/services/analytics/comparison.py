from collections import Counter, defaultdict
from datetime import date
import pandas as pd

from app.db.models.clinical import ExtractedMedicalRecord, HealthParameter
from app.services.validation.units import convert_to_canonical

CLINICAL_INTERPRETATION_DISCLAIMER = (
    "Numerical changes are calculated deterministically from validated database records. "
    "Whether a change represents clinical improvement, deterioration, or normal variation "
    "must be interpreted by a qualified clinician alongside your full medical history."
)


def _compute_pct(abs_delta: float, baseline: float) -> float | None:
    if abs(baseline) < 1e-12:
        return None
    return round((abs_delta / abs(baseline)) * 100.0, 2)


def _direction_label(abs_delta: float) -> str:
    if abs(abs_delta) < 1e-9:
        return "unchanged"
    return "increased" if abs_delta > 0 else "decreased"


def _opt_str(val) -> str | None:
    return None if pd.isna(val) else str(val)


def _range_status(value: float | None, ref_low: float | None, ref_high: float | None) -> str:
    if value is None or ref_low is None or ref_high is None or ref_high <= ref_low:
        return "range_unavailable"
    return "within_range" if ref_low <= value <= ref_high else "out_of_range"


def _build_change_note(
    *,
    abs_delta: float | None,
    pct_delta: float | None,
    unit: str,
    latest_val: float | None,
    ref_low: float | None,
    ref_high: float | None,
) -> str:
    if abs_delta is None:
        return "Only one measurement available; comparison requires at least two dated reports."
    direction = _direction_label(abs_delta)
    sign = "+" if abs_delta > 0 else ""
    pct_str = f" ({sign}{pct_delta:.1f}%)" if pct_delta is not None else ""
    r_status = _range_status(latest_val, ref_low, ref_high)
    if r_status == "within_range":
        range_msg = f"Latest value falls within source reference range ({ref_low}–{ref_high} {unit})."
    elif r_status == "out_of_range":
        range_msg = f"Latest value is outside source reference range ({ref_low}–{ref_high} {unit})."
    else:
        range_msg = "No uniform source reference range available."
    return (
        f"Numerically {direction} by {sign}{round(abs_delta, 3)} {unit}{pct_str}. "
        f"{range_msg} Clinical significance requires physician interpretation."
    )


def _normalize_records_to_dataframe(
    records: list[ExtractedMedicalRecord],
    params_by_id: dict[str, HealthParameter],
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[pd.DataFrame, dict[tuple[str, str], int]]:
    """
    Validate, unit-normalize, and convert extracted lab records into a Pandas DataFrame.
    Returns (dataframe, excluded_counts_map).
    """
    excluded_counts: dict[tuple[str, str], int] = Counter()

    # Group first to determine modal unit for unmapped parameters
    grouped: dict[str, list[ExtractedMedicalRecord]] = defaultdict(list)
    for rec in records:
        if rec.verification_status == "rejected":
            continue
        if rec.record_type != "lab_result":
            continue
        key = rec.parameter_id or f"raw:{rec.parameter_name_raw.strip().lower()}"
        grouped[key].append(rec)

    normalized_rows: list[dict] = []

    for key, group in grouped.items():
        param = params_by_id.get(key) if not key.startswith("raw:") else None
        label = param.canonical_name if param else group[0].parameter_name_raw.strip()
        category = param.category if param else "other"

        if param and not param.is_trendable:
            excluded_counts[(label, f"{label} is excluded from cross-report trending due to formula variability.")] += len(group)
            continue

        unit_freq = Counter(r.unit_raw.strip() for r in group if r.unit_raw and r.unit_raw.strip())
        modal_unit = unit_freq.most_common(1)[0][0] if unit_freq else ""
        target_unit = (param.canonical_unit if param and param.canonical_unit else modal_unit) or ""

        for r in group:
            eff_date = r.report_date or (r.document.document_date if r.document else None)
            if eff_date is None:
                excluded_counts[(label, "Missing report date")] += 1
                continue
            if date_from and eff_date < date_from:
                continue
            if date_to and eff_date > date_to:
                continue
            if r.value_numeric is None:
                excluded_counts[(label, "Non-numeric qualitative result")] += 1
                continue
            if r.comparator:
                excluded_counts[(label, f"Reported as bound comparator ({r.comparator}) rather than exact value")] += 1
                continue

            val = float(r.value_numeric)
            ref_low = r.ref_low
            ref_high = r.ref_high
            converted = False

            if target_unit and r.unit_raw and r.unit_raw.strip() != target_unit:
                conv = convert_to_canonical(val, r.unit_raw, r.parameter_id, target_unit)
                if conv is None:
                    excluded_counts[(label, f"Incompatible unit '{r.unit_raw}' cannot be converted to '{target_unit}'")] += 1
                    continue
                val = conv.value
                converted = conv.converted
                if ref_low is not None:
                    c_lo = convert_to_canonical(ref_low, r.unit_raw, r.parameter_id, target_unit)
                    ref_low = c_lo.value if c_lo else None
                if ref_high is not None:
                    c_hi = convert_to_canonical(ref_high, r.unit_raw, r.parameter_id, target_unit)
                    ref_high = c_hi.value if c_hi else None
            elif target_unit and not r.unit_raw:
                excluded_counts[(label, "Missing unit prevents safe numerical comparison")] += 1
                continue

            doc_title = r.document.title if r.document else "Unknown Document"
            normalized_rows.append(
                {
                    "record_id": r.id,
                    "parameter_key": key,
                    "parameter_id": r.parameter_id,
                    "label": label,
                    "category": category,
                    "date": eff_date,
                    "value": round(val, 4),
                    "unit": target_unit or (r.unit_raw or ""),
                    "value_raw": float(r.value_numeric),
                    "unit_raw": r.unit_raw,
                    "converted": converted,
                    "ref_low": round(ref_low, 4) if ref_low is not None else None,
                    "ref_high": round(ref_high, 4) if ref_high is not None else None,
                    "abnormal_flag": r.abnormal_flag,
                    "verification_status": r.verification_status,
                    "document_id": r.document_id,
                    "document_title": doc_title,
                    "page_number": r.page_number,
                    "source_quote": r.source_quote,
                    "created_at": r.created_at,
                }
            )

    if not normalized_rows:
        return pd.DataFrame(), excluded_counts

    df = pd.DataFrame(normalized_rows)
    df = df.sort_values(by=["date", "created_at"], ascending=[True, True]).reset_index(drop=True)
    return df, excluded_counts


def build_trend_series(
    records: list[ExtractedMedicalRecord],
    params_by_id: dict[str, HealthParameter],
    *,
    parameter_id: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_points: int = 1,
) -> list[dict]:
    """Build chronological parameter trend series using Pandas."""
    df, excluded_counts = _normalize_records_to_dataframe(
        records, params_by_id, date_from=date_from, date_to=date_to
    )
    if df.empty:
        return []

    if parameter_id and parameter_id != "all":
        df = df[df["parameter_key"] == parameter_id]
        if df.empty:
            return []

    series_list: list[dict] = []
    for pkey, grp in df.groupby("parameter_key", sort=False):
        grp_sorted = grp.sort_values(by=["date", "created_at"], ascending=[True, True])
        if len(grp_sorted) < min_points:
            continue

        first_row = grp_sorted.iloc[0]
        label = str(first_row["label"])
        unit = str(first_row["unit"])
        category = str(first_row["category"])
        param_id_val = first_row["parameter_id"]

        # Shared reference band when all non-null ranges agree
        lo_vals = {round(float(x), 3) for x in grp_sorted["ref_low"].dropna().tolist()}
        hi_vals = {round(float(x), 3) for x in grp_sorted["ref_high"].dropna().tolist()}
        shared_lo = next(iter(lo_vals)) if len(lo_vals) == 1 else None
        shared_hi = next(iter(hi_vals)) if len(hi_vals) == 1 else None

        delta_obj = None
        if len(grp_sorted) >= 2:
            prev_row = grp_sorted.iloc[-2]
            last_row = grp_sorted.iloc[-1]
            abs_d = round(float(last_row["value"]) - float(prev_row["value"]), 4)
            pct_d = _compute_pct(abs_d, float(prev_row["value"]))
            delta_obj = {
                "previous_value": float(prev_row["value"]),
                "latest_value": float(last_row["value"]),
                "absolute_change": abs_d,
                "percentage_change": pct_d,
                "direction": _direction_label(abs_d),
                "previous_date": prev_row["date"],
                "latest_date": last_row["date"],
            }

        last_val = float(grp_sorted.iloc[-1]["value"])
        last_lo = grp_sorted.iloc[-1]["ref_low"]
        last_hi = grp_sorted.iloc[-1]["ref_high"]
        interp_note = _build_change_note(
            abs_delta=delta_obj["absolute_change"] if delta_obj else None,
            pct_delta=delta_obj["percentage_change"] if delta_obj else None,
            unit=unit,
            latest_val=last_val,
            ref_low=float(last_lo) if pd.notna(last_lo) else shared_lo,
            ref_high=float(last_hi) if pd.notna(last_hi) else shared_hi,
        )

        points = []
        for _, row in grp_sorted.iterrows():
            points.append(
                {
                    "record_id": row["record_id"],
                    "date": row["date"],
                    "value": float(row["value"]),
                    "unit": str(row["unit"]),
                    "value_raw": float(row["value_raw"]),
                    "unit_raw": _opt_str(row["unit_raw"]),
                    "converted": bool(row["converted"]),
                    "ref_low": float(row["ref_low"]) if pd.notna(row["ref_low"]) else None,
                    "ref_high": float(row["ref_high"]) if pd.notna(row["ref_high"]) else None,
                    "abnormal_flag": _opt_str(row["abnormal_flag"]),
                    "verification_status": str(row["verification_status"]),
                    "document_id": row["document_id"],
                    "document_title": str(row["document_title"]),
                    "page_number": int(row["page_number"]),
                    "source_quote": str(row["source_quote"]),
                }
            )

        param_excluded = [
            {"parameter_label": lbl, "reason": reason, "count": cnt}
            for (lbl, reason), cnt in excluded_counts.items()
            if lbl == label
        ]

        series_list.append(
            {
                "parameter_key": str(pkey),
                "parameter_id": param_id_val,
                "label": label,
                "category": category,
                "unit": unit,
                "ref_low": shared_lo,
                "ref_high": shared_hi,
                "delta": delta_obj,
                "interpretation_note": interp_note,
                "points": points,
                "excluded": param_excluded,
            }
        )

    # Sort series with most points first, then alphabetically
    series_list.sort(key=lambda s: (-len(s["points"]), s["label"]))
    return series_list


def build_comparison_matrix(
    records: list[ExtractedMedicalRecord],
    params_by_id: dict[str, HealthParameter],
    *,
    parameter_ids: list[str] | None = None,
    document_ids: list[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict:
    """
    Build a chronological side-by-side report comparison matrix using Pandas.
    Handles missing measurements, unit conversions, and incompatible exclusions.
    """
    df, excluded_counts = _normalize_records_to_dataframe(
        records, params_by_id, date_from=date_from, date_to=date_to
    )

    excluded_list = [
        {"parameter_label": lbl, "reason": reason, "count": cnt}
        for (lbl, reason), cnt in excluded_counts.items()
    ]

    if df.empty:
        return {
            "columns": [],
            "rows": [],
            "excluded": excluded_list,
            "clinical_disclaimer": CLINICAL_INTERPRETATION_DISCLAIMER,
        }

    if document_ids:
        doc_id_set = {str(d) for d in document_ids}
        df = df[df["document_id"].astype(str).isin(doc_id_set)]
    if parameter_ids:
        df = df[df["parameter_key"].isin(parameter_ids)]

    if df.empty:
        return {
            "columns": [],
            "rows": [],
            "excluded": excluded_list,
            "clinical_disclaimer": CLINICAL_INTERPRETATION_DISCLAIMER,
        }

    df = df.copy()
    df["column_key"] = df["date"].astype(str) + "|" + df["document_id"].astype(str)

    # Chronological unique report columns
    col_df = (
        df[["column_key", "date", "document_id", "document_title"]]
        .drop_duplicates(subset=["column_key"])
        .sort_values(by=["date", "document_title"], ascending=[True, True])
    )
    columns = [
        {
            "column_key": row["column_key"],
            "report_date": row["date"],
            "document_id": row["document_id"],
            "document_title": str(row["document_title"]),
        }
        for _, row in col_df.iterrows()
    ]
    ordered_col_keys = [c["column_key"] for c in columns]

    # Deduplicate same parameter within the same report column (keep last extracted)
    df_dedup = df.drop_duplicates(subset=["parameter_key", "column_key"], keep="last")

    rows_out: list[dict] = []
    for pkey, pgrp in df_dedup.groupby("parameter_key", sort=False):
        by_col = {row["column_key"]: row for _, row in pgrp.iterrows()}
        first_row = pgrp.iloc[0]
        label = str(first_row["label"])
        unit = str(first_row["unit"])
        param_id_val = first_row["parameter_id"]

        cells: list[dict] = []
        present_values: list[tuple[float, float | None, float | None]] = []
        missing_count = 0

        for ck in ordered_col_keys:
            r = by_col.get(ck)
            if r is None:
                missing_count += 1
                cells.append({"column_key": ck, "missing": True})
            else:
                val = float(r["value"])
                r_lo = float(r["ref_low"]) if pd.notna(r["ref_low"]) else None
                r_hi = float(r["ref_high"]) if pd.notna(r["ref_high"]) else None
                present_values.append((val, r_lo, r_hi))
                cells.append(
                    {
                        "column_key": ck,
                        "missing": False,
                        "value": val,
                        "unit": str(r["unit"]),
                        "value_raw": float(r["value_raw"]),
                        "unit_raw": _opt_str(r["unit_raw"]),
                        "converted": bool(r["converted"]),
                        "abnormal_flag": _opt_str(r["abnormal_flag"]),
                        "ref_low": r_lo,
                        "ref_high": r_hi,
                        "verification_status": str(r["verification_status"]),
                        "document_id": r["document_id"],
                        "page_number": int(r["page_number"]),
                        "source_quote": str(r["source_quote"]),
                    }
                )

        prev_abs = prev_pct = earliest_abs = earliest_pct = None
        direction = None
        latest_val = present_values[-1][0] if present_values else None
        latest_lo = present_values[-1][1] if present_values else None
        latest_hi = present_values[-1][2] if present_values else None

        if len(present_values) >= 2:
            prev_val = present_values[-2][0]
            earliest_val = present_values[0][0]
            prev_abs = round(latest_val - prev_val, 4)
            prev_pct = _compute_pct(prev_abs, prev_val)
            earliest_abs = round(latest_val - earliest_val, 4)
            earliest_pct = _compute_pct(earliest_abs, earliest_val)
            direction = _direction_label(prev_abs)

        rows_out.append(
            {
                "parameter_key": str(pkey),
                "parameter_id": param_id_val,
                "label": label,
                "unit": unit,
                "cells": cells,
                "missing_count": missing_count,
                "latest_vs_previous_abs": prev_abs,
                "latest_vs_previous_pct": prev_pct,
                "latest_vs_earliest_abs": earliest_abs,
                "latest_vs_earliest_pct": earliest_pct,
                "direction": direction,
                "range_status": _range_status(latest_val, latest_lo, latest_hi),
                "change_note": _build_change_note(
                    abs_delta=prev_abs,
                    pct_delta=prev_pct,
                    unit=unit,
                    latest_val=latest_val,
                    ref_low=latest_lo,
                    ref_high=latest_hi,
                ),
            }
        )

    rows_out.sort(key=lambda r: r["label"])
    return {
        "columns": columns,
        "rows": rows_out,
        "excluded": excluded_list,
        "clinical_disclaimer": CLINICAL_INTERPRETATION_DISCLAIMER,
    }

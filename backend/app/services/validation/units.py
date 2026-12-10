from dataclasses import dataclass
import re
from typing import Iterable


@dataclass(frozen=True)
class UnitConversion:
    parameter_id: str | None
    from_unit: str
    to_unit: str
    factor: float
    offset: float = 0.0


@dataclass(frozen=True)
class ConversionResult:
    value: float
    unit: str
    converted: bool


def normalize_unit(unit: str) -> str:
    u = unit.lower().strip()
    u = re.sub(r"\s+", "", u)
    u = u.replace("µ", "u").replace("μ", "u").replace("·", "").replace("^", "")
    u = re.sub(r"percent|per cent", "%", u)
    u = re.sub(r"x10(\d+)", r"10*\1", u)
    u = u.replace("gm/dl", "g/dl").replace("gms/dl", "g/dl")
    u = u.replace("iu/l", "u/l") if u in {"iu/l"} else u
    return u


CONVERSIONS: list[UnitConversion] = [
    # Glucose
    UnitConversion("glucose", "mmol/l", "mg/dl", 18.016),
    UnitConversion("glucose_fasting", "mmol/l", "mg/dl", 18.016),
    # Creatinine
    UnitConversion("creatinine", "umol/l", "mg/dl", 1.0 / 88.4),
    # BUN / Urea
    UnitConversion("bun", "mmol/l", "mg/dl", 2.8),
    # Lipids
    UnitConversion("cholesterol_total", "mmol/l", "mg/dl", 38.67),
    UnitConversion("hdl", "mmol/l", "mg/dl", 38.67),
    UnitConversion("ldl", "mmol/l", "mg/dl", 38.67),
    UnitConversion("triglycerides", "mmol/l", "mg/dl", 88.57),
    # HbA1c (IFCC mmol/mol -> NGSP %)
    UnitConversion("hba1c", "mmol/mol", "%", 1.0 / 10.929, 2.15),
    # Electrolytes / Chemistry
    UnitConversion("bilirubin_total", "umol/l", "mg/dl", 1.0 / 17.1),
    UnitConversion("calcium", "mmol/l", "mg/dl", 4.008),
    UnitConversion("uric_acid", "umol/l", "mg/dl", 1.0 / 59.48),
    UnitConversion("magnesium", "mmol/l", "mg/dl", 2.43),
    UnitConversion("phosphorus", "mmol/l", "mg/dl", 3.097),
    UnitConversion("vitamin_d", "nmol/l", "ng/ml", 1.0 / 2.496),
    UnitConversion("vitamin_b12", "pmol/l", "pg/ml", 1.355),
    UnitConversion("free_t4", "pmol/l", "ng/dl", 1.0 / 12.87),
    # Generic mass/volume
    UnitConversion(None, "g/l", "g/dl", 0.1),
    UnitConversion(None, "mg/l", "mg/dl", 0.1),
    UnitConversion(None, "ug/l", "ng/ml", 1.0),
    UnitConversion(None, "mg/dl", "mg/dl", 1.0),
    UnitConversion(None, "meq/l", "mmol/l", 1.0),
    # Cell counts
    UnitConversion(None, "10*9/l", "10*3/ul", 1.0),
    UnitConversion(None, "10*12/l", "10*6/ul", 1.0),
    UnitConversion(None, "k/ul", "10*3/ul", 1.0),
    UnitConversion(None, "m/ul", "10*6/ul", 1.0),
    UnitConversion(None, "cells/ul", "10*3/ul", 0.001),
    UnitConversion(None, "/ul", "10*3/ul", 0.001),
    # CRP & TSH
    UnitConversion("crp", "mg/dl", "mg/l", 10.0),
    UnitConversion("tsh", "uiu/ml", "miu/l", 1.0),
]


def convert_to_canonical(
    value: float,
    from_unit: str | None,
    parameter_id: str | None,
    canonical_unit: str | None,
) -> ConversionResult | None:
    """Convert a measured value into the parameter's canonical unit, or return None if incompatible."""
    if not from_unit or not canonical_unit:
        return None
    from_norm = normalize_unit(from_unit)
    to_norm = normalize_unit(canonical_unit)
    if from_norm == to_norm:
        return ConversionResult(value=round(value, 4), unit=canonical_unit, converted=False)

    specific = next(
        (
            c
            for c in CONVERSIONS
            if c.parameter_id == parameter_id
            and normalize_unit(c.from_unit) == from_norm
            and normalize_unit(c.to_unit) == to_norm
        ),
        None,
    )
    generic = next(
        (
            c
            for c in CONVERSIONS
            if c.parameter_id is None
            and normalize_unit(c.from_unit) == from_norm
            and normalize_unit(c.to_unit) == to_norm
        ),
        None,
    )
    rule = specific or generic
    if not rule:
        return None

    converted_val = round(value * rule.factor + rule.offset, 4)
    return ConversionResult(value=converted_val, unit=canonical_unit, converted=True)


def normalize_parameter_name(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[(),.\-_/?!;:'\"“”‘’]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def resolve_parameter(raw_name: str, parameters: Iterable) -> tuple[object | None, str]:
    """
    Resolve raw test name to a canonical HealthParameter using exact name/alias
    match first, then longest boundary-safe alias match.
    """
    norm = normalize_parameter_name(raw_name)
    if not norm:
        return None, "unmapped"

    param_list = list(parameters)
    for p in param_list:
        if normalize_parameter_name(p.canonical_name) == norm:
            return p, "exact"
        for alias in p.aliases or []:
            if normalize_parameter_name(alias) == norm:
                return p, "alias"

    # Longest whole-word alias contained inside raw_name (e.g., "Serum Creatinine (Jaffe)")
    best_param = None
    best_len = 0
    padded_norm = f" {norm} "
    for p in param_list:
        candidates = [p.canonical_name, *(p.aliases or [])]
        for cand in candidates:
            cn = normalize_parameter_name(cand)
            if len(cn) >= 2 and f" {cn} " in padded_norm and len(cn) > best_len:
                best_param = p
                best_len = len(cn)

    if best_param is not None:
        return best_param, "substring_alias"

    return None, "unmapped"

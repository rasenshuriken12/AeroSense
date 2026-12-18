"""CPCB AQI calculation engine.

Independent of the ML models: this module only converts concentrations into
sub-indices and an index, using the CPCB (2014) breakpoint tables.

Honesty rules baked in:
  * only the pollutants actually supplied get a sub-index;
  * the CPCB index is defined over eight pollutants, so a result built from
    four of them is reported as a partial index, never as "the CPCB AQI";
  * a single morning reading is not a 24-hour average, and the response says so;
  * noise is not an AQI input and is not accepted here.
"""
from __future__ import annotations

from typing import Any

# Concentration bands -> sub-index bands. Each tuple: (conc_low, conc_high, sub_low, sub_high)
BREAKPOINTS: dict[str, dict[str, Any]] = {
    "pm25": {
        "label": "PM2.5", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 30, 0, 50), (30, 60, 51, 100), (60, 90, 101, 200),
                  (90, 120, 201, 300), (120, 250, 301, 400), (250, 500, 401, 500)],
    },
    "pm10": {
        "label": "PM10", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 50, 0, 50), (50, 100, 51, 100), (100, 250, 101, 200),
                  (250, 350, 201, 300), (350, 430, 301, 400), (430, 600, 401, 500)],
    },
    "no2": {
        "label": "NO2", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 40, 0, 50), (40, 80, 51, 100), (80, 180, 101, 200),
                  (180, 280, 201, 300), (280, 400, 301, 400), (400, 500, 401, 500)],
    },
    "so2": {
        "label": "SO2", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 40, 0, 50), (40, 80, 51, 100), (80, 380, 101, 200),
                  (380, 800, 201, 300), (800, 1600, 301, 400), (1600, 2000, 401, 500)],
    },
    "co": {
        "label": "CO", "unit": "mg/m³", "averaging": "8-hour",
        "bands": [(0, 1, 0, 50), (1, 2, 51, 100), (2, 10, 101, 200),
                  (10, 17, 201, 300), (17, 34, 301, 400), (34, 50, 401, 500)],
    },
    "o3": {
        "label": "O3", "unit": "µg/m³", "averaging": "8-hour",
        "bands": [(0, 50, 0, 50), (50, 100, 51, 100), (100, 168, 101, 200),
                  (168, 208, 201, 300), (208, 748, 301, 400), (748, 1000, 401, 500)],
    },
    "nh3": {
        "label": "NH3", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 200, 0, 50), (200, 400, 51, 100), (400, 800, 101, 200),
                  (800, 1200, 201, 300), (1200, 1800, 301, 400), (1800, 3000, 401, 500)],
    },
    "pb": {
        "label": "Pb", "unit": "µg/m³", "averaging": "24-hour",
        "bands": [(0, 0.5, 0, 50), (0.5, 1.0, 51, 100), (1.0, 2.0, 101, 200),
                  (2.0, 3.0, 201, 300), (3.0, 3.5, 301, 400), (3.5, 5.0, 401, 500)],
    },
}

CPCB_POLLUTANTS = list(BREAKPOINTS)
DATASET_POLLUTANTS = ["pm25", "pm10", "no2", "so2"]

CATEGORY_BANDS = [(50, "Good", "Green"), (100, "Moderate", "Yellow"), (150, "Poor", "Orange"),
                  (200, "Unhealthy", "Red"), (300, "Severe", "Purple"),
                  (500, "Hazardous", "Maroon")]


def category_for(aqi: float) -> dict:
    for upper, label, colour in CATEGORY_BANDS:
        if aqi <= upper:
            return {"label": label, "color": colour, "band_max": upper}
    return {"label": "Hazardous", "color": "Maroon", "band_max": 500}


def sub_index(pollutant: str, concentration: float) -> float | None:
    """Linear interpolation inside the CPCB band. None if out of range."""
    spec = BREAKPOINTS.get(pollutant)
    if spec is None or concentration is None:
        return None
    value = max(0.0, float(concentration))
    for c_lo, c_hi, i_lo, i_hi in spec["bands"]:
        if value <= c_hi:
            value = max(value, c_lo)
            return round(i_lo + (i_hi - i_lo) * (value - c_lo) / (c_hi - c_lo), 1)
    return 500.0


def calculate(values: dict[str, float | None]) -> dict:
    """Sub-indices for whatever was supplied, plus the index (max sub-index)."""
    supplied, missing, parts = {}, [], []
    for key in CPCB_POLLUTANTS:
        raw = values.get(key)
        if raw is None:
            missing.append(key)
            continue
        supplied[key] = float(raw)
        si = sub_index(key, raw)
        spec = BREAKPOINTS[key]
        parts.append({
            "pollutant": key,
            "label": spec["label"],
            "unit": spec["unit"],
            "averaging": spec["averaging"],
            "concentration": round(float(raw), 2),
            "sub_index": si,
            "band": category_for(si)["label"] if si is not None else None,
        })

    if not parts:
        raise ValueError("no pollutant concentration supplied")

    parts.sort(key=lambda p: (p["sub_index"] is None, -(p["sub_index"] or 0)))
    worst = parts[0]
    aqi = worst["sub_index"]
    cat = category_for(aqi)

    return {
        "aqi": aqi,
        "category": cat["label"],
        "color": cat["color"],
        "dominant_pollutant": worst["pollutant"],
        "dominant_label": worst["label"],
        "pollutants": parts,
        "pollutants_used": len(parts),
        "pollutants_missing": missing,
        "complete_cpcb_index": len(parts) == len(CPCB_POLLUTANTS),
        "method": "CPCB (2014) breakpoints, sub-index interpolated within each band, "
                  "AQI = maximum sub-index.",
        "caveats": [
            f"Built from {len(parts)} of {len(CPCB_POLLUTANTS)} CPCB pollutants"
            + (f" (missing: {', '.join(BREAKPOINTS[m]['label'] for m in missing)})" if missing else "")
            + ", so this is a partial index, not the official CPCB AQI.",
            "The CPCB sub-indices are defined on 24-hour (or 8-hour) averages. A single "
            "morning station reading is neither, so treat this as indicative.",
            "Noise is a separate indicator and is deliberately not part of this calculation.",
        ],
    }


def scenario(base: dict[str, float], changed: dict[str, float]) -> dict:
    """Compare a base observation against hypothetical concentrations."""
    base_result = calculate(base)
    scenario_values = {**base, **{k: v for k, v in changed.items() if v is not None}}
    scenario_result = calculate(scenario_values)

    base_map = {p["pollutant"]: p for p in base_result["pollutants"]}
    deltas = []
    for part in scenario_result["pollutants"]:
        before = base_map.get(part["pollutant"])
        deltas.append({
            "pollutant": part["pollutant"],
            "label": part["label"],
            "unit": part["unit"],
            "base": before["concentration"] if before else None,
            "scenario": part["concentration"],
            "sub_index_base": before["sub_index"] if before else None,
            "sub_index_scenario": part["sub_index"],
        })

    return {
        "base": base_result,
        "scenario": scenario_result,
        "delta_aqi": round(scenario_result["aqi"] - base_result["aqi"], 1),
        "category_change": {
            "from": base_result["category"],
            "to": scenario_result["category"],
            "changed": base_result["category"] != scenario_result["category"],
        },
        "pollutant_deltas": deltas,
        "disclaimer": [
            "This is an arithmetic calculation on hypothetical concentrations, not a "
            "measurement, a model prediction or a policy forecast.",
            "Real air quality responds to emissions, meteorology and chemistry together; a "
            "percentage cut in one pollutant does not produce a proportional change in AQI.",
            "Only the four pollutants present in this dataset are varied; CO, O3, NH3 and Pb "
            "are absent from the record.",
        ],
    }


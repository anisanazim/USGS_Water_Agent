"""Pure matching of user terms against a station's advertised sensor series."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from water_agent.metadata.param_resolver import MEASUREMENT_WORDS

SYNONYMS = {
    "stream flow": "discharge", "streamflow": "discharge", "flow": "discharge",
    "discharge": "discharge", "gauge height": "gage height",
    "gage height": "gage height", "stage": "gage height", "water level": "gage height",
    "temp": "temperature", "conductivity": "specific conductance",
    "conductance": "specific conductance", "specific conductance": "specific conductance",
}
_FILLER = ({"daily", "mean", "max", "min", "sensor", "continuous"}
           | MEASUREMENT_WORDS | {word + "s" for word in MEASUREMENT_WORDS})
_SYNONYM_PATTERN = re.compile(r"\b(?:" + "|".join(
    re.escape(key) for key in sorted(SYNONYMS, key=len, reverse=True)
) + r")\b")


def _words(text: str) -> set[str]:
    text = " ".join(re.findall(r"\w+", text.lower().replace("_", " ")))
    text = _SYNONYM_PATTERN.sub(lambda match: SYNONYMS[match.group()], text)
    return set(text.split()) - _FILLER


@dataclass
class SeriesMatch:
    status: Literal["matched", "ambiguous", "none"]
    matched_series: list[dict[str, Any]]
    all_series: list[dict[str, Any]]


def daily_series(series: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Honor explicit periods; when absent, statistics identify daily series.

    Older projected metadata lacking both fields remains usable.
    """
    return [s for s in series if (
        str(s["computation_period_identifier"]).lower() == "daily"
        if s.get("computation_period_identifier") else
        bool(s["statistic_id"]) if "statistic_id" in s else True
    )]


def match_station_series(term: str, series: list[dict[str, Any]]) -> SeriesMatch:
    code = term.strip()
    words = _words(term)
    exact = bool(re.fullmatch(r"[0-9]{5}", code))
    matches = []
    for s in series:
        if not s.get("parameter_code"):
            continue
        if exact:
            if s["parameter_code"] == code:
                matches.append(s)
            continue
        name_words = _words(s.get("parameter_name") or "")
        if words and (
            (name_words and (words <= name_words or name_words <= words))
            or words <= _words(s.get("parameter_description") or "")
        ):
            matches.append(s)
    codes = {s["parameter_code"] for s in matches}
    status = "matched" if len(codes) == 1 else "ambiguous" if codes else "none"
    return SeriesMatch(status, matches, list(series))

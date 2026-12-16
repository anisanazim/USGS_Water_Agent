"""Offline parameter resolution with explicit choices for distinct sample forms."""
import csv
import json
import math
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Literal

from water_agent.metadata.discrete_families import (
    ALIAS_TO_FAMILY, DISCRETE_FAMILIES, INORGANIC_CARBON_PATTERN, get_parameter,
)
from water_agent.metadata.registry import daily_registry

ROOT = Path(__file__).resolve().parents[3] / "metadata/raw/references"
MARGIN = 1.0
MEASUREMENT_WORDS = {
    "concentration", "value", "reading", "record", "measurement", "observation",
    "result", "sample", "data", "amount",
}
VOCABULARY = json.loads((ROOT / "analyte_vocabulary.json").read_text(encoding="utf-8"))


@dataclass
class Resolution:
    status: Literal["resolved", "choose", "ambiguous", "not_found", "unsupported"]
    codes: list[str] = field(default_factory=list)
    family: str | None = None
    candidates: list[dict] = field(default_factory=list)


def _singular(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(text):
    return frozenset(_singular(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()))


@cache
def _catalog():
    reference = daily_registry.get("parameter_code").reference
    data = json.loads((ROOT / f"{reference.collection}.json").read_text(encoding="utf-8"))
    return {p["id"]: (p["parameter_name"], _words(p["parameter_name"]), _words(p["parameter_description"]))
            for feature in data["features"] for p in [feature["properties"]]}


# The Daily registry references the national catalog, not a daily-only subset.
DAILY_CODES = {"00010", "00060", "00065", "00095"}
DAILY_CODES.update(f.major_pcodes[0] for f in DISCRETE_FAMILIES.values() if f.mixed_modality and f.major_pcodes)


@cache
def _sample_order():
    # Break equal scores in the same order as the Samples characteristic catalog.
    with (ROOT / "characteristics_filtered.csv").open(encoding="utf-8") as source:
        return {row["parameterCode"]: i for i, row in enumerate(csv.DictReader(source))}


def _candidate(code, reason, score=0, label=None):
    name = _catalog().get(code, (code,))[0] or code
    return dict(code=code, name=name, label=label or name, score=score, reason=reason)


FAMILY_WORDS = {_words(alias): name for alias, name in ALIAS_TO_FAMILY.items()}
FAMILY_WORDS.update({_words(name): name for name in DISCRETE_FAMILIES})


def _vocabulary(words, modality):
    for entry in VOCABULARY:
        if modality is not None and entry["modality"] not in ("any", modality):
            continue
        for term in entry["terms"]:
            base = _words(term)
            if entry["kind"] == "single":
                if words != base:
                    continue
                codes = entry["codes"]
            else:
                if not base <= words:
                    continue
                qualifiers = words - base
                codes = [c for c in entry["codes"] if qualifiers <= _words(entry["labels"][c])]
                if not codes:
                    continue
            return Resolution("choose" if len(codes) > 1 else "resolved", codes,
                              candidates=[_candidate(c, "vocabulary", label=entry["labels"][c]) for c in codes])


def resolve(term: str, context: dict | None = None) -> Resolution:
    modality = (context or {}).get("modality")
    term = term.strip().lower()
    term = " ".join(w for w in re.findall(r"[a-z0-9]+", term) if _singular(w) not in MEASUREMENT_WORDS)
    if re.fullmatch(r"[0-9]{5}", term):
        return Resolution("resolved", [term], candidates=[_candidate(term, "exact code")])
    if INORGANIC_CARBON_PATTERN.search(term):
        return Resolution("unsupported")
    words = _words(term)
    if not words:
        return Resolution("not_found")
    curated = _vocabulary(words, modality)
    if curated:
        return curated
    if modality != "continuous":
        key = FAMILY_WORDS.get(words)
        family = DISCRETE_FAMILIES.get(key)
        if family:
            codes = family.major_pcodes or list(family.parameters)
            candidates = [_candidate(c, "family", family.parameters[c].verified_records_nc,
                                     family.parameters[c].descriptor) for c in codes]
            return Resolution("resolved", list(codes), key, candidates)

    ranked = []
    for code, (_, name, description) in _catalog().items():
        if not words <= (name | description):
            continue
        parameter = get_parameter(code)
        count = parameter.verified_records_nc if parameter else 0
        prior = math.log10(1 + count) / 4
        boost = 2 if modality == "continuous" and code in DAILY_CODES else 0
        score = 2 * len(words & name) + len(words & description) + prior + boost
        ranked.append(_candidate(code, "catalog word match", score))
    order = _sample_order() if modality == "discrete" else {}
    ranked.sort(key=lambda c: (-c["score"], order.get(c["code"], math.inf)))
    if not ranked:
        return Resolution("not_found")
    top = ranked[:5]
    if len(top) == 1 or top[0]["score"] - top[1]["score"] >= MARGIN:
        return Resolution("resolved", [top[0]["code"]], candidates=top)
    return Resolution("ambiguous", [c["code"] for c in top], candidates=top)

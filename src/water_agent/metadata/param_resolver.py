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
STOPWORDS = {"of", "the", "in", "for", "at", "to", "and", "with", "a", "an", "all", "including"}
FILLER_WORDS = {
    "concentration", "value", "reading", "record", "measurement", "observation",
    "result", "sample", "data", "amount", "daily", "mean", "max", "min",
    "maximum", "minimum", "sensor", "continuous",
}
VOCABULARY = json.loads((ROOT / "analyte_vocabulary.json").read_text(encoding="utf-8"))


@dataclass
class Resolution:
    status: Literal["resolved", "choose", "ambiguous", "not_found", "unsupported"]
    codes: list[str] = field(default_factory=list)
    family: str | None = None
    candidates: list[dict] = field(default_factory=list)


def _singular(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") and word != "continuous" else word


def _tokens(text):
    return tuple(_singular(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()))


def _words(text):
    return frozenset(_tokens(text))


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


def is_qualified_sensor_name(term: str) -> bool:
    return "," in term and any(
        name and name.casefold() == term.strip().casefold() for name, _, _ in _catalog().values()
    )


def _family(key):
    family = DISCRETE_FAMILIES[key]
    codes = family.major_pcodes or list(family.parameters)
    candidates = [_candidate(c, "family", family.parameters[c].verified_records_nc,
                             family.parameters[c].descriptor) for c in codes]
    return Resolution("resolved", list(codes), key, candidates)


@cache
def _phrases(modality):
    # Vocabulary overrides legacy aliases such as TP and orthophosphate.
    phrases = {}
    if modality != "continuous":
        for alias, key in ALIAS_TO_FAMILY.items():
            phrases[_tokens(alias)] = (key, alias)
        for key in DISCRETE_FAMILIES:
            phrases[_tokens(key)] = (key, key.replace("_", " "))
    for entry in VOCABULARY:
        if modality is None or entry["modality"] in ("any", modality):
            for term in entry["terms"]:
                phrases[_tokens(term)] = (None, term)
    return phrases


def _spot(tokens, modality):
    phrases = _phrases(modality)
    used = set()
    targets = {}
    for size in range(min(len(tokens), max(map(len, phrases))), 0, -1):
        for start in range(len(tokens) - size + 1):
            phrase = tokens[start:start + size]
            span = range(start, start + size)
            if phrase not in phrases or not used.isdisjoint(span):
                continue
            # Let the catalog resolve air temperature instead of spotting the
            # unqualified water-temperature alias inside it.
            if "air" in tokens and phrase in (("temperature",), ("temp",)):
                continue
            used.update(span)
            key, label = phrases[phrase]
            result = _family(key) if key else _vocabulary(frozenset(phrase), modality)
            identity = (result.family, tuple(result.codes))
            targets.setdefault(identity, (start, result, label))
    if not targets:
        return None
    if len(targets) == 1:
        return next(iter(targets.values()))[1]

    # Keep families and form groups intact, even when their codes overlap.
    candidates = []
    codes = []
    for _, result, phrase in sorted(targets.values()):
        if result.family:
            target = {"family": result.family}
            label = result.family.replace("_", " ") + " family"
        elif result.status == "choose":
            target = {"forms": result.codes}
            label = f"{phrase} forms ({', '.join(result.codes)})"
        else:
            target = {"code": result.codes[0]}
            label = result.candidates[0]["label"]
        candidates.append(dict(code=target.get("code"), name=phrase, label=label,
                               score=0, reason="known phrase", target=target))
        codes.extend(result.codes)
    return Resolution("ambiguous", list(dict.fromkeys(codes)), candidates=candidates)


def resolve(term: str, context: dict | None = None) -> Resolution:
    modality = (context or {}).get("modality")
    tokens = _tokens(term)
    cleaned = tuple(w for w in tokens if w not in FILLER_WORDS and w not in STOPWORDS)
    if len(cleaned) == 1 and re.fullmatch(r"[0-9]{5}", cleaned[0]):
        return Resolution("resolved", [cleaned[0]], candidates=[_candidate(cleaned[0], "exact code")])
    if INORGANIC_CARBON_PATTERN.search(" ".join(cleaned)):
        return Resolution("unsupported")

    # Preserve phrase boundaries for spotting. A set alone would collapse
    # "total phosphorus and phosphorus" into a single vocabulary entry.
    words = frozenset(cleaned)
    for phrase in (tokens, cleaned) if tokens != cleaned else (tokens,):
        if len(set(phrase)) != len(phrase):
            continue
        curated = _vocabulary(frozenset(phrase), modality)
        if curated:
            return curated
    spotted = _spot(tokens, modality)
    if spotted:
        return spotted
    if not words:
        return Resolution("not_found")
    if modality != "continuous" and words in FAMILY_WORDS:
        return _family(FAMILY_WORDS[words])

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

"""Offline, top-choice evaluation. Pending proposals are never loaded here."""
import inspect
import json
from collections import defaultdict
from pathlib import Path

from water_agent.metadata.discrete_families import resolve_discrete_parameter
from water_agent.metadata.references.store import ReferenceStore
from water_agent.metadata.registry import daily_registry
from water_agent.metadata.resolver import ReferenceResolver
from water_agent.tools.reference_search import ReferenceSearchTool

ROOT = Path(__file__).parent


def current_resolver(term, modality):
    if modality == "discrete":
        result = resolve_discrete_parameter(term)
        status = ("choose" if result.choose_form else
                  "unsupported" if result.query_type == "unsupported" else
                  "ambiguous" if result.status == "clarification_needed" else result.status)
        return {"status": status, "codes": result.pcodes,
                "targets": [c.get("target") for c in result.candidates or []],
                "family": result.family.name if result.family and result.pcodes == result.family.major_pcodes else None}
    tool = ReferenceSearchTool(ReferenceResolver(
        registry=daily_registry,
        store=ReferenceStore(ROOT.parents[1] / "metadata/raw/references")))
    results = tool.search("parameter_code", term, modality=modality)
    if not results:
        return {"status": "not_found", "codes": []}
    first = results[0]
    return {"status": "ambiguous" if first.get("clarification_needed") else "resolved",
            "codes": [first["resolved_value"]] if "resolved_value" in first else []}


def station_resolver(term, modality, station_series=None):
    if station_series is None:
        return current_resolver(term, modality)
    from water_agent.metadata.station_series import match_station_series
    result = match_station_series(term, station_series)
    return {"status": {"matched": "resolved", "none": "not_found", "ambiguous": "ambiguous"}[result.status],
            "codes": sorted({s["parameter_code"] for s in result.matched_series})}


def passes(case, got):
    expected = case["expect"]
    # The human-verified temperature safety case explicitly permits ambiguity,
    # but never a conductance code, even among ambiguous candidates.
    if case["term"] == "temperature" and case["context"]["modality"] == "discrete":
        return (not set(got.get("codes", [])) & {"00094", "00095", "90095", "00402", "99982"}
                and (got["status"] == "ambiguous" or
                     (got["status"] == "resolved" and got.get("codes") == ["00010"])))
    if got["status"] != expected["status"]:
        return False
    if "targets" in expected:
        return len(got["targets"]) == len(expected["targets"]) and all(
            target in got["targets"] for target in expected["targets"])
    if case["context"]["station_fixture"] and expected["status"] == "ambiguous":
        return set(got["codes"]) == set(expected["codes"])
    if expected["status"] == "choose":
        return set(got["codes"]) == set(expected["codes"])
    if "family" in expected:
        return got.get("family") == expected["family"]
    return got.get("codes", []) == expected["codes"]


def evaluate(resolver_fn):
    counts = defaultdict(lambda: [0, 0])
    failures = []
    skipped = 0
    for case in json.loads((ROOT / "golden.json").read_text()):
        context = case["context"]
        fixture = context["station_fixture"]
        kwargs = {}
        if fixture:
            if "station_series" not in inspect.signature(resolver_fn).parameters:
                skipped += 1
                continue
            kwargs["station_series"] = [f["properties"] for f in json.loads(
                (ROOT / "fixtures" / fixture).read_text())["features"]]
        got = resolver_fn(case["term"], context["modality"], **kwargs)
        ok = passes(case, got)
        category = case.get("category") or ("station" if fixture else context["modality"] or "unknown")
        counts[category][0] += int(ok)
        counts[category][1] += 1
        if not ok:
            failures.append({"term": case["term"], "expected": case["expect"], "got": got})
    correct = sum(c[0] for c in counts.values())
    total = sum(c[1] for c in counts.values())
    return {"accuracy": correct / total, "correct": correct, "total": total,
            "skipped": skipped, "per_category": {k: a / b for k, (a, b) in counts.items()},
            "failures": failures}


if __name__ == "__main__":
    print(json.dumps({"before": evaluate(current_resolver), "after": evaluate(station_resolver)}, indent=2))

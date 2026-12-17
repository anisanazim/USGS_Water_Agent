"""Keep distinct reporting forms separate when answering Samples questions."""
from dataclasses import dataclass

from water_agent.fetchers.samples_fetcher import USGSSamplesFetcher
from water_agent.metadata.param_resolver import VOCABULARY, resolve


@dataclass
class Form:
    code: str
    label: str
    count: int = 0

    def describe(self, counts=True):
        name = f"{self.code} ({self.label})"
        if not counts:
            return name
        return f"{name}: {self.count:,} record{'s' if self.count != 1 else ''}"


def mixed_forms(records):
    codes = {row.get("pcode") for row in records}
    return any(entry["kind"] == "forms" and len(codes.intersection(entry["codes"])) > 1
               for entry in VOCABULARY)


def requested_forms(plan):
    raw = plan.filters.get("parameter_code") or plan.filters.get("parameters")
    if isinstance(raw, str) and raw.strip().isdigit():
        return []
    if isinstance(raw, str) and "," in raw:
        codes = {c.strip() for c in raw.split(",")}
        for entry in VOCABULARY:
            if entry["kind"] == "forms" and len(codes) > 1 and codes <= set(entry["codes"]):
                return [Form(c, entry["labels"][c]) for c in entry["codes"] if c in codes]
    for term in (raw, plan.semantic.get("parameter"), plan.semantic.get("measurement")):
        if not isinstance(term, str) or not term or term.isdigit():
            continue
        result = resolve(term, {"modality": "discrete"})
        if result.status == "choose":
            return [Form(c["code"], c["label"]) for c in result.candidates]
    return []


async def summarize_forms(forms, station, spec, fetcher):
    """Count each code independently: summary descriptors can span multiple codes."""
    if fetcher is None:
        async with USGSSamplesFetcher() as client:
            return await summarize_forms(forms, station, spec, client)

    urls = []
    for form in forms:
        params = {"monitoringLocationIdentifier": station, "activityMediaName": "Water",
                  "usgsPCode": form.code}
        if spec:
            params.update(spec.to_samples_params())
        form.count = await fetcher.get_results_count(params)
        urls.append(fetcher._build_source_url(f"{fetcher.base_url}/results/count", params))
    return urls

"""Keep distinct reporting forms separate when answering Samples questions."""
from dataclasses import dataclass

from water_agent.fetchers.samples_fetcher import DiscreteFetchResult, USGSSamplesFetcher, to_iso_date
from water_agent.metadata.discrete_families import get_parameter
from water_agent.metadata.param_resolver import VOCABULARY, resolve


@dataclass
class Form:
    code: str
    label: str
    count: int = 0
    first: str | None = None
    last: str | None = None
    fetched: DiscreteFetchResult | None = None

    def describe(self, counts=True):
        name = f"{self.code} ({self.label})"
        return f"{name}: {self.count:,} records, {self.first or '—'}–{self.last or '—'}" if counts else name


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


async def summarize_forms(forms, station, spec, fetcher, *, count_only=False):
    if fetcher is None:
        async with USGSSamplesFetcher() as client:
            return await summarize_forms(forms, station, spec, client, count_only=count_only)

    groups, _, url = await fetcher.fetch_station_summary(station, strict=True)
    by_code = {form.code: form for form in forms}
    by_descriptor = {get_parameter(f.code).descriptor.casefold(): f for f in forms}
    for group in groups.values():
        for row in group:
            code = row.get("pcode") or row.get("parameter_code")
            form = by_code.get(code) if code else by_descriptor.get(row.get("descriptor", "").strip().casefold())
            if not form or not row["count"]:
                continue
            form.count += row["count"]
            first = to_iso_date(row.get("first_activity"))
            last = to_iso_date(row.get("most_recent_activity"))
            if first and (not form.first or first < form.first):
                form.first = first
            if last and (not form.last or last > form.last):
                form.last = last

    if spec:
        lower = spec.start.isoformat() if spec.start else None
        upper = spec.end.isoformat() if spec.end else None
        for form in forms:
            if not form.count:
                continue
            if (lower and form.last and form.last < lower) or (upper and form.first and form.first > upper):
                form.count, form.first, form.last = 0, None, None
            elif (lower and (not form.first or form.first < lower)) or (upper and (not form.last or form.last > upper)):
                # The station summary is lifetime-only. Never clip a lifetime count
                # to a partial window. Reuse the bounded result if it is selected.
                params = {"monitoringLocationIdentifier": station, "activityMediaName": "Water",
                          "usgsPCode": form.code, **spec.to_samples_params()}
                if count_only:
                    form.count = await fetcher.get_results_count(params)
                    # Count responses contain no observation dates. Keep only
                    # lifetime endpoints known to be inside this window.
                    if not form.count or (lower and form.first and form.first < lower):
                        form.first = None
                    if not form.count or (upper and form.last and form.last > upper):
                        form.last = None
                    continue
                form.fetched = await fetcher.fetch_results(params=params, pcode=form.code)
                dates = [r["activity_date"] for r in form.fetched.records if r.get("activity_date")]
                form.count = form.fetched.total_count
                form.first, form.last = min(dates, default=None), max(dates, default=None)
    return url

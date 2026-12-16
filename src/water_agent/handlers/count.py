from __future__ import annotations

from datetime import datetime, timezone
import logging
import re
import uuid
from typing import Any

from ichatbio.agent_response import ResponseContext
from water_agent.fetchers.samples_fetcher import USGSSamplesFetcher
from water_agent.handlers.common import (
    format_family_name,
    resolve_handler_temporal_window,
)
from water_agent.handlers.sample_forms import requested_forms, summarize_forms
from water_agent.handlers.reply_utils import ResultSummary, send_result
from water_agent.metadata.discrete_families import (
    DISCRETE_FAMILIES,
    INORGANIC_CARBON_UNSUPPORTED_MSG,
    get_family_for_pcode,
    get_parameter,
    is_inorganic_carbon_request,
    resolve_discrete_parameter,
)
from water_agent.query_planner import QueryPlan
from water_agent.results import RequestContext

logger = logging.getLogger(__name__)


def extract_station_id(plan: QueryPlan, request: str) -> str | None:
    """Extract and normalize the USGS station identifier."""
    raw = (
        plan.filters.get("monitoring_location_id")
        or plan.filters.get("station")
        or plan.semantic.get("station")
    )
    if raw:
        raw_s = str(raw).strip()
        if raw_s.upper().startswith("USGS-"):
            return raw_s.upper()
        if re.fullmatch(r"\d{8,15}", raw_s):
            return f"USGS-{raw_s}"

    # Search in natural language request text
    m = re.search(r"\bUSGS-(\d{8,15})\b", request, re.IGNORECASE)
    if m:
        return f"USGS-{m.group(1)}"
    m2 = re.search(r"\b(\d{8,15})\b", request)
    if m2:
        return f"USGS-{m2.group(1)}"
    return None


def extract_pcodes_and_family(
    plan: QueryPlan, request: str
) -> tuple[list[str], str, list[dict[str, str]]]:
    """Extract constituent parameter codes, family display name, and parameter metadata."""
    # Guard: inorganic carbon (including DIC/PIC) is not supported
    if is_inorganic_carbon_request(plan.filters, plan.semantic, request):
        return [], "inorganic carbon", []

    raw_pcode = (
        plan.filters.get("parameter_code")
        or plan.filters.get("parameters")
        or plan.semantic.get("parameter")
        or ""
    )

    pcodes: list[str] = []
    family_name: str = ""

    # 1. Parse raw_pcode if it's a dict, list, or stringified collection
    if isinstance(raw_pcode, dict):
        pcodes = [
            str(k).strip()
            for k in raw_pcode.keys()
            if str(k).strip().isdigit() and len(str(k).strip()) == 5
        ]
    elif isinstance(raw_pcode, (list, tuple)):
        pcodes = [
            str(p).strip()
            for p in raw_pcode
            if str(p).strip().isdigit() and len(str(p).strip()) == 5
        ]
    elif isinstance(raw_pcode, str) and ("{" in raw_pcode or "[" in raw_pcode or "," in raw_pcode):
        found = re.findall(r"\b\d{5}\b", raw_pcode)
        if found:
            pcodes = found
    elif isinstance(raw_pcode, str) and raw_pcode.strip().isdigit() and len(raw_pcode.strip()) == 5:
        pcodes = [raw_pcode.strip()]

    # 2. Check if request mentions a series of explicit 5-digit parameter codes
    st_match = re.search(r"\bUSGS-(\d{8,15})\b", request, re.IGNORECASE)
    st_num = st_match.group(1) if st_match else ""
    found_in_req = [
        c
        for c in re.findall(r"\b\d{5}\b", request)
        if c not in st_num
    ]
    if len(found_in_req) >= 2 and not pcodes:
        pcodes = found_in_req

    # 3. Check for parameter family (e.g. 'phosphorus', 'calcium', 'nitrate')
    search_term = ""
    if isinstance(raw_pcode, str) and not raw_pcode.isdigit() and "[" not in raw_pcode and "{" not in raw_pcode:
        search_term = raw_pcode.strip()
    if not search_term and plan.semantic.get("parameter"):
        sem_p = str(plan.semantic.get("parameter")).strip()
        if not sem_p.isdigit() and "[" not in sem_p and "{" not in sem_p:
            search_term = sem_p
    if not search_term:
        req_lower = request.lower()
        for fam_key in sorted(DISCRETE_FAMILIES.keys(), key=len, reverse=True):
            if re.search(r"\b" + re.escape(fam_key) + r"\b", req_lower):
                search_term = fam_key
                break

    if search_term:
        res = resolve_discrete_parameter(search_term)
        if res.family:
            family_name = res.family.name
            if not pcodes:
                pcodes = list(res.pcodes)
        elif not family_name:
            family_name = search_term

    if pcodes and (not family_name or "{" in family_name or ":" in family_name):
        fam = get_family_for_pcode(pcodes[0])
        family_name = fam.name if fam else f"parameter {pcodes[0]}"

    if not family_name or "{" in family_name:
        family_name = "requested parameter"

    # Deduplicate while preserving order
    unique_pcodes = list(dict.fromkeys(pcodes))

    # Build metadata definitions
    meta_list: list[dict[str, str]] = []
    for p in unique_pcodes:
        p_obj = get_parameter(p)
        if p_obj:
            meta_list.append(
                {
                    "pcode": p,
                    "descriptor": p_obj.descriptor,
                    "unit": p_obj.unit_of_measure,
                }
            )
        else:
            meta_list.append(
                {
                    "pcode": p,
                    "descriptor": f"USGS parameter code {p}",
                    "unit": "",
                }
            )

    return unique_pcodes, family_name, meta_list


async def handle_parameter_count(
    context: ResponseContext,
    process: Any,
    plan: QueryPlan,
    ctx: RequestContext,
    request: str,
    samples_fetcher: USGSSamplesFetcher | None = None,
) -> None:
    """Handle Workflow 3: Station Parameter Counts ('How many records of X at station Y?').
    
    Resolves the constituent parameter codes for the family, queries /results/count
    with all related pcodes to get the exact total sum, presents details of all
    queried codes and what each means, and provides next-step guidance for single-code
    counts or actual values.
    """
    # Guard: inorganic carbon (including DIC/PIC) is not supported
    if is_inorganic_carbon_request(plan.filters, plan.semantic, request):
        await context.reply(INORGANIC_CARBON_UNSUPPORTED_MSG)
        return

    station_id = extract_station_id(plan, request)
    if not station_id:
        await context.reply(
            "Please specify a USGS monitoring station identifier (e.g. USGS-0423205010)."
        )
        return

    forms = requested_forms(plan)
    pcodes, family_name, meta_list = extract_pcodes_and_family(plan, request)
    if not forms and not pcodes:
        disp_family = format_family_name(family_name) if family_name else "requested parameter"
        await context.reply(
            f"I could not determine the specific USGS parameter codes for '{disp_family}' at {station_id}. "
            "Please specify a parameter name (e.g. phosphorus, calcium, nitrate) or a 5-digit USGS parameter code."
        )
        return

    spec, window_ok = await resolve_handler_temporal_window(context, process, plan)
    if not window_ok:
        return

    start_date = spec.start.isoformat() if spec and spec.start else None
    end_date = spec.end.isoformat() if spec and spec.end else None
    temporal_meta = spec.to_metadata() if spec is not None else None

    if forms:
        url = await summarize_forms(forms, station_id, spec, samples_fetcher, count_only=True)
        await process.log(f"Station summary: {url}")
        breakdown = [
            {"code": f.code, "label": f.label, "count": f.count, "first": f.first, "last": f.last}
            for f in forms
        ]
        metadata = {
            "station_id": station_id, "pcodes": [f.code for f in forms], "source_urls": [url],
            "date_lower": start_date, "date_upper": end_date, "temporal": temporal_meta,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }
        notes = []
        if any(f.count and (not f.first or not f.last) for f in forms):
            notes.append("A dash means the first or last sample date is unavailable for this window.")
        summary = ResultSummary(
            kind="count", separate_counts=True, kind_label="discrete counts",
            subject="for " + (plan.semantic.get("parameter") or plan.filters.get("parameter_code") or family_name),
            scope=station_id, unit_label="forms", total_available=len(forms), retrieved=len(forms),
            window=f"{start_date or 'earliest'} to {end_date or 'latest'}" if spec else None,
            interpretation=spec.format_interpretation() if spec else None,
            highlights=[form.describe() for form in forms], notes=notes,
        )
        await send_result(context, process, plan, summary, {**metadata, "forms": breakdown}, metadata)
        return

    fetcher = samples_fetcher or USGSSamplesFetcher()
    params: dict[str, Any] = {
        "monitoringLocationIdentifier": station_id,
        "usgsPCode": pcodes,
        "activityMediaName": "Water",
    }
    if spec is not None:
        params.update(spec.to_samples_params())

    total_count = await fetcher.get_results_count(params)
    req_url = fetcher._build_source_url(
        f"{fetcher.base_url}/results/count", fetcher._normalize_params(params)
    )

    await process.log(f'Final request URL: "{req_url}"', data={"url": req_url})
    await process.log(
        f"Found {total_count:,} total discrete observation(s) across {len(pcodes)} parameter code(s)."
    )

    # Check if a station inventory is stored in RequestContext to correlate individual observation counts
    breakdown_by_pcode: dict[str, int] = {}
    inv_stored = None
    if getattr(plan, "inventory_ref", None):
        try:
            cand = ctx.store.get(plan.inventory_ref, "inventory")
            cand_st = (
                cand.items.get("monitoring_location_id")
                or getattr(cand, "station_id", None)
                if isinstance(cand.items, dict)
                else None
            )
            if cand_st == station_id:
                inv_stored = cand
        except Exception:
            pass
    if not inv_stored:
        for h in ctx.store.refs():
            if h.kind == "inventory":
                try:
                    cand = ctx.store.get(h.ref, "inventory")
                    cand_st = (
                        cand.items.get("monitoring_location_id")
                        or getattr(cand, "station_id", None)
                        if isinstance(cand.items, dict)
                        else None
                    )
                    if cand_st == station_id:
                        inv_stored = cand
                        break
                except Exception:
                    pass

    if inv_stored and inv_stored.items.get("discrete_parameters"):
        discrete_dict = inv_stored.items["discrete_parameters"]
        for grp, items in discrete_dict.items():
            for itm in items:
                desc_lower = itm["descriptor"].lower()
                char_lower = itm["characteristic"].lower()
                for m in meta_list:
                    p = get_parameter(m["pcode"])
                    if p:
                        if (
                            p.descriptor.lower() == desc_lower
                            or p.characteristic_name.lower() == char_lower
                        ):
                            breakdown_by_pcode[m["pcode"]] = itm["count"]
                    elif m["pcode"] in itm.get("descriptor", ""):
                        breakdown_by_pcode[m["pcode"]] = itm["count"]

    disp_family = format_family_name(family_name)
    window = (
        f"{start_date or 'earliest'} to {end_date or 'latest'}"
        if (start_date or end_date)
        else None
    )

    if len(pcodes) == 1:
        p_desc = meta_list[0]["descriptor"]
        p_unit = f", {meta_list[0]['unit']}" if meta_list[0]["unit"] else ""
        subject = f"{p_desc} ({pcodes[0]}){p_unit}"
    else:
        subject = disp_family

    highlights: list[str] = []
    if len(meta_list) > 1:
        codes_str = ", ".join(f"{m['pcode']} ({m['descriptor']})" for m in meta_list)
        highlights.append(f"Parameter codes included: {codes_str}")

    now_iso = datetime.now(timezone.utc).isoformat()
    artifact_id = uuid.uuid4().hex
    artifact_payload: dict[str, Any] = {
        "station_id": station_id,
        "family": family_name,
        "total_count": total_count,
        "parameter_codes": pcodes,
        "parameters": meta_list,
        "request_url": req_url,
        "date_lower": start_date,
        "date_upper": end_date,
        "temporal": temporal_meta,
        "retrieved_at": now_iso,
    }
    if breakdown_by_pcode:
        artifact_payload["lifetime_breakdown_from_inventory"] = breakdown_by_pcode

    artifact_metadata = {
        "count": total_count,
        "station_id": station_id,
        "family": family_name,
        "pcodes": pcodes,
        "source_urls": [req_url],
        "artifact_id": artifact_id,
        "date_lower": start_date,
        "date_upper": end_date,
        "temporal": temporal_meta,
        "retrieved_at": now_iso,
    }

    summary = ResultSummary(
        kind_label="discrete counts",
        subject=subject,
        scope=station_id,
        unit_label="observations",
        total_available=total_count,
        retrieved=total_count,
        kind="count",
        window=window,
        interpretation=spec.format_interpretation() if spec is not None else None,
        highlights=highlights,
        notes=[
            "Modality: discrete sample measurements (not continuous sensors).",
            "Sample media: Water (samples in other media such as sediment/tissue are excluded).",
        ],
    )

    await send_result(context, process, plan, summary, artifact_payload, artifact_metadata)

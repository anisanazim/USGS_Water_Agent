import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from water_agent.fetchers.samples_fetcher import DiscreteFetchResult, USGSSamplesFetcher
from water_agent.handlers.count import handle_parameter_count, extract_pcodes_and_family
from water_agent.handlers.observation import handle_observation
from water_agent.handlers.sample_forms import Form, summarize_forms
from water_agent.query_planner import QueryPlan
from water_agent.results import RequestContext

STATION = "USGS-0423205010"
CODES = ["00671", "00660", "70507", "00650"]


async def run(codes, *, count=False, station=STATION, term="SRP", window=False, returned=None, empty_window=False):
    filters = {"parameter_code": term}
    if station:
        filters["monitoring_location_id"] = station
    if window:
        filters.update(start_date="2022-01-01", end_date="2022-12-31")
    plan = QueryPlan(intent="station_parameter_count" if count else "observation",
                     modality="discrete", filters=filters)
    fetcher = AsyncMock(spec=USGSSamplesFetcher)
    fetcher.base_url = "https://samples.test"
    fetcher._build_source_url.side_effect = lambda url, params: url + "?usgsPCode=" + params["usgsPCode"]
    counts = {code: i + 2 for i, code in enumerate(codes)}
    if window and "00671" in counts:
        counts["00671"] = 7
    fetcher.get_results_count.side_effect = lambda params: 0 if empty_window else counts.get(params["usgsPCode"], 0)
    fetcher.fetch_results.return_value = DiscreteFetchResult(
        [{"pcode": returned or codes[0], "activity_date": "2022-03-01", "result_value": 1}] if codes and not empty_window else [],
        0 if empty_window else 1, ["samples"])
    context, process = MagicMock(), MagicMock()
    context.reply, process.log, process.create_artifact = AsyncMock(), AsyncMock(), AsyncMock()
    args = (context, process, plan, RequestContext(request_id="forms"))
    if count:
        await handle_parameter_count(*args, request="count", samples_fetcher=fetcher)
    else:
        await handle_observation(*args, samples_fetcher=fetcher)
    fetcher.fetch_station_summary.assert_not_called()
    if not station or "," in station:
        fetcher.get_results_count.assert_not_called()
    return context.reply.call_args.args[0], process, fetcher


@pytest.mark.asyncio
async def test_counts_are_separate():
    text, process, fetcher = await run(CODES[:2], count=True)
    assert sum(line.endswith(" records") for line in text.splitlines()) == 4
    assert "00671 (filtered sample, as P): 2 records" in text
    assert "00660 (filtered sample, as PO4): 3 records" in text
    assert "5 records" not in text and "total" not in text
    assert fetcher.get_results_count.await_count == 4
    process.create_artifact.assert_awaited_once()
    artifact = process.create_artifact.call_args.kwargs
    assert artifact["description"] in text
    payload = json.loads(artifact["content"])
    assert [row["count"] for row in payload["forms"]] == [2, 3, 0, 0]
    assert "total" not in payload and "count" not in payload


@pytest.mark.asyncio
async def test_partial_window_counts_do_not_download():
    text, process, fetcher = await run(CODES[:2], count=True, window=True, term="SRP concentrations")
    fetcher.fetch_results.assert_not_called()
    params = [call.args[0] for call in fetcher.get_results_count.await_args_list]
    assert [p["usgsPCode"] for p in params] == CODES
    assert all(p["activityStartDateLower"] == "2022-01-01" and
               p["activityStartDateUpper"] == "2022-12-31" for p in params)
    assert "7 records" in text and "3 records" in text and "10 records" not in text
    payload = json.loads(process.create_artifact.call_args.kwargs["content"])
    assert payload["forms"][0]["first"] is None and payload["forms"][0]["last"] is None
    assert "2020-01-01" not in text and "2023-01-01" not in text


@pytest.mark.asyncio
async def test_one_form():
    text, process, fetcher = await run(["70507"])
    assert "unfiltered sample, as P" in text
    assert fetcher.fetch_results.call_args.kwargs["params"]["usgsPCode"] == "70507"
    process.create_artifact.assert_awaited_once()


@pytest.mark.asyncio
async def test_multiple_forms():
    text, process, fetcher = await run(CODES[:2], term="filtered orthophosphate")
    assert "Which form" in text and "70507" not in text
    assert "00660 (filtered sample, as PO4): 3 records" in text
    fetcher.fetch_results.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_no_forms():
    text, process, fetcher = await run([])
    assert "samples found" in text and all(c in text for c in CODES)
    fetcher.fetch_results.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("station", [None, "USGS-1,USGS-2"])
async def test_no_single_station(station):
    text, process, fetcher = await run([], station=station)
    assert "Which form" in text and all(c in text for c in CODES)
    fetcher.fetch_results.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_partial_window_fetches_only_selected_code():
    text, process, fetcher = await run(["00660"], window=True)
    fetcher.fetch_results.assert_awaited_once()
    assert fetcher.fetch_results.call_args.kwargs["params"]["activityStartDateLower"] == "2022-01-01"
    assert "filtered sample, as PO4" in text
    process.create_artifact.assert_awaited_once()


@pytest.mark.asyncio
async def test_wrong_form_not_published():
    _, process, _ = await run(["00660"], returned="00671")
    process.create_artifact.assert_not_called()


def test_single_analyte_count_not_expanded():
    plan = QueryPlan(intent="station_parameter_count", filters={"parameter_code": "TP"})
    assert extract_pcodes_and_family(plan, "count TP")[0] == ["00665"]


@pytest.mark.asyncio
async def test_lifetime_records_but_empty_window():
    text, process, fetcher = await run(["00660"], window=True, empty_window=True)
    assert "samples found" in text and all(c in text for c in CODES)
    fetcher.fetch_results.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_broad_family_cannot_publish_mixed_forms():
    plan = QueryPlan(intent="observation", modality="discrete", filters={"parameter_code": "phosphorus"})
    fetcher = AsyncMock(spec=USGSSamplesFetcher)
    fetcher.fetch_results.return_value = DiscreteFetchResult([{"pcode": c} for c in CODES], 4, [])
    context, process = AsyncMock(), AsyncMock()
    await handle_observation(context, process, plan, RequestContext(request_id="mixed"), samples_fetcher=fetcher)
    assert "select one parameter code" in context.reply.call_args.args[0]
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_shared_descriptor_does_not_merge_counts():
    fetcher = AsyncMock(spec=USGSSamplesFetcher)
    fetcher.base_url = "https://samples.test"
    forms = [Form(code, "Orthophosphate as phosphorus, water, filtered") for code in ("00671", "91004")]
    fetcher.get_results_count.side_effect = lambda params: {"00671": 13, "91004": 2}[params["usgsPCode"]]
    await summarize_forms(forms, STATION, None, fetcher)
    assert [form.count for form in forms] == [13, 2]
    assert fetcher.get_results_count.await_count == 2
    fetcher.fetch_station_summary.assert_not_called()

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from run_eval import ROOT, passes, station_resolver
from usgs_water_data import PagedResult, USGSWaterDataFetcher
from water_agent.handlers.observation import handle_observation
from water_agent.metadata.station_series import daily_series, match_station_series
from water_agent.query_planner import QueryPlan
from water_agent.results import RequestContext

FIXTURE = json.loads((ROOT / "fixtures/USGS-0423205010_time_series.json").read_text())
SERIES = [f["properties"] for f in FIXTURE["features"]]
CASES = [c for c in json.loads((ROOT / "golden.json").read_text()) if c["context"]["station_fixture"]]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["term"])
def test_station_golden(case):
    fixture = json.loads((ROOT / "fixtures" / case["context"]["station_fixture"]).read_text())
    series = [f["properties"] for f in fixture["features"]]
    assert passes(case, station_resolver(case["term"], "continuous", series))


@pytest.mark.parametrize("term", ["streamflow", "flow", "stream flow", "daily mean discharge readings"])
def test_synonyms(term):
    result = match_station_series(term, SERIES)
    assert result.status == "matched"
    assert {s["parameter_code"] for s in result.matched_series} == {"00060"}


def test_ambiguous_and_whole_words():
    series = [{"parameter_code": "00010", "parameter_name": "Temperature, water"},
              {"parameter_code": "00020", "parameter_name": "Temperature, air"}]
    assert match_station_series("temperature", series).status == "ambiguous"
    assert match_station_series("water air temperature levels", series).status == "ambiguous"
    assert match_station_series("temper", [{"parameter_code": "00010", "parameter_name": "daily data"}]).status == "none"
    assert match_station_series("temper", series).status == "none"
    assert match_station_series("daily readings", series).status == "none"
    assert match_station_series("00010", series).status == "matched"
    assert match_station_series("water temp", series).status == "matched"


def test_daily_filter():
    assert len(SERIES) == 14
    daily = daily_series(SERIES)
    assert {s["parameter_code"] for s in daily} == {"00010", "00060", "00095"}
    assert [s["statistic_id"] for s in daily if s["parameter_code"] == "00060"] == ["00003"]
    assert daily_series([{"parameter_code": "00060"}]) == [{"parameter_code": "00060"}]
    assert daily_series([{"statistic_id": "00003"}, {"statistic_id": None}]) == [{"statistic_id": "00003"}]


async def run_handler(term, *, statistic=None, features=None, error=None, semantic=None, station="USGS-0423205010", readings=None, area=None):
    fetcher = AsyncMock(spec=USGSWaterDataFetcher)
    fetcher.fetch_time_series_metadata.return_value = PagedResult(
        features=FIXTURE["features"] if features is None else features, source_urls=[], truncated=False)
    fetcher.fetch_time_series_metadata.side_effect = error
    fetcher.fetch_daily_values.return_value = PagedResult(features=readings or [], source_urls=[], truncated=False)
    context, process = MagicMock(), MagicMock()
    context.reply, process.log, process.create_artifact = AsyncMock(), AsyncMock(), AsyncMock()
    filters = {"parameter_code": term, **(area or {"monitoring_location_id": station})}
    if statistic:
        filters["statistic_id"] = statistic
    plan = QueryPlan(intent="observation", modality="continuous", filters=filters, semantic=semantic or {})
    await handle_observation(context, process, plan, RequestContext(request_id="station-test"), water_data_fetcher=fetcher)
    return context, process, fetcher


@pytest.mark.asyncio
@pytest.mark.parametrize("term", ["dissolved oxygen", "gage height", "00065"])
async def test_none_daily_no_fetch_or_artifact(term):
    context, process, fetcher = await run_handler(term)
    fetcher.fetch_daily_values.assert_not_called()
    process.create_artifact.assert_not_called()
    reply = context.reply.call_args.args[0]
    assert "has no daily sensor series" in reply
    assert "Temperature, water (00010" in reply
    assert "Specific cond at 25C (00095" in reply


@pytest.mark.asyncio
async def test_non_daily_matching_series_is_explained_as_unsupported():
    features = [
        {"properties": {"parameter_code": "00065", "parameter_name": "Gage height",
                        "computation_period_identifier": period}}
        for period in ("Points", "Water Year")
    ]
    context, _, fetcher = await run_handler("gage height", features=features)
    reply = context.reply.call_args.args[0]
    assert "has no daily sensor series" in reply
    assert "The station does include Points and Water Year series" in reply
    assert "fetches only Daily data (mean, maximum, and minimum) values" in reply
    fetcher.fetch_daily_values.assert_not_called()


@pytest.mark.asyncio
async def test_non_daily_clarification_uses_planner_code_fallback():
    features = [{"properties": {"parameter_code": "00065", "parameter_name": "Gage height",
                                 "computation_period_identifier": "Points"}}]
    context, _, fetcher = await run_handler(
        "00065", semantic={"parameter": "unmatched planner wording"}, features=features
    )
    reply = context.reply.call_args.args[0]
    assert "The station does include Points series" in reply
    assert "fetches only Daily data (mean, maximum, and minimum) values" in reply
    fetcher.fetch_daily_values.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("term,semantic", [("temperature", {}), ("00095", {"parameter": "temperature"}), ("water temperature", {})])
async def test_matched_temperature_skips_discrete(term, semantic):
    with patch("water_agent.handlers.observation.resolve_discrete_parameter", side_effect=AssertionError("Must skip discrete resolution")):
        context, process, fetcher = await run_handler(term, statistic="00003", semantic=semantic)
    assert fetcher.fetch_daily_values.call_args.args[0]["parameter_code"] == "00010"
    assert not any("Station series matching branch" in str(call) for call in process.log.await_args_list)
    assert "1994-11-10" in context.reply.call_args.args[0]
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_planner_code_fallback_for_daily_conductance():
    _, process, fetcher = await run_handler("00095", semantic={"parameter": "specific conductance at 25C"})
    assert not any("Station series matching branch" in str(call) for call in process.log.await_args_list)
    assert fetcher.fetch_daily_values.call_args.args[0]["parameter_code"] == "00095"


@pytest.mark.asyncio
@pytest.mark.parametrize("term,code,reply", [
    ("dissolved oxygen", "00300", "has no daily sensor series"),
    ("gage height sensor level", "00065", "has no daily sensor series"),
    ("water", "00095", "Several daily sensor parameters"),
])
async def test_planner_code_cannot_override_missing_daily_series_or_ambiguity(term, code, reply):
    context, process, fetcher = await run_handler(code, semantic={"parameter": term})
    assert reply in context.reply.call_args.args[0]
    fetcher.fetch_daily_values.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_streamflow_daily_match():
    _, process, fetcher = await run_handler("streamflow", statistic="00003")
    fetcher.fetch_daily_values.assert_awaited_once()
    filters = fetcher.fetch_daily_values.call_args.args[0]
    assert filters["parameter_code"] == "00060"
    assert filters["statistic_id"] == "00003"
    final_url_log = next(call for call in process.log.await_args_list if str(call.args[0]).startswith("Final request URL:"))
    assert final_url_log.args == ('Final request URL: ""',)
    assert "urls" not in final_url_log.kwargs


@pytest.mark.asyncio
async def test_default_mean_unavailable():
    features = [f for f in FIXTURE["features"] if f["properties"].get("statistic_id") in ("00001", "00002")]
    context, process, fetcher = await run_handler("temperature", features=features)
    process.log.assert_any_await("No statistic requested; using daily mean (00003).")
    reply = context.reply.call_args.args[0]
    assert "Available statistics: 00001 maximum, 00002 minimum." in reply
    assert "00003" in reply and "Which statistic" in reply
    fetcher.fetch_daily_values.assert_not_called()
    process.create_artifact.assert_not_called()


@pytest.mark.asyncio
async def test_missing_statistic():
    context, process, fetcher = await run_handler("temperature", statistic="00011")
    fetcher.fetch_daily_values.assert_not_called()
    process.create_artifact.assert_not_called()
    reply = context.reply.call_args.args[0]
    assert "Temperature, water (00010)" in reply
    assert "00001 maximum, 00002 minimum, 00003 mean" in reply
    assert "Which statistic" in context.reply.call_args.args[0]


@pytest.mark.asyncio
async def test_ambiguous_handler():
    features = [{"properties": {"parameter_code": code, "parameter_name": name, "begin": "2000", "end": "2020"}}
                for code, name in [("00010", "Temperature, water"), ("00020", "Temperature, air")]]
    context, process, fetcher = await run_handler("temperature", features=features)
    fetcher.fetch_daily_values.assert_not_called()
    process.create_artifact.assert_not_called()
    reply = context.reply.call_args.args[0]
    assert "00010" in reply and "00020" in reply and "2000–2020" in reply and "Which" in reply


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError("offline"), TimeoutError("timed out")])
async def test_metadata_error_uses_national_temperature(error):
    _, process, fetcher = await run_handler("temperature", error=error)
    assert fetcher.fetch_daily_values.call_args.args[0]["parameter_code"] == "00010"
    assert any("fallback" in c.args[0] for c in process.log.call_args_list)


@pytest.mark.asyncio
async def test_multiple_stations_unchanged():
    _, _, fetcher = await run_handler("00060", station="USGS-1,USGS-2")
    fetcher.fetch_time_series_metadata.assert_not_called()
    assert fetcher.fetch_daily_values.call_args.args[0]["parameter_code"] == "00060"


@pytest.mark.asyncio
async def test_actual_timeout_falls_back():
    async def slow_metadata(*args, **kwargs):
        await asyncio.sleep(10)
    with patch("water_agent.handlers.observation.STATION_METADATA_TIMEOUT", 0.001):
        _, process, fetcher = await run_handler("00060", error=slow_metadata)
    fetcher.fetch_daily_values.assert_awaited_once()
    assert any("fallback" in c.args[0] for c in process.log.call_args_list)


@pytest.mark.asyncio
async def test_matched_success_creates_artifact():
    readings = [{"properties": {"monitoring_location_id": "USGS-0423205010",
                 "parameter_code": "00010", "statistic_id": "00003", "value": 12,
                 "unit_of_measure": "degC", "time": "2026-12-10"}}]
    _, process, fetcher = await run_handler("temperature", statistic="00003", readings=readings)
    assert fetcher.fetch_daily_values.call_args.args[0]["parameter_code"] == "00010"
    process.create_artifact.assert_awaited_once()


@pytest.mark.asyncio
async def test_metadata_projection_includes_daily_fields():
    fetcher = USGSWaterDataFetcher()
    fetcher._fetch_all_pages = AsyncMock(return_value=PagedResult(features=[], source_urls=[], truncated=False))
    await fetcher.fetch_time_series_metadata({"monitoring_location_id": "USGS-0423205010"})
    projection = fetcher._fetch_all_pages.call_args.args[1]["properties"].split(",")
    assert "parameter_description" in projection
    assert "statistic_id" in projection and "computation_period_identifier" in projection
    await fetcher.aclose()


def test_measurement_words_do_not_block_description_matches():
    result = match_station_series("specific conductance concentrations", SERIES)
    assert result.status == "matched"
    assert {s["parameter_code"] for s in result.matched_series} == {"00095"}


@pytest.mark.asyncio
async def test_multiple_daily_statistics():
    readings = [{"properties": {"statistic_id": code, "time": "2022-01-01", "value": 3}}
                for code in ("00003", "00002", "00001", "00003")]
    context, process, fetcher = await run_handler("temperature", statistic="00003,00002,00001", readings=readings)
    assert fetcher.fetch_daily_values.call_args.args[0]["statistic_id"] == "00003,00002,00001"
    text = context.reply.call_args.args[0]
    label = "daily mean, minimum and maximum values"
    assert label in text and label in process.create_artifact.call_args.kwargs["description"]
    assert "Mean (00003): 2 readings" in text
    assert "Minimum (00002): 1 reading" in text
    assert "Maximum (00001): 1 reading" in text


@pytest.mark.asyncio
@pytest.mark.parametrize("area,name", [
    ({"state_code": "37"}, "North Carolina"),
    ({"state_code": "37", "county_code": "183"}, "Wake County, North Carolina"),
])
async def test_daily_area_description(area, name):
    readings = [{"properties": {"monitoring_location_id": "USGS-1", "time": "2022-01-01", "value": 3}}]
    context, process, _ = await run_handler("00060", readings=readings, area=area)
    assert f"in {name}" in process.create_artifact.call_args.kwargs["description"]
    assert f"in **{name}**" in context.reply.call_args.args[0]

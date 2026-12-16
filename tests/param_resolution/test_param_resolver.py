import pytest

from water_agent.metadata.param_resolver import resolve
from water_agent.tools.reference_search import ReferenceSearchTool


@pytest.mark.parametrize("term,status,codes", [
    ("00671", "resolved", ["00671"]),
    ("DIC", "unsupported", []),
    ("total phosphorus", "resolved", ["00665"]),
    ("SRP", "choose", ["00671", "00660", "70507", "00650"]),
    ("filtered orthophosphate", "choose", ["00671", "00660"]),
    ("unfiltered orthophosphate as PO4", "resolved", ["00650"]),
    ("zzqx flux", "not_found", []),
])
def test_resolution_steps(term, status, codes):
    result = resolve(term, {"modality": "discrete"})
    assert (result.status, result.codes) == (status, codes)


def test_family_and_alias():
    assert resolve("DO").family == resolve("dissolved oxygen").family == "dissolved_oxygen"
    assert resolve("phosphorus").family == "phosphorus"
    assert resolve("temperature", {"modality": "discrete"}).family is None


def test_ranked_search_and_daily_prior():
    ranked = resolve("dissolved oxygen", {"modality": "continuous"})
    assert ranked.status == "resolved" and ranked.codes == ["00300"]
    assert ranked.candidates[0]["reason"] == "catalog word match"
    assert resolve("oxygen dissolved", {"modality": "continuous"}).codes == ["00300"]
    ambiguous = resolve("mercury", {"modality": "discrete"})
    assert ambiguous.status == "ambiguous" and len(ambiguous.candidates) == 5
    rows = ReferenceSearchTool(None).search("parameter_code", "mercury", modality="discrete")
    assert [row["resolved_value"] for row in rows] == ambiguous.codes
    assert all(row["clarification_needed"] for row in rows)


def test_sensor_vocabulary_scope():
    for modality in (None, "continuous"):
        assert resolve("water, temperatures", {"modality": modality}).codes == ["00010"]
        assert resolve("water level measurements", {"modality": modality}).codes == ["00065"]
        assert resolve("conductivity", {"modality": modality}).codes == ["00095"]
    for term in ("specific conductance", "conductivity"):
        result = resolve(term, {"modality": "discrete"})
        assert result.family == "electrical_conductivity" and len(result.codes) > 1


def test_measurement_words_across_resolution_steps():
    assert resolve("00665 records").codes == ["00665"]
    assert resolve("inorganic carbon samples").status == "unsupported"
    assert resolve("data observations results").status == "not_found"
    assert resolve("oxygen dissolved readings", {"modality": "continuous"}).codes == ["00300"]
    assert resolve("nitrate amount").family == "nitrate"


@pytest.mark.parametrize("phrase,term", [
    ("levels of soluble reactive phosphorus in water", "SRP"),
    ("total dissolved phosphorus in water", "TDP"),
    ("the nitrate and NO3", "nitrate"),
    ("all chlorophyll a observations", "chlorophyll a"),
    ("samples of filtered orthophosphate", "filtered orthophosphate"),
    ("observations of filtered orthophosphate as P", "filtered orthophosphate as P"),
])
def test_spotted_target_matches_standalone(phrase, term):
    context = {"modality": "discrete"}
    assert resolve(phrase, context) == resolve(term, context)


def test_distinct_overlapping_targets_are_not_merged():
    result = resolve("total phosphorus and phosphorus", {"modality": "discrete"})
    assert result.status == "ambiguous"
    assert [c["target"] for c in result.candidates] == [{"code": "00665"}, {"family": "phosphorus"}]
    rows = ReferenceSearchTool(None).search("parameter_code", "phosphorus including orthophosphate")
    assert [row["target"] for row in rows] == [
        {"family": "phosphorus"}, {"forms": ["00671", "00660", "70507", "00650"]}]
    assert all("resolved_value" not in row for row in rows)


def test_phrase_scope_and_catalog_fallback():
    assert resolve("levels of conductivity", {"modality": "discrete"}).family == "electrical_conductivity"
    assert resolve("levels of conductivity", {"modality": "continuous"}).codes == ["00095"]
    assert resolve("levels of water level and stage").codes == ["00065"]
    assert resolve("the mercury in water") == resolve("mercury water")
    assert resolve("the and for").status == "not_found"


@pytest.mark.parametrize("modality", [None, "discrete", "continuous"])
def test_temperature_modality_and_air_qualifier(modality):
    for term in ("water temperature", "temperature", "temp", "stream temperature"):
        result = resolve(term, {"modality": modality})
        assert result.status == "resolved" and result.codes == ["00010"]
    for term in ("air temperature", "daily mean air temp readings"):
        assert "00010" not in resolve(term, {"modality": modality}).codes


def test_shared_sensor_fillers():
    from water_agent.metadata.station_series import match_station_series

    term = "daily mean max min maximum minimum continuous sensor dissolved oxygen readings values data"
    assert resolve(term, {"modality": "continuous"}).codes == ["00300"]
    series = [{"parameter_code": "00300", "parameter_name": "DO",
               "parameter_description": "Dissolved oxygen, water"}]
    assert match_station_series(term, series).status == "matched"

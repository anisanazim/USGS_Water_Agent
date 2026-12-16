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
    ranked = resolve("temperature", {"modality": "continuous"})
    assert ranked.status == "resolved" and ranked.codes == ["00010"]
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

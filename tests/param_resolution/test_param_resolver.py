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
    ("water, temperatures", "resolved", ["00010"]),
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

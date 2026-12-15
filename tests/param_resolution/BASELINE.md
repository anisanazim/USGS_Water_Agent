# Parameter resolution baseline

Measured before production changes. Continuous results use the first ranked
ReferenceSearchTool.search result, not any matching candidate buried in the list.
Discrete results use resolve_discrete_parameter unchanged. All inputs and metadata
are local; no network is required. Pending proposals are not scored.

| Category | Before (national only) | After (station matching) |
| --- | ---: | ---: |
| Continuous, no station | 11/14 (78.57%) | 11/14 (78.57%) |
| Discrete | 8/9 (88.89%) | 8/9 (88.89%) |
| Unknown | 1/1 (100%) | 1/1 (100%) |
| Station | skipped (no station context support) | 11/11 (100%) |
| Overall | 20/24 (83.33%) | 31/35 (88.57%) |

The common 24-case subset remains 83.33%; the aggregate increase reflects eleven
newly supported station cases, not improvement to the unchanged national resolver.
The four failures below remain intentionally unchanged.

## Station evaluation scope

The station adapter exercises the pure matcher over all fixture series. Ten cases use
the complete 14-series response for USGS-0423205010. One uses a synthetic
Daily dissolved oxygen series (00300) to verify that "dissolved oxygen
concentrations" matches only when the station advertises it. The golden
cases check matching across all periods. Handler tests verify that streamflow
uses the real Daily discharge series (00060, mean 00003) and that gage height
(00065, Water Year and Points only) produces no daily fetch or artifact.
The original 32 golden expectations are unchanged. The description resolves
"specific conductance" and "conductivity" to 00095, while "water" matches
both 00010 and 00095. Handler tests verify that a planner code is used only
when words find no match and that code has a Daily series at the station.

Metadata failure/timeout intentionally preserves old behavior, including the
temperature-to-conductance defect in that fallback only. Successful station
matching bypasses discrete resolution, including planner-resolved conductance
codes when the semantic user term is temperature.

## Offline verification

Before: 307 tests passed (306 existing plus the golden threshold test).
After: 345 tests passed, including 38 parameter-resolution tests.
External socket connections were blocked during both full runs; Windows asyncio's
internal loopback socket pair was allowed. New tests additionally block DNS and
external sockets. No upstream or LLM calls were made.

Full offline selection (using the repository Python environment):

```text
pytest tests -q -p no:deepeval --ignore=tests/test_e2e_queries.py --ignore=tests/smoke --ignore=tests/eval/test_planner.py --ignore=tests/eval/test_response.py --ignore=tests/eval/test_benchmark_scorecard.py
```

Excluded suites require live USGS/LLM services. Offline eval routing and all
regression tests are included. Two existing temporal test setups now explicitly
mock metadata; their original daily-fetch and temporal assertions are unchanged.
One full run hit an existing flaky count assertion because a random artifact UUID
contained `777`; the unchanged test and full suite passed on rerun (333 passed).

## Files changed on this branch

- [Golden cases](golden.json), [pending proposals](golden_pending_review.json),
  [station fixture](fixtures/USGS-0423205010_time_series.json)
- [Evaluator and adapters](run_eval.py), [threshold](threshold.json),
  [golden test](test_golden.py), [network guard](conftest.py),
  [matcher and handler tests](test_station_series.py), this report
- [Pure station matcher](../../src/water_agent/metadata/station_series.py)
- [Observation handler](../../src/water_agent/handlers/observation.py)
- [Metadata projection](../../src/usgs_water_data.py)
- [Existing temporal test setup](../test_daily_temporal.py)

## Failures

| Term | Expected | Got |
| --- | --- | --- |
| water temperature (continuous) | resolved 00010 | resolved 72442 |
| temperature water (continuous) | resolved 00010 | not_found |
| water temp (continuous) | resolved 00010 | resolved 72442 |
| temperature (discrete) | resolved 00010 or ambiguous, no conductance codes | resolved electrical_conductivity: 00095, 90095, 00094, 00402, 99982 |

The temperature safety case is represented with status ambiguous and acceptable
code 00010; the evaluator implements the explicitly permitted resolved-or-ambiguous
alternative and rejects every forbidden code even in ambiguous candidates.

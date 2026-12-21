# Parameter resolution evaluation

## Shared fillers and water temperature

| Category | Before (26b9321) | After |
| --- | ---: | ---: |
| Continuous | 18/19 (94.74%) | 19/19 (100%) |
| Discrete | 16/18 (88.89%) | 18/18 (100%) |
| Unknown | 1/1 (100%) | 1/1 (100%) |
| Station | 11/11 (100%) | 11/11 (100%) |
| Reworded | 12/12 (100%) | 12/12 (100%) |
| Phrasing | 8/8 (100%) | 8/8 (100%) |
| Overall | 66/69 (95.65%) | 69/69 (100%) |

Both columns use the stricter case-23 (discrete temperature must resolve to
00010) and three additional cases. Previously, discrete "water temperature"
and "temperature" were ambiguous and "daily mean dissolved oxygen sensor
values" was not found. "Air temperature" excludes 00010 without prescribing
another code. The threshold remains 100%. All 381 offline tests passed.

## Known terms inside phrases

| Category | Before (fcdb2ab) | After |
| --- | ---: | ---: |
| Continuous | 18/18 (100%) | 18/18 (100%) |
| Discrete | 16/16 (100%) | 16/16 (100%) |
| Unknown | 1/1 (100%) | 1/1 (100%) |
| Station | 11/11 (100%) | 11/11 (100%) |
| Reworded | 12/12 (100%) | 12/12 (100%) |
| Phrasing | 0/8 (0%) | 8/8 (100%) |
| Overall | 58/66 (87.88%) | 66/66 (100%) |

Before spotting, "concentrations of nitrate" and "nitrate in water" were
ambiguous and the other six phrases returned no match. The mixed phosphorus
case requires exactly two targets: the phosphorus family and the four
orthophosphate forms as one group. All prior cases still pass.

## Measurement words and modality scope

| Category | Before (078316c) | After |
| --- | ---: | ---: |
| Continuous | 18/18 (100%) | 18/18 (100%) |
| Discrete | 16/16 (100%) | 16/16 (100%) |
| Unknown | 1/1 (100%) | 1/1 (100%) |
| Station | 11/11 (100%) | 11/11 (100%) |
| Reworded | 0/12 (0%) | 12/12 (100%) |
| Overall | 46/58 (79.31%) | 58/58 (100%) |

Both columns use the expanded set and require family results to include the
full family code list. Before the fix, ten measurement-word queries returned
not_found. Discrete "specific conductance" and "conductivity" returned only
00095 rather than the electrical_conductivity family. No failures remain.
The threshold stays at 100%. The full offline suite passed (369 tests).

## Original resolver evaluation

The previous set scored 31/35 (88.57%). The expanded set corrects case-17,
adds seven discrete cases, and promotes four reviewed continuous cases.
DOC and TOC were subsequently approved as cases 70 and 71. A single resolution must return
exactly the expected code; choose requires the full set of forms.

| Category | Expanded baseline | Resolver |
| --- | ---: | ---: |
| Continuous | 11/18 (61.11%) | 18/18 (100%) |
| Discrete | 7/16 (43.75%) | 16/16 (100%) |
| Unknown | 1/1 (100%) | 1/1 (100%) |
| Station | 11/11 (100%) | 11/11 (100%) |
| Overall | 30/46 (65.22%) | 46/46 (100%) |

The resolver has no golden failures. A one-point margin separates the daily
temperature, oxygen and pH leaders while preserving ties as ambiguous.
The characteristics CSV has no counts; the popularity prior uses verified NC
family counts. The Daily registry references the whole national catalog, so the
daily boost uses sensor vocabulary codes and mixed-family primary codes.

## Baseline failures (16)

- Continuous: water temperature and water temp returned 72442. Temperature
  water, temp water, water temperatures, discharges and height gauge were not found.
- Discrete: temperature returned electrical conductivity. Total phosphorus, TP,
  total dissolved phosphorus, SRP, soluble reactive phosphorus and orthophosphate
  returned the entire phosphorus family. TDP and filtered orthophosphate were not found.

Station cases use the complete USGS-0423205010 response and one synthetic
dissolved oxygen fixture. The station matcher runs before national search.

## Offline verification

Run with the repository environment and src on PYTHONPATH:

```text
python tests/param_resolution/run_eval.py
pytest tests -q -p no:deepeval --ignore=tests/test_e2e_queries.py --ignore=tests/smoke --ignore=tests/eval/test_planner.py --ignore=tests/eval/test_response.py --ignore=tests/eval/test_benchmark_scorecard.py
```

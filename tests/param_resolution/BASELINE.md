# Parameter resolution evaluation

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
DOC and TOC remain pending and are not scored. A single resolution must return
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

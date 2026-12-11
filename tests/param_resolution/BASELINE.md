# Parameter resolution baseline

Measured before production changes. Continuous results use the first ranked
ReferenceSearchTool.search result, not any matching candidate buried in the list.
Discrete results use resolve_discrete_parameter unchanged. All inputs and metadata
are local; no network is required. Pending proposals are not scored.

| Category | Before |
| --- | ---: |
| Continuous, no station | 11/14 (78.57%) |
| Discrete | 8/9 (88.89%) |
| Unknown | 1/1 (100%) |
| Station | skipped (no station context support) |
| Overall | 20/24 (83.33%) |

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

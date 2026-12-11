# Latency cohorts and path interpretation

Use the Azure MCP Monitor tool descriptions for command arguments and query construction. This
reference keeps only latency-specific measurement choices and interpretation.

## Trace-level duration selectors

For a selected service, use these selectors only when the observed distribution supports a
defensible boundary. They measure whole traces containing the selected service span, not just
the matching spans.

```kql
Traces | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
Traces | where duration_nano > 1000000000 | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
Traces | where duration_nano < 1000000001 | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
```

The first query measures the scoped distribution; the latter two split traces above and at or
below the one-second example boundary. Replace the service and boundary with the selected scope
and the cohort boundary chosen from its evidence. For span-level questions, use matching-span
duration observations instead.

## Path evidence

If neither cohort contains the candidate path, retry once with the slow leaf's immediate parent
as the outer path candidate.

When critical-path analysis is unavailable, raw parent/child inspection supports only the
observed trace-local chain, not a cohort bottleneck. Separate critical-path analyses are not a
compare-analysis result. Parallel durations or extra spans alone do not prove an end-to-end
slowdown.

## Path labels

| Label | Rule |
|---|---|
| NEW in slow | Materially more prevalent in the slow cohort than baseline, accounting for cohort size and sampling |
| GONE in slow | Materially less prevalent in the slow cohort than baseline, accounting for cohort size and sampling |
| REPEATS | Repeated occurrences are meaningfully more common in slow traces; repetition alone is not retry evidence |
| SLOWER | The span's latency distribution is meaningfully slower in the slow cohort than baseline |

Use actual disjoint cohort counts. Rank supported path changes by estimated latency impact and
evidence quality without a fixed count of findings. A difference is association, not proof of
cause. If no material path change is supported, say so and retain the example-trace evidence.

If the measured anchor is too small to plausibly account for the reported delay, move it to the
nearest relevant span in the user's scope and state which span is now measured. Do not attribute
the enclosing delay to it without evidence.

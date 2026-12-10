# Agent behavior regression: details

Read only the section the main skill points to.

## Cache

- Keys vary by producer, for example `gen_ai.usage.cached_tokens`, `cached_input_tokens`,
  `cache_read.input_tokens`; `cache_creation.input_tokens` is a separate write metric.
- Use one key per producer and check that aliases agree. Never sum aliases or add cache to
  input/output totals. Report the sum and nonzero spans; say "unrecorded" only when no span has
  a key.
- A span counts as nonzero once if any cache key is nonzero. Many zeros do not mean absence.
- Input includes cached tokens where the provider defines it so. If cache exceeds input on any
  span, report the subset relation as unverified.

## Reduction

- Per unit compute: total tokens, mean, nearest-rank p50/p95, inference spans, tool spans by
  tool, model mix, and error-bearing units (each counted once).
- Strata: compare the same agent across cohorts. A pooled p50 across different agent mixes is
  confounded.
- Decomposition: `delta = sum(after tokens)/N_after - sum(before tokens)/N_before`, where
  `N` is that cohort's unit count. Split each sum into matched and cohort-only operations.
  If unmatched inference tokens are estimated from that agent's mean, say so.
- Missing parents mean a workflow claim is not possible. Repeated tool spans are repetition
  candidates, not retries, until retry attributes or an ordered error sequence confirm them.

## Structural

- Use the shared contract for evidence integrity; Azure MCP tool descriptions are authoritative
  for query construction.
- Check parent IDs and timestamps on one example trace per side before claiming a direct call or
  order.
- If ancestry returns zero while parent links exist, run one same-scope co-occurrence control.
  If the control reads data but ancestry still returns nothing, report it as a query-engine
  limitation and stop retrying query variants.

## Latency

- Use `monitor traces query analyze-critical-path` for a cohort when available.
  Compare-critical-path is pending release; do not invoke preview/unmerged commands or claim a
  cross-cohort delta. Separate per-cohort analyses are not a comparison. Raw parent/child
  inspection can support structural observations but is not a critical-path substitute or
  end-to-end delta.
- Parallel durations or extra spans alone do not prove an end-to-end slowdown.

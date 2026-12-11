---
name: investigate-changes
description: Compare Azure Monitor Trace Store traces before and after a deployment or week over week. Measure changes in volume, errors, latency, work and paths, then investigate mechanisms across downstream and parallel branches. Use for deployment comparisons and post-mortems.
---

# Investigate changes

Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first trace query;
reuse it throughout. Read only the needed section of
[comparison queries](references/query-patterns.md).

## 1. Choose comparison defaults

- Without a supplied `P`, use `Traces` grouped by stored root name.
- Weekly default: the last completed UTC hour vs
  the same hour seven days earlier, labelled a matched-hour sample. Since-deploy: equal
  before/after durations, shortened together if needed.
- Longer periods need matching daily slices; apply the shared slice aggregation rules.

## 2. Measure complete, comparable evidence

- Pair volume, `success_rate < 100`, p50/p95/p99 duration and `sum(span_count)` per window.
  For same-population before/after statistics, use `monitor traces query compare-statistics` with matching summarize
  aliases/grouping and the flat inputs described in the shared reference. Paired `monitor traces query run`
  calls are useful for raw-row inspection or statistics outside that comparison; label results
  accurately, and label incomplete results as observed samples, not full populations. Never
  assign windows by arrival.
  For a service-scoped raw-row comparison, use the selector in
  [Service-scoped raw-row pairs](references/query-patterns.md#service-scoped-raw-row-pairs).
- Apply the shared counting and coverage rules before deltas. An empty cohort gets one same-`P`
  coverage probe, then load and run `investigate-traces` with the populated window and preserved scope.
  Do not claim an outage from the empty cohort.
- Relative change from paired values; percentage points (pp) from paired rates and shares;
  excess flags = `after_flags - before_rate * after_rows`.

## 3. Rank material changes, not noise

- Ask for a customer-defined materiality threshold or SLO when available. Otherwise rank changes
  by observed magnitude and likely impact, accounting for cohort size, sampling, coverage and
  workload mix. Do not apply a universal minimum count, percentage change or latency delta.
  If the user needs a pass/fail materiality judgment but has provided no criterion, ask for one;
  otherwise report observations and qualify weak or sparse evidence rather than calling it a
  confirmed regression.
- Rank excess flags, then latency, then volume or mix. Give before/after values, relative
  percent, and pp for rates and shares. New scenario roots are not comparable regressions.
- For attribute distributions across the same before/after populations, use `monitor traces query compare-attributes`
  (after as current, before as compare). Reconcile its cohort totals with the paired
  `sum(span_count)`; if they disagree, use the paired distributions instead. Compare GenAI
  usage and tool units across the same cohorts, separating model or workload mix from
  per-inference change.
## 4. Test paths and the leading hypothesis

- Within `P`, sample span vocabulary, then pair forward and reverse ancestry and shared-ancestor
  counts. For repetition, require distinct `(trace_id, span.span_id)` pairs from projected spans;
  raw rows or locally grouped counts are not specialized compare or path analysis.
- Reserve a discriminating confirmation: compare affected-path vs all-affected fractions, or
  test a disjoint workload partition against the pool delta. For latency, floor the before p95
  to integer ns before applying the shared cutoff rule. Revise disproved hypotheses.
## 5. Dig below the implicated operation

- A long wrapper locates elapsed time, not its cause. Inspect bounded before and after
  example traces across downstream services and parallel branches. For a before/after critical
  path comparison, use `monitor traces query compare-critical-path` with the matching population and both windows. For
  one-cohort analysis, use `monitor traces query analyze-critical-path`; if only that tool is exposed, run it
  separately on bounded explicit IDs for both windows and label the results as two analyses, not
  a comparison. If neither is exposed, continue supported paired statistics and example-trace
  inspection; do not infer critical-path time or an equivalent comparison from them. State which
  analysis was unavailable.
- Assemble exact IDs before comparing counts; otherwise label each as observed or lower bound.
  Incomplete example traces cannot support exact workload ratios.
- When children account for the delay, descend again without being asked. Inspect leaf attributes,
  errors, events and links before declaring a boundary. An open span proves neither CPU nor I/O.
- Keep trace/span IDs in private evidence. In the answer, use observed example/root-operation
  labels and MCP-returned links only when available; include verified parent/child relations,
  operation, service and timing, and state what was checked, missing or inaccessible.

## 6. Continue without restarting

For unresolved latency, error or token findings, run `investigate-latency`,
`investigate-errors` or `investigate-gen-ai-traces` now. Carry paired results, frozen windows,
example traces, the path hypothesis and the caller cap (or `unspecified`). Reuse completed
queries; never reset spent calls.

## 7. Return one crisp, checkable answer

Use the shared answer contract, with a concise before/after table for the comparison. Test
workload and instrumentation confounding before attributing a regression or extra work. Name the
skills executed. If blocked or out of budget, name the installed skill that can advance the
investigation, or the exact blocker. Do not stop at a diff.

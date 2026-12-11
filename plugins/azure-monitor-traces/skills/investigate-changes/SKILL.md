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
  For a service-scoped population, the raw trace-row selector can be:

  ```kql
  Traces | project trace_id, duration_nano, success_rate, span_count $$ <<Traces | where ['span.service.name'] == 'checkout'>>
  ```

  Adapt this selector for the requested service and preserve every trace and span predicate in
  `P`; reuse the resulting selector for both explicit windows. These are whole-trace measurements
  for traces containing a matching service span, not service-span duration or work alone.
- Apply the shared counting and coverage rules before deltas. An empty cohort gets one same-`P`
  coverage probe, then load and run `investigate-traces` with the populated window and preserved scope.
  If unavailable, report the missing skill. Do not claim an outage from the empty cohort.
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
- If `monitor traces query compare-statistics` is
  unavailable, paired `monitor traces query run` can still provide supported statistics. If
  `monitor traces query compare-attributes` is unavailable, continue with paired statistics and known GenAI usage
  checks; report attribute-shift analysis as unavailable rather than describing paired query
  results as compare-attributes analysis.

## 4. Test paths and the leading hypothesis

- Within `P`, sample span vocabulary, then pair forward and reverse ancestry, repetition and
  shared-ancestor counts. Raw rows or locally grouped counts are not specialized compare or
  path analysis.
- Reserve a discriminating confirmation: compare affected-path vs all-affected fractions, or
  test a disjoint workload partition against the pool delta. For latency, floor the before p95
  to integer ns before applying the shared cutoff rule. Revise disproved hypotheses.
- Working estimate: about 13 base and 16 path trace commands, including failures and resumes.
  These are estimates, not caller caps. At an estimate, stop new hypotheses and finish pending
  operations; never drop pages.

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
- Give trace and span IDs, actual parent/child relations, operation, service and timing; state
  exactly what was checked, missing or inaccessible.

## 6. Continue without restarting

For unresolved latency, error or token findings, run `investigate-latency`,
`investigate-errors` or `investigate-gen-ai-traces` now. Carry paired results, frozen windows,
example traces, the path hypothesis and the caller cap (or `unspecified`). Continuation estimate:
about 26 trace commands, not a whole-chain ceiling. Reuse completed queries; never reset spent
calls.

## 7. Return one crisp, checkable answer

Start with a short executive summary, then a before/after table of at most 3 rows, concrete
operation and linked examples labeled by observed root-span name (or `Example trace` if unavailable),
never raw trace IDs, and the exact windows and scope. Keep detailed calculations internal. Test
workload and instrumentation confounding before attributing a regression or extra work. Name the
skills executed. If blocked or out of budget, name the installed skill that can advance the
investigation, or the exact blocker. Do not stop at a diff.

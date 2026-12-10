---
name: investigate-changes
description: Compare Azure Monitor Trace Store traces before and after a deployment, or week over week. Quantifies material changes in volume, error indicators, latency, span work, distributions and paths with paired measurements, then investigates the mechanism of each change, including downstream services and parallel branches. Use for "what changed since the deploy", "is this week worse than last week", or post-mortems.
---

# Investigate changes

Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first trace query;
reuse it throughout. Read only the needed section of
[comparison queries](references/query-patterns.md).

## 1. Freeze workspace, windows and population

- Default `P`: `Traces`, grouped by stored root name. A narrower supplied predicate stays
  unchanged. `root_span_name` is a grouping label, not a guarantee that every requested
  operation is a root.
- Explicit UTC windows. Weekly default: the last completed UTC hour vs
  the same hour seven days earlier, labelled a matched-hour sample. Since-deploy: equal
  before/after durations, shortened together if needed.
- Longer periods need matching daily slices; apply the shared slice aggregation rules.

## 2. Measure complete, comparable evidence

- Pair volume, `success_rate < 100`, p50/p95/p99 duration and `sum(span_count)` per window.
  `analyze-compare-statistics` is pending release; do not invoke a preview/unmerged command.
  Run paired `query run` calls for that scope and those windows, returning raw rows for local
  statistics; label these as paired query results, not compare-statistics analysis. Never assign
  windows by arrival.
  For a service-scoped population, the raw trace-row selector can be:

  ```kql
  Traces | project trace_id, duration_nano, success_rate, span_count $$ <<Traces | where ['span.service.name'] == 'checkout'>>
  ```

  Replace `checkout` with the requested service, preserve every trace and span predicate in `P`,
  and reuse the selector for both explicit windows.
  These are whole-trace measurements for traces containing a matching service span, not
  service-span duration or work alone.
- Apply the shared counting and coverage rules before deltas. An empty cohort gets one same-`P`
  coverage probe, then run `investigate-traces` with the populated window and preserved scope; if
  unavailable, report the missing skill. Do not claim an outage from the empty cohort.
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
  percent, and pp for rates and shares. A zero baseline means new or not observed, not
  infinity. New scenario roots are not comparable regressions.
- `analyze-compare-attributes` is pending release; do not invoke a preview/unmerged command.
  Continue with paired statistics and GenAI usage and tool-unit checks across the same cohorts,
  separating model or workload mix from per-inference change, but report attribute-shift
  analysis as unavailable rather than describing those checks as compare-attributes analysis.
- Do not invoke compare-statistics, compare-attributes, or compare-critical-path until the
  corresponding command is included in a released package. Paired query results and separate
  critical-path analyses remain useful but are not compare-analysis results.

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
  example traces across downstream services and parallel branches. When exposed,
  `analyze-compare-critical-path` is pending release; do not invoke a preview/unmerged command.
  If `analyze-critical-path` is available, run
  it separately for both windows with matched settings and label the result as two analyses,
  not a compare-analysis result. If neither is exposed, continue supported paired statistics
  and example-trace inspection; do not infer critical-path time or an equivalent comparison
  from them. State which analysis was unavailable.
- Assemble exact IDs before comparing counts; otherwise label each as observed or lower bound.
  Incomplete example traces cannot support exact workload ratios.
- Union overlapping intervals; never sum nested or parallel durations as wall time. When
  children account for the delay, descend again without being asked. Inspect leaf attributes,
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

Bottom line, a before/after table of at most 3 rows, concrete operation and ID evidence, and the
exact windows and scope. Keep detailed calculations internal. Test workload and instrumentation
confounding before attributing a regression or extra work. Name the skills executed. If blocked
or out of budget, name the installed skill that can advance the investigation, or the exact
blocker. Do not stop at a diff.

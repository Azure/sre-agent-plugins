# Query evidence integrity

Use the available Azure MCP Monitor tool descriptions for command selection details, parameters,
query construction, limits and continuation. This reference covers only shared measurement and
data-integrity rules.

- Same-span conditions use chained `where` clauses. `$$` in a membership block does not guarantee
  distinct span occurrences; identical predicates can be satisfied by one span. For repetition,
  require distinct `(trace_id, span.span_id)` pairs from projected spans. Trace projections belong
  at the top level, with `--include-spans true` for spans.
- Resume pending query and analysis calls, including independent comparisons, using
  the same operation ID and required scope parameters. Preserve all pages, including when a
  final page is empty.
- Current `monitor traces query analyze-critical-path` takes explicit `--trace-ids` and a window. Use at most 1,000
  distinct IDs; disclose samples and never treat incomplete discovery as a full cohort.
- To compare populations, use `monitor traces query compare-statistics` for numeric summaries,
  `monitor traces query compare-attributes` for attribute shifts, or
  `monitor traces query compare-critical-path` for frozen trace-ID cohorts. Use
  `monitor traces query analyze-top-attributes` only when comparing a selected subset with its
  complement in one scope; it is not a general substitute for a before/after comparison.
  For statistics and attributes, set current/after with `--query`, `--start-time`, `--end-time`
  and baseline/before with `--compare-query`, `--compare-start-time`, `--compare-end-time`.
  Keep both windows, workspace and `P`/`Q` aligned. Use matching aliases/grouping for statistics
  and population filters for attributes. For critical-path comparisons, discover IDs with
  `monitor traces query run`, then pass frozen sets through `--trace-ids` and
  `--compare-trace-ids` with both windows; limit each side to 1,000 distinct IDs and report
  incomplete discovery as a sample, not a full cohort.
- `monitor traces portal explorer get` takes the workspace ARM `--resource-id` and frozen
  investigation bounds as UTC `--start-time` and `--end-time`. Translate representable population
  filters into JSON `--filters`; keep same-span conditions in one `spanGroups[].filters`
  group. For Error spans use `{"field":"status.code","values":["Error"]}` in that group.
- `monitor traces portal details get` takes the workspace ARM `--resource-id`, selected
  `--trace-id` and actual trace start as UTC `--start-time`. Never replace the actual trace start
  with investigation bounds. Optional `--event-id` is a telemetry event ID, not a span ID.
  Include the returned `url` and any `scopeNotice`; disclose broader or unverified UI scope
  when a predicate cannot be represented.
- For span-level conclusions, inspect all available fragments for each selected trace rather than
  filtering away parent or root spans. Null aggregates do not prove absence.
- Do not average slice percentiles or sum overlapping root-label groups. Add time-slice counts
  only when trace membership is known to be disjoint; otherwise deduplicate the union of trace IDs
  or report overlapping record counts.

# Query evidence integrity

Use the available Azure MCP Monitor tool descriptions for command selection details, parameters,
query construction, limits and continuation. This reference covers only shared measurement and
data-integrity rules.

- Same-span conditions use chained `where` clauses; `$$` inside a membership block means
  different spans. Trace projections belong at the top level, with `--include-spans true` for spans.
- Resume pending query and analysis calls, including independent comparisons, using
  the same operation ID and required scope parameters. Preserve all pages, including when a
  final page is empty.
- Current `monitor traces query analyze-critical-path` takes explicit `--trace-ids` and a window. Use at most 1,000
  distinct IDs; disclose samples and never treat incomplete discovery as a full cohort.
- Use a compare command only when the connected server lists it. Comparison tools expose backend `compareTo` through flat MCP arguments, not a nested object.
  Choose them by the question: `monitor traces query compare-statistics` and `monitor traces query compare-attributes` compare explicit
  current/baseline populations or windows; `monitor traces query compare-critical-path` compares frozen ID sets.
  `monitor traces query analyze-top-attributes` instead compares a selected subset with its complement in one scope. Use
  whichever operation matches the intended populations; neither is a general fallback for the
  other. For statistics/attributes, current/after uses `--query`, `--start-time`, `--end-time`;
  baseline/before uses `--compare-query`, `--compare-start-time`, `--compare-end-time`. Keep both windows
  explicit and the same workspace and `P`/`Q`. Statistics use matching aliases/grouping;
  attributes use population filters. Comparison CPA requires `--trace-ids`/`--compare-trace-ids`, not
  query filters: discover IDs with `monitor traces query run`, then reuse the frozen sets and both windows,
  at most 1,000 distinct IDs per side. Incomplete discovery remains a sample, not a full cohort.
- Check that each Portal link command is exposed before invoking it.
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

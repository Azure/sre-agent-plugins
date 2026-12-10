# Query evidence integrity

Use the available Azure MCP Monitor tool descriptions for command selection details, parameters,
query construction, limits and continuation. This reference covers only shared measurement and
data-integrity rules.

- Resume pending queries with `monitor traces query resume` and the same operation ID and scope
  options. Keep every page, including when a final page is empty.
- Span aggregation may count all spans of matching traces, so a status-filtered trace selector is
  not an error-span count. Critical-path bucket percentiles are not whole-trace percentiles and
  bucket counts can overlap; rollups are subtotals, not one row per trace. These come from the
  shared trace backend contract; Azure tool descriptions do not restate them, so verify against
  returned rows before relying on them.
- Preserve all observations returned for a measurement. Do not discard partial results; report
  their coverage boundary.
- For span-level conclusions, inspect all available fragments for each selected trace rather than
  filtering away parent or root spans. Deduplicate by `(trace_id, span_id)` while retaining
  conflicting observations.
- Treat truncation, partial results and row caps as incomplete coverage. Report observed counts as
  samples or lower bounds when appropriate. Null aggregates do not prove absence.
- Do not average slice percentiles or sum overlapping root-label groups. Add time-slice counts
  only when trace membership is known to be disjoint; otherwise deduplicate the union of trace IDs
  or report overlapping record counts.
- Keep population and time-window choices consistent across comparisons. If a query shape or
  backend behavior is not established by its tool description, validate it against a known trace
  before relying on it.

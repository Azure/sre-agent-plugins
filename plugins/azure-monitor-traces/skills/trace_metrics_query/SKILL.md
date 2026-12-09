---
name: trace_metrics_query
description: Request, error and duration (RED) queries for Azure Monitor Workspace trace-derived metrics (trace.requests, trace.errors, trace.duration) - request rate, error percentage, p50/p99 by service and operation, raw error deltas - plus the matching Trace Store queries to find contributing traces. Use for RED or trend questions, "are there errors", or reconciling a dashboard with traces.
---

# Trace metrics queries

When using Trace Store for trace samples or contributors, load [trace_investigation](../trace_investigation/SKILL.md) once and apply its shared scope, unit and coverage rules. Use the Azure MCP tool descriptions for command mechanics and query construction. This contract does not apply to a PromQL-only request. Run only the matching metric or trace query; do not dispatch a root-cause workflow unless the user asks for diagnosis.

For PromQL, use the Azure MCP `dashboards` namespace and discover the schema for
`amgmcp_prometheus_query` before calling it. `monitor metrics query` covers Azure resource
metrics, not these. If the dashboards tool or its required authentication is unavailable,
say so; label any trace-query results as samples rather than metric totals.

The dashboards endpoint requires an Entra user with a workspace data role such as Monitoring
Data Reader; managed identities and service principals are not supported. Whether SRE Agent
exposes and authenticates the dashboards namespace is unverified.

The mapping between a Trace Store workspace identifier and a Prometheus workspace or data source
UID is unverified. Discover or obtain the correct Prometheus workspace independently; do not
derive a UID or assume the identifiers are interchangeable.

## PromQL

`F` = `"service.name"=~"<service>","trace.operation.name"=~"<operation>"` (`.*` for all).
Discover label names first; newer workspaces use `trace.service.name` and `trace.name`. `W` =
window (for example `1h`). Evaluate at a fixed UTC time.

| Question | Query |
|---|---|
| Requests per operation | `sum by ("service.name","trace.operation.name") (sum_over_time({"trace.requests",F}[W]))` |
| Request rate (/s) | `sum(sum_over_time({"trace.requests",F}[W])) / <W seconds>` |
| Errors per operation | `sum by ("service.name","trace.operation.name") (sum_over_time({"trace.errors",F}[W]))` |
| Error % per operation | `100 * sum by ("service.name","trace.operation.name") (sum_over_time({"trace.errors",F}[W])) / clamp_min(sum by ("service.name","trace.operation.name") (sum_over_time({"trace.requests",F}[W])), 1)` |
| Overall error % | `100 * sum(sum_over_time({"trace.errors",F}[W])) / clamp_min(sum(sum_over_time({"trace.requests",F}[W])), 1)` |
| p50 / p99 ms | `1000 * histogram_quantile(0.99, sum by ("service.name","trace.operation.name") (sum_over_time({"trace.duration",F}[W])))` |
| Fraction under X s | `histogram_fraction(0, X, sum_over_time({"trace.duration",F}[W]))` |
| Raw error deltas | `{"trace.errors","trace.status"="error",F}[W]` (aggregated per export interval, not individual events) |
| Histogram count / sum | `histogram_count(sum_over_time({"trace.duration",F}[W]))` / `histogram_sum(sum_over_time({"trace.duration",F}[W]))` |
| Raw duration exports | `{"trace.duration",F}[W]` (whole-trace durations in seconds; each value is an interval sum, not one trace) |
| Trend | the same expressions as a range query with `[W]` = the step |

Use `sum_over_time`, not `rate`/`increase`: these are delta metrics and `rate` returns 0.

## Trace Store contributors

Use `monitor traces query run` to inspect contributors in the same workspace and requested
population. Start the trace window earlier than the metric window: metric timestamps follow
processing and SDK collection, not trace event time. Apply the shared coverage rules. A
`root_span_name` is useful only when the requested operation is represented by a stored root;
otherwise use the observed span or service that matches the question. Metric label values may be
lowercased, so verify case against observed trace data. Keep trace samples distinct from metric
totals. Equal histogram sums do not establish duplicate traces. A dip and later burst alone do
not prove catch-up.

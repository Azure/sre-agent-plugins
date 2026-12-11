---
name: trace_metrics_query
description: Request, error and duration (RED) queries for Azure Monitor Workspace trace-derived metrics (trace.requests, trace.errors, trace.duration) - request rate, error percentage, p50/p99 by service and operation, raw error deltas - plus trace queries to find examples that explain metric patterns. Use for RED or trend questions, "are there errors", or reconciling a dashboard with traces.
---

# Trace metrics queries

When using traces to explain metric patterns, load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once and apply its shared scope, unit and coverage rules. Use the Azure MCP tool descriptions for command mechanics and query construction. This contract does not apply to a PromQL-only request. Run only the matching metric or trace query; do not dispatch a root-cause workflow unless the user asks for diagnosis.

## PromQL

Use Azure SRE Agent's `RunAzCliReadCommands` tool for the read-only `az rest` request below.
Attach this tool to the skill after importing the plugin; the plugin package does not grant CLI
access. The request uses the agent's identity, which needs access to the workspace
Prometheus query endpoint in `properties.metrics.prometheusQueryEndpoint`:

```text
az rest --method get --resource https://prometheus.monitor.azure.com --url "<workspace Prometheus query endpoint>/api/v1/<query|query_range|series|label/__name__/values>?..."
```

URL-encode query parameters. For example, a range request uses
`query=%7B__name__%3D%22trace.requests%22%2C%22trace.service.name%22%3D%22frontend%22%7D`
with `start`, `end` and `step`. Trace-derived metrics are stored in the same Azure Monitor
workspace where their traces are ingested
([documented here](https://learn.microsoft.com/en-us/azure/azure-monitor/app/trace-derived-metrics#what-trace-derived-metrics-are)).
Select that workspace and discover its actual Prometheus query endpoint from the workspace
Overview or `properties.metrics.prometheusQueryEndpoint`; do not infer the endpoint. Other SRE
Agent hosts' `az` tool and identity are also unverified. If access or the tool is unavailable,
state the limitation; trace samples are not metric totals.

- **Discover metrics and labels:** use `label/__name__/values` to discover the requested Rate,
  Errors, and Duration (RED) metric names (`trace.requests`, `trace.errors`, `trace.duration`).
  Query `/series` with one exact `__name__` matcher and explicit time bounds per metric to
  discover its candidate labels; do not assume RED metrics share labels. Name/label discovery
  does not establish that samples exist in the requested interval. Verify samples and timestamps
  with `/query_range` before making time-window availability claims.
- **Select metric names exactly:** use equality matchers such as `{__name__="trace.requests"}`;
  regex matchers on `__name__` are unsupported.
- **Respect case-insensitivity:** Azure Monitor managed Prometheus compares metric names, label
  names and label values without case sensitivity, but the casing stored and returned is
  unpredictable ([documentation](https://learn.microsoft.com/en-us/azure/azure-monitor/metrics/prometheus-api-promql#case-sensitivity)).
  Do not assume returned values are lowercase or use their casing as a canonical spelling.
- **Respect API limits:** the
  [Prometheus API](https://learn.microsoft.com/en-us/azure/azure-monitor/metrics/prometheus-api-promql)
  allows one `__name__` matcher per fetch, limits `/series` to 12 hours and `/query_range`
  to 32 days including range selectors. Keep requests within these limits; do not rely on an
  unverified server-side `/series` clamp.
- **Use documented access:** assign Monitoring Data Reader as specified by the docs and verify
  access at the target workspace scope. Do not infer the minimum required role from a successful
  request made under a broader or different assignment.
- **Check empty results:** if an instant query returns no samples, inspect an explicit
  `query_range` and its latest sample before concluding there is no data. An empty instant result
  alone does not establish a data gap or its cause.

The [trace-derived metrics documentation](https://learn.microsoft.com/en-us/azure/azure-monitor/app/trace-derived-metrics)
defines these metrics and shared dimensions:

| Metric | Type / unit | Dimensions | Meaning and derived measure |
|---|---|---|---|
| `trace.requests` | Delta counter | `trace.name` (root span name), `trace.service.name` (root span service), `trace.status` (`ok` or `error`) | Number of trace requests; derive request rate over time. |
| `trace.errors` | Delta counter | `trace.name` (root span name), `trace.service.name` (root span service), `trace.status` (`ok` or `error`) | Number of error traces; derive error percentage only against a compatible `trace.requests` population. |
| `trace.duration` | Exponential histogram, seconds | `trace.name` (root span name), `trace.service.name` (root span service), `trace.status` (`ok` or `error`) | End-to-end trace duration distribution; derive percentiles only when the returned histogram supports them. |

Use `/series` to verify which dimensions are present for each metric in the selected workspace
before grouping. Confirm compatible labels, time windows and populations before calculating rates
or percentages; if a prerequisite is unknown, report the missing evidence instead of inventing a
result.

## Find example traces

Correlate a metric series to trace samples as a population match, not a one-to-one mapping:

1. Record the metric name, exact returned label set, workspace and anomalous timestamps or range.
2. Run `monitor traces field list` for the selected workspace. The metrics publisher uses
   `root_span_name` and `root_span_service_name` for the documented `trace.name` and
   `trace.service.name` dimensions. Nonblank values map directly; missing or blank values become
   the metric value `unknown`, so do not equate that label with raw null/blank values. It derives
   `trace.status` from `root_span_status_code`: only OTel Error code `2` becomes `error`; Unset
   (`0`), OK (`1`), null and other codes become `ok`. Child-span errors alone do not mark a trace
   as `error`. Use `/series` to discover each metric's exact PromQL label keys because exporter
   normalization may change their spelling. Verify field availability, scope and type in the
   selected workspace; PromQL's returned label-value casing is not canonical.
   Each trace contributes one `trace.requests`; `trace.errors` counts only code `2`, and
   `trace.duration` covers earliest span start through latest span end, not just the root span;
   it uses `duration_nano` converted from nanoseconds to seconds.
3. Run `monitor traces query run` in the same workspace, filtering only on verified
   field/value mappings and a bounded time range. For root-level metrics, preserve trace context
   and root status in a bounded candidate projection without a server-side status predicate:

   ```kql
   Traces | where root_span_name == 'observed-operation' | project trace_id, root_span_name, root_span_service_name, root_span_status_code, duration_nano, span_count
   ```

   Replace `observed-operation` with the exact value and casing found in Trace Store; do not
   blindly use the metric label value for an exact string filter. Classify returned candidates
   locally: root status code `2` is `error`; all other and null codes are `ok`. Apply the shared
   completeness rules; partial candidates are samples, not full denominators. Set explicit UTC
   `--start-time` and `--end-time`. Metrics are 30-second delta points timestamped when the blob
   is processed; default blob rollover is up to 5 minutes or 10 MB, so widen the trace window to
   account for collection and processing lag.
4. Use matching traces as examples that explain the metric pattern. Note unmatched labels,
   population differences and trace coverage; do not treat trace sample counts as metric totals
   or claim an exact trace-to-point link unless the metric result provides one.

Apply the shared coverage rules. A `root_span_name` is useful only when the requested operation
is represented by a stored root; otherwise use the observed span or service that matches the
question. Use observed Trace Store values and casing for exact string filters; a zero match from
the metric label spelling alone does not establish absence.
Equal histogram sums do not establish duplicate traces. A dip and later burst alone do not prove
catch-up.

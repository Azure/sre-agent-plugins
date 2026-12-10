---
name: trace_metrics_query
description: Request, error and duration (RED) queries for Azure Monitor Workspace trace-derived metrics (trace.requests, trace.errors, trace.duration) - request rate, error percentage, p50/p99 by service and operation, raw error deltas - plus the matching Trace Store queries to find contributing traces. Use for RED or trend questions, "are there errors", or reconciling a dashboard with traces.
---

# Trace metrics queries

When using Trace Store for trace samples or contributors, load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once and apply its shared scope, unit and coverage rules. Use the Azure MCP tool descriptions for command mechanics and query construction. This contract does not apply to a PromQL-only request. Run only the matching metric or trace query; do not dispatch a root-cause workflow unless the user asks for diagnosis.

## PromQL

Use the agent's `az` tool and its identity with the workspace query endpoint, found in the
Azure Monitor workspace ARM property `properties.metrics.prometheusQueryEndpoint`:

```text
az rest --method get --resource https://prometheus.monitor.azure.com --url "<workspace Prometheus query endpoint>/api/v1/<query|query_range|series|label/__name__/values>?..."
```

URL-encode query parameters. For example, a range request uses
`query=%7B__name__%3D%22trace.requests%22%2C%22trace.service.name%22%3D%22frontend%22%7D`
with `start`, `end` and `step`. Choose the workspace independently: which workspace holds a
given Trace Store account's metrics is unverified. Other SRE Agent hosts' `az` tool and identity
are also unverified. If access or the tool is unavailable, state the limitation; trace samples
are not metric totals.

- **Observed, one agent/workspace:** `label/__name__/values` listed `trace.duration`,
  `trace.errors` and `trace.requests`. `/series` for `{__name__="trace.requests"}` returned
  `trace.service.name`, `trace.name`, `trace.status` (`ok`/`error`) and
  `microsoft.amwresourceid` labels; `query_range` for
  `{__name__="trace.requests","trace.service.name"="frontend"}` returned samples. Labels for
  `trace.errors` and `trace.duration` are unverified; discover them before grouping.
- **Observed:** dotted metric names use `{__name__="..."}`; `=~` on `__name__` was rejected
  with `Not implemented: Metric name only support equality(=) filter`.
- **Docs:** [Prometheus API](https://learn.microsoft.com/en-us/azure/azure-monitor/metrics/prometheus-api-promql)
  requires one `__name__` matcher per fetch, limits `/series` to 12 hours and `/query_range`
  to 32 days including range selectors. The `/series` 12-hour clamp has not been verified.
- **Access:** docs specify Monitoring Data Reader; Monitoring Reader on the workspace plus
  Reader on the resource group was enough on the one tested workspace (observed), not a
  general access rule.
- **Observed:** an empty instant result can reflect a newest sample outside the lookback window;
  one workspace had a roughly four-hour gap with unknown cause. Retry with `query_range` before
  concluding there is no data.

For RED questions, inspect the returned series and verify metric type, units, labels and
coverage before choosing calculations. Compute request rates from the verified request metric;
compute error percentages only with compatible error and request populations and denominators;
compute duration percentiles only when the duration metric supports them. If a prerequisite is
unknown, report the missing evidence rather than inventing a rate or percentile.

## Trace Store contributors

Use `monitor traces query run` to inspect contributors in the same workspace and requested
population. Start the trace window earlier than the metric window: metric timestamps follow
processing and SDK collection, not trace event time. Apply the shared coverage rules. A
`root_span_name` is useful only when the requested operation is represented by a stored root;
otherwise use the observed span or service that matches the question. Metric label values may be
lowercased, so verify case against observed trace data. Keep trace samples distinct from metric
totals. Equal histogram sums do not establish duplicate traces. A dip and later burst alone do
not prove catch-up.

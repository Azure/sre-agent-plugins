# Comparison queries

Read only the needed section. The shared contract owns population, counting, assembly and
coverage. Azure MCP Monitor tool descriptions are authoritative for query construction and
parameters. This reference keeps comparison-specific measurement and interpretation.

## Paired metrics

For the paired raw-row fallback, deduplicate by `trace_id` before counting and
keep the first paired percentile estimates as the comparison source. Choose grouping fields
that represent the user's population; `root_span_name` is not a universal operation label.

## Service-scoped raw-row pairs

For a service-scoped population, adapt this selector to the requested service:

```kql
Traces | project trace_id, duration_nano, success_rate, span_count $$ <<Traces | where ['span.service.name'] == 'checkout'>>
```

Preserve every trace and span predicate in `P`, then reuse the selector for both explicit
windows. This measures whole traces containing a matching service span, not service-span
duration or work alone.

## GenAI usage pairs

Pair per-inference input/output usage and classified tool counts from the producing inference
spans. Use matching verified trace or labelled-record denominators per window, and compare
model and workload mix alongside per-inference usage. Unknown ownership or coverage means usage
is unavailable in the inspected data, not absent from the workspace.

## Discriminating confirmation

For latency, floor the BEFORE root p95 to an integer ns cutoff and pair affected/all vs
affected/path counts. For flags use `success_rate < 100`. For volume or mix, partition rows and
duration tails to test whether a branch accounts for the pool delta or dilutes its tail. Reserve
four calls when both affected denominators still need queries; never repeat the same branch
count as confirmation.

Before a pair, reserve enough of the stage allowance and caller cap to finish both sides. If the
pair does not fit, submit neither and keep the untested hypothesis for continuation.

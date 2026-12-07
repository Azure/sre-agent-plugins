# Comparison queries

Read only the needed section. The shared contract owns population, counting, assembly and
coverage. Azure MCP Monitor tool descriptions are authoritative for query construction and
parameters. This reference keeps comparison-specific measurement and interpretation.

## Paired metrics

Compare-statistics is pending release; do not invoke preview/unmerged commands. Use matching
measurements and grouping keys for both cohorts and label sampled or incomplete results
accurately. Local MCP tests verify query forwarding, not backend aggregation or root-label
semantics.

If compare-statistics is unavailable, use paired `monitor traces query run` calls with identical
population and windows on each side. Return raw trace rows, then calculate counts, percentiles
and sums locally. Choose grouping fields that represent the user's population;
`root_span_name` is not a universal operation label. This fallback does not reproduce
compare-statistics analysis semantics. Deduplicate by `trace_id` before counting and keep the
first paired percentile estimates as the comparison source.

## Time-separated distributions

Compare-attributes is pending release; do not invoke preview/unmerged commands. Until a released
command is verified, report attribute-shift analysis as unavailable and use only supported
paired statistics.

## GenAI usage pairs

Pair per-inference input/output usage and classified tool counts from the producing inference
spans. Use matching verified trace or labelled-record denominators per window, and compare
model and workload mix alongside per-inference usage. Unknown ownership or coverage means usage
is unavailable in the inspected data, not absent from the workspace.

## Path pairs

Compare observed forward and reverse paths, repetitions and shared ancestors within the same
population in both windows. Use returned path rows only as documented by the query endpoint. Do
not treat raw rows or locally grouped counts as a specialized compare or path analysis.

## Discriminating confirmation

For latency, floor the BEFORE root p95 to an integer ns cutoff and pair affected/all vs
affected/path counts. For flags use `success_rate < 100`. For volume or mix, partition rows and
duration tails to test whether a branch accounts for the pool delta or dilutes its tail. Reserve
four calls when both affected denominators still need queries; never repeat the same branch
count as confirmation.

Before a pair, reserve enough of the stage allowance and caller cap to finish both sides. If the
pair does not fit, submit neither and keep the untested hypothesis for continuation.

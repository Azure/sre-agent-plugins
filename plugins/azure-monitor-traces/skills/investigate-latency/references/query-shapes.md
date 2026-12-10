# Latency cohorts and path interpretation

Use the Azure MCP Monitor tool descriptions for command arguments and query construction. This
reference keeps only latency-specific measurement choices and interpretation.

## Cohorts

`P` is the user's selected population. `T` is a customer-provided latency boundary when available;
otherwise choose one only when the observed distribution supports a useful separation. Explain
why it represents the reported symptom. If the user needs a pass/fail judgment and no defensible
boundary exists, ask for the desired SLO or cutoff; otherwise describe the distribution without
claiming a threshold-based regression.

Define **H** as a comparable observed baseline below the boundary and **S** as observations above
it. Separate **O** only when evidence supports a distinct outlier population. Do not force a
baseline or outlier cohort to fill labels. Choose a representative range for H from the observed
distribution, not a fixed percentile formula. Exclude missing or non-positive durations from
timed cohorts and report their coverage separately. If a cohort is too small or biased to compare
reliably, qualify or omit the comparison rather than inventing a minimum sample count.

Keep cohort predicates identical except for the latency outcome; make the timed cohorts disjoint
and exhaustive. A trace-level duration and a matching span's duration are different measurements:
use the one that matches the user's question and report the unit.

## Path evidence

1. Measure the scoped duration distribution before choosing cohorts.
2. Measure path fingerprints separately for H and S. Compare path prevalence and span latency
   distributions using actual disjoint cohort counts; account for sampling and coverage.
3. Use a critical-path analysis to identify cohort-level bottlenecks when that command is
   available. Compare-critical-path is pending release; do not invoke preview/unmerged versions
   or report a cross-cohort bottleneck delta until a released command is verified.
4. Inspect one slow example trace that contains the leading bottleneck. Follow recorded parent
   IDs to the leaf and check whether children account for the measured span's time.
5. Measure how many traces in each cohort contain the candidate path. If both cohorts show no
   matches, retry once with the slow leaf's immediate parent as the outer path candidate.

When critical-path analysis is unavailable, raw parent/child inspection supports only the
observed trace-local chain, not a cohort bottleneck. Separate critical-path analyses are not a
compare-analysis result. Parallel durations or extra spans alone do not prove an end-to-end
slowdown.

## Path labels

| Label | Rule |
|---|---|
| NEW in slow | Materially more prevalent in the slow cohort than baseline, accounting for cohort size and sampling |
| GONE in slow | Materially less prevalent in the slow cohort than baseline, accounting for cohort size and sampling |
| REPEATS | Repeated occurrences are meaningfully more common in slow traces; repetition alone is not retry evidence |
| SLOWER | The span's latency distribution is meaningfully slower in the slow cohort than baseline |

Use actual disjoint cohort counts. Rank supported path changes by estimated latency impact and
evidence quality without a fixed count of findings. A difference is association, not proof of
cause. If no material path change is supported, say so and retain the example-trace evidence.

If the measured anchor is too small to plausibly account for the reported delay, move it to the
nearest relevant span in the user's scope and state which span is now measured. Do not attribute
the enclosing delay to it without evidence.

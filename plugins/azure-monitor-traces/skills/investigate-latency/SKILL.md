---
name: investigate-latency
description: Answer "why is <operation> slow?" from Azure Monitor Trace Store for an already-selected operation, dependency, span, attribute or parent/descendant scope. Splits the scope into a latency baseline and slow cohorts that differ only in measured latency, runs a critical path per cohort, drills past the first bottleneck to the leaf span that holds the time, and reports a cause per cohort with example trace IDs. For an unscoped "my app is slow", run investigate-traces first.
---

# Investigate latency

Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first trace query.

Threshold selection and path interpretation are in
[latency guidance](references/query-shapes.md). Read it when a step says to.

**Entry.** Scoped question, or arriving from `investigate-traces`: start at 1. Unscoped ("my app is
slow", run `investigate-traces` first, then return scoped to what it selects. If it is
unavailable, report the missing skill rather than substituting a handoff.

Use separate cohorts only when the evidence supports meaningfully different latency behavior;
do not split a continuous distribution just to fill cohort labels.

## Steps

1. **Scope `P`.** Preserve the user's service, operation, span or structural scope. Every cohort
   uses `P` verbatim; only the latency outcome differs. Measure the scoped duration distribution.
2. **Choose and explain the latency cohorts.**
   - Use a customer-provided SLO or cutoff when available; distinguish it from any inferred
     boundary. Otherwise inspect the scoped distribution and choose a boundary only when its
     shape supports a useful separation, such as a distinct slow mode or tail. Explain why the
     boundary represents the reported symptom. If the user needs a pass/fail judgment and no
     defensible boundary exists, ask for the desired SLO or cutoff; otherwise report the
     distribution and investigate representative slow observations without claiming a
     threshold-based regression.
   - Define **H** as a comparable, observed baseline below the boundary and **S** as the
     observations above it. Keep their predicates identical except for the latency outcome.
     Separate **O** from S only when the distribution supports a distinct outlier population;
     otherwise keep one slow cohort. Do not force a baseline or outlier cohort when evidence
     does not support one.
   - Choose a representative range for H from the observed distribution, not a fixed percentile
     formula. Exclude missing or non-positive durations from timed cohorts and report their
     coverage separately. If a cohort is too small or biased to compare reliably, say so and
     qualify or omit the comparison rather than inventing a minimum sample count.
   - Make the timed cohorts disjoint and exhaustive for the observations being compared.
     If coverage is capped, describe cutoffs and cohorts as sample-scoped; do not infer
     full-population percentile boundaries from a capped export.
3. **Check the baseline.** Query the full applicable population below the chosen boundary once.
   An empty or unrepresentative result does not prove that no faster observations exist. Without
   a usable H, report S and any supported O without a baseline delta; never move the boundary or
   widen `P` just to manufacture a comparison.
   For a selected service, if evidence supports an illustrative one-second boundary on
   **trace-level duration**, the paired selectors are:

   ```kql
   Traces | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
   Traces | where duration_nano > 1000000000 | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
   Traces | where duration_nano < 1000000001 | project trace_id, duration_nano $$ <<Traces | where ['span.service.name'] == 'checkout'>>
   ```

   The first query measures the scoped distribution; the latter two split whole traces containing
   a `checkout` span into durations above one second and durations at or below one second. This
   does not measure only the matching service spans. For a span-level latency question, use
   matching-span duration observations instead. Replace the service and boundary with the
   selected scope and step 2's cohort boundary.
4. **IDs per cohort.** One pull each (`--include-spans false`). Describe how cohort size and
   sampling limit generalization; say "k of k examined" when appropriate. Do not present
   incomplete discovery as a full cohort. Stop only at `n = 0`.
5. **Critical path per cohort.** First check whether `monitor traces query analyze-critical-path`
   is exposed. When available, analyze each cohort's distinct IDs using grouping that matches the
   scoped operation. Request root rollups when needed to estimate unattributed time.
   The compare-critical-path command is pending release; do not invoke it from a preview or
   unmerged server. Run individual analyses separately for H and S only when available, and label
   them as separate analyses, not a compare-analysis result. Without released compare-critical-path
   output, do not calculate a cross-cohort bottleneck delta; choose a high-duration span from a
   slow example trace only as an inspection target.
   - If neither analysis command is exposed, do not emulate either analysis with `query run`.
     Continue supported duration-distribution, path and example-trace work where useful, but
     report that no critical-path buckets or cohort comparison are available.
   - With critical-path output, read `E` (trace duration) and idle time from root metrics. Idle
     is critical-path time no span covers: unattributed, not evidence of CPU, I/O or a particular
     wait. If root metrics are absent, `E` = the median duration of the pulled IDs, a sampled
     median, not a rollup.
   - For compare-critical-path output, per-row `C = count / N x p50` is a count-weighted median
     estimate for ranking only. Rows need not sum to `E`; `C` is never "the time this span adds".
     Bottleneck `X` = largest `C_slow - C_base`. A row absent from a truncated baseline is an
     upper bound, never "new". Do not compute this cohort delta from raw-span inspection or
     separately sampled results.
   - If critical-path output leaves a material share of `E` unexplained, say "unattributed, low
     confidence" and quantify the gap.
6. **Drill to the leaf.** Inspect the raw span list for one slow example trace containing `X`.
   Deduplicate by span ID. From the selected span, find children whose parent ID is its span ID
   and compare durations. The child covering most of that span is the next hop; recurse until no
   recorded child accounts for the time. With critical-path evidence, that leaf advances the
   measured bottleneck. Without it,
   report only the observed trace-local chain; it does not establish a cohort bottleneck or cause.
   Keep the span list for step 7.
   - Only when `X` has no recorded children may you say the time is uninstrumented inside it.
     A critical-path result with `--exclude-subtree-prefixes` cannot establish that the excluded
     span has no children.
   - `X` in another service with no children: when critical-path analysis is exposed, rerun it
     with `--resolve-trace-links true`. Keep this option when supported. If the command is not
     exposed, state that linked-span resolution was unavailable; do not claim there are no links.
7. **Paths and attributes.** Compare path prevalence and latency per cohort using NEW / GONE /
   REPEATS / SLOWER labels; read ancestry from step 6's span list and count traces on the path
   in both cohorts. Then
   when exposed, `monitor traces query analyze-top-attributes`, slow selection vs `P`, for
   skewed host, region, version or database attributes. If unavailable, report that attribute
   analysis could not be performed and retain only supported path-prevalence and example-trace
   evidence.
8. **Loop, bounded.** Pick the one query that could disprove the top cause, run it, keep or
   change the hypothesis. Stop when the top cause stops changing or at the stage allowance.
   Say what you tested.
9. **Answer** per the shared contract. Columns: cohort, count, bottleneck, and only the figures
   the cause rests on. Mark figures full-cohort or sampled, ensure reported cohort counts are
   disjoint before giving a combined total, give 1-2 example trace IDs, and label the cause
   measured bottleneck / trace-supported mechanism / causal proof. If the cause is only a
   measured bottleneck, continue into the
   skill that can advance it (`investigate-changes` for a version, region or host skew,
   `investigate-errors` when errors ride along, `investigate-gen-ai-traces` for model or tool
   spans) and fold its findings into this answer.

---
name: investigate-traces
description: Triage broad application symptoms ("my app is slow / flaky / unhealthy") from Azure Monitor Trace Store. Uses bounded trace observations to rank error and latency candidates by observed impact, gathers example trace and analytic evidence for the top candidates, then runs the matching diagnostic skill. Questions already scoped to one operation, dependency, span or before/after window may go straight to that skill.
---

# Investigate traces

Own detection, observation-scoped ranking and the first evidence dispatch. Inherit the shared
rules.

## 1. Enter and load the contract

- Broad app symptoms start here; already-scoped questions may enter the matching skill directly.
- Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first query.
- Defaults when absent: the last 6h, frozen as an explicit UTC window. Disclose defaults.
- `maxFindings` is a nonnegative integer, default 3; 0 means inventory only.

## 2. Plan this bounded stage

- Stage allowance: `16 + 4 * (maxFindings - 1)` fresh trace commands, 24 by default. This is
  not a whole-chain cap; without a caller cap the total stays unspecified.
- Reserve two evidence calls per retained candidate (one query for an example trace, one analytic). Spend
  the rest on bounded observations and tails, not exhaustive scans.
- Order: inventory and errors -> local reduction -> selected tails -> ranking -> example trace and
  analytic per winner -> receiving skill -> one consolidated answer.

## 3. Observe bounded scopes and error indicators

- Capture bounded records of `P` with `monitor traces query run`, projecting `trace_id`,
  `duration_nano`, `success_rate` and the scope and start fields you need. Apply the shared
  sampling and refinement rules; disclose any cap.
- Discover candidate `Q` from observed service, span operation, path or attributes. Root labels
  are optional grouping, not a forced `P`.
- Build a distinct service/operation/path shortlist before deep drilling. If one sample is
  dominated by one scope, take several bounded slices by observed scope or attribute; disclose
  unexamined scopes and do not present cross-slice estimates as representative.
- Reduce each captured set locally using the shared cohort and coverage rules.
- `success_rate < 100` is a trace-record indicator, not a service-span error or customer
  failure. SDK 404s, polling, guardrails and slow background work are candidates, not confirmed
  incidents.
- At `maxFindings = 0`, skip tails, evidence and continuation; go to step 7.

## 4. Count observed tails, then rank

- Measure each candidate scope's error and delay signals in its declared observation set.
  Volume alone does not choose the first investigation.
- Use each scope's own usable p95, or the applicable SLO. A capped sample's p95 is
  sample-scoped, not a full-population percentile. Keep the outcome cohorts disjoint at
  integer precision. A matching-span metric measures the matching spans, not the containing
  trace. Zero observed
  matches describes that set only; zero-duration records are not a healthy baseline.
- Rank candidates by affected population, error and latency evidence, customer impact or SLO
  breach, and evidence quality. Do not use universal numeric weights. Verify affected <= total
  before percentages; differing biased slices support qualified proxies only.
- For overlapping symptoms of one scope, avoid double-counting the same affected traces. Order
  the remaining distinct scopes by evidenced impact, then evidence quality, up to `maxFindings`.
- Finish the score table before deep evidence. Ranking is among observed candidates, not the
  workspace's top issues; record unmeasured scopes. Without an SLO, p95 tails are candidates,
  not violations.

## 5. Fetch an example trace and choose one analytic

- Pick one example trace from retained observations under `P + Q +` the winning outcome. Do not add
  an error-span filter to improve the story.
- Run ONE analytic, not both:
  - **Distinguishing attributes**: when exposed, use `monitor traces query
    analyze-top-attributes` to compare `P + Q` with the selected error or latency cohort over the
    same windows. Skip empty cohorts. Its values are span associations, not trace totals or
    causal proof.
  - **Latency**: when exposed, `monitor traces query analyze-critical-path` on a bounded batch of selected
    distinct IDs under one compatible operation, outcome and window, grouped by the service and
    operation relevant to the question. Stratify mixed operations. Report returned bucket
    percentiles, not raw maxima or exact path shares.
- Before either call, check that its exact command is exposed by the connected server. If
  `analyze-top-attributes` is unavailable, continue with the already measured candidates and
  receiver-skill work; do not describe query-run results as top-attributes analysis. If
  `analyze-critical-path` is unavailable, continue the receiver's supported query and example
  trace work, but do not report critical-path buckets or shares. If neither analytic is
  available, disclose the missing analyses and report only supported observations.
- Keep the measured error cohort (`success_rate < 100` vs `== 100`) separate from the analytic
  selector (`error_rate > 0`). Their equivalence is not established; never swap them silently.

## 6. Dispatch the unresolved winning symptom

- Load and run the receiver now, in the same investigation (report a missing skill rather than
  substituting a handoff): `investigate-latency` for delay,
  `investigate-errors` for failures, `investigate-changes` for changes, `investigate-gen-ai-traces`
  for token or tool behavior.
- Carry the shortlist, scores, selected `Q`, winning outcome, uncounted tails, exact tail
  predicate, example trace IDs and cohort distinctions in the continuation state, plus one next
  query that discriminates the driver.
- Continue to the shared clear-answer endpoint. A sample cap is not an early-stop excuse and
  does not justify exhaustive inventory.

## 7. Consolidate and verify

- Consolidate investigate-traces and receiver results in the shared answer format.
- Separate measured indicators from confirmed issues; sparse evidence can yield zero confirmed
  issues. Never fill `maxFindings` with expected behavior.
- Verify score order, exact cutoffs, scope coverage, winning-outcome evidence and compatible
  critical-path cohorts. Report confirmed issue, cause and impact, or the exact candidate
  boundary, including receiver results and sampled or unmeasured scope.

---
name: investigate-errors
description: Measure how widely an error affects an application in Azure Monitor Trace Store. Use for an error message, status code, exception, failing service, or an error seen in a specific trace ID. Counts distinct affected traces against the scoped population per root-operation group, profiles when it started and whether it is still observed, follows propagation through parent spans, and reports impact plus the evidenced mechanism or the missing prerequisite.
---

# Investigate errors

Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first trace query;
reuse it throughout this investigation. Read only the relevant section of
[error query details](references/query-details.md).

## Choose the signature

1. For a supplied trace ID, inspect its assembled fragments, not the stored root status. Pick
   one explicit error and say which if unrelated errors coexist. Define a stable `E` from
   type/code or a message `contains`, dropping request IDs and timestamps; do not pin it to the
   example trace's root or operation. Without type or message, use observed operation + service +
   error status.
2. Preserve caller `P`/`Q`. If no narrower population is given, default to the affected
   stored-root-label groups after discovery and record that choice. Scoped population `S` = `P`
   with any `Q`; both cohorts use the same `S`.
3. Error-marked span, HTTP status and business failure are separate signals. Discover whether
   span status is represented as numeric `2` or string `Error`; HTTP 200 alone is not
   error-marked. `Ok`/`Unset` elsewhere does not
   prove business success. Baseline means "without this signature".

## Measure prevalence

4. Fetch affected IDs under `S + E` with `monitor traces query run`. Denominator: ALL of `S`
   with no `E` filter, including affected IDs. Analytic baseline, if needed: `S AND NOT E`. Use
   identical UTC windows. Project IDs, stored-root labels, observed starts and needed resources
   with `--include-spans false`; follow the shared result-completion rules. If coverage is
   capped, report only the observed sample and do not claim population prevalence or onset.
   For a service-scoped population, an example span-detail pull for local signature grouping is:

   ```kql
   Traces | project trace_id, ['span.service.name'], ['span.name'], ['span.status.code'] $$ <<Traces | where ['span.service.name'] == 'checkout'>>
   ```

   Use span detail (`--include-spans true`) for this query and replace `checkout` with the selected service. The span
   predicate selects traces containing that service; group matching spans locally by service
   and observed signature `E`. Do not treat this example as the affected-ID denominator.
5. Per label, `100 * affected distinct IDs / selected distinct IDs`. Check affected IDs are a
   subset of selected IDs. Keep unknown or overlapping labels; never sum groups into the
   headline or call labels business transactions. For incomplete results, use only a frozen
   sample and its intersection, label the rate sample-scoped, or leave it unknown.
6. Bucket earliest observed starts locally in integer ns. Report first and last seen, peak and
   the final slice. "First seen" is within this window; whether it is ongoing now is unknown.
7. From assembled, deduplicated detail, filter spans locally with the same `E`. Count matching
   service/operation and resource contributions by trace ID, separating the stored-root
   resource from the matching-span resource. Label sampled or incomplete detail.

## Follow propagation

8. From observed parent IDs, run at most TWO bounded ancestor/descendant or repetition tests,
   keeping `S`. Store exact paths and distinct ID counts; intersect with the affected and
   without-signature sets for cohort shares. Ancestry is not order; repeated spans are not
   proven retries.
9. Optionally run `monitor traces query analyze-top-attributes` to compare `S` with the
   error-marked population and surface associated attributes. Label it an approximation when
   `E` is narrower than the analysis outcome. Identify a trace-supported failure mechanism, not
   causality from association.
10. A handled 404 or default-off fallback does not establish intentional absence. Desired-state
    conclusions need actual configuration evidence; missing access is a real prerequisite.
11. If another installed skill can advance the question, run it now: change or regression ->
    `investigate-changes`, delay -> `investigate-latency`, tool or token behavior ->
    `investigate-gen-ai-traces`. Keep `P`/`Q` and the original `E`; label extra outcomes
    separately.

## Answer

Use the shared answer contract: bottom line with `E`'s observed prevalence, an impact table of
at most 3 rows if useful, workspace, window and brief `S`, peak and final-slice status, 1-2
exact trace or operation IDs, key path-count evidence, and the mechanism or actual
prerequisite. Say "distinct observed traces across root-operation groups", not failed business
transactions. Never fabricate data or give a zero-impact table when coverage leaves impact
unknown.

# Error query details

Read only the relevant section. The shared contract owns tool mechanics and evidence integrity;
the Azure MCP Monitor tool descriptions are authoritative for command inputs and query construction.
This file supplies error-specific population, timing and propagation decisions.

## Service-scoped span detail

Use this projection for local signature grouping in a service-scoped population:

```kql
Traces | project trace_id, ['span.span_id'], ['span.service.name'], ['span.name'], ['span.status.code'] $$ <<Traces | where ['span.service.name'] == 'checkout'>>
```

Set `--include-spans true` and replace `checkout` with the selected service. The span predicate
selects traces containing that service; group matching spans locally by service and observed
signature `E`. Identify spans by `(trace_id, span.span_id)`. This detail pull is not the
affected-ID denominator.

## Impact, timing and contributing errors

Combine all returned records by ID. Keep each ID's observed root labels and use distinct label/ID pairs for
per-label impact. Unknown labels remain; overlapping groups do not sum to unique traces. Check
affected <= selected and that each percentage uses the same label's selected volume.

Choose 4-6 coarse half-open slices; bucket earliest observed starts with
`(start_ns - window_start_ns) // slice_width_ns`. Keep empty slices internally and check the
slices sum to the headline ID count. A final slice with matches means observed ongoing in the
window, not confirmed ongoing now.

Filter assembled span detail by the same `E` before grouping by service, operation or
resource. Count trace IDs per group, not spans. Sampled detail can suggest a mechanism but does
not change complete trace counts.

## Propagation and cause

Pick one evidenced ancestor and, if present, one descendant or repeated-operation candidate
from actual parent IDs. At most two bounded follow-ups, keeping `S`.

Store exact paths and unioned IDs, including complete zero matches. Parent IDs establish
recorded direct links; ancestry is any depth, not order or cause. Repetition requires distinct
`(trace_id, span.span_id)` pairs and is not retry evidence on its own.

`monitor traces query analyze-top-attributes` compares an expressible selection in `S` with its complement over the same
windows, not the selection with all of `S`. Use it when that is the intended comparison; it is not
a general substitute for independent population comparisons. Zero selection despite observed
errors is unusable, not recovery. Associations do not prove the initiating cause.

For handled 404s, distinguish a missing record from explicit disablement: catching NotFound and
defaulting a feature off proves handling, not intent. Intent needs the relevant configuration.
Name missing permissions or data truthfully.

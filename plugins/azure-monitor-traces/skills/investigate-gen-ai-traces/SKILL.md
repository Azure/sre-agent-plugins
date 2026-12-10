---
name: investigate-gen-ai-traces
description: Explain why an AI agent or GenAI workflow uses more tokens, makes more tool calls, fails more or runs slower, by comparing per-unit GenAI usage and structural paths between two Azure Monitor Trace Store cohorts (for example this week vs last week, or version A vs version B).
---

# Agent behavior regression

Load [trace-investigation-rules](../trace-investigation-rules/SKILL.md) once before the first trace query;
reuse it throughout. This skill adds GenAI accounting. Read
[details](references/details.md) only for the section a step names.

## GenAI accounting

- **Unit:** an observed merged trace or a verified agent-invocation subtree. Usage in separate
  traces joined by conversation or session ID is correlated composition, not ancestry, path or
  order.
- **Cache:** project every exposed cache key in both cohorts -> *Cache*.
- **Strata:** compare the same agent across cohorts; report mix shift separately.
- **Decomposition:** split a token delta into operations per unit x tokens per inference, and
  state the formula -> *Reduction*.
- A differing model or version co-occurs; it is never the "because" on its own.

## Steps

1. Schema: `monitor traces field list` for `gen_ai.*` usage, cache, agent, model and tool
   fields.
2. One batched span projection per cohort with usage and cache fields
   (`monitor traces query run`, `--include-spans true`), then apply shared fragment-assembly
   and coverage rules before totaling. If the projected `P` spans carry no usage, one broader
   search for usage-bearing
   spans is discovery only: it never redefines `P` or attributes out-of-`P` usage to the agent
   without verified identity or correlation links. Otherwise usage stays unknown.
   For a service-scoped `P`, this is an illustrative projection if the workspace exposes these
   fields; use only names confirmed by its field list:

   ```kql
   Traces | project trace_id, ['span.service.name'], ['span.name'], ['span.parent_span_id'], ['span.gen_ai.usage.input_tokens'], ['span.gen_ai.usage.output_tokens'] $$ <<Traces | where ['span.service.name'] == 'agent-service'>>
   ```

   The span predicate selects traces containing the service; returned token observations must
   still be attributed to the producing inference span. Token/cache field names are
   schema-dependent; omit unexposed fields rather than assuming these names are present.
3. Answer the direct question (tokens per unit, error counts, latency).
4. Compare-attributes is pending release; do not invoke preview/unmerged commands. Report
   attribute-shift analysis as unavailable. Then run one supported check of the observed
   candidate: test a path hypothesis
   within trace units -> *Structural*. If no path
   delta exists, or units are correlation-only across traces, run the discriminating check that
   is supported and report the ancestry gap. Always do this for failure or path questions, even
   with 0 failures. Latency only on comparable units -> *Latency*.
5. A version, model, deploy or workload-mix difference, or an unknown driver, triggers
   continuation: run `investigate-changes` (or `investigate-latency` / `investigate-errors` for a
   comparable slowdown or an observed error) before answering.

## Table rows

| Per unit | Baseline | Comparison |
|---|---:|---:|
| Units; tokens/unit mean (p50/p95) | | |
| Inferences/unit; tokens/inference | | |
| Errors; cache tokens (nonzero spans) | | |

The bottom line states the measured mechanism and ratio, for example "1.95x tokens per run:
same 1 inference per run, 1.95x tokens per inference", and the driver as found or unknown.

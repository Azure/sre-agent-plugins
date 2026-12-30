---
name: finops-cost-anomaly-detection
description: Detect Azure cost spikes and explain why they happened. Pulls the daily cost time-series through the ARM MCP query_costs tool (Consumption UsageDetails only as a disclosed fallback), detects per-service/per-meter anomalies with the bundled detect.py using the runtime's sandbox Python tool, then correlates each spike to recent deployments, activity-log changes, and GitHub merges to surface a probable cause. Use for scheduled cost monitoring, "did anything spike this week and why", and adding a cost lens to incident investigations.
---

## When to use this skill

Use it when the user wants to **find cost spikes and understand their cause** — daily/weekly
automated cost monitoring, an on-demand "why did cost go up?" question, or a cost check during an
incident. This skill does **detection + root-cause correlation**, not just totals. For a plain
periodic cost summary, use `cost-optimization-report` instead.

## Required access

- The **ARM MCP connector** from this plugin's `.mcp.json`, with its read-only `*_query_costs`
  tool selected. Its calls run as the identity configured on the connector (the agent's managed
  identity when set up as documented), which needs **Cost Management Reader** on the managed
  scopes.
- **Cost Management Reader** for the agent's managed identity, also used by the UsageDetails
  fallback (one-time RBAC grant; see the plugin README).
- Read-only `az` (`RunAzCliReadCommands`) for change correlation, the GitHub connector, and
  sandbox Python: use `ExecutePythonCode` when available, otherwise `RunInTerminal` with
  `python3`. No ARM MCP write tool or Azure write API is used.

## Procedure

### Step 0 — Resolve the managed boundary

First load `finops-managed-scope` and follow its `scope.py` procedure to dynamically GET and validate
the current agent `managedResources`; never reuse cached scope. Managed scopes and expanded descendants
are the default boundary. Scheduled runs are strict/fail-closed and accept no override. An interactive
named resource outside scope requires disclosure and explicit confirmation in a subsequent turn before
any broader query. Broad RBAC never silently expands scope.

Retrieve cost through the ARM MCP `query_costs` contract in `finops-managed-scope` (section 4):
query every effective scope independently (one planned query per scope, never a wider scope),
track truncation and completeness per scope, and let `prepare_cost_query` de-duplicate and
filter rows against the expanded boundary as defense in depth. Scope deployment and Activity Log correlation to the same effective scope/resource.
Report included scopes, excluded rows, unattributed cost, unsupported scopes, and
partial/failed coverage.

### Step 1 — Pull the daily cost time-series

Request a trailing window large enough for a baseline plus the current period (default: 35
days, ending today UTC). Detection happens client-side, so only one query shape is needed:
daily cost by resource and meter category. `resourceGroup` is derived from each resource ID.

```python
from cost_query import plan_cost_queries, prepare_cost_query, split_cost_query

queries = plan_cost_queries(
    managed_resources,
    management_group_expansions=mg_descendants,
    start=START, end=END, as_of=TODAY,
    granularity="Daily",
    group_by="ResourceId,MeterCategory",
)
```

Call `*_query_costs` with each argument object exactly as planned, using
`batch_cost_queries` from `cost_query` and section 4's bounded parallel execution and throttling backoff. When a result
has a non-null `properties.nextLink`, discard it and query both `split_cost_query(arguments)`
halves instead. Then:

```python
coverage = prepare_cost_query(results, managed_resources,
                              management_group_expansions=mg_descendants,
                              window=(START, END))
line_items = coverage["included_rows"]   # {date, cost, meterCategory, resourceGroup, resourceId, ...}
```

Do not concatenate, de-duplicate, or scope-filter rows in model reasoning. `query_costs` has no
tags, so the default dimensions (`meterCategory`, `resourceGroup`, `resourceId`) are used; for a
`tag:<key>` dimension, join resource IDs to Resource Graph tags first. If `prepare_cost_query`
reports `partial`, label every downstream total **"partial — cost pull incomplete, spend
understated"**.

For GBP mode the prepared rows must contain native `cost` and `currency="GBP"` on each row.
The USD `costInUSD` fallback projection below cannot be used for GBP detection.

**Fallback (only when `finops-managed-scope` section 4 requires it):** use the Consumption
UsageDetails contract in `finops-managed-scope` section 5 over the same window with this
projection, then call `prepare_usage_details(...)` and use its `included_rows`:

```bash
az rest --method get --url "https://management.azure.com/subscriptions/<SUB_ID>/providers/Microsoft.Consumption/usageDetails?api-version=2023-05-01&metric=ActualCost&\$top=1000" \
  --query "{value: value[].{id: id, date: properties.date, cost: properties.costInUSD, meterCategory: properties.meterCategory, subscriptionId: properties.subscriptionId, resourceGroup: properties.resourceGroup, resourceId: properties.instanceName || properties.resourceId, tags: tags}, nextLink: nextLink}"
```

Follow every `nextLink` (decode `&amp;` first); on 413 retry with `\$top=100`, then `20`.

### Step 2 — Detect (bundled detect.py, in-sandbox)

Read the detector and run it with the available sandbox Python tool:
`ExecutePythonCode`, or `RunInTerminal` with `python3` when that is the runtime-provided tool.

```
read_skill_file(skill_name="finops-cost-anomaly-detection", file_path="detect.py")
```

```python
from detect import anomaly_history_coverage, detect_anomalies
anomalies = detect_anomalies(line_items)  # default USD: ranked by impact_usd
# Explicit native GBP, only after obtaining native cost and currency=GBP on EVERY row:
# anomalies = detect_anomalies(gbp_line_items, currency="GBP", min_delta_amount=5.0)
history = anomaly_history_coverage(line_items)
```

`currency="USD"` (default) retains the legacy USD cost inputs, `*_usd` fields, and ranking.
For `currency="GBP"`, request native `cost` (not a USD conversion), preserve each row's
`currency` as `GBP`, and call the detector with `currency="GBP"`. It rejects missing, mixed,
or non-GBP row currencies rather than combining them. Do not relabel USD cost as GBP. GBP
findings include `currency="GBP"`, `current_amount`, `baseline_mean_amount`,
`baseline_std_amount`, `dod_delta_amount`, `wow_delta_amount`, and `impact_amount`;
there are no `*_usd` fields. Rank by `impact_amount` in GBP mode. Only report native GBP
when the query/preparation layer has actually supplied currency-qualified GBP rows.

`detect_anomalies` handles all detection rules — do **not** re-implement them in the prompt:

- Per-dimension trailing baseline (`meterCategory`, `resourceGroup`, `resourceId`); a spike fires
  when today exceeds `mean + k*std` **or** is ≥ `wow_ratio`× the same day last week, and only when
  the absolute change clears the selected currency's floor (defaults `k=3`, `wow_ratio=1.5`,
  and 5 units of the selected currency).
- Missing baseline days are excluded, not treated as zero. A dimension with no observed history
  has insufficient evidence for a comparison; do not claim no anomalies means it was checked.
  Observed zero-cost history may produce a `new_spend` finding.
- Check `history["partial"]` and disclose incomplete baselines; mark dashboard anomaly data partial
  rather than presenting a lack of findings as proof that no anomalies occurred.
- Each spike is reported once, at the most specific dimension (resource first, then resource group,
  then service, then tags). A broader dimension is reported only if its other rows still spike after
  removing rows already reported; its figures then cover only that extra cost, and `excludes` lists
  the findings it leaves out.
  Broader and narrower findings with different underlying rows can still overlap; do not sum them.
- Billing lag: pass `assume_last_partial=True` (default) so the partial newest day is excluded and
  the last **complete** day is analysed. Never flag the partial trailing day.
- Results are ranked by **absolute monetary impact in the selected currency**, not percentage.

Tune via keyword args (`baseline_days`, `k`, `wow_ratio`, `min_delta_amount`). The default
absolute floor is 5 units of the selected currency (USD $5 or GBP £5). `min_delta_usd`
remains accepted for existing USD callers only; do not pass it with `min_delta_amount`, or
in GBP mode. Daily watchers can use tighter thresholds than weekly ones.

### Step 3 — Correlate each spike to a probable cause

For every returned anomaly, gather evidence in the same date window (spike day ± 1) scoped to the
spiking `value` (resource / RG / meter):

- **Deployments:** `az deployment group list -g <RG>` and `az deployment sub list` — match
  `properties.timestamp` near the spike.
- **Activity log:** `az monitor activity-log list --start-time <T-1d> --end-time <T+1d>` — write
  and action operations on the resource/RG (scale, SKU change, create).
- **GitHub changes:** via the connector, `List Commits` / `List Pull Requests` (merged) near the
  spike date for the connected repo(s).

Join on **resource/RG identity + timestamp proximity**. Present matches as **candidate causes with
evidence links** — correlation, not proof. If nothing correlates, say so ("no deployment/change
found near this spike") rather than inventing a cause.

### Step 4 — Report

Emit a ranked list; in default USD mode each row includes `{value, current_usd, dod_delta_usd,
dod_delta_pct, wow_delta_usd, date, kind, candidate cause(s) with links}`. In GBP mode use
`currency`, `current_amount`, `dod_delta_amount`, `wow_delta_amount`, `impact_amount` and label
values GBP (£), never USD. Include a one-line executive summary. In scheduled mode,
**report only when `detect_anomalies` returns a non-empty list**; otherwise emit a short "no
anomalies detected in the available history" line, and disclose any missing history.

## Delivery modes

- **Scheduled task (primary):** run daily/weekly; post the report only on a threshold crossing.
- **Interactive:** the main agent (or the optional `finops-investigator` subagent created by
  `finops-setup`) calls this skill for "did anything spike and why?" drill-downs.
- **Incident-time:** invoked during a reliability investigation to check whether an incident had a
  cost signature.

## Known limits

| Limit | Behavior |
|-------|----------|
| Billing lag (1-2 days) | `assume_last_partial=True` excludes the partial newest day |
| Microsoft Fabric cost | Not in the Cost Management surface — out of scope; state it explicitly |
| `query_costs` row cap (5,000, no paging) | Split truncated date ranges with `split_cost_query`; never accept a result with `nextLink` |
| ARM MCP token rejected, or server errors after 2 retries | Token rejected: interactive asks the user to fix the connector, scheduled uses the disclosed UsageDetails fallback. Server errors: disclosed UsageDetails fallback in both |
| Weak tag coverage | Where tags are missing, correlate on resource/RG identity instead of team/owner |
| Correlation != causation | Present candidate causes with evidence; do not claim certainty |
| Cost Management Reader missing | `query_costs` returns an authorization error (or `costInUSD` is null in the fallback) — stop and report the missing grant, don't guess |

## Testing

`detect.py` is pure and offline-testable. Run `pytest tests/` at the repo root — see
`tests/test_detect.py` for the Layer-1 suite (known spike, tiny-meter floor, new-spend labelling,
flat-history no-false-alarm, week-over-week creep, dollar-impact ranking, partial-last-day
handling).

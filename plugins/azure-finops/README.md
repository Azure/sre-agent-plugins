# azure-finops plugin

A read-only Azure SRE Agent plugin with 12 skills and **one consolidated FinOps dashboard**.
Install from the Plugin Marketplace, configure the ARM MCP connector, then say
**"Set up FinOps for me"**.

After updating the plugin, type **"Update the FinOps setup"** in chat. The `finops-update` skill
refreshes the existing scheduled task prompts and rebuilds the existing dashboard in place. It
preserves the saved dashboard scope and subscriptions, native cost currency, alert email, GitHub repository,
configured task set and schedules. The update is explicit; installing a plugin does not change existing agent
tasks or reports by itself.

## Mandatory scope choice and OBO permissions

Setup asks whether the dashboard covers **Managed resources**, **Everything**, or **Selected
subscriptions** and waits for
an explicit answer. Managed mode follows the agent's live managedResources, preserving exact RG
boundaries. Everything covers all resources in the agent's Azure tenant, including unmanaged ones,
using the tenant root management group and fresh recursive subscription discovery.
Selected subscriptions includes all resources in one or multiple explicitly confirmed Enabled
subscriptions in the verified agent tenant. The hosting subscription is listed first,
but still needs confirmation. Caller-visible choices do not establish agent or connector access;
both are independently checked for every selection. Missing or incomplete access leaves setup
pending without dropping subscriptions. This mode requests per-subscription cost grants, not
a tenant-root grant, plus any separate managed-resource anomaly grants needed.

For Everything, setup explicitly explains and requests an **on-behalf-of (OBO)** permission prompt
to assign the **agent's managed identity** the **Cost Management Reader** Azure RBAC role at tenant
root. That role is inherited by existing and future subscriptions. It is a role, not an Entra group.
Reader on the agent is also required. The agent never receives write or role-assignment privileges.
The approving user needs grant rights at those scopes; otherwise setup provides an exact-scope
script for an authorized administrator to review and run. Billing policy may also require EA
AO-view-charges or MCA Azure-charges access.

Only the dashboard uses Everything or Selected subscriptions. Standalone skills, anomaly alerts and the optional subagent
remain managed-resource-only. Setup does not modify managedResources. If the root hierarchy
cannot be completely read, the dashboard fails closed rather than reporting only visible
subscriptions as Everything. Either fixed-scope dashboard can run without managedResources; in that
case setup does not create the managed-only anomaly task.

## ARM MCP connector

`.mcp.json` declares `https://mcp.management.azure.com`, header `x-mcp-toolset: CostManagement`.
Installing the plugin does not create/authenticate the connector.

1. **Plugins > azure-finops > Connectors > Configure** on `azure-resource-manager`.
2. Set authentication to **Managed identity** and pick the agent's managed identity.
3. Replace the default Azure AD token scope (`https://management.azure.com/.default`) with
   `api://22bfbae3-f4e7-485f-be43-8cee15065084/.default`. Do not use **OAuth**: the ARM MCP
   server does not support dynamic client registration, so the OAuth sign-in fails.
4. Select only read tools: `query_costs`, `forecast_costs`, `list_budgets`, `get_budget`,
   `list_dimensions`, `list_alerts`, `get_resource` (read-only GET, used for the UsageDetails
   fallback), `get_retail_prices`, and supported optional read-only benefit/container tools.
   Never select write tools such as `create_budget`, `create_deployment` or `execute_resource_action`.

With managed identity, connector calls run as the agent's identity, including scheduled runs, so
the read-only cost roles that setup grants to the agent (with your OBO approval) also cover the
connector. If ARM MCP is missing, its token is rejected, or `query_costs` keeps failing with server
errors after two retries, the skills fall back to Consumption UsageDetails with a warning.

Uninstalling the plugin does not remove the connector or the agent's memory; delete them yourself
if you want a clean reinstall.

Cost queries run in bounded parallel batches (four calls total, at most two per subscription),
limited to 5,000 rows and split on truncation. Dashboard history starts with 21-day overview
and 7-day resource slices instead of oversized 90-day probes. Throttling pauses new batches
and reduces concurrency; completed reads are reused. Lookback is 92 days;
longer budget-proposal history uses UsageDetails. Tags are joined by resource ID because query_costs
doesn't group by tags. Root management groups are expanded to subscriptions for cost queries.

## Dashboard sections

Decision briefing (ranked findings with likely causes, evidence, owners, a Copy finding button and the agent's own cost); overview; cost explorer; ownership/allocation; billing/adjustments; budgets/forecasts; anomalies;
rightsizing/waste; commitments; containers; AI spend; unit economics; sustainability;
planning/scenarios; governance/scorecards; cost/reliability; prioritized actions; data/scope coverage.

The dashboard is a CSP-safe scheduled snapshot with local keyboard-accessible tabs, search,
inline charts, light/dark themes and print/PDF. It never fetches Azure data in the viewer.
Every source retains its own timestamp, period and ready/partial/unavailable/unsupported status.
Missing optional data is not zero cost or a healthy score.

The core six analyzers are reused where their currency contracts permit; optional benefit, AKS allocation,
business volume, carbon/energy, scenario, billing-export and policy sources populate additional sections
only when available. Native GBP PreTaxCost is an explicit setup option (`task-plan --cost-currency GBP`),
including for an existing USD setup. Omit the flag to preserve saved currency (USD for new or legacy
setups). GBP rows require exactly one GBP currency; there is no USD fallback, conversion or relabeling.
USD-only analyzers remain visible as unavailable tabs with a reason, not bogus GBP-as-USD figures.
This is Azure-only reporting, not a multi-cloud ingestion product.
See the [normalized data contracts](skills/finops-report-renderer/DASHBOARD.md) for what each
section needs and what it deliberately does not cover.

## Scheduled tasks (UTC)

| Task | Cron | Output |
|---|---|---|
| FinOps: Cost Anomaly Detection (Daily) | `0 14 * * *` | Managed-resource alert in task result, optional email |
| FinOps: Dashboard (Live Report, Daily) | `30 14 * * *` | One **FinOps: Dashboard** report |

Setup creates/updates tasks in review mode and builds the dashboard immediately. It stores a
versioned setup record and a fingerprint of the installed skill files in the dashboard task prompt.
The update command uses that record to preserve customer settings and detect stale setup; after
the report saves successfully, it records the applied revision. Older installations are migrated
only when their scope and settings can be recovered safely; otherwise the user is asked to confirm
the missing values.
After the replacement report is successfully saved, setup retires the old individual-report
schedules by exact name. It never deletes historical reports or custom schedules.
Repair reuses the dashboard ID. Email/GitHub/schedule-only edits preserve the stored scope policy;
a setup/repair run asks for the scope choice again.

**Access warning:** local search and tabs are presentation, not security filters. Report viewers
can inspect the entire saved snapshot, especially important for Everything. Use platform report
access controls for the intended audience.

## Skills

| Skill | Purpose |
|---|---|
| `finops-setup` | Scope choice, OBO permissions, tasks, immediate dashboard, safe migration |
| `finops-update` | Preserve setup settings, refresh scheduled prompts and rebuild the existing dashboard after plugin updates |
| `finops-managed-scope` | Managed-resource guard plus isolated explicit dashboard-policy resolver |
| `finops-cost-anomaly-detection` | Spikes with deployment/Activity Log and optional GitHub correlation |
| `finops-rightsizing-advisor` | Advisor/utilization-backed rightsizing and waste; applies the customer's Advisor settings and shows each reservation or savings plan once |
| `finops-cost-allocation` | Tag showback, unallocated spend and tag coverage |
| `finops-budget-governance` | Native-period budgets, forecasts and gaps |
| `finops-budget-editor` | Human-reviewed budget proposal scripts, never unattended writes |
| `finops-cost-optimization-report` | Prioritized actions with distinct impact types |
| `finops-for-ai` | AI cost/model/token attribution |
| `finops-cost-vs-reliability` | Cost joined to health, alerts and availability recommendations |
| `finops-report-renderer` | Deterministic consolidated dashboard and standalone adapters |

## Running the tests

The skill scripts use only the Python standard library. The offline tests live in `tests/`
(outside `skills/`, so they are not installed on the agent) and use mocked Azure responses.
From the repository root:

```bash
pip install "pytest>=8.0"
python -m pytest plugins/azure-finops/tests -q
```

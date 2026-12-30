---
name: finops-setup
description: Sets up Azure FinOps from chat. MUST ask whether the dashboard covers Managed resources, Everything or Selected subscriptions (one or multiple). Grants missing read-only roles on behalf of the user (OBO), creates one daily consolidated dashboard task plus managed-resource anomaly alerts, and builds the single Live Report immediately. Use finops-update for explicit post-plugin-update refreshes.
---

# FinOps setup

Run initial setup end to end. Re-running setup is for an explicitly requested scope change or
repair; for refreshing after a plugin update, use **finops-update** so all saved customer settings
are preserved. Setup is idempotent: check roles, update tasks by exact name and reuse the single
dashboard report ID. Do not create the former six individual reports.

## Step 0: Mandatory dashboard scope choice

**MUST ask the end user for input and wait for an explicit answer before scope/grant discovery or task
changes** on initial setup and any scope change. Only read identity/subscription metadata needed to present
the choices before that answer. Use the platform's user-input tool, not a rhetorical
question or an inferred default:

**How the question tool works.** The SRE Agent `AskUserQuestion` tool takes a `header` (12
characters at most), a `question`, and `options`, each with a `label` (1 to 5 words) and a
`description`. The user picks **one** option or types free text. There is no multi-select and no
help text. Everything is shown as **plain text**: markdown, backticks, bold, bullets and line
breaks are not rendered, so never use them in the header, question, labels or descriptions.
Keep the question to one short sentence and put the details in the option descriptions. Do not
put numbered notes, GUIDs, portal steps or caveats in the question.

**Before asking**, read the agent subscription's verified tenant ID, then run
`az account list --all -o json` with the Azure CLI read tool and save the output as
`subscriptions.json`. This runs as the agent's managed identity, so it lists only subscriptions
where the agent already has at least Reader access; it cannot list the signed-in user's
subscriptions, and OBO does not help because the command succeeds rather than being refused. Do
not try to force or fake an OBO prompt to widen the list. Keep only Enabled subscriptions in the
agent's tenant; call their count N.

Ask exactly this:

- header: `Scope`
- question: `Which resources should the FinOps dashboard cover?`
- options (fill the `<…>` parts from what you read; each description is one plain sentence of
  about 20 words or fewer):

| label | description |
|---|---|
| Managed resources | Only what this agent already manages (`<short list, e.g. "1 resource group: rg-app">`). No new permissions needed. |
| Selected subscriptions | Every resource in the subscriptions you pick. You can pick from: `<readable subscription names>`. |
| Everything in tenant | Every subscription in `<tenant name or "this tenant">`, including future ones. Needs a tenant-wide read-only cost role, and dashboard viewers will see all of it. |

- The middle option depends on N. If N is 1, use label `Whole subscription` and description
  `Every resource in <name>, the only subscription this agent can read.` If N is 2 or more, use
  the Selected subscriptions row above, listing up to 3 names and then "and <N-3> more". If N is
  0, leave the option out.
- Use names, not GUIDs. If an ID is unavoidable, shorten it to its first 8 characters.
- If setup ran before, list the saved choice first and add " (current)" to its label. Otherwise
  list Managed resources first. Do not add "(Recommended)" or "not recommended" labels.
- If the tenant is large or shared (for example a corporate tenant), you may end the Everything
  description with "Large shared tenant." Keep it to those three words.
- Say nothing in this question about adding subscriptions or anomaly alerts. Those notes come
  later, at the step where they matter (see Selected subscriptions below and the final summary).

Silence is not consent. This choice affects the dashboard only; anomaly alerts and other
standalone skills keep their managed-resource boundary. Say this once, in the final setup
summary, as: "Anomaly alerts still cover only managed resources."

- **Managed resources:** use `--scope-mode managed`. Read live managedResources every run; never
  widen a resource-group boundary to its containing subscription for analysis.
- **Everything:** read the agent subscription's tenant ID using the Azure CLI read tool. The scope
  is `/providers/Microsoft.Management/managementGroups/<tenantId>` (the tenant root management
  group), not `az account list` or whichever subscriptions are visible. After the user picks
  Everything (not in the first question), show the exact tenant and root scope with the
  permission explanation in Step 2. Pass `--scope-mode everything
  --dashboard-scope <rootScope>` to both `discover` and `task-plan`. The root must match the agent's
  tenant, not another CLI context. Do not change the agent's managedResources.
- **Selected subscriptions** (or **Whole subscription**): use the N subscriptions read before
  the first question. Never add placeholder options such as "Other" or "Add another
  subscription"; the question tool forbids them, and the free-text box already covers typing.
  If the question tool ever supports multi-select, use it instead of the typed names below.

  - **N is 1:** do not ask a second question. The pick in the first question already chose that
    subscription.
  - **N is 2 to 5:** ask with the same tool:
    - header: `Subscription`
    - question: `Which subscriptions should the dashboard cover? To pick several, type their
      names separated by commas.`
    - options: first, label `All <N> subscriptions`, description `Every subscription this agent
      can read.` Then one option per subscription. The label is the subscription name
      (shortened to 5 words if needed). The description is one short sentence: "Hosts this
      agent." for the subscription hosting the agent (list it first), otherwise "ID starts with
      <first 8 characters>."
  - **N is 6 to 20:** post the readable subscriptions as a short numbered chat message
    (name and first 8 characters of the ID), then ask with the same tool:
    - header: `Subscription`
    - question: `Which subscriptions should the dashboard cover? Type their names or numbers
      from the list above, separated by commas.`
    - options: only label `All <N> subscriptions`, description `Every subscription this agent
      can read.`
  - **N is more than 20:** do not post the full list. Search instead, with the same tool:
    - header: `Subscription`
    - question: `This agent can read <N> subscriptions. Type part of a name or ID to search.
      To pick several, separate them with commas.`
    - options: only label `All <N> subscriptions`, description `Every subscription this agent
      can read.`
    Match each typed term against names and IDs without regard to case. A term with exactly one
    match is picked. For a term with 2 or more matches, ask again with header `Subscription`,
    question `Which subscription did you mean by "<term>"?`, and one option per match (up to 5,
    same label and description rules as above; ask the user to type more of the name if there
    are more than 5). For a term with no match, say so in one sentence and ask the search
    question again. Then confirm as below.

  A click on one option needs no confirmation (except the warning for more than 20 below). When the user typed names, numbers or search
  terms, match them to readable subscriptions and confirm with the same tool: header `Confirm`,
  question `The dashboard will cover every resource in <names>. Is that right?`, options `Yes`
  (`Save these subscriptions and continue setup.`) and `No` (`Ask me again.`). When more than 5
  are picked, name the first 3 and then "and <count-3> more" in the question. On No, or if
  anything typed does not match, ask the subscription question again. No empty, unknown,
  disabled or out-of-tenant selection.

  **More than 20 picked** (including `All <N> subscriptions`): every dashboard refresh runs
  separate cost queries for each subscription, so it will be slow and may be throttled. Instead
  of the Confirm question above, ask with the same tool: header `Confirm`, question `<count>
  subscriptions is a lot. Each dashboard refresh will be slow and Azure may throttle it, so some
  sections can show partial data. Continue?`, options `Yes, continue` (`Save all <count>
  subscriptions and continue setup.`) and `Pick fewer` (`Ask me again.`). On Pick fewer, ask
  the subscription question again.
  Explain that this includes all resources, including unmanaged resources, in exactly those
  subscriptions, not the whole tenant or future subscriptions. Pass `--scope-mode subscriptions`
  and repeat `--dashboard-scope /subscriptions/<guid>` for every confirmed subscription to
  `discover` and `task-plan`. Also pass `--subscriptions-json <subscriptions.json>` and
  `--tenant-id <verified agent tenant ID>` to `discover`. The inventory establishes selectable
  choices only: it does not prove access for the agent identity or the ARM MCP connector user.
  Do not change managedResources.

Apart from confirming the selected subscription list, no other setup questions are necessary.
Use the default schedules, no email and no GitHub
correlation unless supplied. Never ask for secrets.

## Ground rules

- **Grant roles only on behalf of the user (OBO).** Run only `grant-plan`'s printed
  `az role assignment create` commands with the Azure CLI **write** tool. The identity cannot grant
  roles; the platform prompts the signed-in user for permission and runs the approved command as
  that user. Never use the terminal for `az`, or a separate role-assignment tool.
- Grant only **Reader** on the agent and **Cost Management Reader** on the selected cost scopes.
  These are Azure RBAC roles, not an Entra group. Never grant Owner, Contributor or User Access
  Administrator to the agent. Do not automatically grant more roles for optional telemetry.
- **Check roles by listing assignments**, including inherited assignments, not by trying reads
  that may silently retry as the user. Scheduled reads need the agent identity's own access.
- `SKILL_DIR` is this skill's sandbox path. `setup.py` is offline and makes no service calls.
  Keep working files in `tmp/finops-setup/`.
- The ARM MCP connector runs as the identity configured on it. Configured as documented (managed
  identity = the agent's identity), the agent's role grants also cover it. If it is configured
  with a different identity, OBO grants to the agent do not cover it; check and disclose both.

## Step 1: Discover

1. Get `AGENT_RESOURCE_ID` from identity context. With the Azure CLI read tool and explicit agent
   subscription, run `az account show --query user.assignedIdentityInfo -o tsv` and
   `az resource show --ids <AGENT_RESOURCE_ID> -o json`. Save the latter to
   `tmp/finops-setup/agent.json`. A permission prompt to read the agent itself may be expected.
2. Run `python3 $SKILL_DIR/setup.py discover --agent-json tmp/finops-setup/agent.json
   --identity-info "<value>" <selected scope flags> > tmp/finops-setup/discovery.json`.
   In Everything or Selected subscriptions mode, also pass `--tenant-id <verified agent subscription tenant ID>` to discover
   (not task-plan). It must match `identity.tenantId` when present and the selected root, so a
   wrong-tenant grant plan is rejected before any OBO write. Selected subscriptions additionally
   requires `--subscriptions-json` with the agent-visible inventory saved above.
3. Managed mode with empty/malformed managedResources fails closed: ask the user to configure
   **Settings > Managed resources**, then re-run setup. Everything and Selected subscriptions can work without managedResources;
   in that case create only the dashboard task (`--only dashboard-report`) and disclose that
   anomaly alerts require managedResources. Malformed nonempty managedResources still fails.
4. For Everything, verify the root identity against the agent tenant and attempt a complete
   recursive hierarchy read. If permission is missing, proceed to the explicit OBO grant in step 2;
   never treat a partial subscription inventory as Everything.
5. In Selected subscriptions mode, discovery validates each selected ID's tenant and Enabled state.
   `selectableSubscriptions` and `defaultSubscriptionScope` are UI hints, not permission evidence.
   `accessVerification` remains pending until independent role checks and cost probes succeed.

## Step 2: Check roles and obtain OBO consent

1. Run each discovery `requirements[].checkCommand` with the Azure CLI read tool. Save raw JSON
   to `tmp/finops-setup/checks/<key>.json`; don't save successful-looking output on errors.
2. Run `python3 $SKILL_DIR/setup.py grant-plan --discovery tmp/finops-setup/discovery.json
   --checks-dir tmp/finops-setup/checks > tmp/finops-setup/grants.json`.
3. If grants are empty, report permissions already in place. Otherwise explain the exact principal,
   roles and scopes, then execute each printed command with the Azure CLI **write** tool.
   For **Everything**, explicitly say:

   > To query costs for Everything, I need to assign my managed identity `<principalId>` the
   > **Cost Management Reader** Azure RBAC role at tenant root `<rootScope>`, inherited by all
   > subscriptions, including future ones. This is read-only cost access, not permission to change
   > resources. Approve the following on-behalf-of (OBO) permission prompt to grant this access.

   Also disclose any Reader grant on the agent and cost grants needed for the separate
   managed-resource anomaly task. Do not promise that there will be exactly one platform prompt.
   For **Selected subscriptions**, explain and obtain OBO consent for **Cost Management Reader**
   on each exact selected subscription for the resolved agent principal, plus any separate
   managed-resource anomaly scopes printed by the plan. No tenant root grant is needed for
   the dashboard. Never grant a broader scope just because some selected subscriptions fail.
   For a managed resource group, grant at that resource group, not its parent subscription.
   The UsageDetails fallback may require broader subscription access; disclose the limitation
   and obtain separate explicit consent before requesting any broader access. If consent is not
   given, leave the fallback unavailable rather than widening access.
4. Success or "role assignment already exists" is done. If consent is declined, do not retry,
   change scope, or execute a grant elsewhere. If the user lacks grant rights, generate
   `python3 $SKILL_DIR/setup.py grant-script --discovery tmp/finops-setup/discovery.json
   --checks-dir tmp/finops-setup/checks > tmp/finops-setup/finops-rbac.sh`.
   Offer this **reviewable download only** for an authorized Owner / User Access Administrator.
   This fallback preserves Everything or Selected subscriptions and supports either system- or
   user-assigned principal IDs. Never use the old managed-only `rbac-script` for either mode.
5. Re-list assignments after grants. If access or hierarchy discovery remains blocked, mark
   pending, skip the immediate build and don't claim coverage. Do not query under the user's
   identity to disguise missing agent access. EA AO-view-charges / MCA Azure-charges policy may
   also need enabling by a billing administrator; a role grant alone doesn't override it.

## Step 3: Check the cost connector

Determine the saved or explicitly selected cost currency before probing; an omitted currency
preserves the existing choice (USD for a new or legacy setup). After scope and roles are confirmed,
resolve the effective subscription/RG scopes (including fresh descendants for Everything). Verify
agent cost-read assignments and probe **every resolved effective** cost scope independently; a
first-scope sample cannot establish coverage of the others.

**GBP:** require `*_query_costs` on every resolved effective scope. Probe a small seven-day native
`PreTaxCost` query on each scope and inspect its returned `Currency` and cost rows (including the
currency in any coverage result). Require exactly one GBP currency, with no missing, mixed or USD
currency; an empty response without verifiable GBP currency is not proof of access. If the connector
is missing, its token is rejected, access is denied, the probe returns a server error after retry
twice, or native GBP is unavailable on any scope, leave setup pending: no immediate build, no success
claim, and no silently reduced scope. Disclose the affected scopes and error/correlation ID where
available; configure or repair the connector and retry the native probes. The USD-only UsageDetails
fallback cannot count as GBP cost access, even when it succeeds under the agent identity. Never
switch GBP setup to the USD fallback, convert or relabel its amounts.

**USD:** look for `*_query_costs`. If missing, disclose the UsageDetails fallback rather than
stopping setup. Probe a small seven-day query on every resolved effective scope. If the connector
is missing, verify the disclosed UsageDetails fallback on every scope under the agent identity.
Missing, denied or incomplete access on any scope leaves setup pending: no immediate build,
no success claim and no silently reduced selection. Authentication errors mean the connector's
token is rejected (wrong authentication type or token scope); authorization errors mean the
connector identity lacks cost access. HTTP 5xx / "An unexpected error occurred" responses are
ARM MCP server errors, not access problems: retry twice, then verify the UsageDetails fallback
instead and tell the user (with the correlation ID) that the dashboard will use it until the
server recovers.

Configure through **Plugins > azure-finops > Connectors > Configure**: authentication
**Managed identity** (the agent's identity), and replace the default token scope with
`api://22bfbae3-f4e7-485f-be43-8cee15065084/.default`. OAuth fails because the server does not
support dynamic client registration. Select only read tools (`query_costs`, `forecast_costs`,
`list_budgets`, `get_budget`, `list_dimensions`, `list_alerts`, `get_resource`,
`get_retail_prices`, and supported read-only benefit/container tools listed by
finops-managed-scope). Deselect write tools.

Everything uses fresh root descendants every run, with cost queries at descendant subscription
scope to avoid management-group billing-agreement query restrictions. Connector access must cover
those subscriptions too. Never silently narrow to the connector user's visible subscriptions.
Selected subscriptions never expands to caller/connector-visible inventory or newly added
subscriptions; changing the list requires explicit setup confirmation.

## Step 4: Plan tasks

1. Call ListScheduledTasks (`currentThreadOnly=false`), save raw output to
   `tmp/finops-setup/existing.json`.
2. Run `python3 $SKILL_DIR/setup.py task-plan --agent-resource-id <AGENT_RESOURCE_ID>
   --existing tmp/finops-setup/existing.json <selected scope flags>
   [--alert-email <e>] [--github-repo <owner/repo>] [--cost-currency GBP]
   > tmp/finops-setup/plan.json`.
   The plan embeds a versioned setup record and installed-plugin fingerprint in the dashboard task
   prompt. Omitted email, repository, currency and schedule values are preserved from the existing
   setup (USD on legacy/new setups). Pass `--cost-currency GBP` only on the user's explicit GBP
   choice, including when changing an existing USD setup. Do not infer currency from locale, tenant,
   billing account or scope. Pass an explicit empty email or repository only when the user asks to
   turn that option off.
3. Copy each task's strings exactly; never paraphrase `agentPrompt`.
   Create via CreateScheduledMonitoringTask with `useCurrentThread=false`, then
   UpdateScheduledTask with `agentMode="review", threadGrouping="new"`.
   Update existing tasks with the planned cron and prompt, and explicitly enforce `agentMode="review"`
   on updated or unchanged tasks too. Skip only unchanged content, not this safety setting.
4. Schedule one **dashboard-report** task at **14:30 UTC daily**, and a separate managed-resource
   **cost-anomaly** alert at **14:00 UTC daily**. Only the dashboard task saves a report.
5. **Migration:** create/update the replacement task first. Build the dashboard in step 5 and verify
   SaveReport returned its ID/version **before** cancelling `plan.retire` entries. On failure retain
   the old schedules and disclose migration pending; do not remove working reports first. Retire
   only the exact old task names in the manifest, not custom tasks. Never delete existing historical
   reports automatically; tell the user they remain as old snapshots with no future refresh once
   migration completes.

Review mode prevents unattended Azure writes; report snapshots need no Azure write access.

## Step 5: Build the single dashboard now

Run the exact **`dashboard-report`** agentPrompt, even if its task action is unchanged. Say
"Building your consolidated FinOps dashboard." It renders all sections via
`build_dashboard_model` and `write_report`, then calls SaveReport once with `allowedTools: []`.

If fresh cost permissions haven't propagated, wait about two minutes and retry once. If still
denied, mark pending; do not save an all-healthy empty dashboard. Optional source failures retain
their tab, reason and next action; they do not prevent the core dashboard from being saved.
For managedResources-empty Everything or Selected subscriptions setups, do not run the managed-only anomaly task.

Reuse the exact-name **FinOps: Dashboard** report ID. Duplicate exact names are an explicit conflict,
not permission to choose or create another. Verify the saved version, then complete task retirement.
After a successful save, refresh `existing.json`, rerun `task-plan` with `--mark-applied`, and
update the dashboard task with its exact returned prompt. This records the plugin revision only
after the report is verified. Do not mark the revision applied when the report save fails.
This is a scheduled static snapshot with local tab/search/print interactions, not browser-time Azure
access or real-time billing. In GBP mode verify native PreTaxCost and exactly one GBP currency in
all included results; never relabel USD or fall back to USD. Keep all 18 tabs, explicitly marking
USD-only analyzers unavailable rather than feeding them GBP amounts. If the renderer cannot safely
save GBP without USD labeling, leave the build pending and disclose the incompatible contract.

## Step 6: Summary

Summarize identity, **chosen dashboard scope and exact boundary**, OBO grants made or pending,
connector identity/status, created/updated/retired task counts, saved dashboard ID/version, last
refresh time, and partial/unavailable sections with remediation. Link/open the one report under
**Operations Hub > Live Reports > FinOps: Dashboard**. Do not say "all aspects implemented" when
sources or integrations are missing. If the dashboard scope is not Managed resources, add one line:
"Anomaly alerts still cover only managed resources." If the scope is Selected subscriptions or
Whole subscription, also add: "To include another subscription later, give this agent Reader on it
(Settings, Managed resources), then run setup again."

Mention email/GitHub opt-ins once. Do not email cost details to an inferred recipient. Do not claim
client-side filters restrict access: every report viewer can inspect the whole saved snapshot.

## On request only

- Email / GitHub correlation: re-run task-plan with the opt-in. Preserve the existing
  DASHBOARD_POLICY_JSON; omitted scope flags preserve it deterministically. If the old policy is
  missing/malformed, stop and ask the mandatory scope question again. Email is sent by the anomaly
  task, not duplicated by the dashboard.
- Schedule: use `--cron dashboard-report="<five-field cron>"` (or `cost-anomaly`).
- Currency: an explicit request for native GBP uses `--cost-currency GBP` on task-plan, even for an
  existing setup; omit it on later updates to preserve the saved choice. Re-run step 5 and verify
  the rebuilt report before marking the revision applied. Never change dashboard scope just to
  change currency.
- Read-only subagent: use `subagent-yaml --agent-resource-id <id>` with the documented optional
  `--python-tool` and `--arm-mcp-connection`. Save for download; the user adds it in Agent Canvas.
  Its standalone requests remain managed-only; it is not the Everything or Selected subscriptions dashboard task runner.
- The legacy `rbac-script --agent-resource-id <id> --client-id <id>` remains for managed-only,
  user-assigned-identity compatibility. Prefer the discovery-based `grant-script`.

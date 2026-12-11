---
name: azure_service_health_triage
description: Triage Azure Service Health events (service issues, planned maintenance, health/security advisories, retirements) for the subscriptions in scope. Finds active and changed events, maps each one to confirmed and potentially exposed customer resources, checks Resource Health, classifies impact and priority, recommends actions, de-duplicates and sends communications, records every run/event/communication in the ServiceNow ledger, and re-checks open events until they are resolved. Use for the daily or weekly Service Health digest, when a Service Health alert fires, or when asked "are we affected by Tracking ID X".
---

# Azure Service Health triage

This skill covers five modes. Pick one from the request before you start:

| Mode | Trigger | Window | Output |
|---|---|---|---|
| `daily` | Scheduled task | From the last successful `daily` run to now | Digest + one message per new or changed event that needs attention |
| `weekly` | Scheduled task | Last 7 days, **read from the ledger** | Weekly report (no new Azure queries except the Step 9 resolution check) |
| `recheck` | Scheduled task every 30 min | Ledger events that are open, P1/P2, `ServiceIssue` | Steps 1–9 for those Tracking IDs only, no digest |
| `alert` | Service Health alert → HTTP trigger / incident | The Tracking ID in the payload (`data.alertContext.properties.trackingId` in the common alert schema) | Single-event triage |
| `on-demand` | User gives a Tracking ID | That Tracking ID | Single-event triage |

## Required tools and configuration

- `RunAzCliReadCommands` for `az graph query` and `az account list-locations`.
- The ServiceNow ledger tool (Python tool or ServiceNow MCP). In this skill it is called `servicehealth_ledger`; use the real tool name. It must support: `start_run`, `finish_run`, `get_last_success`, `get_event`, `upsert_event`, `list_open_events`, `find_communication`, `record_communication`.
  - `upsert_event` merges the given fields into the stored event, merging nested maps such as `teams_threads` key by key.
  - `record_communication(key, ...)` must be atomic on `key`: it creates the record, or takes over an existing one only if that record is `failed` or has been `sending` for more than 30 minutes (a crashed run). In every other case it is rejected.
  - The ledger lives in its **own ServiceNow table** (or is excluded from the RCA agent's response-plan filters). Never write ledger records as `incident` records that the RCA agent ingests.
- The Teams connector (post + reply). Use a shared non-personal account: a connector signed in as a person posts under that person's name.
- Configuration (store in the ledger or a knowledge file, not in this text):
  - `regions_in_scope`: region codes for the current rollout phase, for example `spaincentral` plus any other region where the in-scope production workloads run.
  - `audiences`: event type / priority / region set → Teams channel and language.
  - `review_channel`: internal operations channel for the human review step.
  - `security_contact`: channel or distribution list for security advisories.
- Service map: [service-type-map.md](service-type-map.md) (Service Health service name → resource types).
- Permissions: Reader **at subscription scope** on every subscription in scope. Service Health events are subscription-level resources: Reader granted only on resource groups returns zero events without any error (Step 1 preflight catches this). Security advisory details and impacted resources may need an extra permission beyond Reader; if those fields come back empty for a security advisory, say "details restricted", never "no impact".
- Run every scheduled task in **Autonomous** mode, one new thread per run. In Review mode every Teams post needs its own approval ("approve for this thread" doesn't carry over to later posts), so an unattended run stalls. Custom tools such as the ledger tool are not gated.
- Scheduled tasks are marked Failed and stop after 3 consecutive failures. Check the task status in the weekly report.
- Normalize every Tracking ID with `toupper()` before comparing or storing it. Ledger keys are upper case.

## Hard rules

1. **Never say "not affected"** unless the confirmed-impact query AND the service/region exposure match both returned empty, and the service was found in the service map. Always state the scope you searched (subscriptions, regions, time window).
2. **Unmapped service = needs review**, never "no exposure".
3. **Security advisories always go to `security_contact`**, whatever their exposure.
4. **Recommend, never execute.** No changes to Azure resources.
5. **Quote the Tracking ID** in every message and ledger record.
6. **Do not send twice.** Check the ledger before every send (Step 8).
7. **Do not advance the window on failure.** If a query or ledger step fails, record the run as `failed` with the error and stop sending; the next run re-covers the same window. Two exceptions: a ledger call rejected for malformed arguments (an argument error, not a ServiceNow failure) is corrected and retried once before it counts as a failure; and a failed Teams post is recorded as `failed` and the run continues (it ends `partial`, Step 10). A failed send is retried because Step 8 selects events by *missing sent communication record*, not by "changed since last run".
8. **Phase rule (human review):** first communications go to `review_channel` with ledger approval `pending_review`. Only send to the wider audience for events a human has marked `approved` in the ledger.
9. Do not rewrite the queries below on each run. If one fails, fix the parameter values, not the logic, and report the error. Read Azure only through the `az graph query` commands in this skill: service-specific commands such as `az webapp show` can need more than Reader and stop an unattended run waiting for authorization.
10. **Paging everywhere.** Every `az graph query` in this skill uses `--first 1000` and repeats with `--skip-token` until it is empty. Never treat a truncated page as the full result.
11. **Keep the `mv-expand ... limit 400`.** Resource Graph silently stops `mv-expand` at 128 items per row without it, and events list up to ~80 services or regions.

## Step 0: Start the run and get the window

1. `servicehealth_ledger.start_run(mode)` → `run_id`.
2. For `daily`: `window_start = servicehealth_ledger.get_last_success("daily").window_end`. If there is none, use now − 24h. `window_end = now`. If the gap is more than 24h, say in the digest that this run catches up missed runs.
3. For `weekly`: run Step 9, then go to Step 10.
4. For `recheck`: the Tracking IDs are the ledger's open P1/P2 `ServiceIssue` events. Use the Step 1 Tracking ID filter.

## Step 1: Get active and changed events (one row per Tracking ID)

Preflight (first run of every thread): confirm that Service Health is readable in each subscription in scope.

```kusto
ServiceHealthResources
| where type =~ 'Microsoft.ResourceHealth/events'
| summarize events = count() by subscriptionId
```

Resource Graph keeps about 90 days of events, and nearly every subscription receives broadcast advisories and retirements. A subscription in scope that is missing from this result almost always means Reader is granted only on resource groups, not on the subscription. Record the run as `failed` with "no Service Health access for <subscription>" and stop. Never report "no events" for that subscription.

Run with `az graph query -q "<query>" --subscriptions <ids> --first 1000`. If the result has a `skip_token`, repeat with `--skip-token` until it is empty.

```kusto
ServiceHealthResources
| where type =~ 'Microsoft.ResourceHealth/events'
| extend p = properties
| extend TrackingId = toupper(tostring(p.TrackingId)),
         EventType = tostring(p.EventType),
         EventSubType = tostring(p.EventSubType),
         Status = tostring(p.Status),
         Title = tostring(p.Title),
         Summary = tostring(p.Summary),
         ExternalIncidentId = tostring(p.ExternalIncidentId),
         Impact = p.Impact,
         ImpactStart = todatetime(tolong(p.ImpactStartTime)),
         ImpactMitigation = todatetime(tolong(p.ImpactMitigationTime)),
         LastUpdate = todatetime(tolong(p.LastUpdateTime))
| where EventType in ('ServiceIssue', 'HealthAdvisory', 'SecurityAdvisory', 'PlannedMaintenance')
| where (EventType == 'ServiceIssue' and Status == 'Active')
     or (EventType in ('HealthAdvisory', 'SecurityAdvisory', 'PlannedMaintenance') and ImpactMitigation > now())
     or LastUpdate >= datetime(<window_start>)
// alert / on-demand / recheck: replace the three lines above with  | where TrackingId in~ (<tracking ids>)
| summarize Subscriptions = make_set(subscriptionId), arg_max(LastUpdate, *) by TrackingId
| project TrackingId, EventType, EventSubType, Status, Title, Summary, ExternalIncidentId, Impact,
          ImpactStart, ImpactMitigation, LastUpdate, Subscriptions
```

Checks before continuing:
- The time fields are .NET ticks (for example `639294999468730000`), which `todatetime(tolong(...))` converts correctly. If `LastUpdate` or `ImpactStart` is empty on every row, the conversion is wrong: stop and report it. Do not report "no events".
- `arg_max(LastUpdate, *)` combined with `make_set` works in Resource Graph; do not split it.
- `Billing` events (price changes) are out of scope for this skill and are filtered out.
- Rows with a `LastUpdate` in the window and `Status == 'Resolved'` are kept: an incident can start and end between two daily runs.
- `Summary` is sometimes only a heading (common for PIRs). Then read `properties.Description` for that Tracking ID before writing the paraphrase in Step 8.
- Emerging issues are not in Resource Graph. Say so in the digest footer.

Then expand each event's impacted services and regions:

```kusto
ServiceHealthResources
| where type =~ 'Microsoft.ResourceHealth/events'
| extend TrackingId = toupper(tostring(properties.TrackingId))
| where TrackingId in~ (<tracking ids from Step 1>)
| mv-expand imp = properties.Impact limit 400
| extend Service = trim('[ ]+', tostring(imp.ImpactedService))
| mv-expand reg = imp.ImpactedRegions limit 400
| extend Region = tostring(reg.ImpactedRegion)
| distinct TrackingId, Service, Region
```

Convert region display names to codes with `az account list-locations --query "[].{name:name, displayName:displayName}"` (this command does not accept `--subscription`). Treat the regions `Global`, `Non-Regional` and an empty region as **all regions**.

Geography filter: keep an event if any of its regions is in `regions_in_scope`, or it is global/non-regional. Record dropped events in the ledger as `out_of_scope`, with their regions, so coverage can be widened later.

## Step 2: Confirmed impact (Microsoft's list)

```kusto
ServiceHealthResources
| where type =~ 'microsoft.resourcehealth/events/impactedresources'
| extend TrackingId = toupper(tostring(split(split(tolower(id), '/events/', 1)[0], '/impactedresources', 0)[0]))
| where TrackingId in~ (<tracking ids in scope>)
| project TrackingId, subscriptionId,
          targetResourceId = tolower(tostring(properties.targetResourceId)),
          targetResourceType = tostring(properties.targetResourceType),
          targetRegion = tostring(properties.targetRegion),
          resourceName = tostring(properties.resourceName),
          resourceGroup = tostring(properties.resourceGroup),
          impactStatus = tostring(properties.status)
| join kind=leftouter (
    Resources
    | project targetResourceId = tolower(id), location, tags
  ) on targetResourceId
| project TrackingId, subscriptionId, targetResourceId, targetResourceType, targetRegion,
          resourceName, resourceGroup, impactStatus, location, tags
```

Keep the `project` before the `join`: `ServiceHealthResources` has its own (empty) `name`, `resourceGroup` and `tags` columns, which would otherwise hide the values from `Resources`. An empty `location` after the join means the resource no longer exists or is outside the subscriptions in scope.

An empty result is normal for many events. It does **not** mean no impact; continue to Step 3.

For `PlannedMaintenance` on VMs, VM scale sets and dedicated hosts, also read `MaintenanceResources`. Resources found here are `confirmed`. Updates are matched on `notificationId` = Tracking ID, and host-level updates on `plannedMaintenanceId` = the event's `ExternalIncidentId` from Step 1:

```kusto
MaintenanceResources
| where type =~ 'microsoft.maintenance/updates'
| mv-expand u = properties.value limit 400
| extend notificationId = toupper(tostring(u.notificationId)),
         plannedMaintenanceId = tostring(u.properties.plannedMaintenanceId)
| where notificationId in~ (<PlannedMaintenance tracking ids>)
     or plannedMaintenanceId in (<their ExternalIncidentId values>)
| project subscriptionId, location,
          targetResourceId = tolower(coalesce(tostring(u.properties.resourceId), name)),
          notificationId, plannedMaintenanceId,
          maintenanceScope = tostring(u.maintenanceScope),
          impactType = tostring(u.impactType),
          status = tostring(u.status),
          notBefore = tostring(u.notBefore),
          endTimeUtc = tostring(u.endTimeUtc)
```

## Step 3: Potential exposure (service + region match)

For each event, look up every `Service` in [service-type-map.md](service-type-map.md), using the lookup rules at the top of that file:
- Mapped to resource types: run the query below.
- Mapped to `tenant-wide`: exposure = every subscription in scope; mark it `potential (tenant-wide)`.
- Not in the map: mark the event `unmapped – needs review` and add the service name to the digest's "Unmapped services" list.

```kusto
Resources
| where type in~ (<resource types from the map>)
| where location in~ (<event region codes ∩ regions_in_scope>) or location =~ 'global'   // omit for global/non-regional events
| project resourceId = tolower(id), name, type, kind, location, resourceGroup, subscriptionId, tags
```

Apply the `kind` or property filter from the map's **Notes** column (for example Functions keeps only `microsoft.web/sites` with `kind` containing `functionapp`). Remove resources already listed in Step 2. Use tags (`app`, `env`, `owner`, `criticality` or the customer's equivalents) to mark production and owners.

## Step 4: Resource Health signals (only for confirmed and potential resources)

```kusto
HealthResources
| where type =~ 'microsoft.resourcehealth/availabilitystatuses'
| extend resourceId = tolower(tostring(properties.targetResourceId))
| where resourceId in (<resource ids from Steps 2 and 3, lower case, in batches of up to 200>)
| project resourceId,
          state = tostring(properties.availabilityState),
          previousState = tostring(properties.previousAvailabilityState),
          occurred = todatetime(properties.occurredTime)
```

In Resource Graph, `availabilitystatuses` carries only `availabilityState`, `previousAvailabilityState`, `occurredTime`, `targetResourceId` and `targetResourceType`. The reason and summary of a state change are in the resource annotations below. If `occurred` is empty on every row, stop and report it.

The cause of a state change (customer- or platform-initiated) is in the resource annotations, which exist mainly for virtual machines:

```kusto
HealthResources
| where type =~ 'microsoft.resourcehealth/resourceannotations'
| extend resourceId = tolower(tostring(properties.targetResourceId))
| where resourceId in (<same resource ids>)
| project resourceId,
          context = tostring(properties.context),
          category = tostring(properties.category),
          annotationName = tostring(properties.annotationName),
          reason = tostring(properties.reason),
          summary = tostring(properties.summary),
          occurred = todatetime(properties.occurredTime)
```

`HealthResources` holds only the **current** state. A resource that was degraded and recovered between two runs looks `Available`. For `ServiceIssue` events, also read the state changes since `ImpactStart` from `HealthResourceChanges`. It keeps about 14 days of history; if `ImpactStart` is older, say that the history is incomplete.

```kusto
HealthResourceChanges
| where tostring(properties.targetResourceType) =~ 'microsoft.resourcehealth/availabilitystatuses'
| extend resourceId = tostring(split(tolower(tostring(properties.targetResourceId)), '/providers/microsoft.resourcehealth/availabilitystatuses/', 0)[0])
| where resourceId in (<same resource ids>)
| extend changeTime = todatetime(properties.changeAttributes.timestamp),
         newState = tostring(properties.changes['properties.availabilityState'].newValue),
         oldState = tostring(properties.changes['properties.availabilityState'].previousValue)
| where changeTime >= datetime(<ImpactStart>) and isnotempty(newState)
| project resourceId, changeTime, oldState, newState
| order by resourceId asc, changeTime asc
```

Interpretation:
- `Unavailable` or `Degraded` since the event's `ImpactStart` (current state or any change in `HealthResourceChanges`) = **signal**.
- If the resource annotation in the same period has `context == 'Customer Initiated'` (for example a user stop, restart or configuration update), it is **not** a platform signal. `Platform Initiated` with `category == 'Unplanned'` supports a platform signal.
- `Unknown` = report it as unknown, not as a signal and not as healthy.
- A resource missing from `HealthResources` = Resource Health does not cover that type. Say "no Resource Health data", never "healthy".
- Run extra checks (metrics, logs, recent deployments) only for resources with a signal.

## Step 5: Classify

Impact class (one per event, the highest that applies):

| Class | Rule |
|---|---|
| `confirmed` | Step 2 returned at least one resource in scope |
| `potential-with-signal` | Step 3 exposure and at least one Step 4 signal |
| `exposure-no-signal` | Step 3 exposure, no Step 4 signal |
| `unmapped` | No exposure found, and at least one service not in the service map |
| `no-exposure` | Steps 2 and 3 both empty and every service was mapped |

Separately from the class, set `needs_review = true` when **any** service is unmapped or security advisory details are restricted. One event can be `exposure-no-signal` and still need review for its unmapped service.

Priority:

| Priority | Rule |
|---|---|
| P1 | Active ServiceIssue, class `confirmed` or `potential-with-signal`, on a production resource |
| P2 | Active ServiceIssue with `exposure-no-signal` on production, or any `confirmed` / `potential-with-signal` on non-production, or a ServiceIssue **resolved since the last run** that was `confirmed` / `potential-with-signal` on production (retrospective notice; follow up on the PIR) |
| P3 | PlannedMaintenance or HealthAdvisory with exposure that is in progress or starts (`ImpactStart`) within 7 days; or a retirement (`EventSubType == 'Retirement'`) with exposure whose retirement date (`ImpactMitigation`) is within 90 days. For retirements `ImpactStart` is the announcement date: do not use it. |
| Info | Other resolved events, `no-exposure`, or advisories further in the future |
| Review | `needs_review = true` and no higher priority applies. If a higher priority applies, keep it and add the review note to the message. |

SecurityAdvisory: priority as above, but always also routed to `security_contact`.

## Step 6: Recommend actions

Use the customer's playbooks (knowledge files) for the service and priority. If there is no playbook, recommend only these categories and say that no playbook exists:
- Fail over or shift traffic for workloads that have a secondary region.
- Postpone deployments or changes on exposed resources until the event is mitigated.
- Notify the owners (from tags) of exposed production workloads.
- For planned maintenance and retirements: the owner, the deadline, and the required change.
- Open or update an internal ticket for P1/P2.

Never run any of these actions.

## Step 7: Compare with the ledger

For each event: `servicehealth_ledger.get_event(TrackingId)`.
- New event: `upsert_event` with all fields from Steps 1–6. Status `open` for P1, P2, P3, Review and security advisories; `info` for everything else (out-of-scope events are already `out_of_scope`). Only `open` events are re-checked in Step 9.
- Known event: compare `LastUpdate`, `Status`, impact class, priority and `needs_review` with the stored values, write the new values with `upsert_event`, and keep the differences for the "What changed" section. Do not keep the previous `approval` value if the priority went up: set it back to `pending_review`.
- Changed-or-not does **not** decide whether to send. Step 8 decides that from the communication records.

## Step 8: Communicate (with duplicate check)

Select every ledger event with status `open` that is P1, P2, P3, Review or a security advisory. This includes events that did not change but were approved since the last run, and events whose last send failed. For each one and each target audience:
1. Target audiences = `review_channel` always; plus `audiences` when the ledger `approval` field is `approved`; plus `security_contact` for security advisories. Approval is set by a human in the ledger record (`pending_review` → `approved`/`rejected`); the agent never sets it.
2. `key = TrackingId|LastUpdate|priority|impact class|kind|audience`: the six values joined with `|` and **no spaces**, `LastUpdate` exactly as Resource Graph returns it, and `audience` as the configured audience ID. Build it the same way every run, or the duplicate check misses. `kind` is `update` (this step) or `closing` (Step 9). Priority and class are in the key so a change in our assessment is sent even when Microsoft's `LastUpdate` did not move; `kind` keeps the closing reply from being swallowed by the last update. If `servicehealth_ledger.find_communication(key)` finds a record with status `sent`, skip.
3. Reserve the key before posting: `record_communication(key, run_id, channel, status = sending)`. The ledger rejects the key if another record for it is `sent`, or `sending` and less than 30 minutes old. If it is rejected, another run (for example `alert` and `daily` at the same time) is sending it: skip.
4. Read the event with `get_event`. If its `teams_threads` map holds a root message ID for this audience, **reply** to that thread with the update reply template. Otherwise post a new message with the new event post template, then store the new root message ID with `upsert_event(TrackingId, {teams_threads: {<audience>: <message id>}})`. Communication keys change with every update, so the thread ID must live on the event, not only on the communication record.
5. Update the record: status `sent`, `teams_message_id`, `content_hash` (SHA-256 of the posted HTML; record `not-computed` if no hashing tool is available, it is informational only), `sent_at`. If the post fails, set status `failed` with the error, and continue with the next event. A `failed` record does not block a retry in the next run: Step 3 takes it over.

### Message format (Teams HTML)

Fill the templates below exactly. Do not add, rename or reorder sections, and do not mention the ledger, keys, records or the agent itself in a message. Use only `p`, `br`, `strong`, `em`, `ul`, `ol`, `li`, `a`, `table`, `tr`, `th` and `td`, with no `style` or `class` attributes and no headings. Replace each `{slot}` and drop any line marked *(optional)* when it doesn't apply.

Writing rules:
- Plain words first. Internal codes (event type, impact class) appear only in the footer.
- Dates: `Mon 7 Dec 2026, 21:51 UTC (in 4 days)` in the bottom line, `7 Dec 21:51 UTC` elsewhere. No fractional seconds, no subscription GUIDs.
- Event link: `https://app.azure.com/h/{TrackingId}/{first 3 and last 3 characters of the subscription ID}` (Microsoft's documented Service Health short link), using the first subscription in the event's `Subscriptions`.
- `{title}`: a plain one-line title of at most about 70 characters, not Microsoft's title copied verbatim.
- Resource table: at most 10 rows, then a row `+{N} more` in the first cell. Put region in a row only if rows differ in region.

Priority badge (`{badge}`), and for security advisories put 🔒 in front of it:

| Priority | Badge |
|---|---|
| P1 | 🔴 P1 · Act now |
| P2 | 🟠 P2 · Act today |
| P3 | 🟡 P3 · Plan ahead |
| Info | 🔵 Info |
| Review | ⚪ Needs review |

"Are we affected?" answer (`{affected}`), from the impact class:

| Impact class | Answer |
|---|---|
| `confirmed` | **Yes.** Microsoft lists {N} of our resources ({names}). |
| `potential-with-signal` | **Probably.** {N} of our resources in the region show problems since it started. |
| `exposure-no-signal` | **Possibly.** We run {N} {service} resources in the region; none show problems. |
| `unmapped` | **Unknown.** We couldn't match {service} to our resources; someone needs to check. |
| `no-exposure` | **No.** Nothing of ours matched. |
| security details restricted | **Unknown.** Microsoft restricts the details; the security contact has been told. |

Event type in words (`{type}`): Service issue, Planned maintenance, Health advisory, Retirement (for `EventSubType == 'Retirement'`), Security advisory.

**New event post** (new thread, any audience):

```html
<p>{badge} · {type} · {services} · {regions}<br><strong>{title}</strong> · {TrackingId}</p>
<p><strong>Are we affected?</strong> {affected}<br><strong>What to do:</strong> {top action}<br><strong>By when:</strong> {deadline with relative time, or "Now" for an active P1/P2}<br><strong>Owner:</strong> {owner tags}</p>
<p><strong>What Microsoft says</strong><br>{two plain sentences paraphrasing the latest Summary}</p>
<p><strong>What changed:</strong> {change}</p>   (optional: only when re-posting because something changed)
<p><strong>Our resources</strong></p>
<table><tr><th>Resource</th><th>Why it's listed</th><th>Health now</th></tr><tr><td>{name}<br><em>{type in words} · {environment}</em></td><td>{Confirmed by Microsoft (…) | Runs {service} in the region | …}</td><td>{Available | Degraded | Unavailable | Unknown | No data}</td></tr></table>
<p><strong>Recommended actions</strong></p>
<ol><li>{action}</li>…</ol>   (at most 4; add "No playbook exists for this service; these are the default actions." only when true)
<p>📋 <strong>Review needed:</strong> this message is only in the review channel until someone approves it in the ledger.</p>   (optional: review channel while approval is pending_review)
<p><em><a href="{event link}">Open {TrackingId} in Azure Service Health</a> · {Status} · {Starts|Deadline} {date} · Microsoft updated {LastUpdate} · Searched {N} subscriptions, {regions} · Next check: {next check} · {priority}, {impact class}</em></p>
```

Skip the "Our resources" table for `no-exposure` and `unmapped` events. `{next check}` is the next `daily` run, or "in 30 minutes (recheck)" for active P1/P2 only if the `recheck` scheduled task exists and is enabled.

**Update reply** (reply in the existing thread):

```html
<p>🔄 <strong>Update · {TrackingId}</strong> · {priority unchanged ({badge}) | priority raised/lowered {old badge} → {new badge}}</p>
<p><strong>What changed:</strong> {one or two sentences: Microsoft's update, or our assessment change, or "Nothing from Microsoft since {date}. This is a reminder: …"}<br><strong>Are we affected?</strong> {affected}   (optional: only if changed)<br><strong>What to do now:</strong> {action}   (or "Still to do:" when unchanged)<br><strong>By when:</strong> {deadline}   (optional: only if changed)</p>
<p><em>Microsoft updated {LastUpdate} · Next check: {next check}</em></p>
```

Every field this step requires is still in the messages: the summary (Tracking ID, type, status, impact class, priority) is in the first line, the answer and the footer; the Azure event (title, services, regions, start, latest update, paraphrase) is in the first line, "What Microsoft says" and the footer; "What changed" is in the update reply; exposure (resource, type, environment, Resource Health, confirmed/potential) is in "Our resources"; business impact is in "Owner" and the resource rows; actions are in "What to do" and "Recommended actions"; scope searched and next check are in the footer.

## Step 9: Resolution check (every daily, weekly and recheck run)

For each event from `servicehealth_ledger.list_open_events()`, close it only when **all** of these are true:
- Microsoft shows `Status == 'Resolved'`, or `ImpactMitigation` is in the past (re-run Step 1 for that Tracking ID).
- Resource Health is `Available` for every resource that had a signal (re-run Step 4).
- The follow-up actions linked in ServiceNow are closed. They are the records whose `<follow-up link field>` holds this Tracking ID (fill in the real table and field). If none are linked, this condition is true.

Then set the ledger status to `resolved` and send a closing reply to the `teams_threads` root message of every audience that received an update (Step 8 duplicate check with `kind = closing`). If only some conditions are true, keep it open and list what is still pending in the digest.

Closing reply template (same HTML rules as Step 8):

```html
<p>✅ <strong>Resolved · {TrackingId}</strong> · closing this thread</p>
<p><strong>Outcome:</strong> {Microsoft's status, e.g. "Microsoft finished the maintenance on 9 Dec"}. {Resource Health of the resources that had a signal, or of the listed resources}, and {no follow-up actions are open | N follow-up actions closed}.<br><strong>Impact we saw:</strong> {None recorded | short summary}</p>
<p><em>Closed by the {mode} run on {date} · <a href="{event link}">Open in Azure Service Health</a></em></p>
```

## Step 10: Digest, weekly report and finishing the run

Daily digest (a new post to `review_channel`, with the Step 8 duplicate check and `key = DIGEST|mode|window_start|window_end|review_channel`, same format rules). It must cover: counts of new, changed and resolved events; open events with their priority, action and deadline; events still waiting on resolution conditions; unmapped services, out-of-scope events by region and restricted security advisories; a catch-up notice if the window was more than 24h; and a footer with the scope searched and the note that emerging issues are not covered. Use this template (same HTML rules as Step 8):

```html
<p>📰 <strong>Service Health daily digest · {date}</strong><br><strong>{N} need action</strong> · {new} new · {changed} changed · {resolved} resolved · {nothing urgent | ⚠ {N} urgent}</p>
<p>⏱ This digest catches up on {hours} hours of missed runs.</p>   (optional: window over 24h)
<p><strong>Needs action</strong> (soonest first)</p>
<ul><li>{badge} <strong>{TrackingId}</strong> · {short title}<br>Affected: <strong>{Yes|Probably|Possibly|Unknown}</strong> · {action} · <strong>by {deadline}</strong> ({relative}) · {📋 awaiting review}</li>…</ul>   (open P1, P2, P3 and Review events)
<p><strong>Still open, waiting on</strong></p><ul><li>{TrackingId} · {pending resolution conditions}</li>…</ul>   (optional)
<p><strong>For awareness</strong> (no action now)</p><ul><li>🔵 {TrackingId} · {short title} · {date} · {affected answer, short}</li>…</ul>   (optional: Info events)
<p><strong>Resolved since the last digest</strong></p><ul><li>✅ {TrackingId} · {short title}</li>…</ul>   (optional)
<p><strong>Not in our regions:</strong> {N} events ({regions}) · no action<br><strong>Gaps:</strong> {unmapped services and restricted security advisories, or "none (no unmapped services or restricted security advisories)"}</p>
<p><em>Covers {window start} to {window end} UTC · {N} subscriptions · {regions} · Emerging issues are not covered · Next digest: {next daily run}</em></p>
```

The badge in "Needs action" is shortened to the emoji plus priority, for example `🟡 P3`.

Weekly report: built **only from the ledger** for the last 7 days: events by type and priority, time from Microsoft's first notice to our first communication, open versus resolved, upcoming maintenance and retirements, and unmapped services to add to the map.

Finish: `servicehealth_ledger.finish_run(run_id, status, window_start, window_end, events_seen, messages_sent, errors)`. Use `status = succeeded` only if every step ran. Use `partial` if some sends failed but every query succeeded, and `failed` otherwise. Only a `succeeded` run moves the window forward.

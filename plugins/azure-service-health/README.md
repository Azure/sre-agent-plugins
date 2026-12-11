# Azure Service Health Plugin

Service Health triage for Azure SRE Agent. The skill turns Azure Service Health events into prioritized, de-duplicated communications about **your** resources, and follows each event until it is resolved.

## Skills included

| Skill | Description |
|-------|-------------|
| `azure_service_health_triage` | Daily and weekly Service Health digest, alert-driven and on-demand triage by Tracking ID, and 30-minute re-checks of open P1/P2 service issues |

## What it does

1. Reads active and changed events (service issues, planned maintenance, health and security advisories, retirements) from Azure Resource Graph.
2. Maps each event to **confirmed** impacted resources (Microsoft's list, plus maintenance updates) and **potentially exposed** resources (service + region match through [`service-type-map.md`](skills/azure_service_health_triage/service-type-map.md)).
3. Checks Resource Health, including state changes since the impact started.
4. Classifies impact and priority (P1, P2, P3, Review, Info) and recommends actions. It never changes Azure resources.
5. Records every run, event and message in a ServiceNow ledger, and posts to Teams with fixed, readable message templates and a duplicate check. Updates go as replies in the event's original thread.
6. Closes events only when Microsoft has resolved them, Resource Health has recovered and follow-up actions are done.

## Prerequisites

- Azure SRE Agent with the built-in `RunAzCliReadCommands` tool.
- **Reader at subscription scope** on every subscription in scope. Reader granted only on resource groups returns no Service Health events at all; the skill's preflight stops the run when this happens. Security advisory details can need more than Reader; the skill reports them as "details restricted".
- A **ServiceNow ledger tool** (Python tool or ServiceNow MCP) in its own table, with these operations: `start_run`, `finish_run`, `get_last_success`, `get_event`, `upsert_event`, `list_open_events`, `find_communication`, `record_communication`. `record_communication` must be atomic on its key. The built-in SRE Agent ServiceNow incident integration does **not** provide these operations (its tools only read and update `incident` records), so a custom tool is required. See the skill's *Required tools and configuration* section.
- A **Teams connector** (post and reply) on a shared, non-personal account.
- Configuration in the ledger or a knowledge file: `regions_in_scope`, `audiences`, `review_channel`, `security_contact`.

This plugin does not ship an MCP server configuration: the ServiceNow ledger and the Teams connector are set up in your SRE Agent.

## Scheduled tasks

| Task | Schedule | Mode |
|------|----------|------|
| Daily digest | Once a day | `daily` |
| Weekly report | Once a week | `weekly` |
| Re-check | Every 30 minutes | `recheck` |

Run every scheduled task in **Autonomous** mode, one new thread per run. Service Health alerts can start the `alert` mode through an HTTP trigger or incident.

## Usage

- "Run the daily Service Health digest"
- "Are we affected by Tracking ID ABCD-123?"
- "Give me the weekly Service Health report"

## Known limitations (v0)

- **Routing is by event, not by owner.** Messages go to the `audiences` channels by event type, priority and region. Owner tags are shown in messages but are not used to route them.
- **Any Microsoft update triggers a message.** An update is sent whenever Microsoft's `LastUpdate` changes, even if nothing material changed.
- **No muting or grouping.** There is no per-service mute list, and related events are not grouped.
- **Light diagnostics.** Metrics, log and deployment checks for resources with a signal are only loosely specified.
- **Limited context.** There is no application dependency map, and no lookup of related ServiceNow incidents or change requests.
- **Teams posts as a person.** The Teams connector posts as its signed-in user. Use a shared, non-personal account.
- **Unique key enforcement.** If the ledger's unique key is enforced by a ServiceNow business rule rather than a database index, two runs inserting the same key at the same moment can both succeed.
- **Review mode.** In Review mode each Teams post needs its own approval ("approve for this thread" doesn't carry over to later posts), so a scheduled run stops at every post. Run scheduled tasks in Autonomous mode. Custom tools such as the ledger tool are not gated.
- **Paths not yet exercised against live data:** P1/P2 service issues, `recheck` and `weekly` modes, security advisories, closing replies, and alert-triggered runs. They are covered by mock tests only.

## Roadmap (v1)

1. **Owner-based routing.** An `owner_routing` setting maps a tag (team, owner or app), subscription or resource group to a channel. Each team gets a post listing only its own resources, and untagged resources fall back to `review_channel`.
2. **Less noise.** Send updates only on a material change, and add a per-service mute list.
3. **More context.** Look up related ServiceNow incidents and changes, and specify the metric and log checks per service.

## License

MIT

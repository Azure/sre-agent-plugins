---
name: druva_protection_coverage
description: Load this skill to find important resources that are not protected by Druva, or whose Druva backups are stale. Compares what Druva protects with the resources in the environment and proposes how to close the gaps. Use when asked about backup coverage, unprotected resources, protection gaps, or whether new resources are being backed up.
---

# Druva Protection Coverage

Use this skill together with `druva_data_protection`, which explains how to call the Druva MCP tools and the guardrails that apply.

## What counts as protected

A resource is **protected** when Druva backs it up under an active backup policy or plan **and** it has a successful backup within its expected schedule. Report three states:

| State | Meaning |
|-------|---------|
| **Protected** | In Druva, policy active, recent successful backup |
| **At risk** | In Druva, but the last successful backup is older than expected, backups keep failing, or the policy is paused or disabled |
| **Unprotected** | Not found in Druva, or found but not assigned to any backup policy |

## Workflow

### 1. Agree on scope
Ask what the user considers important if they have not said. Common choices are production resources (by tag or naming), specific workload types, specific accounts or scopes, or resources created recently (for example, in the last 24 hours or 7 days). Use the user's criteria. Do not invent your own.

### 2. Get the environment's list of resources
Use your own tools to list the resources in scope from the environment, with their names, types, identifiers, owners or tags, and creation time.

### 3. Get Druva's list of protected resources
Use `recommend_skill` and `retrieve_skill` to find the Druva skill that lists protected resources, and fetch, for the matching workload types:
- each resource Druva knows about, with its identifier and name
- its backup policy or plan and whether the policy is active
- the time of its last successful backup

### 4. Compare
- Match resources on the most reliable identifier both sides share (a resource ID first, then name plus location). Report any resource you could not match confidently instead of guessing.
- Classify each resource as protected, at risk, or unprotected.
- Note resources that Druva protects but that no longer exist in the environment. They may be deleted resources whose protection should be reviewed.

### 5. Propose how to close gaps
- **Unprotected:** propose adding the resource to a suitable existing Druva backup policy. Use the policy already applied to similar resources when there is a clear match, and say why you chose it.
- **At risk:** use `druva_backup_failure_investigation` for repeated failures, or point out a paused or disabled policy.
- If a Druva skill supports adding protection through `run_write`, list exactly which resources would be added to which policy and ask for approval before making any change. If not, give the user the list so a Druva admin can act on it.

## Output

1. **Summary**: how many resources are in scope, and how many are protected, at risk, and unprotected.
2. **Gaps table**: resource, type, owner or tag, state, last successful backup (if any), and proposed action. Put the most important first.
3. **Unmatched or orphaned**: resources you could not match, and Druva-protected resources no longer in the environment.
4. **Data freshness**: the time Druva's data was last refreshed, and when you listed the environment.

## Guardrails

- Never describe coverage as complete or guaranteed. Report only what both lists show at the time you checked.
- Newly created resources may not yet appear in Druva because discovery runs on a schedule. Call this out for resources created in the last few hours instead of reporting them as definite gaps.
- Do not add protection, change policies, or change the environment without explicit approval.

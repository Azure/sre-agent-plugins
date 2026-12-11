---
name: druva_recovery_readiness
description: Load this skill before a planned change, deployment, or maintenance to check whether the affected resources have a recent enough Druva recovery point to meet a recovery point objective (RPO). Gives a go or warn result per resource. Also use during an incident to find the latest Druva recovery point before a given time.
---

# Druva Recovery Readiness

Use this skill together with `druva_data_protection`, which explains how to call the Druva MCP tools and the guardrails that apply.

## Inputs

| Input | Source | Default |
|-------|--------|---------|
| Change or incident description | User | Required |
| Affected resources | User, or your own investigation of what the change touches | Required |
| RPO (maximum acceptable data loss) | User | Ask. Do not assume one. |
| Reference time | User (incident start, or "now" for a planned change) | Now |

If the user does not give an RPO, ask for it. Do not use a default value and do not infer it from the backup schedule. Druva may not return a configured RPO, so do not present the backup frequency as the RPO.

## Workflow

### 1. Confirm the resources
If the user describes a change rather than naming resources, use your own tools to work out which resources it affects (for example, the databases and VMs behind a service). Show the list and ask the user to confirm it before continuing.

### 2. Get the latest recovery point from Druva
For each resource, use the Druva skill for recovery points or backup status (find it with `recommend_skill`) to get:
- whether Druva protects the resource
- the most recent successful recovery point before the reference time, and its timestamp
- whether a backup is currently running or recently failed

### 3. Compare with the RPO
For each resource, compute the age of the latest recovery point: reference time minus recovery point time.

| Result | Condition |
|--------|-----------|
| **Go** | Protected, and the age of the latest recovery point is within the RPO |
| **Warn** | Protected, but the latest recovery point is older than the RPO, or the most recent backup failed |
| **Not protected** | Druva does not protect the resource |

### 4. Recommend
- **All go:** say the resources meet the RPO and give each recovery point's timestamp.
- **Any warn:** suggest taking a fresh backup through Druva before the change (only after approval, and only if a Druva skill supports starting one), then re-check. If a backup is failing, use `druva_backup_failure_investigation`.
- **Any not protected:** tell the user clearly that there is no Druva recovery point to fall back on, and suggest `druva_protection_coverage`.

Leave the decision to proceed with the user. Do not block or start the change yourself.

## During an incident

When the user needs to know what can be recovered (for example, after a bad change or data loss):
- Use the incident start time as the reference time.
- Give the latest Druva recovery point **before** that time for each affected resource, plus the next one or two older recovery points as fallbacks.
- Do not start a restore. Restores are outside this skill. Point the user to the Druva console or the restore procedure their Druva admin uses.

## Output

| Resource | Protected | Latest recovery point | Age | RPO | Result |
|----------|-----------|-----------------------|-----|-----|--------|

Follow the table with the recommendation and the time Druva's data was last refreshed.

## Guardrails

- Report timestamps exactly as Druva returns them, and state the time zone.
- A recovery point's age shows how recent it is, not whether its data is free of corruption or malware. Never call a recovery point clean or safe.
- If Druva's data may be stale (for example, the report refresh time is older than the RPO), say so, because the true latest recovery point may be newer than what you can see.

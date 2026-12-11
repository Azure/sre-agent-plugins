---
name: druva_data_protection
description: Load this skill for any question about Druva data protection — whether a resource is protected by Druva, backup job health, failed or skipped backups, workloads with no recent successful backup, and available Druva recovery points. Covers how to use the Druva MCP server tools and the guardrails for answering from Druva data. Use it before the other Druva skills.
---

# Druva Data Protection

Druva Data Security Cloud backs up workloads into an air-gapped, Druva-managed environment. This skill teaches you how to get trusted answers from the Druva MCP server about what is protected, how backups are doing, and what can be recovered.

Druva protects many workload types (cloud VMs and databases, Microsoft 365, endpoints, file servers, NAS, and more). Everything in this skill applies to every workload Druva protects.

## How the Druva MCP server works

The Druva MCP server does not expose one tool per question. It exposes a small set of general tools and keeps the detailed, always up-to-date instructions on the server as **Druva skills**. Some clients show the tool names with a prefix (for example `druva___run_read_script`); they are the same tools.

| Tool | Purpose |
|------|---------|
| `list_skills` | List every Druva skill the server offers |
| `recommend_skill` | Match a natural-language request to the most relevant Druva skill |
| `retrieve_skill` | Get the instructions, commands, and parameters for a Druva skill |
| `run_read` / `run_read_script` | Run a read-only script or command from a Druva skill and return its output |
| `run_write` / `run_write_script` | Run a non-destructive action from a Druva skill (for example, starting a backup or changing a setting) |

## Workflow

1. **Find the right Druva skill.** Call `recommend_skill` with the user's request in plain words. If the match is weak, call `list_skills` and pick the closest one.
2. **Read the skill.** Call `retrieve_skill` and follow its instructions exactly. Do not guess command names, report names, filter names, or parameters — take them from the skill. Only retrieve a large reference skill if a command fails.
3. **Fetch data.** Run the commands with `run_read`. When a skill uses reports, list the reports, read the report's schema, then fetch with filters that exist in that schema.
4. **Start broad, then narrow.** Use a sensible default time window (for example, the last 7 days for backup health). If a short window returns nothing, retry once with a wider window and say that you did.
5. **Answer from the output.** Lead with the most important finding, then the details. Use short tables for lists of resources or jobs.

Never ask the user for IDs or names that a Druva tool can list for you. Ask a short clarifying question only when the request is genuinely ambiguous (for example, two resources with the same name).

## Common questions

### Is a resource protected?
Look the resource up in Druva. Report:
- whether Druva protects it, and under which backup policy or plan
- the time of the last successful backup and the last failed backup, if any
- if it is not found, say so plainly and mention likely reasons to check (different name in Druva, different Druva organization or region, not yet discovered, or not protected)

### Backup health
Report failed, skipped, or partially successful jobs and workloads with no recent successful backup. Group them by workload type and by error so patterns are easy to see. Always state the time range you queried and the report's last refresh time.

### Recovery points
List the available Druva recovery points for the resource, newest first, with their timestamps. Also say which storage tier or location each recovery point is in, if Druva returns it. If the user asks about a specific time (for example, "before Tuesday 10:00"), name the closest recovery point before that time.

### Backup failures
Use the `druva_backup_failure_investigation` skill.

### Coverage gaps across the environment
Use the `druva_protection_coverage` skill.

### Readiness before a planned change
Use the `druva_recovery_readiness` skill.

## Guardrails

- **Only state facts that came from a Druva tool in this conversation.** Never estimate, round, average, or fill gaps with general knowledge. If a value (such as a configured RPO) is not returned, say it is not available.
- **Report data may lag.** Druva reports can be hours behind real time. State the time range and refresh time with every report-based answer. If the user needs a live status, say so and use a live command from the Druva skill if one exists.
- **Writes need explicit approval.** Before any `run_write` call, tell the user exactly what will change, on which resource, and ask for confirmation. Never claim an action was done unless the tool confirmed it.
- **No destructive actions.** The Druva MCP server does not delete backups, recovery points, or configuration. Do not try to work around this.
- **Do not judge recovery points as safe or clean.** A timestamp shows that a recovery point exists and how recent it is. It does not show that the data is free of malware or corruption. Only report a security status if a Druva tool returns one, and quote it as returned.
- **Respect the signed-in user's access.** The Druva MCP server acts as the user who signed in. If something is missing because of permissions, say so rather than implying it does not exist.

## When something goes wrong

Never reply with a bare "I couldn't retrieve that". Say which case applies:

| Case | What to say |
|------|-------------|
| Empty result | State the filter and time range used, for example "No backup jobs failed in the last 7 days." This is a valid answer. |
| 401 / 403 | The signed-in Druva user may lack the required role, or the sign-in expired. Suggest reconnecting the Druva connector or checking the user's Druva role. |
| Timeout or 5xx | Druva did not respond. Say what you tried and suggest retrying shortly. |
| Not supported | Say what cannot be answered with the Druva tools and offer the closest thing you can do. |

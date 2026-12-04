---
name: druva_backup_failure_investigation
description: Load this skill to investigate why a Druva backup failed, was skipped, or only partly succeeded, decide whether the cause is in Druva or in the environment being protected, and get the backup working again. Use when asked about a failed backup, a backup error code, or a resource that has stopped backing up.
---

# Druva Backup Failure Investigation

Use this skill together with `druva_data_protection`, which explains how to call the Druva MCP tools and the guardrails that apply.

## Workflow

### 1. Find the failure in Druva
- Identify the resource and the failed job. If the user did not name one, list recent failed jobs and ask which one to investigate, or start with the most recent.
- Get the job details: time, workload type, error code, error message, and how many recent attempts failed. Note whether this is a one-off or a repeating failure.

### 2. Get Druva's explanation
- Use `recommend_skill` and `retrieve_skill` to find the Druva skill for backup errors or troubleshooting, and use it to get Druva's explanation of the error and the recommended resolution steps.
- If Druva documentation is needed for the error code, say which article or guidance it came from.

### 3. Decide where the cause is
Classify the cause using Druva's explanation:

| Cause | Examples | Who fixes it |
|-------|----------|--------------|
| **Druva side** | Backup policy or schedule settings, credentials stored in Druva, Druva service issue | Druva (you, with approval, through `run_write`, or the Druva admin) |
| **Protected environment** | The resource is stopped, unreachable, deleted, or moved; permissions that Druva relies on were removed; a network, firewall, or lock blocks access; quota or capacity limits | The team that owns the environment |
| **Unclear** | Generic or transient error | Gather more data before acting |

### 4. Hand environment-side causes to your own investigation
When the cause is in the protected environment, Druva can tell you **what** is wrong but not **how** to fix it in that environment. In that case:
- Tell the user what Druva reported and what it implies (for example, "Druva could not reach the resource" or "Druva's access was denied").
- Use your own tools and knowledge of the environment to check the current state of the resource and find the underlying issue, such as recent changes, its running state, its access settings, and network rules.
- Propose a fix and ask the user to approve it before you make any change.

Do not assume the cause from the error text alone. Confirm it in the environment before proposing a fix.

### 5. Get the backup working again
- After the cause is fixed (in Druva or in the environment), offer to start a backup through Druva if a Druva skill supports it. Ask for approval before calling `run_write`.
- Check the job status afterwards and report the result. If you cannot start a backup through Druva, tell the user the backup will run at its next scheduled time, and when that is if Druva returns it.

## Output

Summarize in this order:
1. **What failed**: resource, workload, time, error, and whether it is repeating.
2. **Cause**: Druva side, protected environment, or unclear, and the evidence for it.
3. **Fix**: what was done or what is proposed, and who needs to approve it.
4. **Status**: whether a new backup was started and its result, or when the next scheduled backup will run.

## Guardrails

- Never change anything, in Druva or in the environment, without explicit approval.
- If several resources fail with the same error, say so. A shared cause (such as one permission change) is likely, so investigate it once instead of repeating the steps for each resource.
- If the failure is caused by the resource having been deleted on purpose, do not try to restore access. Tell the user and ask whether protection for that resource should be reviewed.

#!/usr/bin/env python3
"""finops-setup helper: dependency-free renderers used by the finops-setup skill.

All commands are offline. This script makes NO Azure calls and NO SRE Agent API calls;
the agent runs the az commands it prints through its built-in Azure CLI tools.

  discover      --agent-json FILE --identity-info TEXT
      From `az resource show --ids <agent> -o json` and
      `az account show --query user.assignedIdentityInfo -o tsv`, resolve the principal ID of
      the identity the agent's Azure tools run as, the managed scopes, the Cost Management
      transport scopes, and one role-assignment check command per required grant.

  grant-plan    --discovery FILE [--checks-dir DIR]
      Compare the saved check results (DIR/<key>.json, the JSON output of each check command)
      with the required roles and print the exact `az role assignment create` commands still
      needed. Missing or unreadable results count as "grant needed"; granting is idempotent.

  rbac-script   --agent-resource-id ID --client-id GUID
      Fallback only: a reviewable, idempotent Cloud Shell script for an Owner to run when the
      chatting user cannot grant roles through on-behalf-of (OBO).

  subagent-yaml --agent-resource-id ID [--python-tool RunInTerminal|ExecutePythonCode]
      Read-only finops-investigator ExtendedAgent YAML (only when the user asks for it).

  task-plan     --agent-resource-id ID [--alert-email E] [--github-repo owner/repo]
                [--existing FILE] [--only id,id] [--cron id=EXPR ...]
      JSON plan for the dashboard and anomaly scheduled tasks (create | update | unchanged).
      --scope-mode managed|everything|subscriptions [--dashboard-scope ARM_SCOPE ...]
      Fixed scope modes are setup-confirmed dashboard-only policies, persisted in the prompt.

  grant-script  --discovery FILE [--checks-dir DIR]
      Exact-principal, exact-scope fallback for an authorized human, including Everything.

  scopes        --managed-json FILE
      Canonicalize managedResources and print the Cost Management transport scopes.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
TASKS_DIR = ASSETS / "tasks"
MANIFEST = TASKS_DIR / "task-manifest.json"
SCOPE_PROMPT = TASKS_DIR / "prompts" / "_managed-scope.txt"
AGENT_TEMPLATE = ASSETS / "finops-investigator.json"

REQUIRED_SKILLS = (
    "finops-managed-scope",
    "finops-cost-anomaly-detection",
    "finops-rightsizing-advisor",
    "finops-cost-allocation",
    "finops-budget-governance",
    "finops-budget-editor",
    "finops-cost-optimization-report",
    "finops-for-ai",
    "finops-cost-vs-reliability",
    "finops-report-renderer",
)
PYTHON_TOOLS = ("RunInTerminal", "ExecutePythonCode")
# ARM MCP connector declared in the plugin's .mcp.json; only its read-only cost tools are
# ever assigned. Write tools (create_budget, create_or_update_resource, create_deployment,
# execute_resource_action, ...) are deliberately excluded.
ARM_MCP_CONNECTION = "azure-resource-manager"
ARM_MCP_READ_TOOLS = (
    "query_costs",
    "forecast_costs",
    "list_budgets",
    "get_budget",
    "list_dimensions",
    "list_alerts",
)

# Roles that already satisfy each requirement (assignments inherited from a parent scope count).
AGENT_READ_ROLES = ("Reader", "Contributor", "Owner")
COST_READ_ROLES = ("Cost Management Reader", "Cost Management Contributor", "Reader", "Contributor", "Owner")
AGENT_GRANT_ROLE = "Reader"
COST_GRANT_ROLE = "Cost Management Reader"

_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_AGENT_ID = re.compile(
    r"^/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[A-Za-z0-9._()-]{1,90}"
    r"/providers/Microsoft\.App/agents/[A-Za-z0-9._-]{1,128}$",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_REPO = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_CRON = re.compile(r"^[0-9*/,\- ]{9,64}$")
_KEY = re.compile(r"^[a-z0-9-]{1,40}$")
_TOKEN = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
_SUB = re.compile(r"/subscriptions/([^/]+)", re.IGNORECASE)
_RG = re.compile(r"/subscriptions/([^/]+)/resourceGroups/([^/]+)", re.IGNORECASE)
_MG = re.compile(r"/providers/Microsoft\.Management/managementGroups/([^/]+)", re.IGNORECASE)
_STATE_PREFIX = "FINOPS_SETUP_STATE_JSON: "
_STATE_VERSION = 1


class SetupError(ValueError):
    """Invalid input; message is safe to show to the user."""


# --------------------------------------------------------------------------- validation
def agent_resource_id(value):
    value = (value or "").strip().rstrip("/")
    if not _AGENT_ID.fullmatch(value):
        raise SetupError(
            "agent resource ID must look like /subscriptions/<guid>/resourceGroups/<rg>"
            "/providers/Microsoft.App/agents/<name>"
        )
    return value


def guid(value, what):
    if not isinstance(value, str):
        raise SetupError(f"{what} must be a GUID")
    value = value.strip()
    if not _GUID.fullmatch(value):
        raise SetupError(f"{what} must be a GUID")
    return value.lower()


def client_id(value):
    value = (value or "").strip()
    if value.lower().startswith("msiclient-"):
        value = value[len("msiclient-"):]
    return guid(value, "client ID (from `az account show --query user.assignedIdentityInfo`)")


def optional_email(value):
    value = (value or "").strip()
    if value and not _EMAIL.fullmatch(value):
        raise SetupError("alert email must be a single email address")
    return value


def optional_repo(value):
    value = (value or "").strip()
    if value and not _REPO.fullmatch(value):
        raise SetupError("GitHub repo must use owner/repo format")
    return value


def validated_currency(value):
    if value not in ("USD", "GBP"):
        raise SetupError("cost currency must be USD or GBP")
    return value


# --------------------------------------------------------------------------- scopes
def _segment(value):
    if not value or value != value.strip() or any(ord(c) < 32 or c in "\\?#'\"`$ " for c in value):
        raise SetupError(f"unsafe scope segment: {value!r}")
    return value


def canonical_scope(raw):
    if not isinstance(raw, str) or not raw.strip():
        raise SetupError("every managedResources entry must be a non-empty ARM scope ID")
    raw = raw.strip().rstrip("/")
    m = _SUB.fullmatch(raw)
    if m:
        return f"/subscriptions/{_segment(m.group(1))}"
    m = _RG.fullmatch(raw)
    if m:
        return f"/subscriptions/{_segment(m.group(1))}/resourceGroups/{_segment(m.group(2))}"
    m = _MG.fullmatch(raw)
    if m:
        return f"/providers/Microsoft.Management/managementGroups/{_segment(m.group(1))}"
    raise SetupError(f"unsupported managedResources scope: {raw}")


def managed_scopes(managed):
    if isinstance(managed, dict):
        managed = managed.get("managedResources", managed.get("value"))
    if not isinstance(managed, list) or not managed:
        raise SetupError(
            "the agent has no managed resources. Add subscriptions or resource groups to the "
            "agent first; FinOps tasks fail closed without them"
        )
    out, seen = [], set()
    for item in managed:
        if isinstance(item, dict):
            lowered = {str(k).casefold(): v for k, v in item.items()}
            item = next((lowered[k] for k in ("id", "resourceid", "scope") if lowered.get(k)), None)
        scope = canonical_scope(item)
        if scope.casefold() not in seen:
            seen.add(scope.casefold())
            out.append(scope)
    return out


def cost_reader_scopes(scopes):
    """Keep cost-reader grants within the explicitly selected boundaries."""
    out, seen = [], set()
    for scope in scopes:
        scope = canonical_scope(scope)
        if scope.casefold() not in seen:
            seen.add(scope.casefold())
            out.append(scope)
    return out


# --------------------------------------------------------------------------- discovery
def resolve_principal(agent_doc, identity_info):
    """Map `az account show` user.assignedIdentityInfo to the identity's principal (object) ID."""
    identity = agent_doc.get("identity") or {}
    info = (identity_info or "").strip()
    if info.lower().startswith("msiclient-"):
        wanted = client_id(info)
        for resource_id, details in (identity.get("userAssignedIdentities") or {}).items():
            details = details or {}
            if str(details.get("clientId", "")).lower() == wanted:
                return {
                    "kind": "UserAssigned",
                    "clientId": wanted,
                    "principalId": guid(details.get("principalId"), "identity principalId"),
                    "identityResourceId": resource_id,
                }
        raise SetupError(
            f"the Azure tools run as client {wanted}, but no user-assigned identity with that "
            "client ID is attached to the agent resource"
        )
    if info.lower() in ("msi", "systemassignedidentity", "") and identity.get("principalId"):
        return {
            "kind": "SystemAssigned",
            "clientId": "",
            "principalId": guid(identity.get("principalId"), "system identity principalId"),
            "identityResourceId": "",
        }
    raise SetupError(f"cannot resolve the agent identity from assignedIdentityInfo={info!r}")


def _sub_of(scope, fallback):
    m = _SUB.match(scope)
    return m.group(1) if m else fallback


def _check_command(scope, principal, sub):
    return (
        f'az role assignment list --scope "{scope}" --include-inherited '
        "--fill-principal-name false "
        f"--query \"[?principalId=='{principal}'].roleDefinitionName\" -o json "
        f"--subscription {sub}"
    )


def dashboard_policy(mode="managed", scopes=None):
    if mode not in ("managed", "everything", "subscriptions"):
        raise SetupError("dashboard scope mode must be managed, everything or subscriptions")
    if mode == "managed":
        if scopes:
            raise SetupError("managed mode cannot contain fixed dashboard scopes")
        return {"mode": mode, "scopes": []}
    if not isinstance(scopes, list) or not scopes:
        raise SetupError("fixed dashboard scope requires a non-empty confirmed scope list")
    roots = managed_scopes(scopes)
    if mode == "subscriptions":
        selected = []
        for root in roots:
            match = _SUB.fullmatch(root)
            if not match:
                raise SetupError("Selected subscriptions requires subscription scopes only")
            selected.append(f"/subscriptions/{guid(match.group(1), 'subscription ID')}")
        return {"mode": mode, "scopes": selected}
    if len(roots) != 1 or not _MG.fullmatch(roots[0]):
        raise SetupError("Everything requires the explicitly confirmed tenant root management group")
    guid(roots[0].rsplit("/", 1)[-1], "tenant root management group ID")
    return {"mode": mode, "scopes": roots}


def selectable_subscriptions(inventory, tenant_id):
    """Caller-visible choices, never evidence of agent or connector authorization."""
    tenant = guid(tenant_id, "agent tenant ID")
    if not isinstance(inventory, list):
        raise SetupError("subscription inventory must be the JSON list from az account list --all")
    choices, seen = {}, set()
    for row in inventory:
        if not isinstance(row, dict):
            raise SetupError("malformed subscription inventory row")
        sub = guid(row.get("id"), "inventory subscription ID")
        row_tenant = guid(row.get("tenantId"), "inventory tenant ID")
        if sub in seen:
            raise SetupError("duplicate subscription inventory entry")
        seen.add(sub)
        if row_tenant == tenant and row.get("state") == "Enabled":
            choices[sub] = {"scope": f"/subscriptions/{sub}",
                            "name": str(row.get("name") or sub), "tenantId": tenant}
    return list(choices.values())


def discover(agent_doc, identity_info, scope_mode="managed", dashboard_scopes=None,
             tenant_id=None, subscription_inventory=None):
    if not isinstance(agent_doc, dict):
        raise SetupError("agent JSON must be the object returned by `az resource show`")
    agent_id = agent_resource_id(agent_doc.get("id"))
    agent_sub = _SUB.match(agent_id).group(1)
    principal = resolve_principal(agent_doc, identity_info)
    props = agent_doc.get("properties") or {}
    policy = dashboard_policy(scope_mode, dashboard_scopes)
    if scope_mode in ("everything", "subscriptions"):
        identity_tenant = (agent_doc.get("identity") or {}).get("tenantId")
        tenant = guid(identity_tenant or tenant_id, "agent tenant ID")
        if tenant_id is not None and guid(tenant_id, "tenant ID") != tenant:
            raise SetupError("supplied tenant ID does not match the agent identity tenant")
        if scope_mode == "everything" and policy["scopes"][0].rsplit("/", 1)[-1].casefold() != tenant:
            raise SetupError("Everything root must match the agent tenant ID")
    choices = []
    if scope_mode == "subscriptions":
        choices = selectable_subscriptions(subscription_inventory, tenant)
        allowed = {choice["scope"] for choice in choices}
        if any(scope not in allowed for scope in policy["scopes"]):
            raise SetupError("selected subscription is unavailable, disabled or outside the agent tenant")
    raw_managed = (props.get("knowledgeGraphConfiguration") or {}).get("managedResources")
    scopes = managed_scopes(raw_managed) if raw_managed else []
    if not scopes and scope_mode == "managed":
        managed_scopes(raw_managed)  # fail closed, retaining the actionable error
    report_scopes = policy["scopes"] if scope_mode != "managed" else scopes
    cost_scopes = cost_reader_scopes(report_scopes)
    if scope_mode == "subscriptions":
        # The independent anomaly task still needs its original managed boundary.
        cost_scopes = cost_reader_scopes(report_scopes + scopes)
    pid = principal["principalId"]

    requirements = [{
        "key": "agent-reader",
        "scope": agent_id,
        "subscription": agent_sub,
        "grantRole": AGENT_GRANT_ROLE,
        "satisfiedBy": list(AGENT_READ_ROLES),
        "why": "read managedResources on every run",
    }]
    for index, scope in enumerate(cost_scopes, start=1):
        requirements.append({
            "key": f"cost-{index}",
            "scope": scope,
            "subscription": _sub_of(scope, agent_sub),
            "grantRole": COST_GRANT_ROLE,
            "satisfiedBy": list(COST_READ_ROLES),
            "why": "read cost queries and budgets within the selected scope",
        })
    for req in requirements:
        req["checkCommand"] = _check_command(req["scope"], pid, req["subscription"])
    return {
        "agentResourceId": agent_id,
        "identity": principal,
        "managedScopes": scopes,
        "dashboardPolicy": policy,
        "dashboardScopes": report_scopes,
        "costReaderScopes": cost_scopes,
        "requirements": requirements,
        "selectableSubscriptions": choices,
        "defaultSubscriptionScope": (
            f"/subscriptions/{agent_sub.lower()}"
            if scope_mode != "subscriptions"
            or any(choice["scope"] == f"/subscriptions/{agent_sub.lower()}" for choice in choices)
            else ""
        ),
        "accessVerification": {
            "agent": "pending-role-checks",
            "connector": "pending-per-subscription-cost-probes",
            "callerInventoryIsAccessProof": False,
        },
    }


def _read_check(path):
    """Return the list of role names from a saved check result, or None if unknown."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    if isinstance(data, dict):  # tolerate wrappers such as {"output": "[...]"}
        for key in ("output", "result", "value"):
            if key in data:
                data = data[key]
                break
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                return None
    if not isinstance(data, list):
        return None
    roles = []
    for item in data:
        if isinstance(item, str):
            roles.append(item)
        elif isinstance(item, dict) and item.get("roleDefinitionName"):
            roles.append(str(item["roleDefinitionName"]))
    return roles


def grant_plan(discovery, checks_dir=None):
    principal = guid((discovery.get("identity") or {}).get("principalId"), "identity principalId")
    grants, satisfied, unknown = [], [], []
    for req in discovery.get("requirements") or []:
        if not _KEY.fullmatch(str(req.get("key", ""))):
            raise SetupError("malformed requirement key")
        scope = req["scope"]
        if not (_AGENT_ID.fullmatch(scope) or canonical_scope(scope) == scope):
            raise SetupError(f"malformed requirement scope: {scope}")
        sub = guid(req.get("subscription"), "subscription")
        if req["grantRole"] not in (AGENT_GRANT_ROLE, COST_GRANT_ROLE):
            raise SetupError("only read-only roles may be granted")
        roles = _read_check(Path(checks_dir) / f"{req['key']}.json") if checks_dir else None
        accepted = {r.casefold() for r in req.get("satisfiedBy") or []}
        if roles is not None and any(r.casefold() in accepted for r in roles):
            satisfied.append({"key": req["key"], "scope": scope, "existingRoles": roles})
            continue
        if roles is None:
            unknown.append(req["key"])
        grants.append({
            "key": req["key"],
            "role": req["grantRole"],
            "scope": scope,
            "why": req.get("why", ""),
            "command": (
                f"az role assignment create --assignee-object-id {principal} "
                f'--assignee-principal-type ServicePrincipal --role "{req["grantRole"]}" '
                f'--scope "{scope}" --subscription {sub}'
            ),
        })
    return {"principalId": principal, "grants": grants, "satisfied": satisfied, "uncheckedKeys": unknown}


# --------------------------------------------------------------------------- rbac script (fallback)
_RBAC_TEMPLATE = r"""#!/usr/bin/env bash
# FinOps pack - one-time RBAC for Azure SRE Agent (generated by the finops-setup skill).
# FALLBACK ONLY: use when the person chatting with the agent cannot grant roles via OBO.
#
# WHO RUNS THIS: someone with Owner or User Access Administrator on the agent resource and on
# the subscriptions / management groups the agent manages. Run it in Azure Cloud Shell (Bash).
# WHAT IT DOES (read-only roles only, idempotent, never removes anything):
#   1. Reader                 on the agent resource  -> lets each run read managedResources
#   2. Cost Management Reader on each selected cost scope -> cost queries and budgets
# Preview first:  DRY_RUN=1 bash finops-rbac.sh
set -euo pipefail

AGENT_RESOURCE_ID='__AGENT_RESOURCE_ID__'
CLIENT_ID='__CLIENT_ID__'
DRY_RUN="${DRY_RUN:-0}"

command -v az >/dev/null || { echo "az CLI not found (use Azure Cloud Shell)"; exit 1; }
command -v python3 >/dev/null || { echo "python3 not found (use Azure Cloud Shell)"; exit 1; }
az account show >/dev/null || { echo "Run 'az login' first"; exit 1; }

echo "==> Resolving the agent identity (client ID $CLIENT_ID)"
PRINCIPAL_ID="$(az ad sp show --id "$CLIENT_ID" --query id -o tsv 2>/dev/null || true)"
if [ -z "$PRINCIPAL_ID" ]; then
  AGENT_SUB="$(printf '%s' "$AGENT_RESOURCE_ID" | cut -d/ -f3)"
  PRINCIPAL_ID="$(az identity list --subscription "$AGENT_SUB" \
    --query "[?clientId=='$CLIENT_ID'].principalId | [0]" -o tsv 2>/dev/null || true)"
fi
[ -n "$PRINCIPAL_ID" ] || { echo "Could not resolve principal ID for client $CLIENT_ID"; exit 1; }
echo "    principalId: $PRINCIPAL_ID"

echo "==> Reading the agent's managed resources"
MANAGED_JSON="$(az resource show --ids "$AGENT_RESOURCE_ID" \
  --query properties.knowledgeGraphConfiguration.managedResources -o json)"
COST_SCOPES="$(printf '%s' "$MANAGED_JSON" | python3 -c '
import json, re, sys
items = json.load(sys.stdin) or []
sub = re.compile(r"^/subscriptions/([^/]+)(?:/resourceGroups/[^/]+)?$", re.I)
mg = re.compile(r"^/providers/Microsoft\.Management/managementGroups/[^/]+$", re.I)
seen, out = set(), []
for item in items:
    if isinstance(item, dict):
        low = {str(k).casefold(): v for k, v in item.items()}
        item = next((low[k] for k in ("id", "resourceid", "scope") if low.get(k)), "")
    item = str(item).strip().rstrip("/")
    m = sub.match(item)
    scope = item if m or mg.match(item) else ""
    if not scope:
        sys.exit("Unsupported managedResources entry: " + item)
    if scope.casefold() not in seen:
        seen.add(scope.casefold()); out.append(scope)
if not out:
    sys.exit("The agent has no managedResources configured.")
print("\n".join(out))
')"
echo "$COST_SCOPES" | sed 's/^/    cost scope: /'

has_role() { # principal role scope -> 0 if an assignment exists at exactly that scope
  az role assignment list --assignee-object-id "$1" --role "$2" --scope "$3" -o json 2>/dev/null |
    ROLE="$2" SCOPE="$3" python3 -c '
import json, os, sys
items = json.load(sys.stdin)
ok = any(str(i.get("roleDefinitionName","")).casefold() == os.environ["ROLE"].casefold()
         and str(i.get("scope","")).casefold() == os.environ["SCOPE"].casefold() for i in items)
sys.exit(0 if ok else 1)'
}

ensure_role() { # role scope
  if has_role "$PRINCIPAL_ID" "$1" "$2"; then
    echo "    = $1 already on $2"; return
  fi
  if [ "$DRY_RUN" = "1" ]; then
    echo "    + would grant $1 on $2"; return
  fi
  az role assignment create --assignee-object-id "$PRINCIPAL_ID" \
    --assignee-principal-type ServicePrincipal --role "$1" --scope "$2" -o none
  echo "    + granted $1 on $2"
}

echo "==> Ensuring read-only roles"
ensure_role "Reader" "$AGENT_RESOURCE_ID"
while IFS= read -r scope; do
  [ -n "$scope" ] && ensure_role "Cost Management Reader" "$scope"
done <<< "$COST_SCOPES"

echo
echo "Done. Role assignments can take up to ~5 minutes to apply."
echo "Return to the SRE Agent chat and reply: done"
"""


def rbac_script(agent_id, client):
    script = _RBAC_TEMPLATE.replace("__AGENT_RESOURCE_ID__", agent_resource_id(agent_id))
    return script.replace("__CLIENT_ID__", client_id(client))


def grant_script(discovery, checks_dir=None):
    """Fallback uses the exact verified principal and scopes, including Everything."""
    plan = grant_plan(discovery, checks_dir)
    return "\n".join([
        "#!/usr/bin/env bash",
        "# Review these read-only assignments, then run as an authorized Owner.",
        "set -euo pipefail",
        *[grant["command"] for grant in plan["grants"]],
        "",
    ])


# --------------------------------------------------------------------------- subagent yaml
def arm_mcp_tools(connection=ARM_MCP_CONNECTION):
    """Runtime names (`<connection>_<tool>`) of the read-only ARM MCP tools to assign."""
    if not connection:
        return []
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", connection):
        raise SetupError("ARM MCP connection name may only contain letters, digits, dot, underscore, hyphen")
    return [f"{connection}_{tool}" for tool in ARM_MCP_READ_TOOLS]


def subagent_yaml(agent_id, python_tool="RunInTerminal", name="finops-investigator",
                  arm_mcp_connection=ARM_MCP_CONNECTION):
    agent_id = agent_resource_id(agent_id)
    if python_tool not in PYTHON_TOOLS:
        raise SetupError("python tool must be RunInTerminal or ExecutePythonCode")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", name or ""):
        raise SetupError("subagent name may only contain letters, digits, dot, underscore, hyphen")
    mcp_tools = arm_mcp_tools(arm_mcp_connection)
    props = json.loads(AGENT_TEMPLATE.read_text())["properties"]
    instructions = props["instructions"]
    for placeholder in ("{{AGENT_RESOURCE_ID}}", "__AGENT_RESOURCE_ID__", "${AGENT_RESOURCE_ID}"):
        instructions = instructions.replace(placeholder, agent_id)
    if python_tool == "RunInTerminal":
        instructions = instructions.replace(
            "use RunAzCliReadCommands and sandbox Python for analysis",
            "use RunAzCliReadCommands and RunInTerminal for sandbox Python analysis",
        )
    if "{{" in instructions or agent_id not in instructions:
        raise SetupError("agent template is missing the AGENT_RESOURCE_ID placeholder")
    tools = ["RunAzCliReadCommands", python_tool, "ListReports", "GetReport", "SaveReport"]
    skills = list(props.get("allowedSkills") or [])
    missing = [s for s in REQUIRED_SKILLS if s not in skills]
    if missing:
        raise SetupError("agent template allowedSkills is missing: " + ", ".join(missing))
    lines = [
        "api_version: azuresre.ai/v2",
        "kind: ExtendedAgent",
        "metadata:",
        f"  name: {name}",
        "  tags:",
        "    - finops",
        "spec:",
        "  instructions: |",
        *[f"    {line}" if line else "" for line in instructions.splitlines()],
        f"  handoffDescription: {json.dumps(props['handoffDescription'], ensure_ascii=False)}",
        "  tools:",
        *[f"    - {tool}" for tool in tools],
        *(["  mcpTools:", *[f"    - {tool}" for tool in mcp_tools]] if mcp_tools else []),
        f"  allowParallelToolCalls: {str(bool(props.get('allowParallelToolCalls', True))).lower()}",
        f"  maxReflectionCount: {int(props.get('maxReflectionCount', 2))}",
        "  enableSkills: true",
        f"  addSystemSkills: {str(bool(props.get('addSystemSkills', True))).lower()}",
        "  allowedSkills:",
        *[f"    - {skill}" for skill in skills],
        f"  outputType: {props.get('outputType', 'markdown')}",
    ]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- task plan
def _load_manifest():
    data = json.loads(MANIFEST.read_text())
    if data.get("schemaVersion") != 2 or len(data.get("tasks", [])) != 2:
        raise SetupError("unsupported task manifest")
    return data["tasks"], data.get("retiredTasks", [])


def _substitute(text, values):
    tokens = set(_TOKEN.findall(text))
    unknown = tokens - values.keys()
    if unknown:
        raise SetupError("unresolved prompt variables: " + ", ".join(sorted(unknown)))
    for key in tokens:
        text = text.replace("{{" + key + "}}", values[key])
    if "{{" in text or "}}" in text:
        raise SetupError("malformed prompt placeholder")
    return text.strip()


def _values(agent_id, email, repo):
    correlation = (
        "Correlate each anomaly only within its effective scope to deployments, Activity "
        f"Log writes, and commits plus merged PRs from `{repo}`."
        if repo
        else "Correlate each anomaly only within its effective scope to deployments and "
        "Activity Log writes. GitHub correlation is disabled because no repository was "
        "configured during FinOps setup."
    )

    def delivery(subject, importance):
        if email:
            return f"email `{email}` with subject `{subject} — <date>` and {importance} importance."
        return ("do not send email; no alert email was configured during FinOps setup, so "
                "return it only in the scheduled-task result.")

    return {
        "AGENT_RESOURCE_ID": agent_id,
        "ANOMALY_CORRELATION": correlation,
        "ANOMALY_DELIVERY": delivery("Cost anomaly detected", "High"),
        "RIGHTSIZE_DELIVERY": delivery("Weekly rightsizing review", "Normal"),
    }


def _existing_tasks(data):
    """Accept the scheduled-task list in any of the shapes the chat tools / API return."""
    if isinstance(data, dict):
        for key in ("value", "tasks", "items", "scheduledTasks"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        low = {str(k).casefold(): v for k, v in item.items()}
        name = low.get("name") or low.get("taskname")
        if name:
            out.append({
                "name": str(name),
                "id": str(low.get("id") or low.get("taskid") or ""),
                "cron": str(low.get("cronexpression") or low.get("cron") or ""),
                "prompt": str(low.get("agentprompt") or low.get("prompt") or ""),
            })
    return out


def _plugin_root():
    """Plugin folder in the repo/marketplace layout; the skills folder when SRE Agent copied only skills."""
    for folder in ROOT.parents:
        if (folder / "plugin.json").is_file():
            return folder
    return ROOT.parent


def _plugin_revision():
    """Fingerprint installed skill files so an explicit update can detect stale setup."""
    # Hash only the skills folder (the part SRE Agent copies into live/) and skip hidden
    # files such as the platform's .sync-version marker, so the marketplace copy and the
    # live copy of the same commit give the same revision. render.py uses the same rules.
    digest = hashlib.sha256()
    skills_root = ROOT.parent
    for path in sorted(skills_root.rglob("*")):
        relative_path = path.relative_to(skills_root)
        if (not path.is_file() or "__pycache__" in relative_path.parts or path.suffix == ".pyc"
                or any(part.startswith(".") for part in relative_path.parts)):
            continue
        relative = relative_path.as_posix().encode()
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        content = path.read_bytes()
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _plugin_version():
    # SRE Agent installs only the skills folders, without plugin.json; PLUGIN_VERSION ships
    # inside this skill and is kept equal to plugin.json by the tests.
    manifest = _plugin_root() / "plugin.json"
    if manifest.is_file():
        version = json.loads(manifest.read_text(encoding="utf-8-sig")).get("version")
    else:
        try:
            version = (ROOT / "PLUGIN_VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            version = None
    if not isinstance(version, str) or not version:
        raise SetupError("plugin version is missing")
    return version


def _task_fingerprints(tasks):
    result = {}
    for task in tasks:
        source = TASKS_DIR / task["prompt"]
        digest = hashlib.sha256(source.read_bytes())
        digest.update(SCOPE_PROMPT.read_bytes())
        if task["id"] == "dashboard-report":
            digest.update((TASKS_DIR / "prompts" / "_dashboard-scope.txt").read_bytes())
        result[task["id"]] = digest.hexdigest()
    return result


def _setup_state(prompt):
    lines = [line[len(_STATE_PREFIX):] for line in prompt.splitlines()
             if line.startswith(_STATE_PREFIX)]
    if len(lines) > 1:
        raise SetupError("existing FinOps setup state is duplicated; do not update until repaired")
    if not lines:
        return None
    try:
        state = json.loads(lines[0])
    except ValueError as exc:
        raise SetupError("existing FinOps setup state is invalid; ask the user to review it") from exc
    if not isinstance(state, dict) or state.get("schemaVersion") != _STATE_VERSION:
        raise SetupError("unsupported FinOps setup state version; ask the user before migration")
    settings = state.get("settings")
    if not isinstance(settings, dict):
        raise SetupError("existing FinOps setup settings are missing; ask the user before migration")
    task_ids = {task["id"] for task in _load_manifest()[0]}
    try:
        policy = settings["dashboardPolicy"]
        dashboard_policy(policy["mode"], policy["scopes"])
        optional_email(settings["alertEmail"])
        optional_repo(settings["githubRepo"])
        validated_currency(settings.get("costCurrency", "USD"))
        configured = settings["configuredTasks"]
        schedules = settings["schedules"]
        if (not isinstance(configured, list) or not configured
                or len(set(configured)) != len(configured) or set(configured) - task_ids):
            raise ValueError
        if not isinstance(schedules, dict) or set(schedules) - task_ids:
            raise ValueError
        if any(not _CRON.fullmatch(value) or len(value.split()) != 5 for value in schedules.values()):
            raise ValueError
        if not re.fullmatch(r"[0-9a-f]{64}", state.get("pluginRevision", "")):
            raise ValueError
        if not isinstance(state.get("pluginVersion"), str) or not state["pluginVersion"]:
            raise ValueError
        if state.get("appliedRevision") and not re.fullmatch(r"[0-9a-f]{64}", state["appliedRevision"]):
            raise ValueError
        applied = state.get("appliedTaskTemplates")
        if not isinstance(applied, dict) or set(applied) - task_ids or any(
                not re.fullmatch(r"[0-9a-f]{64}", value) for value in applied.values()):
            raise ValueError
        desired = state.get("desiredTaskTemplates")
        if not isinstance(desired, dict) or set(desired) - task_ids or any(
                not re.fullmatch(r"[0-9a-f]{64}", value) for value in desired.values()):
            raise ValueError
    except (KeyError, TypeError, ValueError) as exc:
        raise SetupError("existing FinOps setup state is malformed; ask the user before migration") from exc
    return state


def _legacy_settings(current, policy):
    """Recover settings from known setup prompts; ambiguous legacy values must be confirmed."""
    by_id = {task["id"]: task for task in _load_manifest()[0]}
    anomaly = next((item for item in current if item["name"] == by_id["cost-anomaly"]["defaultName"]), None)
    tasks = [key for key, definition in by_id.items()
             if any(item["name"] == definition["defaultName"] for item in current)]
    if not tasks:
        return None
    email = ""
    repo = ""
    if anomaly:
        match = re.search(r"email `([^`]+)` with subject", anomaly["prompt"])
        if match:
            email = match.group(1)
        elif "do not send email; no alert email was configured" not in anomaly["prompt"]:
            email = None
        match = re.search(r"commits plus merged PRs from `([^`]+)`", anomaly["prompt"])
        if match:
            repo = match.group(1)
        elif "GitHub correlation is disabled because no repository was configured" not in anomaly["prompt"]:
            repo = None
    if email is None or repo is None:
        raise SetupError("legacy email or repository settings cannot be recovered; ask the user to confirm them")
    return {
        "dashboardPolicy": policy,
        "alertEmail": email,
        "githubRepo": repo,
        "costCurrency": "USD",
        "configuredTasks": tasks,
        "schedules": {task["id"]: next(item["cron"] for item in current
                                      if item["name"] == task["defaultName"])
                      for task in by_id.values()
                      if task["id"] in tasks and next(item for item in current
                                                       if item["name"] == task["defaultName"])["cron"]},
    }


def task_plan(agent_id, email=None, repo=None, existing=None, only=None, cron_overrides=None,
              scope_mode=None, dashboard_scopes=None, mark_applied=False, cost_currency=None):
    agent_id = agent_resource_id(agent_id)
    tasks, retired = _load_manifest()
    ids = [t["id"] for t in tasks]
    only = [o.strip() for o in only if o.strip()] if only is not None else None
    bad = [o for o in (only or []) if o not in ids]
    if bad:
        raise SetupError("unknown task id(s): " + ", ".join(bad) + "; valid: " + ", ".join(ids))
    cron_overrides = dict(cron_overrides or {})
    for key, expr in cron_overrides.items():
        if key not in ids or not _CRON.fullmatch(expr) or len(expr.split()) != 5:
            raise SetupError(f"invalid cron override {key}={expr}")
    current = _existing_tasks(existing or [])
    task_by_id = {task["id"]: task for task in tasks}
    dashboard_task = next((item for item in current
                          if item["name"] == task_by_id["dashboard-report"]["defaultName"]), None)
    saved_state = _setup_state(dashboard_task["prompt"]) if dashboard_task else None
    if saved_state:
        settings = saved_state["settings"]
        prior_policy = dashboard_policy(settings["dashboardPolicy"]["mode"],
                                        settings["dashboardPolicy"]["scopes"])
    else:
        settings = None
        prior_policy = None
    if scope_mode is None:
        if dashboard_scopes:
            raise SetupError("dashboard scopes require an explicit scope mode")
        previous = [task for task in current if task["name"] == task_by_id["dashboard-report"]["defaultName"]]
        if len(previous) > 1:
            raise SetupError("multiple existing dashboard tasks; cancel duplicates first")
        if previous:
            if prior_policy:
                policy = prior_policy
            else:
                lines = [line.removeprefix("DASHBOARD_POLICY_JSON: ")
                         for line in previous[0]["prompt"].splitlines()
                         if line.startswith("DASHBOARD_POLICY_JSON: ")]
                if len(lines) != 1:
                    raise SetupError("existing dashboard policy missing; ask for scope again")
                try:
                    prior = json.loads(lines[0])
                except ValueError as exc:
                    raise SetupError("existing dashboard policy invalid; ask for scope again") from exc
                if not isinstance(prior, dict) or set(prior) != {"mode", "scopes"}:
                    raise SetupError("existing dashboard policy invalid; ask for scope again")
                policy = dashboard_policy(prior["mode"], prior["scopes"])
                settings = _legacy_settings(current, policy)
        else:
            policy = dashboard_policy("managed", dashboard_scopes)
    else:
        policy = dashboard_policy(scope_mode, dashboard_scopes)
    if settings:
        if email is None:
            email = settings["alertEmail"]
        if repo is None:
            repo = settings["githubRepo"]
    if cost_currency is None:
        cost_currency = settings.get("costCurrency", "USD") if settings else "USD"
    cost_currency = validated_currency(cost_currency)
    email, repo = optional_email(email), optional_repo(repo)
    values = _values(agent_id, email, repo)
    values["COST_CURRENCY"] = cost_currency
    values["DETECTOR_CURRENCY"] = "currency='GBP'" if cost_currency == "GBP" else "currency='USD'"
    values["BRIEFING_MONTHLY_FIELD"] = (
        "a native GBP amount only when the GBP briefing contract supports it; otherwise mark "
        "tag_gaps unavailable" if cost_currency == "GBP" else "monthly_usd"
    )
    values["BRIEFING_AGENT_FIELDS"] = (
        "a native GBP period amount only when supported; otherwise mark agent_cost unavailable"
        if cost_currency == "GBP" else '{"period_usd", "window", "source", "runs"}'
    )
    values["COST_FALLBACK"] = (
        "If native GBP cost retrieval fails, mark the affected shape unavailable; do not use a "
        "USD-only UsageDetails fallback or convert/relabel its amounts. Retain successful GBP "
        "slices and disclose incomplete coverage."
        if cost_currency == "GBP" else
        "If the connector is unavailable, or `*_query_costs` still fails with a server error "
        "(HTTP 5xx or \"An unexpected error occurred\") after two retries with identical "
        "arguments, switch all remaining cost pulls to the disclosed UsageDetails fallback in "
        "finops-managed-scope section 5 (ARM MCP `*_get_resource` with `startDate`/`endDate` "
        "query parameters; never `az rest` or a `$filter` on dates). Keep results that already "
        "succeeded, add the fallback warning with the correlation ID, fully paginate and filter "
        "to the same exact scope, and normalize daily dates, USD cost and the dimensions above "
        "before building each shape."
    )
    values["CURRENCY_CONTRACT"] = (
        "Use native GBP PreTaxCost only. Require exactly one GBP currency across every included "
        "cost row and coverage result; reject missing, mixed, or USD results rather than convert, "
        "relabel, or fall back to USD. USD-only analyzers that cannot consume native GBP are "
        "explicitly unavailable, with a reason and next action; never feed GBP amounts into "
        "*_usd fields or USD-only models. Keep all 18 sections visible, including unavailable tabs."
        if cost_currency == "GBP" else
        "Use USD PreTaxCostUSD as the default cost basis; validate a single USD currency and "
        "never relabel or combine currencies."
    )

    if only is None and settings:
        only = settings["configuredTasks"]
    selected_task_ids = [task_id for task_id in (only or ids) if task_id in ids]
    if mark_applied and not dashboard_task:
        raise SetupError("cannot mark setup applied before the dashboard task exists")
    schedules = dict(settings.get("schedules", {})) if settings else {}
    for item in current:
        task_id = next((key for key, definition in task_by_id.items()
                        if definition["defaultName"] == item["name"]), None)
        if task_id and item["cron"]:
            schedules[task_id] = item["cron"]
    for task_id, expr in cron_overrides.items():
        schedules[task_id] = expr
    for task_id in selected_task_ids:
        schedules.setdefault(task_id, task_by_id[task_id]["defaultCron"])

    fingerprints = _task_fingerprints(tasks)
    plugin_revision = _plugin_revision()
    plugin_version = _plugin_version()
    applied_revision = (plugin_revision if mark_applied else
                        saved_state.get("appliedRevision", "") if saved_state else "")
    applied_templates = dict(saved_state.get("appliedTaskTemplates", {})) if saved_state else {}
    if mark_applied:
        applied_templates.update({task_id: fingerprints[task_id] for task_id in selected_task_ids})
    config = {
        "schemaVersion": _STATE_VERSION,
        "pluginVersion": plugin_version,
        "pluginRevision": plugin_revision,
        "appliedRevision": applied_revision,
        "appliedTaskTemplates": applied_templates,
        "desiredTaskTemplates": {task_id: fingerprints[task_id] for task_id in selected_task_ids},
        "settings": {
            "dashboardPolicy": policy,
            "alertEmail": email,
            "githubRepo": repo,
            "costCurrency": cost_currency,
            "configuredTasks": selected_task_ids if only is not None and not settings else
                               settings["configuredTasks"] if settings else selected_task_ids,
            "schedules": {key: value for key, value in schedules.items()
                          if key in selected_task_ids},
        },
    }
    values["DASHBOARD_POLICY"] = json.dumps(policy, sort_keys=True)
    scope_text = SCOPE_PROMPT.read_text()

    plan = []
    for task in tasks:
        if task["id"] not in selected_task_ids:
            continue
        task_values = dict(values)
        if task.get("defaultReportName"):
            task_values["REPORT_NAME"] = task["defaultReportName"]
        preamble = (
            (TASKS_DIR / "prompts" / "_dashboard-scope.txt").read_text()
            if task["id"] == "dashboard-report" else scope_text
        )
        prompt = _substitute(preamble, task_values) + "\n\n" + _substitute(
            (TASKS_DIR / task["prompt"]).read_text(), task_values)
        if task["id"] == "dashboard-report":
            prompt += "\n\n" + _STATE_PREFIX + json.dumps(config, sort_keys=True, separators=(",", ":"))
        cron = cron_overrides.get(task["id"], schedules.get(task["id"], task["defaultCron"]))
        matches = [c for c in current if c["name"] == task["defaultName"]]
        if len(matches) > 1:
            raise SetupError(f"multiple existing tasks named {task['defaultName']!r}; cancel duplicates first")
        match = matches[0] if matches else None
        if match is None:
            action = "create"
        elif match["cron"] == cron and match["prompt"].strip() == prompt.strip():
            action = "unchanged"
        else:
            action = "update"
        plan.append({
            "id": task["id"],
            "action": action,
            "existingTaskId": match["id"] if match else "",
            "taskName": task["defaultName"],
            "description": task["description"] + (" (native GBP PreTaxCost)" if cost_currency == "GBP" else ""),
            "cronExpression": cron,
            "agentPrompt": prompt,
            "liveReport": task.get("defaultReportName", ""),
        })

    retire = [
        {"taskName": r["defaultName"], "existingTaskId": c["id"], "reason": r.get("reason", "")}
        for r in retired for c in current if c["name"] == r["defaultName"]
    ]
    return {"agentResourceId": agent_id, "alertEmail": email, "githubRepo": repo,
            "dashboardPolicy": policy, "costCurrency": cost_currency,
            "pluginVersion": plugin_version,
            "pluginRevision": plugin_revision,
            "updateRequired": bool(dashboard_task and not mark_applied and (
                not saved_state or
                saved_state.get("appliedRevision") != plugin_revision or
                any(saved_state.get("appliedTaskTemplates", {}).get(key) != value
                    for key, value in fingerprints.items()
                    if key in settings["configuredTasks"]))),
            "setupState": config,
            "tasks": plan, "retire": retire}


# --------------------------------------------------------------------------- cli
def _load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise SetupError(f"cannot read JSON from {path}: {exc}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("discover")
    p.add_argument("--agent-json", type=Path, required=True)
    p.add_argument("--identity-info", required=True)
    p.add_argument("--scope-mode", choices=("managed", "everything", "subscriptions"), default="managed")
    p.add_argument("--dashboard-scope", action="append", default=[])
    p.add_argument("--tenant-id", help="verified agent subscription tenant for Everything or Selected subscriptions")
    p.add_argument("--subscriptions-json", type=Path,
                   help="agent-visible az account list --all JSON (subscriptions the agent can read); required for subscriptions mode, not cost-access proof")

    p = sub.add_parser("grant-plan")
    p.add_argument("--discovery", type=Path, required=True)
    p.add_argument("--checks-dir", type=Path)

    p = sub.add_parser("scopes")
    p.add_argument("--managed-json", type=Path, required=True)

    p = sub.add_parser("rbac-script")
    p.add_argument("--agent-resource-id", required=True)
    p.add_argument("--client-id", required=True)

    p = sub.add_parser("grant-script")
    p.add_argument("--discovery", type=Path, required=True)
    p.add_argument("--checks-dir", type=Path)

    p = sub.add_parser("subagent-yaml")
    p.add_argument("--agent-resource-id", required=True)
    p.add_argument("--python-tool", default="RunInTerminal", choices=PYTHON_TOOLS)
    p.add_argument("--name", default="finops-investigator")
    p.add_argument("--arm-mcp-connection", default=ARM_MCP_CONNECTION,
                   help="ARM MCP connector name; pass an empty string to omit ARM MCP tools")

    p = sub.add_parser("task-plan")
    p.add_argument("--agent-resource-id", required=True)
    p.add_argument("--alert-email")
    p.add_argument("--github-repo")
    p.add_argument("--existing", type=Path)
    p.add_argument("--only", default="")
    p.add_argument("--cron", action="append", default=[], metavar="ID=EXPR")
    p.add_argument("--scope-mode", choices=("managed", "everything", "subscriptions"))
    p.add_argument("--dashboard-scope", action="append", default=[])
    p.add_argument("--cost-currency", choices=("USD", "GBP"),
                   help="native cost currency; omit to preserve saved choice (USD for new setups)")
    p.add_argument("--mark-applied", action="store_true",
                   help="record the current plugin revision after the dashboard was saved")

    args = parser.parse_args(argv)
    try:
        if args.command == "discover":
            out = discover(_load_json(args.agent_json), args.identity_info,
                           args.scope_mode, args.dashboard_scope, args.tenant_id,
                           _load_json(args.subscriptions_json) if args.subscriptions_json else None)
        elif args.command == "grant-plan":
            out = grant_plan(_load_json(args.discovery), args.checks_dir)
        elif args.command == "scopes":
            scopes = managed_scopes(_load_json(args.managed_json))
            out = {"managedScopes": scopes, "costReaderScopes": cost_reader_scopes(scopes)}
        elif args.command == "rbac-script":
            sys.stdout.write(rbac_script(args.agent_resource_id, args.client_id))
            return 0
        elif args.command == "grant-script":
            sys.stdout.write(grant_script(_load_json(args.discovery), args.checks_dir))
            return 0
        elif args.command == "subagent-yaml":
            sys.stdout.write(subagent_yaml(args.agent_resource_id, args.python_tool, args.name,
                                           args.arm_mcp_connection))
            return 0
        else:
            existing = _load_json(args.existing) if args.existing else []
            overrides = {}
            for item in args.cron:
                key, _, expr = item.partition("=")
                overrides[key.strip()] = expr.strip()
            out = task_plan(args.agent_resource_id, args.alert_email, args.github_repo,
                            existing, args.only.split(",") if args.only else None, overrides,
                            args.scope_mode, args.dashboard_scope, args.mark_applied, args.cost_currency)
        print(json.dumps(out, ensure_ascii=False, indent=2))
    except SetupError as exc:
        print(f"finops-setup: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

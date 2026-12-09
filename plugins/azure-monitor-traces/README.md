# Azure Monitor Traces Plugin

Distributed-trace investigation skills for Azure SRE Agent. The skills query Azure Monitor Trace Store through the [Azure MCP Server](https://github.com/microsoft/mcp) `monitor traces` commands and turn trace evidence into a short, checkable answer.

## Skills included

| Skill | Description |
|-------|-------------|
| `triage` | Rank error and latency candidates for a broad "my app is unhealthy" question, then run the matching diagnostic skill |
| `latency_root_cause` | Explain why a selected operation, span or path is slow, per latency cohort, down to the leaf span that holds the time |
| `error_blast_radius` | Measure how many distinct traces an error affects, when it started and how it propagates |
| `what_changed` | Compare traces before/after a deployment or week over week and investigate the mechanism of each material change |
| `agent_behavior_regression` | Explain why an AI agent or workflow uses more tokens, makes more tool calls, fails more or runs slower |
| `trace_metrics_query` | Request, error and duration (RED) queries for trace-derived Prometheus metrics, plus the matching trace queries |
| `trace_investigation` | Shared execution rules the other skills load once before querying (not invoked directly) |

## Prerequisites

- Azure SRE Agent configured on your subscription.
- An Azure Monitor Workspace onboarded to Trace Store. Trace Store is in private preview and supports Azure public cloud only.
- The Azure MCP Server connector configured for this plugin, and an identity with read access to the workspace. Its bundled stdio command uses `@azure/mcp@latest` and selects the `monitor` and `dashboards` namespaces.

The plugin declares its MCP server requirement in `.mcp.json`; installing the plugin records the requirement but does not provision the connector. Configure the connector under **Builder > Connectors**. Marketplace pinning and auto-update apply to the plugin's source commit, not the MCP package. The command resolves `@azure/mcp@latest` on each start and requests online cache checks, so it can pick up new package releases.

Do not publish this plugin until a released `@azure/mcp` version exposes the required comparison commands. The compare commands tracked in [microsoft/mcp#4226](https://github.com/microsoft/mcp/pull/4226) are pending, not usable; do not invoke them based on preview discovery. Critical-path and top-attributes analysis must also be verified in the released package and connected tool list before use. Portal-link tools are not available; do not construct or fabricate Portal URLs.

Tool descriptions are authoritative for command names, parameters, query syntax, result limits, and continuation behavior. The shared [trace investigation contract](skills/trace_investigation/SKILL.md) contains only cross-skill evidence and workflow rules.

For PromQL, `trace_metrics_query` uses `amgmcp_prometheus_query` through the Azure MCP dashboards namespace. This selection exposes the entire dashboards namespace, including dashboard write tools, not only PromQL. The endpoint requires an Entra user with a workspace data role such as Monitoring Data Reader; managed identities and service principals are not supported. Whether SRE Agent exposes and authenticates this namespace is unverified. The mapping from a Trace Store workspace identifier to a Prometheus workspace or data source UID is also unverified. See the [dashboards MCP documentation](https://learn.microsoft.com/en-us/azure/managed-grafana/azure-monitor-dashboards-mcp-server).

## Installation

Install the plugin from the Azure SRE Agent portal:

1. Navigate to **Azure portal > SRE Agent > Skills**
2. Browse the marketplace and search for "Azure Monitor Traces"
3. Click **Install** and select which skills to enable. Enable `trace_investigation` with any other skill.

## Usage

- "My checkout service has been flaky for the last 6 hours, what's wrong?"
- "Why is `POST /orders` slow in workspace `my-amw`?"
- "How many traces hit this `TimeoutException`, and since when?"
- "What changed after yesterday's 14:00 UTC deployment?"
- "Why does the support agent use twice as many tokens this week?"
- "What is the error rate and p99 per operation for the payments service?"

## License

MIT

# Azure Monitor Traces Plugin

Distributed-trace investigation skills for Azure SRE Agent. The skills query Azure Monitor Trace Store through the [Azure MCP Server](https://github.com/microsoft/mcp) `monitor traces` commands and turn trace evidence into a short, checkable answer.

## Skills included

| Skill | Description |
|-------|-------------|
| `investigate-traces` | Rank error and latency candidates for a broad "my app is unhealthy" question, then run the matching diagnostic skill |
| `investigate-latency` | Explain why a selected operation, span or path is slow, per latency cohort, down to the leaf span that holds the time |
| `investigate-errors` | Measure how many distinct traces an error affects, when it started and how it propagates |
| `investigate-changes` | Compare traces before/after a deployment or week over week and investigate the mechanism of each material change |
| `investigate-gen-ai-traces` | Explain why an AI agent or workflow uses more tokens, makes more tool calls, fails more or runs slower |
| `trace_metrics_query` | Request, error and duration (RED) queries for trace-derived Prometheus metrics, plus the matching trace queries |
| `trace-investigation-rules` | Shared execution rules the other skills load once before querying (not invoked directly) |

## Prerequisites

- Azure SRE Agent configured on your subscription.
- An Azure Monitor Workspace onboarded to Trace Store (Azure public cloud only).
- The Azure MCP Server connector configured under **Builder > Connectors**, with an identity that has read access to the workspace. The plugin's `.mcp.json` declares the `monitor` namespace requirement; installing the plugin does not provision the connector.
- For `trace_metrics_query`, the agent's `az rest` tool and access to the workspace Prometheus query endpoint.

## How it works

The skills use only the `monitor traces` commands exposed by the connected server and do not invoke operations missing from its tool list. Comparison analyses and Portal links are not used. Tool descriptions are authoritative for command parameters, query syntax and result limits. Cross-skill evidence rules are in [`trace-investigation-rules`](skills/trace-investigation-rules/SKILL.md).
## Installation

Install the plugin from the Azure SRE Agent portal:

1. Navigate to **Azure portal > SRE Agent > Skills**
2. Browse the marketplace and search for "Azure Monitor Traces"
3. Click **Install** and select which skills to enable. Enable `trace-investigation-rules` with any other skill.

## Usage

- "My checkout service has been flaky for the last 6 hours, what's wrong?"
- "Why is `POST /orders` slow in workspace `my-amw`?"
- "How many traces hit this `TimeoutException`, and since when?"
- "What changed after yesterday's 14:00 UTC deployment?"
- "Why does the support agent use twice as many tokens this week?"
- "What is the error rate and p99 per operation for the payments service?"

## License

MIT

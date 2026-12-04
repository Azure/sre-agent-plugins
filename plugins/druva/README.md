# Druva MCP Server Plugin

Connects Azure SRE Agent to [Druva Data Security Cloud](https://www.druva.com/) through the official Druva MCP server. With it, the agent can see what Druva protects, how backups are doing, why a backup failed, and which recovery points are available, and use that alongside what it already knows about your environment.

## What you can ask

| Skill | Example requests |
|-------|------------------|
| `druva_data_protection` | "Is `sql-orders-prod` protected by Druva? When was its last successful backup?"<br>"Summarize Druva backup health for the last 7 days."<br>"What Druva recovery points do we have for `vm-web-02` from last week?" |
| `druva_backup_failure_investigation` | "Why did the Druva backup of `vm-web-02` fail last night, and how do we fix it?" |
| `druva_protection_coverage` | "Which production resources aren't backed up by Druva?"<br>"Are the resources created in the last 24 hours protected?" |
| `druva_recovery_readiness` | "We're upgrading the orders service tonight. Do its resources have a Druva recovery point within a 4-hour RPO?"<br>"What's the latest Druva recovery point for `sql-orders-prod` before 09:00 today?" |

The skills cover every workload Druva protects. For anything that has to be checked or fixed outside Druva, such as a resource that is stopped or a permission that was removed, the agent uses its own tools and asks for your approval before changing anything.

## Endpoint

| Account type | Endpoint URL |
|--------------|--------------|
| Druva customers | `https://mcp.druva.com/mcp` |
| Druva managed service providers (MSPs) | `https://msp-mcp.druva.com/mcp` |

The Druva MCP server is not available for Druva Australia Cloud or FedRAMP GovCloud.

## Authentication

The Druva MCP server uses **OAuth 2.1** (authorization code with PKCE and dynamic client registration). No API keys or tokens need to be created or stored. The agent acts as the Druva user who signs in, so it can only see and do what that user's Druva role allows.

Sign in with a Druva administrator account that has access to the workloads you want the agent to see. For production, consider a dedicated Druva administrator with only the roles the agent needs.

## Add the connector in Azure portal

1. Navigate to your SRE Agent resource.
2. Select **Builder** > **Connectors** > **Add connector**.
3. Select **Remote MCP server** and select **Next**.
4. Configure the connector:

   | Field | Value |
   |-------|-------|
   | **Name** | `druva` |
   | **Connection type** | Streamable-HTTP |
   | **URL** | Your endpoint from the table above |
   | **Authentication method** | OAuth |

5. Select **Authorize**. A window opens with the Druva sign-in page.
6. Sign in to Druva (password or TOTP) and approve the access request.
7. When the wizard shows **Connected**, select **Add connector**.

Once the connector shows **Connected** status, the Druva MCP tools are available to your agent.

## How it works

The Druva MCP server exposes a small set of general tools instead of one tool per question:

| Tool | Purpose |
|------|---------|
| `list_skills` | List the Druva skills the server offers |
| `recommend_skill` | Match a request to the most relevant Druva skill |
| `retrieve_skill` | Get the instructions for a Druva skill |
| `run_read` | Run a read-only command from a Druva skill |
| `run_write` | Run a non-destructive action from a Druva skill |

The detailed Druva instructions are kept on the server and updated by Druva, so new Druva capabilities are available without updating this plugin. The skills in this plugin tell the agent how to use those tools for common SRE tasks.

## Safety

- **Read first.** The skills answer from Druva data and state the time range and data refresh time they used.
- **Approval before changes.** The agent asks for confirmation before any change in Druva or in your environment.
- **No destructive actions.** The Druva MCP server cannot delete backups, recovery points, or configuration.
- **Your permissions only.** Every request runs with the signed-in Druva user's role.

## Learn more

- [Getting started with the Druva MCP server](https://help.druva.com/en/articles/15654265-getting-started-with-the-druva-mcp-server)
- [Druva MCP server for MSPs](https://help.druva.com/en/articles/17225223-complete-guide-to-druva-msp-mcp-server-for-msps)
- [Druva Help Center](https://help.druva.com)

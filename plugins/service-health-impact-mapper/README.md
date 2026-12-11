# Service Health Impact Mapper

Provide one Azure Service Health tracking ID to assess potentially affected resources, health evidence, and zone resilience. Requires read access to the relevant subscriptions and monitoring sources. The skill produces an impact report and does not modify Azure resources.

The bundled Python 3.10+ helper validates tracking IDs, derives UTC investigation windows, and
pages Resource Graph inventory deterministically. See the skill's query reference for usage.
Resource discovery uses `azure-identity` and the SRE Agent's configured user-assigned managed
identity in Azure public cloud, not an Azure CLI login. Enable ARM authentication for the
Python execution tool and ensure `AZURE_CLIENT_ID` contains that identity's application
(client) ID. Do not hardcode a deployment-specific client ID into the public skill.
Validation and window calculation are offline and use only the Python standard library.

If `AZURE_CLIENT_ID` is missing, the skill now instructs the agent to read its own attached
managed-identity metadata using an existing authenticated Azure tool and pass the verified
client ID to the bundled helper process. No customer-specific ID is stored in this package.
This requires read access to the agent/identity metadata and an unambiguous configured UAMI;
the agent must not guess when several identities are possible. The launch preserves the
same tool's inherited environment and supplies the setting on each resource-discovery call.
This addresses the missing setting, not a missing managed-identity endpoint, proxy support,
or resource permissions. Authentication must still be verified in the target SRE Agent.

The skill automatically requires the bundled `scripts/impact_mapper.py` for tracking-ID
validation, investigation-window calculation, and paginated direct-resource discovery. Users
only need to supply the tracking ID and optional scope; they do not need to request Python
execution separately. The agent resolves the script relative to the installed skill and
records actual execution results in report Appendix E1. No separate custom Python adapter
is part of, or required by, this plugin. The runtime must provide a tool that can access and
execute the installed file with the identity configuration described above. Skill instructions
do not provision that capability: if it is unavailable, the report must disclose the gap and
cannot claim complete discovery.

Install the SDK dependency in a local virtual environment before running resource discovery
or the tests (SRE Agent Python tools already include `azure-identity`):

```bash
python -m pip install -r plugins/service-health-impact-mapper/skills/service-health-impact-mapper/scripts/requirements.txt
```

The helper sends the SDK-returned token value unchanged in the ARM Authorization header and
never prints it. In the SRE Agent sandbox, the platform may provide a placeholder and supply
the real credential through its outbound proxy; do not reject or attempt to decode that value.

From the repository root, run the focused offline tests:

```bash
python -B -m unittest discover -s plugins/service-health-impact-mapper/skills/service-health-impact-mapper/scripts -p "test_*.py" -v
```

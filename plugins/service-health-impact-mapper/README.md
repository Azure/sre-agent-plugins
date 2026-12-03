# Service Health Impact Mapper

Provide one Azure Service Health tracking ID to assess potentially affected resources, health evidence, and zone resilience. Requires read access to the relevant subscriptions and monitoring sources. The skill produces an impact report and does not modify Azure resources.

The bundled Python 3.10+ helper validates tracking IDs, derives UTC investigation windows, and
pages Resource Graph inventory deterministically. See the skill's query reference for usage.
Resource discovery uses `azure-identity` and the SRE Agent's configured user-assigned managed
identity in Azure public cloud, not an Azure CLI login. Enable ARM authentication for the
Python execution tool and ensure `AZURE_CLIENT_ID` contains that identity's application
(client) ID. Do not hardcode a deployment-specific client ID into the public skill.
Validation and window calculation are offline and use only the Python standard library.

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

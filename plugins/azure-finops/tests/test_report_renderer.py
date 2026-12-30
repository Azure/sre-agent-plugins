"""Deterministic static FinOps report renderer tests."""

import copy
import hashlib
import importlib.util
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest


PATH = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "finops-report-renderer"
    / "render.py"
)
SPEC = importlib.util.spec_from_file_location("finops_report_renderer", PATH)
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)

MODELS_PATH = PATH.with_name("models.py")
MODELS_SPEC = importlib.util.spec_from_file_location("finops_report_models", MODELS_PATH)
models = importlib.util.module_from_spec(MODELS_SPEC)
MODELS_SPEC.loader.exec_module(models)

REFRESHED_AT = "2026-08-07T01:30:00Z"
SCOPE = "/subscriptions/sub/resourceGroups/managed"
EVIL = '<script>alert("owned")</script>'


def _model():
    return {
        "title": "FinOps: Cost Overview",
        "description": "Daily snapshot <safe>",
        "refreshedAt": "2026-08-07T01:30:00Z",
        "scopeSummary": ["/subscriptions/sub/resourceGroups/managed"],
        "partial": True,
        "warnings": ["Billing is still settling."],
        "metrics": [
            {
                "label": "30-day spend",
                "value": "$123.45",
                "detail": "ActualCost",
                "tone": "warning",
            }
        ],
        "chart": {
            "type": "line",
            "label": "Daily cost",
            "labels": ["Aug 1", "Aug 2"],
            "values": [12.3, 14.8],
        },
        "sections": [
            {
                "title": "Top services",
                "description": "Ranked by cost.",
                "columns": ["Service", "Cost"],
                "rows": [["Storage<script>", "$80.00"]],
            }
        ],
    }


def test_render_is_deterministic_secure_and_static():
    first = renderer.render_report(_model())
    second = renderer.render_report(_model())

    assert first == second
    assert "Content-Security-Policy" in first
    assert "nonce=\"{REPORT_NONCE}\"" in first
    assert "cdn.jsdelivr.net" not in first
    assert "<polyline" in first and "<script src=" not in first
    assert "window.sreagent" not in first
    assert "innerHTML" not in first
    assert "Storage&lt;script&gt;" in first
    assert "Daily snapshot &lt;safe&gt;" in first
    assert "Billing is still settling." in first


def test_browser_script_is_a_complete_sibling_asset_without_html_drift():
    asset = PATH.with_name("dashboard-script.html")
    script = asset.read_text(encoding="utf-8")
    assert script.startswith('\n<script nonce="{REPORT_NONCE}">\n')
    assert script.endswith("})();\n</script>")
    assert renderer._DASHBOARD_SCRIPT == script
    dashboard = {"title": "Dashboard", "refreshedAt": REFRESHED_AT,
                 "tabs": [{"id": "coverage", "title": "Coverage", "status": "ready"}]}
    assert script in renderer.render_report(dashboard)
    assert hashlib.sha256(renderer.render_report(_model()).encode("utf-8")).hexdigest() == (
        "ef5561bd17d4687c5cf05a7586e447ed7113750e3e59edf0168ca040e454c420"
    )


def test_render_handles_empty_sections_and_no_chart():
    model = {
        "title": "Empty",
        "refreshedAt": "2026-08-07T01:30:00Z",
        "sections": [
            {
                "title": "Rows",
                "columns": ["Name"],
                "rows": [],
                "emptyMessage": "Nothing found.",
            }
        ],
    }
    output = renderer.render_report(model)

    assert "Nothing found." in output
    assert "chart.umd.min.js" not in output
    assert "No headline metrics were produced." in output


def test_render_rejects_invalid_shapes():
    with pytest.raises(ValueError, match="title is required"):
        renderer.render_report({"refreshedAt": "now"})
    with pytest.raises(ValueError, match="equal length"):
        renderer.render_report(
            {
                "title": "Bad",
                "refreshedAt": "now",
                "chart": {"label": "x", "labels": ["a"], "values": []},
            }
        )


def test_write_report_creates_file(tmp_path):
    path = tmp_path / "nested" / "report.html"
    assert renderer.write_report(_model(), path) == str(path)
    assert path.read_text().startswith("<!doctype html>")


def _context():
    return {
        "refreshed_at": REFRESHED_AT,
        "scope_summary": [SCOPE],
        "partial": True,
        "warnings": ["Scope z failed.", "Billing is settling."],
        "scope_coverage": [
            {
                "scope": SCOPE,
                "status": "partial",
                "included": 4,
                "excluded": 2,
                "unattributed": 1,
                "cost_usd": 30.03,
                "partial": True,
                "detail": EVIL,
            }
        ],
    }


def _overview():
    return {
        "total_usd": 30.03,
        "daily": [
            {"date": "2026-08-02", "cost_usd": 20.02},
            {"date": "2026-08-01", "cost_usd": 10.01},
        ],
        "by_service": [
            {"service": EVIL, "cost_usd": 15.015},
            {"service": "Storage", "cost_usd": 15.015},
        ],
        "by_resource_group": [
            {"resource_group": "rg-b", "cost_usd": 10},
            {"resource_group": "rg-a", "cost_usd": 20.03},
        ],
    }


def _rightsizing():
    return [
        {
            "resourceId": f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/{EVIL}",
            "resourceType": "microsoft.compute/virtualmachines",
            "kind": "oversized",
            "currentSku": "D4",
            "recommendedAction": "Resize",
            "currentMonthlyUsd": 1.0,
            "estMonthlySavingsUsd": 0.1,
            "validated": True,
            "evidence": ["p95 CPU 4%"],
            "sources": ["azure-monitor"],
        },
        {
            "resourceId": f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/vm-b",
            "resourceType": "microsoft.compute/virtualmachines",
            "kind": "advisor",
            "currentSku": "D2",
            "recommendedAction": "Verify and resize",
            "currentMonthlyUsd": 2.0,
            "estMonthlySavingsUsd": 0.2,
            "validated": None,
            "evidence": ["Advisor only"],
            "sources": ["advisor"],
        },
        {
            "resourceId": f"{SCOPE}/providers/Microsoft.Storage/storageAccounts/review",
            "resourceType": "microsoft.storage/storageaccounts",
            "kind": "review",
            "currentSku": "",
            "recommendedAction": "Review cost",
            "currentMonthlyUsd": 100,
            "estMonthlySavingsUsd": None,
            "validated": None,
            "evidence": [],
            "sources": ["cost"],
        },
    ]


def _budgets():
    return {
        "as_of": "2026-08-06",
        "budget_count": 2,
        "budgets": [
            {
                "name": "safe",
                "scope": SCOPE,
                "amount": 1000,
                "currency": "USD",
                "current_spend": 0,
                "pct_used": 0,
                "forecast_spend": 0,
                "forecast_source": "run-rate",
                "pct_forecast": 0,
                "status": "on_track",
                "breached_notifications": [],
                "mtd_crosscheck": None,
            },
            {
                "name": EVIL,
                "scope": SCOPE,
                "amount": 100,
                "currency": "USD",
                "current_spend": 110,
                "pct_used": 110,
                "forecast_spend": 150,
                "forecast_source": "azure",
                "pct_forecast": 150,
                "status": "over_budget",
                "breached_notifications": [
                    {"name": "actual_100", "threshold": 100, "type": "actual"}
                ],
                "mtd_crosscheck": None,
            },
        ],
        "summary": {
            "total_amount": 1100,
            "total_current": 110,
            "total_forecast": 150,
            "over_budget": 1,
            "forecast_over": 0,
            "at_risk": 0,
            "on_track": 1,
        },
        "gates": [{"name": EVIL, "reason": "current spend is over", "status": "over_budget"}],
        "no_budgets": False,
    }


def _optimization():
    finding = _rightsizing()[1]
    return {
        "as_of": "2026-08-06",
        "headline": {
            "total_monthly_spend": 500,
            "potential_monthly_savings": 0.2,
            "anomaly_count": 1,
            "top_anomaly_impact_usd": 90,
            "budgets_over": 0,
            "budgets_forecast_over": 1,
            "budgets_at_risk": 0,
            "untagged_usd": 40,
            "unallocated_pct": 8,
        },
        "priorities": [
            {
                "rank": 2,
                "category": "rightsizing",
                "impact_type": "savings",
                "impact_usd": 0.2,
                "title": "Resize vm-b",
                "detail": "advisor",
                "action": "Verify and resize",
                "validated": None,
            },
            {
                "rank": 1,
                "category": "budget",
                "impact_type": "overrun",
                "impact_usd": 200,
                "title": EVIL,
                "detail": "forecast over",
                "action": "Review",
                "validated": None,
            },
        ],
        "rightsizing": {
            "potential_monthly_savings": 0.2,
            "count": 1,
            "top": [finding],
        },
        "anomalies": {
            "count": 1,
            "top_impact_usd": 90,
            "top": [
                {
                    "kind": "spike",
                    "dimension": "service",
                    "value": "Compute",
                    "current_usd": 100,
                    "baseline_mean_usd": 10,
                    "impact_usd": 90,
                }
            ],
        },
        "budgets": {
            "no_budgets": False,
            "summary": {},
            "over": [],
            "forecast_over": [
                {
                    "name": "prod",
                    "status": "forecast_over",
                    "currency": "USD",
                    "current_spend": 800,
                    "amount": 1000,
                    "forecast_spend": 1200,
                    "forecast_source": "run-rate",
                }
            ],
            "at_risk": [],
        },
        "governance": {
            "untagged_usd": 40,
            "unallocated_usd": 40,
            "unallocated_pct": 8,
            "untagged_top": [{"resourceId": EVIL, "monthly_usd": 40}],
            "tag_hygiene": [
                {
                    "canonical": "prod",
                    "variants": {"Prod": 20, "prod": 10},
                    "cost_affected": 30,
                }
            ],
            "budget_gates": [
                {
                    "name": "prod",
                    "status": "forecast_over",
                    "overrun_usd": 200,
                    "currency": "USD",
                }
            ],
        },
    }


def _ai_spend():
    return {
        "as_of": "2026-08-06",
        "total_ai_usd": 30.03,
        "resource_count": 2,
        "model_count": 2,
        "by_service_family": [
            {"service_family": "Machine Learning", "monthly_usd": 10, "pct": 33.3},
            {
                "service_family": "Cognitive Services / OpenAI",
                "monthly_usd": 20.03,
                "pct": 66.7,
            },
        ],
        "by_meter_type": [
            {"meter_type": "compute", "monthly_usd": 0.2, "pct": 0.7},
            {"meter_type": "model_token", "monthly_usd": 0.1, "pct": 0.3},
            {"meter_type": "model_token", "monthly_usd": 19.73, "pct": 65.7},
            {"meter_type": "other_cognitive", "monthly_usd": 10, "pct": 33.3},
        ],
        "by_resource": [
            {
                "resourceId": f"{SCOPE}/providers/Microsoft.CognitiveServices/accounts/a",
                "resourceName": EVIL,
                "kind": "AIServices",
                "service_family": "Cognitive Services / OpenAI",
                "monthly_usd": 20.03,
                "pct": 66.7,
                "top_model": "gpt-4o",
            }
        ],
        "by_model": [
            {"model": "gpt-4o-mini", "monthly_usd": 5, "pct": 25.2, "resource_count": 1},
            {"model": "gpt-4o", "monthly_usd": 14.83, "pct": 74.8, "resource_count": 1},
        ],
        "top_drivers": [
            {
                "resourceName": EVIL,
                "service_family": "Cognitive Services / OpenAI",
                "model": "gpt-4o",
                "meter_type": "model_token",
                "monthly_usd": 14.83,
            }
        ],
        "hints": [
            {
                "type": "commitment_opportunity",
                "target": EVIL,
                "detail": "Evaluate PTU.",
                "monthly_usd": 14.83,
            }
        ],
    }


def _reliability():
    return {
        "as_of": "2026-08-06",
        "total_usd": 1200,
        "resource_count": 2,
        "reliability_signal_count": 4,
        "coverage": {
            "cost_resource_count": 2,
            "reliability_resource_count": 2,
            "joined_resource_count": 1,
            "unmatched_reliability_count": 1,
            "subscription_level_event_count": 1,
        },
        "by_resource": [
            {
                "resourceId": f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/a",
                "resourceName": EVIL,
                "resourceGroup": "managed",
                "service": "Compute",
                "monthly_usd": 1200,
                "pct": 100,
                "alert_count": 2,
                "sev_counts": {"Sev0": 0, "Sev1": 1, "Sev2": 1, "Sev3": 0, "Sev4": 0},
                "sev0": 0,
                "sev1": 1,
                "sev2": 1,
                "sev3": 0,
                "sev4": 0,
                "health_event_count": 1,
                "advisor_reliability_count": 1,
                "reliability_score": 14,
                "pain_per_1000_usd": 11.67,
                "risk_band": "high",
                "primary_signal": "alert",
            }
        ],
        "by_service": [
            {
                "service": "Compute",
                "monthly_usd": 1200,
                "resource_count": 1,
                "alert_count": 2,
                "health_event_count": 1,
                "advisor_reliability_count": 1,
                "reliability_score": 14,
                "pct": 100,
                "risk_band": "high",
            }
        ],
        "top_drivers": [],
        "hints": [
            {
                "type": "high_incident_low_spend",
                "target": "api",
                "detail": "Invest in resilience.",
                "monthly_usd": 50,
                "reliability_score": 12,
            },
            {
                "type": "high_spend_no_pain",
                "target": "batch",
                "detail": "Verify before rightsizing.",
                "monthly_usd": 2000,
                "reliability_score": 0,
            },
        ],
        "unmatched_reliability": [
            {
                "resourceId": f"{SCOPE}/providers/Microsoft.Web/sites/missing",
                "resourceName": "missing",
                "signal_type": "alert",
                "severity": "Sev2",
                "score": 3,
                "date": "2026-08-05",
                "detail": EVIL,
            }
        ],
        "data_quality": {
            "cost_partial": True,
            "sources_used": {
                "usage_details": True,
                "alerts": True,
                "resource_health": False,
                "advisor_highavailability": True,
            },
            "limitations": ["Alerts are weighted counts.", EVIL],
        },
    }


def _digest(value):
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _contains_exact(value, wanted):
    if isinstance(value, dict):
        return any(_contains_exact(item, wanted) for item in value.values())
    if isinstance(value, list):
        return any(_contains_exact(item, wanted) for item in value)
    return value == wanted


def _reverse_lists(value):
    copied = copy.deepcopy(value)
    if isinstance(copied, list):
        return list(reversed(copied))
    for key, item in copied.items():
        if isinstance(item, list):
            copied[key] = list(reversed(item))
        elif isinstance(item, dict):
            for child_key, child in item.items():
                if isinstance(child, list):
                    item[child_key] = list(reversed(child))
    return copied


def test_cost_overview_adapter_preserves_partial_scope_and_sorts():
    model = models.build_cost_overview_model(_overview(), **_context())

    assert model["partial"] is True
    assert model["refreshedAt"] == REFRESHED_AT
    assert model["scopeSummary"] == [SCOPE]
    assert model["chart"]["labels"] == ["2026-08-01", "2026-08-02"]
    assert model["sections"][0]["rows"] == [
        [EVIL, "$15.02"],
        ["Storage", "$15.02"],
    ]
    assert model["sections"][-1]["title"] == "Scope coverage"


def test_rightsizing_adapter_uses_decimal_boundaries_and_verify_labels():
    model = models.build_rightsizing_savings_model(_rightsizing(), **_context())

    assert model["metrics"][0]["value"] == "$0.30"
    assert model["metrics"][3]["value"] == "2"
    assert model["chart"]["values"] == [0.2, 0.1]
    assert model["sections"][0]["rows"][-1][6] == "—"
    assert model["sections"][0]["rows"][0][7] == "verify first"


def test_missing_cost_is_not_rendered_as_zero_and_contradicted_savings_are_excluded():
    overview = _overview()
    overview["total_usd"] = None
    overview_model = models.build_cost_overview_model(overview, **_context())
    assert overview_model["metrics"][0]["value"] == "—"
    assert overview_model["partial"] is True
    assert "Total cost was not supplied." in overview_model["warnings"]
    rightsizing = [
        {"resourceId": "/r/a", "estMonthlySavingsUsd": 20, "validated": None},
        {"resourceId": "/r/b", "estMonthlySavingsUsd": 100, "validated": False},
    ]
    model = models.build_rightsizing_savings_model(rightsizing, **_context())
    assert model["metrics"][0]["value"] == "$20.00"
    assert model["chart"]["values"] == [20]


def test_missing_optimization_headline_is_unknown():
    model = models.build_cost_optimization_model({"headline": {}}, **_context())
    assert [metric["value"] for metric in model["metrics"]] == ["—"] * 5


def test_budget_adapter_gates_first_and_labels_estimates():
    model = models.build_budget_status_model(_budgets(), **_context())

    assert model["sections"][0]["rows"][0][0] == "over_budget"
    assert model["sections"][1]["rows"][0][0] == EVIL
    assert "Run-rate forecasts are estimates" in " ".join(model["warnings"])
    assert "asynchronously" in " ".join(model["warnings"])
    assert model["chart"]["label"].endswith("(100% = budget limit)")


def test_cost_optimization_adapter_keeps_impact_types_separate():
    model = models.build_cost_optimization_model(_optimization(), **_context())

    priorities = model["sections"][0]["rows"]
    assert priorities[0][2] == "overrun"
    assert priorities[1][2] == "savings"
    assert model["metrics"][1]["value"] == "$0.20"
    assert model["metrics"][4]["value"] == "$40.00"
    assert priorities[1][-1] == "verify first"
    assert "Run-rate budget forecasts are estimates." in model["warnings"]


def test_ai_spend_adapter_keeps_token_and_compute_separate():
    model = models.build_ai_spend_model(_ai_spend(), **_context())

    assert model["metrics"][3]["value"] == "$19.83"
    assert model["metrics"][4]["value"] == "$0.20"
    assert model["metrics"][5]["value"] == "$0.00"
    assert model["chart"]["labels"] == ["gpt-4o", "gpt-4o-mini"]
    assert model["sections"][-3]["rows"][0][-1] == "$14.83"
    assert model["sections"][-2]["rows"][0][-1] == "verify first"


def test_ai_spend_adapter_separates_agent_service_cost_from_model_tokens():
    result = _ai_spend()
    result["by_meter_type"].append(
        {"meter_type": "agent_service", "monthly_usd": 241.21, "pct": 88.0}
    )
    model = models.build_ai_spend_model(result, **_context())

    assert model["metrics"][3]["value"] == "$19.83"
    assert model["metrics"][5]["value"] == "$241.21"
    split_rows = model["sections"][0]["rows"]
    assert ["meter type", "agent_service", "$241.21", "88.0%"] in split_rows


@pytest.mark.parametrize(
    ("resource_id", "expected"),
    [
        (
            f"{SCOPE}/providers/Microsoft.CognitiveServices/accounts/foundry",
            ["sub", "managed", "Microsoft.CognitiveServices/accounts", "foundry"],
        ),
        (
            "/SUBSCRIPTIONS/s/RESOURCEGROUPS/rg/providers/Microsoft.Sql/servers/sql/databases/db",
            ["s", "rg", "Microsoft.Sql/servers/databases", "db"],
        ),
        (
            f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/vm/providers/"
            "Microsoft.Insights/diagnosticSettings/logs",
            ["sub", "managed", "Microsoft.Insights/diagnosticSettings", "logs"],
        ),
        (
            "/subscriptions/s/providers/Microsoft.CognitiveServices/accounts/ai",
            ["s", "(unknown)", "Microsoft.CognitiveServices/accounts", "ai"],
        ),
        (
            f"{SCOPE}/providers/Microsoft.CognitiveServices/accounts",
            ["sub", "managed", "(unknown)", "(unknown)"],
        ),
        ("", ["(unknown)", "(unknown)", "(unknown)", "(unknown)"]),
    ],
)
def test_ai_spend_resource_columns_split_arm_identity(resource_id, expected):
    result = _ai_spend()
    result["by_resource"] = [{**result["by_resource"][0], "resourceId": resource_id, "resourceName": ""}]

    model = models.build_ai_spend_model(result, **_context())
    section = next(item for item in model["sections"] if item["title"] == "By resource")

    assert section["columns"][:4] == ["Subscription ID", "Resource group", "Resource type", "Name"]
    assert section["rows"][0][:4] == expected
    assert section["resourceIds"] == [resource_id]


def test_ai_spend_resource_id_is_available_in_expanded_name_and_escaped():
    result = _ai_spend()
    resource_id = f"{SCOPE}/providers/Microsoft.CognitiveServices/accounts/{EVIL}"
    result["by_resource"][0]["resourceId"] = resource_id
    model = models.build_ai_spend_model(result, **_context())

    output = renderer.render_report(model)
    assert "<th>Resource ID</th>" not in output
    assert '<details class="resource-identity"><summary>&lt;script&gt;' in output
    assert f"<code>{renderer._escape(resource_id)}</code>" in output
    assert EVIL not in output


def test_ai_resource_details_follow_cost_sorted_rows():
    result = _ai_spend()
    first = result["by_resource"][0]
    second = {
        **first,
        "resourceId": f"{SCOPE}/providers/Microsoft.App/agents/second",
        "resourceName": "second",
        "monthly_usd": 50,
    }
    result["by_resource"].append(second)
    model = models.build_ai_spend_model(result, **_context())
    section = next(item for item in model["sections"] if item["title"] == "By resource")

    assert section["rows"][0][3] == "second"
    assert section["resourceIds"][0] == second["resourceId"]
    assert section["resourceIds"][1] == first["resourceId"]


def _rendered_table(section):
    markup = renderer._sections({"sections": [section]}, heading_level=3)
    root = ET.fromstring(markup)
    headings = [cell.text for cell in root.findall(".//thead/tr/th")]
    rows = [row.findall("td") for row in root.findall(".//tbody/tr")]
    return markup, headings, rows


def test_resource_tables_split_nested_and_partial_ids_without_losing_details():
    nested = f"{SCOPE}/providers/Microsoft.Sql/servers/sql/databases/db"
    extension = (
        f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/vm/providers/"
        "Microsoft.Insights/diagnosticSettings/logs"
    )
    incomplete = f"{SCOPE}/providers/Microsoft.Compute/virtualMachines"
    section = {
        "title": "Resources",
        "columns": ["Resource", "Cost"],
        "rows": [[nested, "$3.00"], [extension, "$2.00"], [incomplete, "$1.00"]],
    }
    original = copy.deepcopy(section)

    _, headings, rows = _rendered_table(section)
    assert headings == ["Subscription ID", "Resource group", "Resource type", "Name", "Cost"]
    assert [[cell.text for cell in row[:3]] for row in rows] == [
        ["sub", "managed", "Microsoft.Sql/servers/databases"],
        ["sub", "managed", "Microsoft.Insights/diagnosticSettings"],
        ["sub", "managed", "(unknown)"],
    ]
    assert [row[3].find("details/summary").text for row in rows] == ["db", "logs", "(unknown)"]
    assert [row[3].find("details/span/code").text for row in rows] == [nested, extension, incomplete]
    assert [row[4].text for row in rows] == ["$3.00", "$2.00", "$1.00"]
    assert section == original


def test_mixed_resource_and_nonresource_values_preserve_scopes_and_labels():
    resource_id = f"{SCOPE}/providers/Microsoft.App/agents/assistant"
    section = {
        "title": "Detected anomalies",
        "columns": ["Dimension", "Driver", "Current"],
        "rows": [
            ["resourceId", resource_id, "$9.00"],
            ["service", "Storage", "$2.00"],
            ["resourceGroup", SCOPE, "$1.00"],
        ],
    }
    _, headings, rows = _rendered_table(section)

    assert headings == [
        "Dimension", "Subscription ID", "Resource group", "Resource type", "Name / Driver", "Current",
    ]
    assert [cell.text for cell in rows[0][1:4]] == ["sub", "managed", "Microsoft.App/agents"]
    assert rows[0][4].find("details/summary").text == "assistant"
    assert rows[0][4].find("details/span/code").text == resource_id
    assert [cell.text for cell in rows[1][1:5]] == ["—", "—", "—", "Storage"]
    assert [cell.text for cell in rows[2][1:5]] == ["—", "—", "—", SCOPE]


def test_multiple_resource_columns_keep_their_own_ids_and_escape_untrusted_names():
    observed = f"{SCOPE}/providers/Microsoft.App/agents/observed"
    target = f'{SCOPE}/providers/Microsoft.App/agents/<img onerror="x">'
    section = {
        "title": "Accountability",
        "columns": ["Control", "Observed", "Target"],
        "rows": [["Review", observed, target]],
    }
    markup, headings, rows = _rendered_table(section)

    assert headings == [
        "Control",
        "Observed - Subscription ID", "Observed - Resource group", "Observed - Resource type", "Observed - Name",
        "Target - Subscription ID", "Target - Resource group", "Target - Resource type", "Target - Name",
    ]
    assert rows[0][4].find("details/span/code").text == observed
    assert rows[0][8].find("details/summary").text == '<img onerror="x">'
    assert rows[0][8].find("details/span/code").text == target
    assert '<img onerror="x">' not in markup


def test_missing_resource_id_keeps_supplied_name_and_group_without_fabricating_details():
    resource_id = f"{SCOPE}/providers/Microsoft.Web/sites/known"
    section = {
        "title": "Resources",
        "columns": ["Resource", "Resource ID", "Resource group", "Score"],
        "rows": [["known", resource_id, "managed", "2"], ["orphan", "", "other", "1"]],
    }

    _, headings, rows = _rendered_table(section)
    assert headings == ["Subscription ID", "Resource group", "Resource type", "Name", "Score"]
    assert [cell.text for cell in rows[1][:4]] == ["(unknown)", "other", "(unknown)", "orphan"]
    assert rows[1][3].find("details") is None


def test_reliability_tables_merge_existing_name_and_group_with_full_id():
    model = models.build_cost_vs_reliability_model(_reliability(), **_context())
    for title in ("Spend and pain", "Unmatched reliability signals"):
        section = next(item for item in model["sections"] if item["title"] == title)
        _, headings, rows = _rendered_table(section)
        assert headings[:4] == ["Subscription ID", "Resource group", "Resource type", "Name"]
        assert "Resource ID" not in headings
        assert rows[0][0].text == "sub"
        assert rows[0][1].text == "managed"
        assert rows[0][3].find("details/span/code").text == section["rows"][0][1]
    assert rows[0][3].find("details/summary").text == "missing"


def test_optimization_tables_split_ids_and_preserve_nonresource_targets():
    result = _optimization()
    resource_id = f"{SCOPE}/providers/Microsoft.Compute/virtualMachines/vm-b"
    result["governance"]["untagged_top"] = [{"resourceId": resource_id, "monthly_usd": 40}]
    result["anomalies"]["top"].append({
        "kind": "spike", "dimension": "resourceId", "value": resource_id,
        "current_usd": 5, "baseline_mean_usd": 1, "impact_usd": 4,
    })
    result["priorities"].append({
        "rank": 3, "category": "anomaly", "impact_type": "spike", "impact_usd": 4,
        "title": f"spike: resourceId={resource_id}", "resourceId": resource_id,
        "detail": "current 5 vs baseline 1", "action": "Investigate",
    })
    model = models.build_cost_optimization_model(result, **_context())

    for title in ("Top priorities", "Rightsizing", "Cost anomalies", "Governance and policy"):
        section = next(item for item in model["sections"] if item["title"] == title)
        markup, headings, rows = _rendered_table(section)
        assert "Subscription ID" in headings
        assert "Resource group" in headings
        assert "Resource type" in headings
        assert resource_id in [
            code.text for row in rows for cell in row for code in cell.findall(".//details/span/code")
        ]
        assert resource_id not in [cell.text for row in rows for cell in row]
        if title == "Top priorities":
            assert "spike: resourceId=vm-b" in markup
            budget = next(row for row in rows if row[1].text == "budget")
            budget_identity = headings.index("Subscription ID")
            assert [cell.text for cell in budget[budget_identity:budget_identity + 4]] == ["—"] * 4
            rightsizing = next(row for row in rows if row[1].text == "rightsizing")
            assert [cell.text for cell in rightsizing[budget_identity:budget_identity + 4]] == ["(unknown)"] * 4
        if title == "Governance and policy":
            assert "Name / Target" in headings
            assert any(cell.text == "prod" for row in rows for cell in row)


def test_cost_vs_reliability_adapter_preserves_quality_and_signal_fields():
    model = models.build_cost_vs_reliability_model(_reliability(), **_context())

    assert model["partial"] is True
    assert model["metrics"][3]["value"] == "50.0%"
    spend_row = model["sections"][0]["rows"][0]
    assert spend_row[5:13] == ["2", "0", "1", "1", "0", "0", "1", "1"]
    assert spend_row[13:] == ["14", "11.67", "high", "alert"]
    assert model["sections"][2]["rows"][0][0] == "high_incident_low_spend"
    assert model["sections"][3]["rows"][0][0] == "high_spend_no_pain"
    assert any(row[0] == "limitation" for row in model["sections"][5]["rows"])
    assert "complete incident system" in " ".join(model["warnings"])


@pytest.mark.parametrize(
    ("builder", "empty"),
    [
        (
            models.build_cost_overview_model,
            {"total_usd": 0, "daily": [], "by_service": [], "by_resource_group": []},
        ),
        (models.build_rightsizing_savings_model, []),
        (
            models.build_budget_status_model,
            {
                "budgets": [],
                "summary": {
                    "total_amount": 0,
                    "total_current": 0,
                    "total_forecast": 0,
                    "over_budget": 0,
                    "forecast_over": 0,
                    "at_risk": 0,
                    "on_track": 0,
                },
                "gates": [],
                "no_budgets": True,
            },
        ),
        (
            models.build_cost_optimization_model,
            {
                "headline": {},
                "priorities": [],
                "rightsizing": {},
                "anomalies": {},
                "budgets": {},
                "governance": {},
            },
        ),
        (
            models.build_ai_spend_model,
            {
                "total_ai_usd": 0,
                "resource_count": 0,
                "model_count": 0,
                "by_service_family": [],
                "by_meter_type": [],
                "by_resource": [],
                "by_model": [],
                "top_drivers": [],
                "hints": [],
            },
        ),
        (
            models.build_cost_vs_reliability_model,
            {
                "total_usd": 0,
                "resource_count": 0,
                "reliability_signal_count": 0,
                "coverage": {},
                "by_resource": [],
                "by_service": [],
                "hints": [],
                "unmatched_reliability": [],
                "data_quality": {},
            },
        ),
    ],
)
def test_all_adapters_render_empty_states(builder, empty):
    model = builder(empty, refreshed_at=REFRESHED_AT)
    output = renderer.render_report(model)

    assert output.startswith("<!doctype html>")
    assert "No chart data was produced." in output
    assert "class=\"empty\"" in output


@pytest.mark.parametrize(
    ("builder", "fixture", "model_hash", "html_hash"),
    [
        (
            models.build_cost_overview_model,
            _overview,
            "7ef73ae67ce1086e0ed8eb7a431f821c75c6c0cb8f207b4585819b3ddf4c7dab",
            "eafedc7acaadc020e19781d45f66f51be524382bf838db27a24db1530b81caad",
        ),
        (
            models.build_rightsizing_savings_model,
            _rightsizing,
            "582d55595fb372e18e87690e04380614a2ba67cc84a3535f0441674e5095801f",
            "b613c034718243724f7d82ededbd168b720005cae429d7ed630fb2ab5b8ab2d4",
        ),
        (
            models.build_budget_status_model,
            _budgets,
            "07f8af03e2ff258a9252aa7ef8697235ec6379ddf6ad10bf6ab031ef929c4732",
            "550638f271c4ccf169fda14afaeee90999905557b3775c77bc4a8b50f5617a91",
        ),
        (
            models.build_cost_optimization_model,
            _optimization,
            "b042471933ac40875fa4f538021bd9bf9ab111e4908d53ee06047e53ecdd3146",
            "63ecbc42077756223b9b79b6ff052fec8f3730908a3d6479e4a087eab67e5460",
        ),
        (
            models.build_ai_spend_model,
            _ai_spend,
            "bb41d64f6ec60c2cb24cb5e2740b2c218b710fcb72c462ebdd2b8aa49b438eed",
            "79cbcc406911f6a978e2bc9b596c94ce054b43c8043d4c9c55aa0c353325e3a5",
        ),
        (
            models.build_cost_vs_reliability_model,
            _reliability,
            "82f4594649f737f150f756ed662a1f062fc19dbeebfeb4be5669d0055bc4725b",
            "eb11e4fccae35371f1b9ac24ceb1cf548f9ae67611afbd1860e3da28b75f62ec",
        ),
    ],
)
def test_adapter_models_and_html_have_stable_hashes(
    builder, fixture, model_hash, html_hash
):
    original = builder(fixture(), **_context())
    reordered = builder(_reverse_lists(fixture()), **_context())
    rendered = renderer.render_report(original)

    assert _digest(original) == _digest(reordered) == model_hash
    assert hashlib.sha256(rendered.encode()).hexdigest() == html_hash
    assert hashlib.sha256(renderer.render_report(reordered).encode()).hexdigest() == html_hash


@pytest.mark.parametrize(
    ("builder", "fixture"),
    [
        (models.build_cost_overview_model, _overview),
        (models.build_rightsizing_savings_model, _rightsizing),
        (models.build_budget_status_model, _budgets),
        (models.build_cost_optimization_model, _optimization),
        (models.build_ai_spend_model, _ai_spend),
        (models.build_cost_vs_reliability_model, _reliability),
    ],
)
def test_malicious_strings_are_unescaped_in_models_and_escaped_at_render(builder, fixture):
    model = builder(fixture(), **_context())
    output = renderer.render_report(model)

    assert _contains_exact(model, EVIL)
    assert EVIL not in output
    assert "&lt;script&gt;alert(&quot;owned&quot;)&lt;/script&gt;" in output


def test_adapters_require_supplied_refresh_and_reject_unsafe_numbers():
    with pytest.raises(ValueError, match="refreshed_at is required"):
        models.build_cost_overview_model({"total_usd": 0}, refreshed_at="")
    with pytest.raises(ValueError, match="finite number"):
        models.build_cost_overview_model(
            {"total_usd": "1.00"}, refreshed_at=REFRESHED_AT
        )
    with pytest.raises(ValueError, match="finite number"):
        models.build_ai_spend_model(
            {
                "total_ai_usd": float("nan"),
                "resource_count": 0,
                "model_count": 0,
            },
            refreshed_at=REFRESHED_AT,
        )


def test_model_adapters_have_no_clock_or_network_access():
    source = MODELS_PATH.read_text()

    assert "datetime" not in source
    assert "date.today" not in source
    assert "socket" not in source
    assert "requests" not in source
    assert "urllib" not in source


def test_skill_documents_all_adapter_apis():
    skill = MODELS_PATH.with_name("SKILL.md").read_text()

    for name in models.__all__:
        assert name in skill
    assert "refreshed_at" in skill
    assert "scope_coverage" in skill
    assert "write_report(model, output_path)" in skill

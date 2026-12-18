"""Offline tests for the Advisor query helpers ported from the ARM MCP azure-optimization skill."""

import importlib.util
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent.parent / "skills" / "finops-rightsizing-advisor"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


aq = _load("advisor_query")
rightsize = _load("rightsize")

SUB = "00000000-0000-0000-0000-000000000001"
SCOPE = f"/subscriptions/{SUB}"
RG_SCOPE = f"/subscriptions/{SUB}/resourceGroups/rg-app"
VM = f"/subscriptions/{SUB}/resourcegroups/rg-app/providers/microsoft.compute/virtualmachines/vm1"
VM2 = f"/subscriptions/{SUB}/resourcegroups/rg-other/providers/microsoft.compute/virtualmachines/vm2"
VM_RI = aq.VM_RI_TYPE_ID
SQL_RI = "0169a2e1-c7bf-4c37-90b8-0714811c82d3"
UNDER_VM = aq.UNDERUTILIZED_VM_TYPE_IDS[0]


def _row(**kw):
    base = {"subscriptionId": SUB, "resourceGroup": "rg-app", "resourceId": VM,
            "recommendationTypeId": UNDER_VM, "problem": "Right-size VM",
            "savingsAmount": 10.0, "savingsCurrency": "USD"}
    base.update(kw)
    return base


def test_queries_are_single_line_scoped_and_cli_safe():
    q = aq.build_advisor_queries(RG_SCOPE)
    for text in (q["recommendations"], q["unattached_disks"]):
        assert "\n" not in text and '"' not in text
        assert f"subscriptionId =~ '{SUB}'" in text
        assert "resourceGroup =~ 'rg-app'" in text
    assert q["recommendations"].count(f"subscriptionId =~ '{SUB}'") == 2
    assert aq.UNATTACHED_DISK_TYPE_ID in q["unattached_disks"]
    assert "resourceGroup =~" not in aq.build_advisor_queries(SCOPE)["recommendations"]
    # Contracted (negotiated) savings must win over retail list price.
    rec = q["recommendations"]
    assert rec.index("useContracted = not(hasExt)") < rec.index("useRetail = not(hasExt) and not(useContracted)")


@pytest.mark.parametrize("bad", ["", "/subscriptions/not-a-guid",
                                 f"/subscriptions/{SUB}/resourceGroups/x' or 1==1",
                                 "/providers/Microsoft.Management/managementGroups/mg"])
def test_invalid_scope_is_rejected(bad):
    with pytest.raises(ValueError):
        aq.build_advisor_queries(bad)


def test_commitments_keep_only_three_year_thirty_day():
    sub_id = f"/subscriptions/{SUB}"
    rows = [
        _row(resourceId=sub_id, resourceGroup="", recommendationTypeId=SQL_RI, term="P1Y", lookbackPeriod="30"),
        _row(resourceId=sub_id, resourceGroup="", recommendationTypeId=SQL_RI, term="P3Y", lookbackPeriod="7"),
        _row(resourceId=sub_id, resourceGroup="", recommendationTypeId=SQL_RI, term="P3Y", lookbackPeriod="30",
             savingsAmount=50.0),
        _row(resourceId=sub_id, resourceGroup="", recommendationTypeId=VM_RI, term="P3Y", lookbackPeriod=""),
    ]
    out = aq.normalize_advisor_rows(rows, SCOPE)
    assert sorted((r["recommendationTypeId"], r["savingsUsd"]) for r in out) == [(SQL_RI, 50.0), (VM_RI, 10.0)]


def test_cpu_threshold_disk_type_scope_and_duplicates():
    rows = [
        _row(maxCpuP95=30.0, lowCpuThreshold=15.0),
        _row(maxCpuP95=12.0, lowCpuThreshold=15.0, savingsAmount=20.0),
        _row(maxCpuP95=12.0, lowCpuThreshold=15.0, savingsAmount=5.0),
        _row(recommendationTypeId=aq.UNATTACHED_DISK_TYPE_ID),
        _row(resourceId=VM2, resourceGroup="rg-other"),
        _row(subscriptionId="00000000-0000-0000-0000-000000000000"),
    ]
    out = aq.normalize_advisor_rows(rows, RG_SCOPE)
    assert len(out) == 1 and out[0]["savingsUsd"] == 20.0
    assert [r["resourceId"] for r in aq.normalize_advisor_rows(rows[4:5], SCOPE)] == [VM2]


def test_other_currency_is_not_treated_as_usd():
    out = aq.normalize_advisor_rows(
        [_row(savingsAmount=None, annualSavingsAmount=120.0, savingsCurrency="EUR")], SCOPE)
    assert out[0]["savingsUsd"] is None
    assert out[0]["savingsAmount"] == 10.0 and out[0]["savingsCurrency"] == "EUR"
    assert "10.00 EUR/month, not converted" in out[0]["problem"]
    finding = rightsize.recommend_rightsizing(advisor=out)[0]
    assert finding["estMonthlySavingsUsd"] is None
    assert any("EUR" in e for e in finding["evidence"])


def test_normalized_rows_feed_recommend_rightsizing_unchanged():
    out = aq.normalize_advisor_rows([_row(targetSku="Standard_D2s_v5", savingsAmount=42.0)], SCOPE)
    via_helper = rightsize.recommend_rightsizing(advisor=out)
    legacy = rightsize.recommend_rightsizing(advisor=[{
        "resourceId": VM, "problem": "Right-size VM", "targetSku": "Standard_D2s_v5", "savingsUsd": 42.0}])
    assert via_helper == legacy


def test_unattached_disk_summary():
    other = "11111111-1111-1111-1111-111111111111"
    s = aq.unattached_disk_summary(
        [{"unattachedDiskCount": 6, "subscriptionIds": [SUB]}, {"unattachedDiskCount": 0, "subscriptionIds": []}],
        [SCOPE, f"/subscriptions/{other}"])
    assert s["count"] == 6
    assert s["advisorUrl"].endswith(f"%5B%22{SUB}%22%2C%22{other}%22%5D")
    assert aq.UNATTACHED_DISK_TYPE_ID in s["advisorUrl"]
    assert aq.unattached_disk_summary([{"unattachedDiskCount": 0}], [SCOPE])["advisorUrl"] is None

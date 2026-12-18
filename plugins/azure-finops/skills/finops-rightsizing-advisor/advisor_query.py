"""Advisor cost-recommendation retrieval helpers for finops-rightsizing-advisor.

The filtering rules are ported from the ARM MCP azure-optimization skill (v0.1.0):
only New, untracked cost recommendations; the customer's Advisor configuration
(subscription and resource-group exclusions, low-CPU threshold) is honoured;
reservation and savings plan recommendations are limited to the 3-year term with
a 30-day lookback so several term/lookback variants of one purchase are not listed;
savings fall back to retail pricing when Advisor gives no amount.

One deliberate change from the source: Resource Graph often omits Advisor's own
`extendedProperties.savingsAmount` and the source then uses the retail (list) price,
which overstates savings on discounted subscriptions. Here the contracted (negotiated)
daily saving is used before retail; it matches the Advisor API amount.

Pure and dependency-free. The agent runs the returned query text with read-only
`az graph query` and passes the rows back to `normalize_advisor_rows`, whose output
is the `advisor` input of `rightsize.recommend_rightsizing`.
"""

from __future__ import annotations

import math
import re

UNATTACHED_DISK_TYPE_ID = "48eda464-1485-4dcf-a674-d0905df5054a"
VM_RI_TYPE_ID = "84b1a508-fc21-49da-979e-96894f1665df"
UNDERUTILIZED_VM_TYPE_IDS = (
    "e10b1381-5f0a-47ff-8c7b-37bd13d7c974",
    "94aea435-ef39-493f-a547-8408092c22a7",
)
COMMITMENT_TYPE_IDS = (
    "0169a2e1-c7bf-4c37-90b8-0714811c82d3", "06ad499a-0952-48d3-b061-ec81c9cabb8b",
    "0d524e8d-4cfd-4db5-9f91-8b4bb5235a8e", "0eb54047-acd9-4f26-8ffb-8cec713782d6",
    "10aedd06-621e-4b4f-a45c-5256573e0191", "148cdd60-97e8-426b-a7b9-141b7cb4bc2f",
    "171f87ad-4ead-42fc-8f32-a3b18d451837", "1b8c5187-32a6-4a2f-8ca1-b0b7d6ce9e86",
    "32755df6-aa2f-48d7-9ab7-92b8a80352ea", "3327646a-c325-417f-a3e3-36ae7119da69",
    "3f6c5689-6a05-4896-a6e0-c6f8a22a44c2", "407b6ad6-8e0b-40e7-9384-643520cae0ed",
    "5b8ddf04-be28-44ec-ab2c-a63a34d1de13", "680a5388-28aa-44e8-88af-32e3598dc869",
    "6dcd6657-7a07-404a-b462-db76946f6a97", VM_RI_TYPE_ID,
    "885cd4f5-dfa0-4d68-bbfd-00f89fc2b69c", "8ee30d6b-2c73-452a-b4ad-e4386cd6f7d0",
    "a205074f-8049-48b3-903f-556f5e530ae3", "a8fd63ce-4600-43eb-af33-a6d5481f5930",
    "db621e98-4a20-4942-b174-c455dc71dbae", "f0382960-6906-4b0d-add3-ed12690bff31",
    "89515250-1243-43d1-b4e7-f9437cedffd8",
)

_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_RG_NAME = re.compile(r"^[-\w._()]{1,90}$", re.UNICODE)
_SCOPE = re.compile(r"^/subscriptions/([^/]+)(?:/resourcegroups/([^/]+))?/?$", re.IGNORECASE)
_ADVISOR_DISK_URL = (
    "https://portal.azure.com/#view/Microsoft_Azure_Expert/RecommendationList.ReactView/"
    "recommendationTypeId/" + UNATTACHED_DISK_TYPE_ID + "/recommendationStatus~/0/subscriptionIds~/%5B{ids}%5D"
)


def _quoted_list(values):
    return ", ".join("'" + v + "'" for v in values)


def parse_scope(scope):
    """Split an effective scope into (subscription_id, resource_group or None).

    Only subscription and resource-group scopes are accepted; both parts are
    validated so they are safe to place inside a query literal.
    """
    match = _SCOPE.match(str(scope or "").strip())
    if not match:
        raise ValueError(f"Unsupported Advisor scope: {scope!r}")
    sub, rg = match.group(1), match.group(2)
    if not _GUID.match(sub):
        raise ValueError(f"Invalid subscription id in scope: {scope!r}")
    if rg is not None and not _RG_NAME.match(rg):
        raise ValueError(f"Invalid resource group in scope: {scope!r}")
    return sub.lower(), (rg.lower() if rg is not None else None)


def _commitment_filter():
    return (
        f"| where typeId !in ({_quoted_list(COMMITMENT_TYPE_IDS)}) or isnull(ext) "
        "or not(bag_has_key(ext, 'term') or bag_has_key(ext, 'lookbackPeriod')) "
        "or (tostring(ext.term) == 'P3Y' and (tostring(ext.lookbackPeriod) == '30' "
        f"or (typeId == '{VM_RI_TYPE_ID}' and isempty(tostring(ext.lookbackPeriod)))))"
    )


def build_advisor_queries(scope):
    """Return the two Resource Graph queries for one effective scope.

    `recommendations` (Query A) lists filtered cost recommendations except
    unattached disks; `unattached_disks` (Query B) counts Advisor's unattached-disk
    recommendations. Each query is a single line that uses only single-quoted
    literals, so it can be passed to `az graph query -q "<query>"` as-is.
    Run both with `--subscriptions <subscription_id>` and page with `--skip-token`.
    """
    sub, rg = parse_scope(scope)
    sub_filter = f"| where subscriptionId =~ '{sub}'"
    rg_filter = f"| where resourceGroup =~ '{rg}'" if rg else ""
    vm_types = _quoted_list(UNDERUTILIZED_VM_TYPE_IDS)
    recommendations = " ".join(part for part in [
        "advisorresources",
        "| where type =~ 'microsoft.advisor/recommendations'",
        "| where isempty(properties.serviceGroupId)",
        sub_filter, rg_filter,
        "| where properties.category == 'Cost'",
        "| where properties.recommendationStatus == 'New'",
        "| where isempty(properties.tracked) or properties.tracked == false",
        "| extend typeId = tostring(properties.recommendationTypeId), ext = properties.extendedProperties",
        f"| where typeId != '{UNATTACHED_DISK_TYPE_ID}'",
        _commitment_filter(),
        "| extend extMonthly = toreal(ext.savingsAmount), extAnnual = toreal(ext.annualSavingsAmount), "
        "cBill = toreal(properties.savings.contracted.dailyPotentialSavingsInBillingCurrency), "
        "cProv = toreal(properties.savings.contracted.dailyPotentialSavings), "
        "retailDaily = toreal(properties.savings.retail.dailyPotentialSavings)",
        "| extend hasExt = isnotnull(extMonthly) or isnotnull(extAnnual), "
        "contractedDaily = iff(isnotnull(cBill), cBill, cProv), "
        "contractedCurrency = iff(isnotnull(cBill), tostring(properties.savings.billingCurrency), "
        "tostring(properties.savings.providerCurrency))",
        "| extend useContracted = not(hasExt) and isnotnull(contractedDaily)",
        "| extend useRetail = not(hasExt) and not(useContracted) and isnotnull(retailDaily)",
        "| extend daily = iff(useContracted, contractedDaily, retailDaily)",
        "| project id = tolower(id), subscriptionId = tolower(subscriptionId), "
        "resourceGroup = tolower(resourceGroup), typeId, impact = tolower(tostring(properties.impact)), "
        "resourceId = tostring(properties.resourceMetadata.resourceId), "
        "problem = tostring(properties.shortDescription.problem), "
        "recommendationMessage = tostring(properties.shortDescription.solution), "
        "targetSku = tostring(ext.targetSku), term = tostring(ext.term), "
        "lookbackPeriod = tostring(ext.lookbackPeriod), maxCpuP95 = todouble(ext.MaxCpuP95), "
        "savingsSource = case(useContracted, 'savings.contracted', useRetail, 'savings.retail', "
        "hasExt, 'extendedProperties', 'none'), "
        "savingsAmount = iff(useContracted or useRetail, daily * 365.0 / 12.0, extMonthly), "
        "annualSavingsAmount = iff(useContracted or useRetail, daily * 365.0, extAnnual), "
        "savingsCurrency = case(useContracted, contractedCurrency, useRetail, "
        "tostring(properties.savings.providerCurrency), tostring(ext.savingsCurrency))",
        "| join kind=leftouter (advisorresources "
        "| where type =~ 'microsoft.advisor/configurations' "
        "| where isempty(properties.serviceGroupId) "
        f"{sub_filter} "
        "| extend rg = tolower(resourceGroup), excluded = coalesce(tobool(properties.exclude), false) "
        "| summarize subscriptionExcluded = max(iff(isempty(rg) and excluded, 1, 0)), "
        "lowCpuThreshold = take_anyif(todouble(properties.lowCpuThreshold), isempty(rg)), "
        "excludedResourceGroups = make_set_if(rg, isnotempty(rg) and excluded) "
        "by subscriptionId = tolower(subscriptionId)) on subscriptionId",
        "| where coalesce(subscriptionExcluded, 0) == 0 and (isnull(excludedResourceGroups) "
        "or not(set_has_element(excludedResourceGroups, resourceGroup)))",
        f"| where typeId !in ({vm_types}) or iff(isnotnull(lowCpuThreshold) and isnotnull(maxCpuP95), "
        "maxCpuP95 < lowCpuThreshold, isnull(maxCpuP95) or maxCpuP95 < 100)",
        "| project id, subscriptionId, resourceGroup, recommendationTypeId = typeId, resourceId, "
        "problem, recommendationMessage, targetSku, term, lookbackPeriod, impact, maxCpuP95, "
        "lowCpuThreshold, savingsCurrency, savingsSource, savingsAmount, annualSavingsAmount",
        "| order by annualSavingsAmount desc",
    ] if part)
    unattached_disks = " ".join(part for part in [
        "advisorresources",
        "| where type =~ 'microsoft.advisor/recommendations'",
        "| where isempty(properties.serviceGroupId)",
        sub_filter, rg_filter,
        "| where properties.category == 'Cost'",
        "| where properties.impactedField contains 'Microsoft.Compute/disks'",
        "| where properties.recommendationStatus == 'New'",
        f"| where tostring(properties.recommendationTypeId) == '{UNATTACHED_DISK_TYPE_ID}'",
        "| summarize unattachedDiskCount = count(), subscriptionIds = make_set(tolower(subscriptionId))",
    ] if part)
    return {"subscriptionId": sub, "resourceGroup": rg,
            "recommendations": recommendations, "unattached_disks": unattached_disks}


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _in_scope(row, sub, rg):
    row_sub = str(row.get("subscriptionId") or "").lower()
    rid = str(row.get("resourceId") or "").lower().rstrip("/")
    if row_sub and row_sub != sub:
        return False
    sub_prefix = f"/subscriptions/{sub}"
    if rg is None:
        return rid == sub_prefix or rid.startswith(sub_prefix + "/")
    return str(row.get("resourceGroup") or "").lower() == rg and rid.startswith(f"{sub_prefix}/resourcegroups/{rg}/")


def _passes_rules(row):
    """Re-apply the query's term and CPU rules in case rows came from another source."""
    type_id = str(row.get("recommendationTypeId") or "").lower()
    if type_id == UNATTACHED_DISK_TYPE_ID:
        return False
    if type_id in COMMITMENT_TYPE_IDS:
        term = str(row.get("term") or "")
        lookback = str(row.get("lookbackPeriod") or "")
        if term or lookback:
            if term != "P3Y":
                return False
            if lookback != "30" and not (type_id == VM_RI_TYPE_ID and not lookback):
                return False
    if type_id in UNDERUTILIZED_VM_TYPE_IDS:
        cpu = _number(row.get("maxCpuP95"))
        threshold = _number(row.get("lowCpuThreshold"))
        if cpu is not None and cpu >= (threshold if threshold is not None else 100.0):
            return False
    return True


def normalize_advisor_rows(rows, scope):
    """Turn Query A rows into the `advisor` list that `recommend_rightsizing` accepts.

    Keeps only rows inside `scope`, re-checks the ported rules, and keeps one row per
    resource and recommendation type (the largest saving). Monthly savings in USD (or
    with no currency) become `savingsUsd`. Other currencies are never converted: the
    row keeps `savingsAmount`/`savingsCurrency`, `savingsUsd` stays None, and the quote
    is added to the `problem` text so it appears as evidence.
    """
    sub, rg = parse_scope(scope)
    best = {}
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("resourceId"):
            continue
        if not _in_scope(row, sub, rg) or not _passes_rules(row):
            continue
        monthly = _number(row.get("savingsAmount"))
        annual = _number(row.get("annualSavingsAmount"))
        if monthly is None and annual is not None:
            monthly = annual / 12.0
        currency = str(row.get("savingsCurrency") or "").strip().upper()
        problem = str(row.get("problem") or row.get("recommendationMessage") or "Cost recommendation")
        rec = {
            "resourceId": str(row["resourceId"]),
            "problem": problem,
            "recommendation": row.get("recommendationMessage") or None,
            "targetSku": row.get("targetSku") or None,
            "savingsUsd": None,
            "savingsAmount": monthly,
            "savingsCurrency": currency or None,
            "savingsSource": row.get("savingsSource") or None,
            "recommendationTypeId": str(row.get("recommendationTypeId") or "").lower() or None,
        }
        if monthly is not None:
            if currency in ("", "USD"):
                rec["savingsUsd"] = monthly
            else:
                rec["problem"] = f"{problem} (Advisor estimate {monthly:,.2f} {currency}/month, not converted to USD)"
        key = (rec["resourceId"].lower(), rec["recommendationTypeId"])
        current = best.get(key)
        if current is None or (monthly or 0.0) > (current["savingsAmount"] or 0.0):
            best[key] = rec
    return list(best.values())


def unattached_disk_summary(rows, scopes):
    """Summarize Query B results across scopes as one line of data plus an Advisor link.

    `rows` is every Query B row returned (one per scope). Returns
    {"count", "subscriptionIds", "advisorUrl"}; the link is None when the count is 0.
    """
    count = 0
    subs = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        count += int(_number(row.get("unattachedDiskCount")) or 0)
        for sub in row.get("subscriptionIds") or []:
            sub = str(sub).lower()
            if sub not in subs:
                subs.append(sub)
    for scope in scopes or []:
        sub, _ = parse_scope(scope)
        if sub not in subs:
            subs.append(sub)
    url = None
    if count > 0 and subs:
        url = _ADVISOR_DISK_URL.format(ids="%2C".join(f"%22{s}%22" for s in subs))
    return {"count": count, "subscriptionIds": subs, "advisorUrl": url}

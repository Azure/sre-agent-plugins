"""Cost anomaly detector for the FinOps SRE Agent pack (skill: finops-cost-anomaly-detection).

Pure, dependency-free logic so it is unit-testable offline. The agent reads this file
and runs `detect_anomalies(...)` with the runtime's sandbox Python tool after loading
Cost Management line items (ARM MCP query_costs rows, or the UsageDetails fallback).
No Azure calls happen here.

Line-item shape (one dict per daily cost row, already flattened by the skill):
    {
        "date": "2026-07-12",        # properties.date (day granularity)
        "cost": 172.89,               # USD by default; native GBP in explicit GBP mode
        "currency": "GBP",             # required on every row in GBP mode
        "meterCategory": "Container Apps",
        "resourceGroup": "sre-agent-demo-2",
        "resourceId": "/subscriptions/.../containerApps/foo",
        "tags": {"env": "prod"}       # optional; may be {} or missing
    }
"""

from __future__ import annotations

import statistics
import math
from collections import defaultdict
from datetime import date, timedelta

DEFAULT_DIMENSIONS = ("meterCategory", "resourceGroup", "resourceId")


def _parse_date(value) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _dimension_value(item: dict, dimension: str):
    """Resolve a dimension value. `tag:<key>` reads from the item's tags bag."""
    if dimension.startswith("tag:"):
        return (item.get("tags") or {}).get(dimension[len("tag:"):])
    return item.get(dimension)


def resolve_today(dates, assume_last_partial: bool = True) -> date:
    """Pick the latest COMPLETE day.

    Cost Management billing lags 1-2 days, so the newest day is usually partial and
    must not be treated as a spike or drop. With `assume_last_partial`, the newest
    distinct day is dropped and the day before it is used as "today".
    """
    distinct = sorted({_parse_date(d) for d in dates})
    if not distinct:
        raise ValueError("no dates provided")
    if assume_last_partial and len(distinct) >= 2:
        return distinct[-2]
    return distinct[-1]


def _daily_totals(items, dimension, value) -> dict:
    totals: dict = defaultdict(float)
    for item in items:
        if _dimension_value(item, dimension) == value:
            cost = item.get("cost")
            if cost is None or isinstance(cost, bool):
                raise ValueError("anomaly cost rows require a finite cost")
            try:
                amount = float(cost)
            except (TypeError, ValueError) as exc:
                raise ValueError("anomaly cost rows require a finite cost") from exc
            if not math.isfinite(amount):
                raise ValueError("anomaly cost rows require a finite cost")
            totals[_parse_date(item["date"])] += amount
    return totals


def anomaly_history_coverage(line_items, *, today=None, assume_last_partial=True,
                             dimensions=DEFAULT_DIMENSIONS, baseline_days=28):
    """Report current dimension values without complete observed baseline history."""
    if not line_items:
        return {"partial": True, "reason": "No daily cost rows were supplied.", "incomplete": []}
    day = (resolve_today((i["date"] for i in line_items), assume_last_partial)
           if today is None else _parse_date(today))
    incomplete = []
    for dimension in dimensions:
        values = {_dimension_value(item, dimension) for item in line_items
                  if _parse_date(item["date"]) == day and _dimension_value(item, dimension) is not None}
        for value in sorted(values, key=str):
            totals = _daily_totals(line_items, dimension, value)
            observed = sum(day - timedelta(days=offset) in totals
                           for offset in range(1, baseline_days + 1))
            if observed < baseline_days:
                incomplete.append({"dimension": dimension, "value": value,
                                   "observed_days": observed, "required_days": baseline_days})
    return {"partial": bool(incomplete), "reason": "Baseline history is incomplete." if incomplete else "",
            "incomplete": incomplete}


def _detect_for_dimension(
    items, dimension, today, baseline_days, k, min_delta, wow_ratio, currency
):
    anomalies = []
    rows_by_value = defaultdict(list)
    for index, item in enumerate(items):
        value = _dimension_value(item, dimension)
        if value is not None:
            rows_by_value[value].append(index)
    for value, rows in rows_by_value.items():
        anomaly = _score(items, rows, dimension, value, today, baseline_days, k, min_delta,
                         wow_ratio, currency)
        if anomaly:
            anomaly["_rows"] = frozenset(rows)
            anomalies.append(anomaly)
    return anomalies


def _score(items, rows, dimension, value, today, baseline_days, k, min_delta, wow_ratio, currency):
    """Return one anomaly for the given cost rows, or None when they do not spike."""
    totals = _daily_totals((items[index] for index in rows), dimension, value)
    current = totals.get(today, 0.0)
    if current <= 0:
        return None

    baseline = [
        totals[day]
        for offset in range(1, baseline_days + 1)
        if (day := today - timedelta(days=offset)) in totals
    ]
    if not baseline:
        return None  # no observed history; absence of rows does not prove zero spend
    has_history = any(v > 0 for v in baseline)
    mean = statistics.fmean(baseline)
    std = statistics.pstdev(baseline) if len(baseline) > 1 else 0.0

    wow_prev = totals.get(today - timedelta(days=7))

    triggers = []
    if not has_history:
        # First time this dimension shows meaningful spend.
        if current >= min_delta:
            triggers.append("new_spend")
    else:
        baseline_hit = current > mean + k * std and (current - mean) >= min_delta
        wow_hit = (
            wow_prev is not None
            and wow_prev > 0
            and current >= wow_prev * wow_ratio
            and (current - wow_prev) >= min_delta
        )
        if baseline_hit:
            triggers.append("baseline")
        if wow_hit:
            triggers.append("wow")

    if not triggers:
        return None

    kind = "new_spend" if triggers == ["new_spend"] else "spike"
    dod_delta = current - mean
    wow_delta = (current - wow_prev) if wow_prev is not None else None
    impact = max(dod_delta, wow_delta if wow_delta is not None else dod_delta)

    suffix = "amount" if currency == "GBP" else "usd"
    finding = {
        "dimension": dimension,
        "value": value,
        "date": today.isoformat(),
        "kind": kind,
        "triggers": triggers,
        f"current_{suffix}": round(current, 2),
        f"baseline_mean_{suffix}": round(mean, 2),
        f"baseline_std_{suffix}": round(std, 2),
        f"dod_delta_{suffix}": round(dod_delta, 2),
        "dod_delta_pct": round((dod_delta / mean * 100) if mean > 0 else float("inf"), 1),
        f"wow_delta_{suffix}": round(wow_delta, 2) if wow_delta is not None else None,
        f"impact_{suffix}": round(impact, 2),
        "baseline_days_observed": len(baseline),
    }
    if currency == "GBP":
        finding["currency"] = currency
    return finding


def detect_anomalies(
    line_items,
    *,
    today=None,
    assume_last_partial: bool = True,
    dimensions=DEFAULT_DIMENSIONS,
    baseline_days: int = 28,
    k: float = 3.0,
    min_delta_usd: float | None = None,
    wow_ratio: float = 1.5,
    currency: str = "USD",
    min_delta_amount: float | None = None,
):
    """Detect cost anomalies across the given dimensions.

    Returns a list of anomaly dicts sorted by absolute impact (descending).
    USD defaults to the legacy USD output. GBP requires native GBP rows and emits
    currency-neutral amount fields. `min_delta_amount` is denominated in `currency`;
    `min_delta_usd` remains supported for USD callers only. Both default to 5.
    A spike fires when the current day exceeds the trailing baseline (mean + k*std)
    OR is at least `wow_ratio`x the same day last week -- in both cases only if the
    absolute change clears the minimum delta. Dimensions with no prior history are
    labelled `new_spend` instead of `spike` only when observed history is zero.
    Missing days are excluded from the baseline; no history means no comparison.
    A spike is reported once, at its most specific dimension. A broader dimension is reported
    only if its other rows also spike; its figures then exclude the rows already reported and
    `excludes` lists the anomalies whose rows were removed.
    """
    if currency not in ("USD", "GBP"):
        raise ValueError("currency must be USD or GBP")
    if min_delta_usd is not None and min_delta_amount is not None:
        raise ValueError("use only one of min_delta_usd and min_delta_amount")
    if currency == "GBP":
        if min_delta_usd is not None:
            raise ValueError("min_delta_usd is only valid for USD")
        if any(item.get("currency") != "GBP" for item in line_items):
            raise ValueError("GBP mode requires every row to have currency GBP")
    min_delta = (min_delta_amount if min_delta_amount is not None else
                 min_delta_usd if min_delta_usd is not None else 5.0)
    if not line_items:
        return []

    if today is None:
        today = resolve_today((i["date"] for i in line_items), assume_last_partial)
    else:
        today = _parse_date(today)

    anomalies = []
    for dimension in dimensions:
        anomalies.extend(
            _detect_for_dimension(
                line_items, dimension, today, baseline_days, k, min_delta, wow_ratio, currency
            )
        )

    # Report the most specific scope first. A broader scope (resource group, service, tag) is kept
    # only when its remaining rows still spike after removing rows already reported, and then it
    # shows just that remaining cost so one spike is never counted twice.
    specificity = {"resourceId": 0, "resourceGroup": 1, "meterCategory": 2}
    impact_key = "impact_amount" if currency == "GBP" else "impact_usd"
    anomalies.sort(key=lambda a: (specificity.get(a["dimension"], 3), -a[impact_key],
                                  str(a["dimension"]), str(a["value"])))
    kept, covered = [], set()
    for anomaly in anomalies:
        rows = anomaly["_rows"]
        overlapping = [prior for prior in kept if prior["_rows"] & rows]
        if overlapping:
            rest = sorted(rows - covered)
            residual = rest and _score(line_items, rest, anomaly["dimension"], anomaly["value"],
                                       today, baseline_days, k, min_delta, wow_ratio, currency)
            if not residual:
                continue
            residual["excludes"] = [{"dimension": prior["dimension"], "value": prior["value"]}
                                    for prior in overlapping]
            residual["_rows"] = rows
            anomaly = residual
        kept.append(anomaly)
        covered |= rows
    for anomaly in kept:
        del anomaly["_rows"]
    kept.sort(key=lambda a: (-a[impact_key], specificity.get(a["dimension"], 3),
                             str(a["dimension"]), str(a["value"])))
    return kept

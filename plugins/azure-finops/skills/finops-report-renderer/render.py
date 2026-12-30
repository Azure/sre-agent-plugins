"""Deterministic CSP-compliant static HTML renderer for FinOps reports."""

import functools
import html
import json
import math
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_spec = spec_from_file_location("finops_renderer_models", Path(__file__).with_name("models.py"))
_models = module_from_spec(_spec)
_spec.loader.exec_module(_models)


_CSP = ("default-src 'none'; script-src 'nonce-{REPORT_NONCE}'; "
        "style-src 'nonce-{REPORT_NONCE}'; img-src data:; connect-src 'self'; "
        "base-uri 'none'; form-action 'none';")

_TONES = {"neutral", "good", "warning", "critical"}
_STATUS_LABELS = {
    "ready": "Ready",
    "partial": "Partial",
    "unavailable": "Data not available",
    "unsupported": "Not supported",
}
_LIVE_REPORT_MAX_BYTES = 10_000_000
_NONCE_ALLOWANCE_BYTES = 4096
_TAB_ICONS = {
    "briefing": "agents",
    "overview": "home",
    "explorer": "product-cost-management",
    "allocation": "people-team",
    "billing": "receipt",
    "budgets": "wallet",
    "anomalies": "alert",
    "rightsizing": "arrow-trending",
    "commitments": "calendar-clock",
    "containers": "box",
    "ai": "brain-circuit",
    "unit-economics": "calculator",
    "sustainability": "leaf-one",
    "planning": "document-bullet-list",
    "governance": "shield-checkmark",
    "reliability": "pulse",
    "optimization": "checkmark-circle",
    "coverage": "database",
}
_THEME = """
<script nonce="{REPORT_NONCE}">
(() => {
  const param = new URLSearchParams(window.location.search).get("scoutTheme");
  const theme = ["light", "dark"].includes(param) ? param :
    (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.setAttribute("data-theme", theme);
})();
</script>"""

_DASHBOARD_SCRIPT = Path(__file__).with_name("dashboard-script.html").read_text(encoding="utf-8")


def _escape(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _icon(name):
    symbol = name if name.startswith("product-") else "fluent-" + name
    return (
        '<svg class="icon" aria-hidden="true" focusable="false">'
        f'<use href="#{symbol}"></use></svg>'
    )


def _list(value, field):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array")
    return value


def _required_text(model, field):
    value = str(model.get(field) or "").strip()
    if not value:
        raise ValueError(f"{field} is required")
    return value


def _metrics(model):
    rendered = []
    for index, metric in enumerate(_list(model.get("metrics"), "metrics")):
        if not isinstance(metric, dict):
            raise ValueError(f"metrics[{index}] must be an object")
        label = _required_text(metric, "label")
        value = _required_text(metric, "value")
        detail = str(metric.get("detail") or "")
        tone = str(metric.get("tone") or "neutral").lower()
        if tone not in _TONES:
            raise ValueError(f"metrics[{index}].tone is invalid")
        rendered.append(
            f'<article class="metric {tone}"><div class="metric-label">{_escape(label)}</div>'
            f'<div class="metric-value">{_escape(value)}</div>'
            f'<div class="metric-detail">{_escape(detail)}</div></article>'
        )
    if not rendered:
        return '<p class="empty">No headline metrics were produced.</p>'
    return '<div class="metrics">' + "".join(rendered) + "</div>"


def _is_resource_id(value, explicit=False):
    if not isinstance(value, str) or not value.strip().startswith("/"):
        return False
    parts = value.strip().strip("/").split("/")
    if parts[0].casefold() == "providers":
        return explicit and len(parts) > 2
    return parts[0].casefold() == "subscriptions" and any(
        index > 0 and index % 2 == 0 and part.casefold() == "providers"
        for index, part in enumerate(parts)
    )


def _identity_table(columns, rows, title):
    """Split resource ID cells without changing the source rows or resource browsers."""
    candidates = [
        index for index, column in enumerate(columns)
        if any(_is_resource_id(row[index], column.casefold() in {"resource", "resource id"})
               for row in rows)
    ]
    if not candidates:
        return columns, rows, {}

    claimed, blocks = set(), {}
    for identity in candidates:
        label = columns[identity].casefold()
        companions = {}

        def claim(key, column):
            matches = [
                index for index, name in enumerate(columns)
                if name.casefold() == column and index not in candidates and index not in claimed
            ]
            if len(matches) == 1:
                companions[key] = matches[0]
                claimed.add(matches[0])

        if label == "resource id":
            claim("name", "resource")
            if "name" not in companions:
                claim("name", "name")
        if label in {"resource", "resource id"}:
            claim("group", "resource group")
            claim("type", "resource type")
            if title == "Ranked savings opportunities" and "type" not in companions:
                claim("type", "type")
        selected = {identity, *companions.values()}
        claimed.update(selected)
        blocks[min(selected)] = (identity, companions)

    result_columns = []
    result_rows = [[] for _ in rows]
    disclosures = {}
    for index, column in enumerate(columns):
        if index in blocks:
            identity, companions = blocks[index]
            label = columns[identity]
            explicit = label.casefold() in {"resource", "resource id"}
            mixed = not explicit and any(
                row[identity] not in ("", None)
                and not _is_resource_id(row[identity])
                for row in rows
            )
            name_label = f"Name / {label}" if mixed else "Name"
            headings = ["Subscription ID", "Resource group", "Resource type", name_label]
            if len(candidates) > 1:
                headings = [f"{label} - {heading}" for heading in headings]
            name_index = len(result_columns) + 3
            result_columns.extend(headings)
            disclosures[name_index] = []
            for output, row in zip(result_rows, rows):
                raw = row[identity]
                is_id = _is_resource_id(raw, explicit)
                if explicit and raw == "—" and not companions:
                    subscription = group = resource_type = name = "—"
                    full_id = ""
                elif is_id or explicit:
                    subscription, group, resource_type, name = _models._resource_identity_parts(
                        str(raw or "").strip()
                    )
                    if not is_id and raw:
                        name = str(raw)
                    for key in ("name", "group", "type"):
                        value = row[companions[key]] if key in companions else None
                        if value not in (None, "", "(unknown)"):
                            if key == "name":
                                name = value
                            elif key == "group":
                                group = value
                            else:
                                resource_type = value
                    full_id = (
                        str(raw) if raw not in (None, "", "(unknown)")
                        and (is_id or label.casefold() == "resource id") else ""
                    )
                else:
                    subscription = group = resource_type = "—"
                    name = raw if raw not in (None, "") else "—"
                    full_id = ""
                output.extend([subscription, group, resource_type, name])
                disclosures[name_index].append(full_id)
        elif index not in claimed:
            result_columns.append(column)
            for output, row in zip(result_rows, rows):
                output.append(row[index])
    return result_columns, result_rows, disclosures


def _sections(model, heading_level=2, id_prefix="section"):
    rendered = []
    for index, section in enumerate(_list(model.get("sections"), "sections")):
        if not isinstance(section, dict):
            raise ValueError(f"sections[{index}] must be an object")
        title = _required_text(section, "title")
        description = str(section.get("description") or "")
        columns = [str(item) for item in _list(section.get("columns"), "columns")]
        rows = _list(section.get("rows"), "rows")
        empty_message = str(section.get("emptyMessage") or "No rows.")
        if rows and not columns:
            raise ValueError(f"sections[{index}].columns is required when rows exist")

        resource_ids = section.get("resourceIds")
        disclosures = {}
        if resource_ids is not None:
            resource_ids = _list(resource_ids, f"sections[{index}].resourceIds")
            if len(resource_ids) != len(rows) or not all(isinstance(item, str) for item in resource_ids):
                raise ValueError(f"sections[{index}].resourceIds must contain one text ID per row")
            if columns.count("Name") != 1:
                raise ValueError(f"sections[{index}].resourceIds requires one Name column")
            disclosures[columns.index("Name")] = resource_ids

        for row_index, row in enumerate(rows):
            if not isinstance(row, list) or len(row) != len(columns):
                raise ValueError(
                    f"sections[{index}].rows[{row_index}] must match columns"
                )

        if section.get("breakdown") and heading_level > 2:
            rendered.append(_resource_browser(section, f"{id_prefix}-{index}"))
            continue
        if section.get("visualization") == "service-bars" and heading_level > 2 and rows:
            rendered.append(_service_bars(section))
            continue
        if resource_ids is None:
            columns, rows, disclosures = _identity_table(columns, rows, title)

        body = []
        text_columns = {"action", "detail", "evidence", "methodology", "recommended action", "title"}
        for row_index, row in enumerate(rows):
            cells = []
            for column_index, cell in enumerate(row):
                value = _escape(cell)
                ids = disclosures.get(column_index)
                full_id = ids[row_index] if ids is not None else ""
                if full_id:
                    value = (
                        f'<details class="resource-identity"><summary>{value}</summary>'
                        '<span class="resource-context">Full resource ID: '
                        f'<code>{_escape(full_id)}</code></span></details>'
                    )
                text_class = (
                    ' class="resource-table-text"'
                    if disclosures and columns[column_index].casefold() in text_columns else ""
                )
                cells.append(f"<td{text_class}>{value}</td>")
            body.append("<tr>" + "".join(cells) + "</tr>")

        if body:
            dashboard_table = heading_level > 2
            table_hint = (
                '<p class="table-hint">Scroll horizontally to view more columns.</p>'
                if dashboard_table and len(columns) > 2 else ""
            )
            table_class = "table-wrap resource-identity-table" if disclosures else "table-wrap"
            table_wrap = (
                f'<div class="{table_class}" role="region" tabindex="0" aria-label="{_escape(title)} table">'
                if dashboard_table else f'<div class="{table_class}">'
            )
            column_scope = ' scope="col"' if dashboard_table else ""
            content = (
                table_hint + table_wrap + "<table><thead><tr>"
                + "".join(f"<th{column_scope}>{_escape(column)}</th>" for column in columns)
                + "</tr></thead><tbody>"
                + "".join(body)
                + "</tbody></table></div>"
            )
        else:
            content = f'<p class="empty">{_escape(empty_message)}</p>'
        section_id = ' id="coverage-source"' if id_prefix == "coverage" and title == "Source coverage" else ""
        rendered.append(
            f'<section{section_id}><h{heading_level}>{_escape(title)}</h{heading_level}>'
            f'<p class="section-description">'
            f"{_escape(description)}</p>{content}</section>"
        )
    return "".join(rendered)


def _compact_breakdown(entries):
    members = {value: [value] for value, _ in entries}
    if len(entries) <= 11:
        return entries, members
    rest = entries[10:]
    label = f"Other ({len(rest)})"
    while label in members:
        label += " combined"
    members[label] = [value for value, _ in rest]
    totals = tuple(sum(group[index] for _, group in rest) for index in range(3))
    return entries[:10] + [(label, totals)], members


def _column_chart(entries, tones, currency="USD"):
    compact, members = _compact_breakdown(entries)
    high = max([amount for _, (amount, _, _) in compact] + [0])
    low = min([amount for _, (amount, _, _) in compact] + [0])
    span = high - low or 1
    axis = "".join(f"<span>{_usd(round(Decimal(high) - Decimal(span) * index / 4), currency)}</span>"
                   for index in range(5)) if high != low else ""
    columns = []
    def svg_line(css_class, **attrs):
        rendered_attrs = " ".join(f'{name.replace("_", "-")}="{_escape(value)}"'
                                  for name, value in attrs.items())
        return f'<line class="{css_class}" {rendered_attrs}/>'
    for value, (amount, count, missing) in compact:
        tone = tones.get(value, "other")
        label = "Not quantified" if missing == count else _usd(amount, currency)
        description = f"{value}: {label}, {count} records"
        if missing:
            description += f", {missing} unquantified"
        vertical_zero = high / span * 160
        horizontal_zero = -low / span * 100
        bar_height = abs(amount) / span * 160
        bar_y = vertical_zero if amount < 0 else vertical_zero - bar_height
        bar_width = abs(amount) / span * 100
        bar_x = (amount - low) / span * 100 if amount < 0 else horizontal_zero
        columns.append(
            f'<button type="button" class="chart-tone-{tone}" '
            f'data-value="{_escape(value)}" data-values="{_escape(json.dumps(members[value]))}" '
            f'aria-label="{_escape(description)}" title="{_escape(description)}" aria-pressed="false" disabled="disabled">'
            f'<strong>{_escape(label)}</strong><svg class="column-track-vertical" viewBox="0 0 100 160" '
            f'preserveAspectRatio="none" aria-hidden="true">'
            f'{svg_line("column-zero", x1=0, x2=100, y1=vertical_zero, y2=vertical_zero)}'
            f'<rect class="column-fill" x="22" width="56" y="{bar_y:.6f}" height="{bar_height:.6f}" '
            f'data-negative="{str(amount < 0).lower()}"/></svg>'
            f'<svg class="column-track-horizontal" viewBox="0 0 100 14" preserveAspectRatio="none" aria-hidden="true">'
            f'{svg_line("column-zero", x1=horizontal_zero, x2=horizontal_zero, y1=0, y2=14)}'
            f'<rect class="column-fill" x="{bar_x:.6f}" width="{bar_width:.6f}" y="2" height="10" '
            f'data-negative="{str(amount < 0).lower()}"/></svg>'
            f'<span class="breakdown-name">{_escape(value)}</span></button>'
        )
    return (
        '<div class="column-plot">'
        f'<div class="column-axis" aria-hidden="true">{axis}</div>'
        f'<div class="breakdown-bars columns-{max(1, len(compact))}">{"".join(columns)}</div></div>'
    )


def _resource_browser(section, id_prefix="resource"):
    """Render compact identities and faceted, exact-cent breakdowns from adapter tables."""
    config = section["breakdown"]
    dimensions = config["dimensions"]
    savings = config["kind"] == "savings"
    currency = section.get("currency", "USD")
    groups = [{}, {}]
    all_values = [set(), set()]
    body = []
    total = 0
    unknown = 0
    visible_records = 0
    filter_values = {"subscription": set(), "type": set(), "d0": set(), "d1": set()}
    history_records = section.get("historyRecords")
    def resource_key(fields):
        return tuple(value.strip().casefold() if index in {0, 1, 2, 4} else value.strip()
                     for index, value in enumerate(fields))

    history_lookup = {
        resource_key(record["fields"]): (index, record["active"])
        for index, record in enumerate(history_records or [])
    }
    rows = section["rows"]
    rows = sorted(rows, key=lambda row: (
        row[config["amount"]] == "\u2014",
        -Decimal(row[config["amount"]].replace("$", "").replace("£", "").replace(" GBP", "").replace(",", ""))
        if row[config["amount"]] != "\u2014" else Decimal(0),
    ))
    for row_index, row in enumerate(rows):
        history_record = history_lookup.get(resource_key(row[:6])) if history_records is not None else None
        if history_records is not None and history_record is None:
            raise ValueError("resource record is missing its cost history")
        active = history_record is None or history_record[1]
        amount = row[config["amount"]]
        cents = None if amount == "\u2014" else int(Decimal(amount.replace("$", "").replace("£", "").replace(" GBP", "").replace(",", "")) * 100)
        if active:
            visible_records += 1
            if cents is None:
                unknown += 1
            else:
                total += cents
        attrs = []
        for index, (_, column) in enumerate(dimensions):
            value = str(row[column]).strip() or "(unknown)"
            if savings and index == 0:
                value = _resource_type_label(value)
            attrs.append(f'data-d{index}="{_escape(value)}"')
            all_values[index].add(value)
            if not savings:
                filter_values[f"d{index}"].add(value)
            if active:
                group = groups[index].setdefault(value, [0, 0, 0])
                group[0] += cents or 0
                group[1] += 1
                group[2] += cents is None
        identity = str(row[0])
        resource_type = _resource_type_from_id(identity) if not savings else str(row[1])
        if not savings:
            subscription = str(row[1]).strip() or "(unknown)"
            type_label = _resource_type_label(resource_type)
            attrs.extend([f'data-subscription="{_escape(subscription)}"',
                          f'data-type="{_escape(type_label)}"'])
            for key, value in (("subscription", subscription), ("type", type_label),
                               ("d1", str(row[4]).strip() or "(unknown)")):
                filter_values[key].add(value)
        name = identity.rstrip("/").rsplit("/", 1)[-1] or "(unknown)"
        segments = identity.split("/")
        group_name = next((segments[i + 1] for i, part in enumerate(segments[:-1])
                           if part.lower() == "resourcegroups"), "(unknown)")
        details = "".join(
            f'<div class="resource-detail-field"><dt>{_escape(label)}</dt>'
            + ('<dd class="resource-detail-cost">' if not savings and index == config["amount"] else "<dd>")
            + f'{_escape(value)}</dd></div>'
            for index, (label, value) in enumerate(zip(section["columns"], row)) if index
        )
        if not savings:
            details += f'<div class="resource-detail-field"><dt>Resource type</dt><dd>{_escape(resource_type)}</dd></div>'
        details += (
            f'<div class="resource-detail-field resource-detail-id"><dt>{_escape(section["columns"][0])}</dt>'
            f'<dd>{_escape(identity)}</dd></div>'
        )
        detail_id = f"{id_prefix}-resource-{row_index}"
        identity_html = (
            f'<details class="resource-identity"><summary title="{_escape(identity)}" aria-controls="{detail_id}">'
            f'{_icon(_service_icon(row[1] if savings else row[3]))}'
            f'<span class="resource-name">{_escape(name)}</span></summary></details>'
            f'<span class="resource-context">{_escape(group_name if savings else row[2])}</span>'
        )
        cells = (
            [identity_html, _escape(_resource_type_label(row[1])), _escape(row[4]), _escape(row[6]), _escape(row[7])]
            if savings else
            [identity_html, _escape(row[3]), _escape(row[4]), _escape(row[6])]
        )
        if history_record is not None:
            attrs.extend([f'data-history-index="{history_record[0]}"',
                          f'data-period-present="{str(active).lower()}"',
                          f'data-search-base="{_escape(" ".join(str(cell) for cell in row[:6]))}"'])
        inactive = ' class="period-inactive" hidden' if not active else ""
        body.append(
            f'<tr{inactive} {" ".join(attrs)} data-amount="{cents if cents is not None else ""}" '
            f'data-search="{_escape(" ".join(str(cell) for cell in row))}">'
            + "".join(('<td class="resource-cost">' if not savings and index == 3 else "<td>")
                      + cell + "</td>" for index, cell in enumerate(cells)) + "</tr>"
            + f'<tr class="resource-detail-row{" period-inactive" if not active else ""}"'
            f'{" hidden" if not active else ""} id="{detail_id}"><td colspan="{len(cells)}">'
            f'<div class="resource-detail-panel"><h4>Resource details</h4><dl>{details}</dl></div></td></tr>'
        )
    charts = []
    for index, (label, _) in enumerate(dimensions):
        entries = sorted(groups[index].items(), key=lambda item: (-item[1][0], item[0]))
        tones = _chart_tones(all_values[index])
        charts.append(
            f'<div class="breakdown-chart" data-dimension="d{index}"'
            f' data-tone-map="{_escape(json.dumps(tones, ensure_ascii=True))}">'
            f'<div class="chart-heading"><div><h4>{"Savings" if savings else "Spend"} by {_escape(label.lower())}</h4>'
            f'<p class="chart-caption">{len(entries)} categories'
            f'{" · Top 10 + Other" if len(entries) > 11 else ""}</p></div>'
            '<button type="button" class="chart-back" hidden>Back to broader view</button></div>'
            f'{_column_chart(entries, tones, currency)}</div>'
        )
    chart_choices = "".join(
        f'<button type="button" data-chart-choice="d{index}" aria-pressed="{str(index == 0).lower()}" disabled>'
        f'{_escape(label)}</button>' for index, (label, _) in enumerate(dimensions)
    )
    columns = ["Resource name", "Resource type", "Recommended action", "Monthly savings", "Validation"] if savings else [
        "Resource name", "Service", "Region", f"Cost ({currency})",
    ]
    filter_html = ""
    if not savings:
        controls = []
        for key, label in (("d0", "Service"), ("subscription", "Subscription"), ("type", "Resource type"), ("d1", "Region")):
            options = "".join(
                f'<label><input type="checkbox" data-filter-option value="{_escape(value)}" disabled>'
                f'<span>{_escape(value)}</span></label>'
                for value in sorted(filter_values[key])
            )
            controls.append(
                f'<details class="resource-filter" data-filter="{key}"><summary>'
                f'<span class="filter-label">{label}:</span> <strong class="filter-selection">All</strong></summary>'
                f'<div class="filter-menu"><button type="button" data-filter-all="{key}" '
                f'aria-label="{label}: All" aria-pressed="true" disabled>All</button>'
                f'<fieldset><legend class="sr-only">{label}</legend>{options}</fieldset></div></details>'
            )
        filter_html = '<div class="resource-filters" role="group" aria-label="Cost explorer filters">' + "".join(controls) + "</div>"
    return (
        f'<section class="resource-browser" '
        f'data-export-columns="{_escape(json.dumps(section["columns"] + ([] if savings else ["Resource type"])))}" '
        f'data-export-name="finops-{"savings" if savings else "resource-costs"}.csv">'
        f'<h3>{_escape(section["title"])}</h3>'
        f'<p class="section-description">{_escape(section["description"])}</p>'
        f'{filter_html}'
        f'<div class="chart-choices" role="group" aria-label="Chart grouping">{chart_choices}</div>'
        '<p class="breakdown-instructions">Select a bar to explore resources. Other opens its categories in this chart. Credits retain their negative sign.</p>'
        f'<div class="breakdown-grid">{"".join(charts)}</div>'
        '<div class="breakdown-toolbar"><p class="breakdown-result" role="status">'
        f'{visible_records} records · {"No quantified amount" if visible_records and unknown == visible_records else _usd(total, currency)}'
        + (f" · {unknown} unquantified" if unknown else "") +
        '</p><button type="button" class="clear-breakdown" disabled>Clear filters</button></div>'
        '<div class="resource-preview-toolbar"><label>Show top '
        '<select data-resource-limit disabled aria-label="Number of resource records to show">'
        '<option value="10">10</option><option value="25">25</option><option value="50">50</option>'
        '</select> records</label>'
        f'<span class="resource-preview-count" role="status">{visible_records} records in the saved table</span>'
        '<button type="button" class="download-resources" disabled>Export CSV · all matching</button></div>'
        '<p class="resource-export-note">Search and totals include every matching record, not just the preview. '
        'CSV includes full resource IDs and details; amounts use displayed cent precision. '
        'Embedded viewers show selectable CSV below because they block file downloads. '
        'Use the Live Reports toolbar to download the HTML and open it locally for file downloads.</p>'
        '<section class="csv-preview" hidden aria-label="Matching records as CSV">'
        '<h4>CSV · all matching records</h4><p>Select the text, copy it, and save it as a .csv file. '
        'A downloaded HTML report can also save the CSV directly.</p>'
        '<textarea readonly aria-label="CSV data" spellcheck="false"></textarea>'
        '<div class="csv-actions"><button type="button" class="select-csv">Select CSV text</button>'
        '<button type="button" class="close-csv">Close CSV</button></div></section>'
        f'<p class="breakdown-empty"{ " hidden" if visible_records else ""}>No records match these filters.</p>'
        '<p class="breakdown-print-note">Complete saved resource detail; interactive filters are not applied to print.</p>'
        '<div class="table-wrap" role="region" tabindex="0" aria-label="' + _escape(section["title"]) + ' table">'
        '<table class="resource-table"><thead><tr>'
        + "".join(f'<th scope="col">{label}</th>' for label in columns)
        + '</tr></thead><tbody>' + "".join(body) + '</tbody></table></div></section>'
    )


def _usd(cents, currency="USD"):
    return ("-" if cents < 0 else "") + ("£" if currency == "GBP" else "$") + f"{abs(Decimal(cents)) / 100:,.2f}"


def _resource_type_label(value):
    return {
        "microsoft.compute/virtualmachines": "Virtual machines",
        "microsoft.compute/disks": "Managed disks",
        "microsoft.web/sites": "App Service apps",
        "microsoft.web/serverfarms": "App Service plans",
        "microsoft.storage/storageaccounts": "Storage accounts",
        "microsoft.sql/servers/databases": "SQL databases",
        "microsoft.containerservice/managedclusters": "Kubernetes clusters",
    }.get(value.casefold(), value or "(unknown)")


def _chart_tones(values):
    service_tones = {
        "virtual machines": 0, "storage": 1, "storage accounts": 1,
        "azure sql database": 2, "sql databases": 2, "app service": 3,
        "app service apps": 3, "app service plans": 3, "other services": 4,
    }
    return {value: service_tones.get(value.casefold(), index % 8)
            for index, value in enumerate(sorted(set(values)))}


def _resource_type_from_id(identity):
    return _models._resource_identity_parts(identity)[2].casefold()


def _service_icon(value):
    value = value.casefold()
    if "storage" in value:
        return "product-storage"
    if "disk" in value:
        return "hard-drive"
    if value in {"azure sql database", "sql database", "microsoft.sql/servers/databases"}:
        return "product-sql"
    if "sql" in value or "database" in value:
        return "database"
    if value in {"virtual machines", "virtual machine", "microsoft.compute/virtualmachines"}:
        return "product-virtual-machine"
    if "compute" in value:
        return "cloud-desktop"
    if value in {"app service", "app service apps", "app service plans"} or value.startswith("microsoft.web/"):
        return "product-app-service"
    if "web" in value:
        return "globe"
    if "container" in value or "kubernetes" in value:
        return "box"
    if "openai" in value or "cognitive" in value:
        return "brain-circuit"
    return "cloud"


def _service_bars(section):
    currency = section.get("currency", "USD")
    values = [(str(row[0]), int(Decimal(row[1].replace("$", "").replace("£", "").replace(" GBP", "").replace(",", "")) * 100))
              for row in section["rows"]]
    maximum = max([abs(value) for _, value in values] + [1])
    tones = _chart_tones(section.get("toneValues") or [name for name, _ in values])
    bars = "".join(
        f'<li class="chart-tone-{tones[name]}"><span class="service-symbol">{_icon(_service_icon(name))}</span>'
        f'<span class="service-label">{_escape(name)}</span><strong>{_usd(value, currency)}</strong>'
        f'<meter min="0" max="{maximum}" value="{abs(value)}" aria-label="{_escape(name)} cost magnitude in {currency} cents"></meter></li>'
        for name, value in values
    )
    table = {key: value for key, value in section.items() if key != "visualization"}
    return (
        f'<section class="service-chart"><div class="service-chart-heading"><h3>{_escape(section["title"])}</h3>'
        f'<span>Cost ({currency})</span></div><p class="section-description">'
        f'{_escape(section["description"])} Bars show magnitude; labels retain credits.</p>'
        f'<ol class="service-bars" aria-label="Top services by cost">{bars}</ol>'
        '<details class="chart-data"><summary>View service cost data</summary>'
        + _sections({"sections": [table]}, heading_level=4) + '</details></section>'
    )


def _chart(model):
    markup = _dashboard_chart(model)
    if model.get("chart") is not None and not markup:
        markup = '<p class="empty">No chart data was produced.</p>'
    return markup, ""


def _dashboard_chart(model):
    chart = model.get("chart")
    if chart is None:
        return ""
    if not isinstance(chart, dict):
        raise ValueError("chart must be an object")
    labels = _list(chart.get("labels"), "chart.labels")
    values = _list(chart.get("values"), "chart.values")
    if len(labels) != len(values):
        raise ValueError("chart labels and values must have equal length")
    if not values:
        return ""
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
        raise ValueError("chart values must be finite numbers")
    chart_type = chart.get("type", "bar")
    if chart_type not in {"line", "bar", "doughnut"}:
        raise ValueError("invalid dashboard chart type")
    low, high = min(min(values), 0), max(max(values), 0)
    span = high - low or 1
    if not math.isfinite(span):
        raise ValueError("chart range must be finite")
    zero = 152 - (0 - low) / span * 144
    if chart_type == "line":
        coordinates = [
            (
                400 if len(values) == 1 else 8 + index * 784 / (len(values) - 1),
                152 - (value - low) / span * 144,
            )
            for index, value in enumerate(values)
        ]
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in coordinates)
        shapes = (f'<polyline points="{points}" fill="none" stroke="currentColor" '
                  'stroke-width="3" vector-effect="non-scaling-stroke"/>')
        if len(coordinates) <= 31:
            shapes += "".join(
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3" fill="currentColor"/>'
                for x, y in coordinates
            )
    else:
        step = 784 / len(values)
        shapes = "".join(
            f'<rect x="{8 + index * step:.2f}" y="{min(zero, 152 - (value - low) / span * 144):.2f}" '
            f'width="{step * .7:.2f}" height="{abs(value / span * 144):.2f}" fill="currentColor"/>'
            for index, value in enumerate(values)
        )
    label = _escape(chart.get("label") or "Cost trend")
    table = _sections({"sections": [{
        "title": str(chart.get("label") or "Cost trend"), "columns": ["Label", "Value"],
        "rows": [[label, str(value)] for label, value in zip(labels, values)],
    }]}, heading_level=4)

    def axis_label(value):
        if value == 0:
            return "0"
        if abs(value) >= 1:
            return f"{value:,.2f}".rstrip("0").rstrip(".")
        return f"{value:.4g}"

    ticks = "".join(
        f"<span>{_escape(axis_label(value))}</span>"
        for value in (high, low + (high - low) / 2, low)
    )
    x_labels = f'<span>{_escape(labels[0])}</span>'
    if len(labels) > 1:
        x_labels += f'<span>{_escape(labels[-1])}</span>'
    grid = "".join(
        f'<line x1="8" y1="{y}" x2="792" y2="{y}" class="chart-grid" '
        'vector-effect="non-scaling-stroke"/>'
        for y in (8, 80, 152)
    )
    if low < 0 < high:
        grid += (
            f'<line x1="8" y1="{zero:.2f}" x2="792" y2="{zero:.2f}" '
            'class="chart-baseline" vector-effect="non-scaling-stroke"/>'
        )
    return (
        f'<section class="chart-panel"><div class="chart-heading">'
        f'<div class="chart-heading-title">{_icon("chart-multiple")}<h3>{label}</h3></div>'
        f'<span class="chart-count">{len(values)} data points</span></div>'
        f'<div class="chart-plot"><div class="chart-ticks" aria-hidden="true">{ticks}</div>'
        f'<div class="chart-body"><figure><svg role="img" aria-label="{label}" '
        f'viewBox="0 0 800 160" preserveAspectRatio="none">'
        f'<title>{label}</title>{grid}{shapes}</svg></figure>'
        f'<div class="chart-x-labels" aria-hidden="true">{x_labels}</div></div></div>'
        f'<details class="chart-data"><summary>View chart data</summary>{table}</details></section>'
    )


def _cost_history_controls(model):
    history = model.get("costHistory")
    if history is None:
        return ""
    default_start, default_end = model["window"]
    available = history["available"]
    reason = "" if available else (
        f'<p class="history-unavailable" role="status">90-day history unavailable: {_escape(history["reason"])}</p>'
    )
    date_fields = ""
    payload = ""
    if available:
        start, end = history["window"]
        services = history["overview"]["services"]
        tones = _chart_tones(services)
        service_data = []
        for name in services:
            icon = _service_icon(name)
            service_data.append({
                "name": name, "tone": tones[name],
                "icon": icon if icon.startswith("product-") else "fluent-" + icon,
            })
        data = {
            "window": history["window"], "defaultWindow": model["window"], "scale": history["scale"],
            "overview": {**history["overview"], "services": service_data},
            "explorer": [record["series"] for record in history["explorer"]],
        }
        encoded = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
        encoded = encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
        date_fields = (
            '<div class="history-custom" id="history-custom" hidden>'
            f'<label for="history-start">From <input id="history-start" type="date" min="{_escape(start)}" '
            f'max="{_escape(end)}" value="{_escape(default_start)}"></label>'
            f'<label for="history-end">To <input id="history-end" type="date" min="{_escape(start)}" '
            f'max="{_escape(end)}" value="{_escape(default_end)}"></label>'
            '<button type="button" id="history-apply">Apply dates</button></div>'
            '<p class="history-error" id="history-error" role="alert" hidden></p>'
        )
        trend_template = _dashboard_chart({"chart": {
            "label": f"Daily ActualCost ({model.get('currency', 'USD')})", "type": "line",
            "labels": ["2000-01-01"], "values": [1.0],
        }})
        services_template = _service_bars({
            "title": "Top services", "description": "Service totals ranked by cost.",
            "columns": ["Service", "Cost"], "currency": model.get("currency", "USD"),
            "rows": [["Service", "£1.00" if model.get("currency") == "GBP" else "$1.00"]],
        })
        groups_template = _sections({"sections": [{
            "title": "Top resource groups", "description": "Resource-group totals ranked by cost.",
            "columns": ["Resource group", "Cost"], "rows": [["Resource group", "£1.00" if model.get("currency") == "GBP" else "$1.00"]],
        }]}, heading_level=3)
        payload = (
            f'<script type="application/json" id="cost-history-data" nonce="{{REPORT_NONCE}}">{encoded}</script>'
            f'<template id="history-trend-template">{trend_template}</template>'
            f'<template id="history-services-template">{services_template}</template>'
            f'<template id="history-groups-template">{groups_template}</template>'
        )
    return (
        '<section class="cost-history"><div class="history-heading">'
        f'{_icon("calendar-clock")}<label for="history-range">Cost history</label>'
        '<select id="history-range" disabled>'
        '<option value="30">Last 30 days</option>'
        f'<option value="90"{" disabled" if not available else ""}>Last 90 days</option>'
        f'<option value="custom"{" disabled" if not available else ""}>Custom dates</option></select>'
        f'<strong id="history-period" role="status">{_escape(default_start)} to {_escape(default_end)} UTC</strong>'
        '</div><p class="history-help">Applies to Overview and Cost explorer. Other sections retain their '
        'own source periods. Daily UTC dates; hourly cost data is not available in this snapshot.</p>'
        '<p class="history-no-js">Date selection requires JavaScript; showing the saved 30-day view.</p>'
        + date_fields + reason + payload + '</section>'
    )


def _finding_text(finding):
    """Plain-text summary of one finding, for the Copy finding button."""
    return "\n".join(
        [f'{finding["title"]}: {finding["impactText"]} {finding["impactLabel"]}',
         f'Finding {finding["id"]} · {finding["confidence"]} confidence · '
         f'Owner: {finding["owner"]} ({finding["ownerSource"]})',
         f'Why: {finding["why"]}']
        + (["Evidence:"] + [f"- {item}" for item in finding["evidence"]] if finding["evidence"] else []))


def _briefing_panel(briefing):
    findings = _list(briefing.get("findings"), "findings")
    chips = ['<button type="button" data-job-filter="" aria-pressed="true">All '
             f'<span>{len(findings)}</span></button>']
    jobs = {}
    for finding in findings:
        jobs.setdefault(finding["job"], [finding["jobLabel"], 0])[1] += 1
    for job, (label, count) in jobs.items():
        chips.append(f'<button type="button" data-job-filter="{_escape(job)}" aria-pressed="false">'
                     f'{_escape(label)} <span>{count}</span></button>')
    cards = []
    for finding in findings:
        evidence = "".join(f"<li>{_escape(item)}</li>" for item in finding["evidence"])
        confidence = _escape(finding["confidence"])
        cards.append(
            f'<article class="decision-card" data-job="{_escape(finding["job"])}" id="{_escape(finding["id"])}">'
            f'<div class="decision-impact"><strong>{_escape(finding["impactText"])}</strong>'
            f'<span>{_escape(finding["impactLabel"])}</span></div>'
            '<div class="decision-body"><div class="decision-tags">'
            f'<span class="decision-job">{_escape(finding["jobLabel"])}</span>'
            f'<span class="confidence confidence-{confidence.lower()}">{confidence} confidence</span>'
            f'<span class="decision-owner">{_icon("people-team")}<span>{_escape(finding["owner"])}</span>'
            f'<small>{_escape(finding["ownerSource"])}</small></span>'
            f'<span class="decision-id">{_escape(finding["id"])}</span></div>'
            f'<h3>{_escape(finding["title"])}</h3><p class="decision-why">{_escape(finding["why"])}</p>'
            + (f'<details class="decision-evidence"><summary>Evidence ({len(finding["evidence"])})</summary>'
               f'<ul>{evidence}</ul></details>' if evidence else "")
            + '<div class="decision-actions"><button type="button" class="copy-finding" '
            f'data-copy="{_escape(_finding_text(finding))}">' + _icon("copy") + '<span>Copy finding</span></button>'
            '<span class="copy-status" role="status" aria-live="polite"></span></div>'
            '<div class="copy-fallback" hidden><label>Finding text'
            '<textarea readonly rows="5"></textarea></label></div></div></article>'
        )
    hidden = briefing.get("hiddenFindings") or 0
    queue = ('<ol class="decision-list">' + "".join(f"<li>{card}</li>" for card in cards) + "</ol>"
             if cards else '<p class="decision-empty">Nothing needs a decision right now. '
             'The checks below show what was reviewed.</p>')
    if hidden:
        queue += f'<p class="decision-more">{hidden} smaller decision(s) are not shown. Ask the agent for the full list.</p>'
    rollups = "".join(
        f'<article class="rollup-card"><h4>{_escape(item["title"])}</h4>'
        f'<p class="rollup-value">{_escape(item["impactText"])} <span>{_escape(item["impactLabel"])}</span></p>'
        f'<p>{_escape(item["why"])}</p></article>'
        for item in _list(briefing.get("rollups"), "rollups") if item["job"] == "waste"
    )
    checks = "".join(
        f'<li class="check-{_escape(check["state"].lower().replace(" ", "-"))}">'
        f'<strong>{_escape(check["label"])}</strong><span class="check-state">{_escape(check["state"])}</span>'
        f'<p>{_escape(check["detail"])}</p></li>'
        for check in _list(briefing.get("checks"), "checks")
    )
    agent = next((item for item in _list(briefing.get("rollups"), "rollups") if item["job"] == "agent-cost"), None)
    agent_html = ""
    if agent:
        runs = _list(briefing.get("agentRuns"), "agentRuns")
        agent_html = (
            '<section class="briefing-block agent-cost"><h3>What this agent cost</h3>'
            f'<p>{_escape(agent["why"])}</p><ul>' + "".join(f"<li>{_escape(e)}</li>" for e in agent["evidence"])
            + "</ul>" + (_sections({"sections": [{"title": "Recent runs", "columns": ["Run", "Started", "Cost"],
                                                   "rows": runs}]}, heading_level=4, id_prefix="agent-runs")
                         if runs else "")
            + '</section>'
        )
    owner_rows = _list(briefing.get("ownerQueue"), "ownerQueue")
    owners = (_sections({"sections": [{
        "title": "Savings by owner", "columns": ["Owner", "Items", "Monthly saving", "No estimate"],
        "rows": owner_rows,
        "description": "Savings grouped by owner, so each team sees its own items.",
    }]}, heading_level=3, id_prefix="briefing-owners") if owner_rows else "")
    return (
        f'<section class="briefing-summary">{_icon("agents")}<div><h3>This week in one line</h3>'
        f'<p>{_escape(briefing.get("headline"))}</p></div></section>'
        '<section class="briefing-block"><div class="briefing-heading"><h3>Decisions</h3>'
        '<div class="job-filters" role="group" aria-label="Filter decisions">' + "".join(chips) + '</div></div>'
        '<p class="briefing-note">Ranked by money involved. This report only shows findings; it changes '
        'nothing. Use Copy finding to share one with its owner or paste it into the SRE Agent chat.</p>'
        + queue + '</section>'
        + (f'<section class="briefing-block"><h3>Weekly waste review</h3><div class="rollups">{rollups}</div>'
           f'{owners}</section>' if rollups else "")
        + agent_html
        + f'<section class="briefing-block"><h3>What the agent checked</h3>'
        f'<p class="briefing-note">{_escape(briefing.get("checksSummary"))}. Evidence sections in the menu hold '
        f'the full data.</p><ul class="check-list">{checks}</ul></section>'
    )


def _dashboard(model, intro=""):
    tabs = _list(model.get("tabs"), "tabs")
    if not tabs:
        raise ValueError("dashboard tabs must not be empty")
    buttons, options, panels, seen = [], [], [], set()
    for index, tab in enumerate(tabs):
        if not isinstance(tab, dict):
            raise ValueError(f"tabs[{index}] must be an object")
        key = _required_text(tab, "id")
        if not key.isascii() or not all(c.isalnum() or c == "-" for c in key) or key in seen:
            raise ValueError("dashboard tab IDs must be unique ASCII identifiers")
        seen.add(key)
        title, status = _required_text(tab, "title"), _required_text(tab, "status")
        if status not in _STATUS_LABELS:
            raise ValueError("invalid dashboard tab status")
        status_label = _escape(tab.get("displayStatus") or _STATUS_LABELS[status])
        icon = _TAB_ICONS.get(key, "chart-multiple")
        group = {"briefing": "Decisions", "overview": "Cost analysis", "rightsizing": "Efficiency",
                 "governance": "Operations", "coverage": "Report information"}.get(key)
        if group:
            buttons.append(f'<div class="nav-group" role="presentation">{group}</div>')
        buttons.append(
            f'<button type="button" role="tab" id="tab-{key}" aria-controls="panel-{key}" '
            f'aria-selected="{str(index == 0).lower()}">'
            f'<span class="tab-title">{_icon(icon)}<span>{_escape(title)}</span></span>'
            f'<span class="tab-status {status}">{status_label}</span></button>'
        )
        options.append(
            f'<option value="{index}">{_escape(title)} - {status_label}</option>'
        )
        panel_warnings = str(tab.get("reason") or "")
        next_step = str(tab.get("nextStep") or "")
        panel_body = _dashboard_chart(tab) + _sections(tab, heading_level=3, id_prefix=key)
        if key == "briefing" and isinstance(tab.get("briefing"), dict):
            panel_body = _briefing_panel(tab["briefing"])
        if key == "overview" and model.get("costHistory", {}).get("available"):
            sections = tab["sections"]
            panel_body = (
                '<div class="history-trend-slot" id="history-trend-slot">' + _dashboard_chart(tab) + '</div>'
                '<div class="history-services-slot" id="history-services-slot">'
                + _sections({"sections": sections[:1]}, heading_level=3, id_prefix=key) + '</div>'
                '<div class="history-groups-slot" id="history-groups-slot">'
                + _sections({"sections": sections[1:2]}, heading_level=3, id_prefix=key) + '</div>'
                + _sections({"sections": sections[2:]}, heading_level=3, id_prefix=key)
            )
        if key == "overview":
            panel_body += (
                '<aside class="cost-records-note"><p>Overview shows the top 15 services, not every resource. '
                'Cost explorer includes every saved cost record and a Service filter for the smaller categories. '
                'Web apps commonly share charges billed to an App Service plan. Resources without cost records '
                'may not appear: this is not a resource inventory. These are reported costs, not estimates from SKU prices.</p>'
                '<button type="button" data-browse-services>Browse every service in Cost explorer</button></aside>'
            )
        panels.append(
            f'<div role="tabpanel" tabindex="0" id="panel-{key}" aria-labelledby="heading-{key}">'
            f'<section class="panel-intro"><div class="panel-heading">'
            f'<div><h2 id="heading-{key}">{_escape(title)}</h2>'
            f'<p class="section-description">{_escape(tab.get("description"))}</p></div>'
            f'<span class="status-badge {status}">{status_label}</span></div>'
            f'<p class="provenance">Source: {_escape(tab.get("source"))} '
            f'<span aria-hidden="true"> | </span> As of: {_escape(tab.get("refreshedAt") or "Unknown")} '
            f'<span aria-hidden="true"> | </span> <span class="source-period">{_escape(tab.get("period"))}</span></p>'
            + (f'<aside class="source-state"><p>{_escape(panel_warnings)}</p>'
               + (f'<p><strong>Next step:</strong> {_escape(next_step)}</p>' if next_step else "")
               + '</aside>' if panel_warnings else "")
            + '</section>' + (_metrics(tab) if tab.get("metrics") else "")
            + panel_body + '</div>'
        )
    return (
        '<div class="dashboard-layout"><aside class="dashboard-sidebar">'
        f'<div class="workspace-identity">{_icon("product-cost-management")}<div><strong>Financial operations</strong>'
        '<span>Azure cost workspace</span></div></div>'
        '<div class="sidebar-heading"><span>Report sections</span>'
        f'<span class="section-count">{len(tabs)}</span></div>'
        '<div class="mobile-section-selector"><label for="section-select">Report section</label>'
        '<select id="section-select">' + "".join(options) + '</select></div>'
        '<nav role="tablist" aria-label="FinOps sections" aria-orientation="vertical">'
        + "".join(buttons) + '</nav></aside><div class="dashboard-content">' + intro
        + _cost_history_controls(model) +
        '<div class="toolbar"><div class="search-control">'
        f'{_icon("search")}<label class="sr-only" for="table-search">Search table rows in this section</label>'
        '<input id="table-search" type="search" placeholder="Search rows in this section" '
        'aria-describedby="search-count"></div><span id="search-count" role="status"></span>'
        '<button type="button" id="clear-report-filters">Clear filters</button>'
        f'<button type="button" id="print-report">{_icon("print")}<span>Print / save PDF</span></button>'
        '</div><aside id="print-help" hidden role="status"><p>Print view shows all saved sections and resource details. '
        'The embedded viewer blocks print dialogs. Download HTML using the Live Reports toolbar, '
        'open that file in your browser, then choose Print / save PDF.</p>'
        '<button type="button" id="close-print-view">Return to dashboard</button></aside>'
        + "".join(panels) + '</div></div>'
    )


@functools.lru_cache(maxsize=1)
def _plugin_build():
    """Installed plugin version.

    Only the version is shown: scheduled runs copy this renderer into a scratch folder next
    to their own scripts, so a fingerprint of the surrounding files would not identify the
    plugin build.
    """
    # SRE Agent installs only the skills folders, without plugin.json; fall back to the
    # PLUGIN_VERSION file shipped in this skill (kept equal to plugin.json by the tests).
    here = Path(__file__).resolve().parent
    root = next((folder for folder in here.parents if (folder / "plugin.json").is_file()), here.parent)
    try:
        version = json.loads((root / "plugin.json").read_text(encoding="utf-8-sig")).get("version")
    except (OSError, ValueError):
        try:
            version = (here / "PLUGIN_VERSION").read_text(encoding="utf-8").strip()
        except OSError:
            version = None
    return {"version": str(version or "unknown")}


def _refresh_card(refreshed_at, build):
    build_html = (
        f'<small class="build-info">'
        f'Azure FinOps plugin v{_escape(build.get("version") or "unknown")}</small>'
    )
    return (
        f'<div class="refresh-card">{_icon("clock")}<div><span>Last refreshed</span>'
        f'<strong>{_escape(refreshed_at)}</strong><small>Scheduled snapshot, not real-time billing</small>'
        f'{build_html}</div></div>'
    )


def _dashboard_header(title, description, refreshed_at, mode, scopes, warnings="", build=None):
    return (
        '<header class="dashboard-header"><p class="workspace-breadcrumb">'
        'Live Reports <span aria-hidden="true">/</span> Financial operations</p>'
        '<div class="page-heading"><div class="page-title">'
        f'<p class="eyebrow">{_icon("product-azure")}<span>Azure Cost Management</span></p>'
        f'<h1>{_escape(title)}</h1><p class="powered-by">{_icon("product-sre-agent")}'
        '<span>Powered by Azure SRE Agent</span></p>'
        f'<p class="subtitle">{_escape(description)}</p></div>'
        f'{_refresh_card(refreshed_at, build or _plugin_build())}</div>'
        f'<div class="context-disclosures"><details class="scope-details"><summary>{_icon("product-subscriptions")}'
        f'<span>Scope: <strong>{_escape(mode)}</strong></span>'
        f'<span class="scope-action">View scopes</span></summary>{scopes}</details>{warnings}</div></header>'
    )


def render_report(model):
    """Return deterministic self-contained report HTML for one structured model."""

    if not isinstance(model, dict):
        raise ValueError("model must be an object")
    title = _required_text(model, "title")
    description = str(model.get("description") or "")
    refreshed_at = _required_text(model, "refreshedAt")
    scopes = [str(item) for item in _list(model.get("scopeSummary"), "scopeSummary")]
    warnings = [str(item) for item in _list(model.get("warnings"), "warnings")]
    partial = bool(model.get("partial"))
    is_dashboard = "tabs" in model

    warning_items = list(warnings)
    if partial and not warning_items:
        warning_items.append("Partial data: one or more source pulls were incomplete.")
    warning_html = ""
    if warning_items:
        notices = "".join(
            f"<li>{_escape(item)}</li>" for item in warning_items
        )
        if is_dashboard:
            warning_html = (
                f'<aside class="warnings quality-warning"><details><summary>{_icon("warning")}'
                f'<span><strong>Data quality</strong> · {len(warning_items)} '
                f'notice{"s" if len(warning_items) != 1 else ""} - review before acting</span>'
                f'<span class="notice-action">Review</span></summary><ul>{notices}</ul></details></aside>'
            )
        else:
            warning_html = '<aside class="warnings"><strong>Data quality</strong><ul>' + notices + "</ul></aside>"

    scope_html = (
        "<ul>" + "".join(f"<li><code>{_escape(scope)}</code></li>" for scope in scopes) + "</ul>"
        if scopes
        else '<p class="empty">No managed scope summary was supplied.</p>'
    )
    chart_markup, chart_script = ("", "") if is_dashboard else _chart(model)
    content = "" if is_dashboard else (
        _metrics(model) + chart_markup + _sections(model)
    )
    stylesheet = Path(__file__).with_name("theme.css").read_text(encoding="utf-8")
    if not is_dashboard:
        stylesheet += "\n" + Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
    scope_modes = {
        "managed": "Managed resources",
        "everything": "Everything (tenant)",
        "subscriptions": "Selected subscriptions",
    }
    scope_mode = model.get("scopeMode", "managed")
    if is_dashboard and scope_mode not in scope_modes:
        raise ValueError("unknown dashboard scopeMode")
    mode = scope_modes.get(scope_mode, "Managed resources")
    header_html = (
        f'<header><p class="eyebrow">Azure FinOps / Decision workspace</p><h1>{_escape(title)}</h1>'
        f'<p class="subtitle">{_escape(description)}</p><p class="refreshed">Last refreshed: '
        f'{_escape(refreshed_at)} | Scope: {_escape(mode)} | Scheduled snapshot, not real-time billing</p></header>'
    )
    scope_details = f'<details class="scope-details"><summary>Report scope: {_escape(mode)}</summary>{scope_html}</details>'
    body_class, sprite = "", ""
    if is_dashboard:
        stylesheet += "\n" + Path(__file__).with_name("dashboard.css").read_text(encoding="utf-8")
        sprite = Path(__file__).with_name("fluent-icons.svg").read_text(encoding="utf-8")
        sprite += Path(__file__).with_name("microsoft-product-icons.svg").read_text(encoding="utf-8")
        intro = _dashboard_header(title, description, refreshed_at, mode, scope_html, warning_html,
                                  build=model.get("build"))
        header_html = (
            '<div class="appbar"><div class="appbar-brand">'
            f'<span class="brand-icon">{_icon("cloud")}</span><strong>FinOps</strong>'
            '<span class="appbar-divider" aria-hidden="true">/</span>'
            '<span>Cost intelligence</span></div>'
            f'<div class="appbar-context">{_icon("clock")}<span>Scheduled snapshot</span>'
            '<span class="snapshot-label">Saved report</span></div>'
            '<div class="theme-switch" role="group" aria-label="Color theme">'
            '<button type="button" data-theme-choice="light" aria-pressed="false" disabled>Light</button>'
            '<button type="button" data-theme-choice="dark" aria-pressed="false" disabled>Dark</button>'
            '</div></div>'
        )
        content = _dashboard(model, intro)
        warning_html = ""
        scope_details = ""
        body_class = ' class="dashboard"'
    csp = (
        "default-src 'none'; script-src 'nonce-{REPORT_NONCE}'; "
        "style-src 'nonce-{REPORT_NONCE}'; img-src data:; connect-src 'self'; "
        "base-uri 'none'; form-action 'none';"
        if is_dashboard else _CSP
    )

    currency = model.get("currency", "USD")
    html_currency = f' data-currency="{_escape(currency)}"' if currency != "USD" else ""
    dashboard_script = _DASHBOARD_SCRIPT
    if is_dashboard and currency == "GBP":
        dashboard_script = dashboard_script.replace("  const money = cents => {",
            "  const currency = document.documentElement.dataset.currency;\n  const money = cents => {")
        dashboard_script = dashboard_script.replace("+ '$' +", "+ '£' +")
        dashboard_script = dashboard_script.replace("if (/^-?\\$[\\d,]+\\.\\d{2}$/.test(text)) text = text.replace(/[$,]/g, '');",
            "if (/^-?£[\\d,]+\\.\\d{2}$/.test(text)) text = text.replace(/[£,]/g, '');")
        dashboard_script = dashboard_script.replace("service.name + ' cost magnitude in USD cents'",
            "service.name + ' cost magnitude in GBP cents'")
    report = f"""<!doctype html>
<html lang="en"{html_currency}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<title>{_escape(title)}</title>
{_THEME}
<style nonce="{{REPORT_NONCE}}">
{stylesheet}
</style>
</head>
<body{body_class}>
{sprite}<main>
{header_html}
{warning_html}
{scope_details}
{content}
</main>
{chart_script}
{dashboard_script if is_dashboard else ""}
</body>
</html>
"""
    if is_dashboard and len(report.encode("utf-8")) > _LIVE_REPORT_MAX_BYTES - _NONCE_ALLOWANCE_BYTES:
        raise ValueError("dashboard exceeds the Live Report 10 MB size limit; no data was saved")
    return report


def write_report(model, output_path):
    """Render a report and write it to output_path, returning the path."""

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(model), encoding="utf-8")
    return str(path)

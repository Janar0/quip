"""Skill: finance — Display a stock, crypto, or FX quote card with sparkline."""

SKILL = {
    "id": "finance",
    "name": "Finance Quote",
    "description": "Display a stock, cryptocurrency, index, or FX quote card with price, delta badge, sparkline chart, and key metrics.",
    "category": "widget",
    "icon": "M3 17l6-6 4 4 8-8M14 7h7v7",
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """Widget: finance — display a stock, crypto, or FX price card.

Call: use_widget(name="finance", data={...})

Data schema:
{
  "symbol": "AAPL",
  "name": "Apple Inc.",
  "price": 215.4,
  "currency": "USD",
  "change": "+3.20",
  "change_percent": "+1.51%",
  "direction": "up",
  "period": "1D",
  "series": [210.1, 211.8, 213.0, 215.4],
  "metrics": [
    {"label": "Market Cap", "value": "3.2T"},
    {"label": "P/E", "value": "31.4"}
  ],
  "updated_at": "2027-01-01 12:00 UTC"
}

direction: one of "up", "down", "flat".
series: optional numeric array rendered as an SVG sparkline.
Use web_search first to ground current prices and metrics.""",
    "data_schema": {
        "symbol": "string",
        "name": "string (optional)",
        "price": "number|string",
        "currency": "string (optional)",
        "change": "string|number (optional)",
        "change_percent": "string|number (optional)",
        "direction": "string: up|down|flat (optional)",
        "period": "string (optional)",
        "series": ["number"],
        "metrics": [{"label": "string", "value": "string|number"}],
        "updated_at": "string (optional)",
    },
    "api_config": None,
    "template_html": """<div class="widget-finance">
  <div class="wf-head">
    <div>
      <div class="wf-symbol">{{symbol}}</div>
      {{#name}}<div class="wf-name">{{name}}</div>{{/name}}
    </div>
    {{#period}}<span class="wf-period">{{period}}</span>{{/period}}
  </div>
  <div class="wf-price-row">
    <span class="wf-price">{{price}}</span>
    {{#currency}}<span class="wf-currency">{{currency}}</span>{{/currency}}
    <span class="wf-delta wf-{{direction}}">{{change}} {{#change_percent}}({{change_percent}}){{/change_percent}}</span>
  </div>
  <div class="wf-metrics">
    {{#metrics}}
    <div class="wf-metric">
      <div class="wf-metric-label">{{label}}</div>
      <div class="wf-metric-value">{{value}}</div>
    </div>
    {{/metrics}}
  </div>
  {{#updated_at}}<div class="wf-updated">Updated: {{updated_at}}</div>{{/updated_at}}
</div>""",
    "template_css": """.widget-card .widget-finance {
  padding: 1.25rem;
  background: var(--quip-bg-raised);
  border: 1px solid var(--quip-border);
  border-radius: var(--quip-radius, 12px);
  color: var(--quip-text);
  font-family: system-ui, -apple-system, sans-serif;
}
.widget-card .wf-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; }
.widget-card .wf-symbol { font-size: 1.15rem; font-weight: 800; color: var(--quip-text); }
.widget-card .wf-name { font-size: 0.82rem; color: var(--quip-text-dim); }
.widget-card .wf-period { font-size: 0.7rem; font-weight: 600; color: var(--quip-text-muted); background: var(--quip-hover); border: 1px solid var(--quip-border); padding: 0.14rem 0.5rem; border-radius: 999px; }
.widget-card .wf-price-row { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0.45rem; margin-top: 0.65rem; }
.widget-card .wf-price { font-size: 1.9rem; font-weight: 800; color: var(--quip-text); font-variant-numeric: tabular-nums; }
.widget-card .wf-currency { font-size: 0.88rem; font-weight: 600; color: var(--quip-text-muted); }
.widget-card .wf-delta { font-size: 0.82rem; font-weight: 700; padding: 0.15rem 0.5rem; border-radius: 999px; background: var(--quip-hover); color: var(--quip-text-muted); font-variant-numeric: tabular-nums; }
.widget-card .wf-up { color: var(--quip-success); }
.widget-card .wf-down { color: var(--quip-error); }
.widget-card .wf-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 0.6rem; margin-top: 0.9rem; padding-top: 0.75rem; border-top: 1px solid var(--quip-border); }
.widget-card .wf-metric-label { font-size: 0.7rem; color: var(--quip-text-muted); }
.widget-card .wf-metric-value { font-size: 0.88rem; font-weight: 700; color: var(--quip-text); font-variant-numeric: tabular-nums; }
.widget-card .wf-updated { margin-top: 0.65rem; font-size: 0.72rem; color: var(--quip-text-muted); }""",
}

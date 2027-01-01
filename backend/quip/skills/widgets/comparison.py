"""Skill: comparison — Display a side-by-side comparison card."""

SKILL = {
    "id": "comparison",
    "name": "Comparison",
    "description": "Display a side-by-side comparison of 2-4 products, tools, or options with scores, specs, pros, cons, and a verdict.",
    "category": "widget",
    "icon": "M9 3H5a2 2 0 00-2 2v14a2 2 0 002 2h4m6-18h4a2 2 0 012 2v14a2 2 0 01-2 2h-4M9 3v18m6-18v18",
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """Widget: comparison — display a side-by-side comparison card.

Call: use_widget(name="comparison", data={...})

Data schema:
{
  "title": "Laptop Comparison",
  "subtitle": "Top ultrabooks for travel",
  "items": [
    {
      "name": "Option A",
      "subtitle": "Short summary",
      "badge": "Best Value",
      "price": "$999",
      "score": "9.2/10",
      "pros": ["Fast", "Long battery"],
      "cons": ["Only 2 ports"],
      "specs": [{"label": "Weight", "value": "1.24 kg"}]
    }
  ],
  "verdict": "Choose Option A for portability and value."
}

Include 2 to 4 items. badge, subtitle, price, score, pros, cons, specs, and verdict are optional.""",
    "data_schema": {
        "title": "string",
        "subtitle": "string (optional)",
        "items": [
            {
                "name": "string",
                "subtitle": "string (optional)",
                "badge": "string (optional)",
                "price": "string|number (optional)",
                "score": "string|number (optional)",
                "pros": ["string"],
                "cons": ["string"],
                "specs": [{"label": "string", "value": "string"}],
            }
        ],
        "verdict": "string (optional)",
    },
    "api_config": None,
    "template_html": """<div class="widget-comparison">
  <div class="wcm-header">
    {{#title}}<div class="wcm-title">{{title}}</div>{{/title}}
    {{#subtitle}}<div class="wcm-subtitle">{{subtitle}}</div>{{/subtitle}}
  </div>
  <div class="wcm-grid">
    {{#items}}
    <div class="wcm-item">
      <div class="wcm-item-head">
        <div class="wcm-name">{{name}}</div>
        {{#badge}}<span class="wcm-badge">{{badge}}</span>{{/badge}}
      </div>
      {{#subtitle}}<div class="wcm-item-sub">{{subtitle}}</div>{{/subtitle}}
      <div class="wcm-meta">
        {{#price}}<span class="wcm-price">{{price}}</span>{{/price}}
        {{#score}}<span class="wcm-score">{{score}}</span>{{/score}}
      </div>
      <dl class="wcm-specs">
        {{#specs}}
        <div class="wcm-spec"><dt>{{label}}</dt><dd>{{value}}</dd></div>
        {{/specs}}
      </dl>
      <ul class="wcm-pros">{{#pros}}<li>+ {{.}}</li>{{/pros}}</ul>
      <ul class="wcm-cons">{{#cons}}<li>− {{.}}</li>{{/cons}}</ul>
    </div>
    {{/items}}
  </div>
  {{#verdict}}<div class="wcm-verdict"><strong>Verdict:</strong> {{verdict}}</div>{{/verdict}}
</div>""",
    "template_css": """.widget-card .widget-comparison {
  padding: 1.25rem;
  background: var(--quip-bg-raised);
  border: 1px solid var(--quip-border);
  border-radius: var(--quip-radius, 12px);
  color: var(--quip-text);
  font-family: system-ui, -apple-system, sans-serif;
}
.widget-card .wcm-title { font-size: 1.15rem; font-weight: 700; color: var(--quip-text); }
.widget-card .wcm-subtitle { font-size: 0.82rem; color: var(--quip-text-dim); margin-top: 0.2rem; }
.widget-card .wcm-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 0.75rem; margin-top: 0.9rem; }
.widget-card .wcm-item { padding: 0.9rem; background: var(--quip-bg); border: 1px solid var(--quip-border); border-radius: calc(var(--quip-radius, 12px) * 0.7); }
.widget-card .wcm-item-head { display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; flex-wrap: wrap; }
.widget-card .wcm-name { font-size: 0.96rem; font-weight: 700; color: var(--quip-text); }
.widget-card .wcm-badge { font-size: 0.65rem; font-weight: 600; color: var(--quip-link); background: var(--quip-hover); border: 1px solid var(--quip-border); padding: 0.12rem 0.45rem; border-radius: 999px; }
.widget-card .wcm-item-sub { font-size: 0.78rem; color: var(--quip-text-dim); margin-top: 0.25rem; }
.widget-card .wcm-meta { display: flex; justify-content: space-between; align-items: baseline; margin-top: 0.55rem; gap: 0.5rem; }
.widget-card .wcm-price { font-size: 1.05rem; font-weight: 700; color: var(--quip-text); }
.widget-card .wcm-score { font-size: 0.82rem; font-weight: 600; color: var(--quip-link); }
.widget-card .wcm-specs { margin: 0.6rem 0 0; display: grid; gap: 0.25rem; font-size: 0.78rem; }
.widget-card .wcm-spec { display: flex; justify-content: space-between; gap: 0.5rem; border-top: 1px solid var(--quip-border); padding-top: 0.25rem; }
.widget-card .wcm-spec dt { color: var(--quip-text-muted); }
.widget-card .wcm-spec dd { color: var(--quip-text); font-weight: 600; margin: 0; }
.widget-card .wcm-pros, .widget-card .wcm-cons { list-style: none; padding: 0; margin: 0.55rem 0 0; font-size: 0.78rem; display: grid; gap: 0.2rem; }
.widget-card .wcm-pros { color: var(--quip-success); }
.widget-card .wcm-cons { color: var(--quip-error); }
.widget-card .wcm-verdict { margin-top: 0.9rem; padding: 0.7rem 0.9rem; background: var(--quip-hover); border-left: 3px solid var(--quip-link); border-radius: calc(var(--quip-radius, 12px) * 0.5); font-size: 0.84rem; color: var(--quip-text); }""",
}

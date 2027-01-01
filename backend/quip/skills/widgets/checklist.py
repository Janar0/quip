"""Skill: checklist — Display an interactive task checklist with progress bar."""

SKILL = {
    "id": "checklist",
    "name": "Checklist",
    "description": "Display an interactive task checklist with live progress bar, optional details, and priority badges.",
    "category": "widget",
    "icon": "M9 11l3 3L22 4M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11",
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """Widget: checklist — display an interactive task checklist with progress bar.

Call: use_widget(name="checklist", data={...})

Data schema:
{
  "title": "Release Checklist",
  "description": "Final checks before deploying",
  "items": [
    {"id": "tests", "label": "Run tests", "detail": "Backend and frontend", "checked": true, "priority": "high"},
    {"id": "docs", "label": "Update docs", "checked": false, "priority": "medium"}
  ]
}

id, detail, checked (boolean), and priority ("high" | "medium" | "low") are optional.""",
    "data_schema": {
        "title": "string",
        "description": "string (optional)",
        "items": [
            {
                "id": "string (optional)",
                "label": "string",
                "detail": "string (optional)",
                "checked": "boolean (optional)",
                "priority": "string: high|medium|low (optional)",
            }
        ],
    },
    "api_config": None,
    "template_html": """<div class="widget-checklist">
  {{#title}}<div class="wcl-title">{{title}}</div>{{/title}}
  {{#description}}<div class="wcl-desc">{{description}}</div>{{/description}}
  <ul class="wcl-items">
    {{#items}}
    <li class="wcl-item">
      <span class="wcl-label">{{label}}</span>
      {{#priority}}<span class="wcl-priority wcl-{{priority}}">{{priority}}</span>{{/priority}}
      {{#detail}}<div class="wcl-detail">{{detail}}</div>{{/detail}}
    </li>
    {{/items}}
  </ul>
</div>""",
    "template_css": """.widget-card .widget-checklist {
  padding: 1.25rem;
  background: var(--quip-bg-raised);
  border: 1px solid var(--quip-border);
  border-radius: var(--quip-radius, 12px);
  color: var(--quip-text);
  font-family: system-ui, -apple-system, sans-serif;
}
.widget-card .wcl-title { font-size: 1.1rem; font-weight: 700; color: var(--quip-text); }
.widget-card .wcl-desc { font-size: 0.82rem; color: var(--quip-text-dim); margin-top: 0.2rem; }
.widget-card .wcl-items { list-style: none; margin: 0.85rem 0 0; padding: 0; display: grid; gap: 0.45rem; }
.widget-card .wcl-item { padding: 0.6rem 0.75rem; background: var(--quip-bg); border: 1px solid var(--quip-border); border-radius: calc(var(--quip-radius, 12px) * 0.65); }
.widget-card .wcl-label { font-size: 0.88rem; font-weight: 600; color: var(--quip-text); }
.widget-card .wcl-priority { margin-left: 0.5rem; font-size: 0.68rem; font-weight: 600; text-transform: uppercase; color: var(--quip-text-muted); }
.widget-card .wcl-high { color: var(--quip-error); }
.widget-card .wcl-medium { color: var(--quip-warning); }
.widget-card .wcl-detail { font-size: 0.78rem; color: var(--quip-text-dim); margin-top: 0.2rem; }""",
}

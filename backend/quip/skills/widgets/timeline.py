"""Skill: timeline — Display a chronological timeline or roadmap card."""

SKILL = {
    "id": "timeline",
    "name": "Timeline",
    "description": "Display a vertical chronological timeline or project roadmap with dates, titles, descriptions, and status markers.",
    "category": "widget",
    "icon": "M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z",
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """Widget: timeline — display a vertical chronology or roadmap card.

Call: use_widget(name="timeline", data={...})

Data schema:
{
  "title": "Launch Roadmap",
  "subtitle": "2027 milestones",
  "events": [
    {"date": "Q1 2027", "title": "Spec", "description": "Design complete", "status": "done"},
    {"date": "Q2 2027", "title": "Build", "description": "Core work", "status": "active"},
    {"date": "Q3 2027", "title": "Ship", "status": "upcoming"}
  ]
}

status: optional, one of "done", "active", "upcoming".""",
    "data_schema": {
        "title": "string",
        "subtitle": "string (optional)",
        "events": [
            {
                "date": "string",
                "title": "string",
                "description": "string (optional)",
                "status": "string: done|active|upcoming (optional)",
            }
        ],
    },
    "api_config": None,
    "template_html": """<div class="widget-timeline">
  {{#title}}<div class="wt-title">{{title}}</div>{{/title}}
  {{#subtitle}}<div class="wt-subtitle">{{subtitle}}</div>{{/subtitle}}
  <ol class="wt-events">
    {{#events}}
    <li class="wt-event wt-{{status}}">
      <span class="wt-dot" aria-hidden="true"></span>
      <div class="wt-content">
        <div class="wt-date">{{date}}</div>
        <div class="wt-event-title">{{title}}</div>
        {{#description}}<div class="wt-desc">{{description}}</div>{{/description}}
      </div>
    </li>
    {{/events}}
  </ol>
</div>""",
    "template_css": """.widget-card .widget-timeline {
  padding: 1.25rem;
  background: var(--quip-bg-raised);
  border: 1px solid var(--quip-border);
  border-radius: var(--quip-radius, 12px);
  color: var(--quip-text);
  font-family: system-ui, -apple-system, sans-serif;
}
.widget-card .wt-title { font-size: 1.1rem; font-weight: 700; color: var(--quip-text); }
.widget-card .wt-subtitle { font-size: 0.82rem; color: var(--quip-text-dim); margin-top: 0.2rem; }
.widget-card .wt-events { list-style: none; margin: 0.9rem 0 0; padding: 0 0 0 0.5rem; border-left: 2px solid var(--quip-border); display: grid; gap: 0.85rem; }
.widget-card .wt-event { position: relative; padding-left: 0.9rem; }
.widget-card .wt-dot { position: absolute; left: -0.92rem; top: 0.3rem; width: 0.65rem; height: 0.65rem; border-radius: 999px; background: var(--quip-bg); border: 2px solid var(--quip-border-strong); }
.widget-card .wt-done .wt-dot { background: var(--quip-success); border-color: var(--quip-success); }
.widget-card .wt-active .wt-dot { background: var(--quip-link); border-color: var(--quip-link); }
.widget-card .wt-date { font-size: 0.72rem; font-weight: 600; color: var(--quip-text-muted); text-transform: uppercase; letter-spacing: 0.04em; }
.widget-card .wt-event-title { font-size: 0.9rem; font-weight: 700; color: var(--quip-text); margin-top: 0.1rem; }
.widget-card .wt-desc { font-size: 0.8rem; color: var(--quip-text-dim); margin-top: 0.15rem; line-height: 1.45; }""",
}

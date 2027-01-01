"""Skill: entity — Display a knowledge panel / entity summary card."""

SKILL = {
    "id": "entity",
    "name": "Entity Card",
    "description": "Display a knowledge panel card for a person, company, technology, book, film, or concept with facts and links.",
    "category": "widget",
    "icon": "M12 2a10 10 0 100 20 10 10 0 000-20zm0 5a1 1 0 110 2 1 1 0 010-2zm-1 4h2v6h-2v-6z",
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """Widget: entity — display a knowledge panel / entity summary card.

Call: use_widget(name="entity", data={...})

Data schema:
{
  "title": "Python",
  "subtitle": "Programming language",
  "category": "Technology",
  "image": "https://example.com/python.png",
  "description": "High-level, general-purpose programming language.",
  "facts": [
    {"label": "Creator", "value": "Guido van Rossum"},
    {"label": "First appeared", "value": "1991"}
  ],
  "links": [
    {"label": "Official Site", "url": "https://www.python.org/"}
  ]
}

Only title is required. image, subtitle, category, description, facts, and links are optional.
Only use verified http(s) URLs (or generated /api/images/... paths for image).""",
    "data_schema": {
        "title": "string",
        "subtitle": "string (optional)",
        "category": "string (optional)",
        "image": "string URL (optional)",
        "description": "string (optional)",
        "facts": [{"label": "string", "value": "string"}],
        "links": [{"label": "string", "url": "string URL"}],
    },
    "api_config": None,
    "template_html": """<div class="widget-entity">
  {{#image}}<div class="we-hero"><img src="{{image}}" alt="{{title}}" class="we-img" /></div>{{/image}}
  <div class="we-body">
    <div class="we-header">
      <div class="we-title">{{title}}</div>
      {{#category}}<span class="we-badge">{{category}}</span>{{/category}}
    </div>
    {{#subtitle}}<div class="we-subtitle">{{subtitle}}</div>{{/subtitle}}
    {{#description}}<p class="we-desc">{{description}}</p>{{/description}}
    <dl class="we-facts">
      {{#facts}}
      <div class="we-fact">
        <dt class="we-fact-label">{{label}}</dt>
        <dd class="we-fact-value">{{value}}</dd>
      </div>
      {{/facts}}
    </dl>
    <div class="we-links">
      {{#links}}<a href="{{url}}" target="_blank" rel="noopener noreferrer" class="we-link">{{label}} →</a>{{/links}}
    </div>
  </div>
</div>""",
    "template_css": """.widget-card .widget-entity {
  overflow: hidden;
  background: var(--quip-bg-raised);
  border: 1px solid var(--quip-border);
  border-radius: var(--quip-radius, 12px);
  color: var(--quip-text);
  font-family: system-ui, -apple-system, sans-serif;
}
.widget-card .we-img { width: 100%; max-height: 220px; object-fit: cover; display: block; }
.widget-card .we-body { padding: 1.25rem; }
.widget-card .we-header { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0.5rem; }
.widget-card .we-title { font-size: 1.2rem; font-weight: 700; color: var(--quip-text); }
.widget-card .we-badge {
  font-size: 0.65rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--quip-link); background: var(--quip-hover); border: 1px solid var(--quip-border);
  padding: 0.14rem 0.5rem; border-radius: 999px;
}
.widget-card .we-subtitle { font-size: 0.85rem; color: var(--quip-text-dim); margin-top: 0.2rem; }
.widget-card .we-desc { font-size: 0.86rem; color: var(--quip-text-dim); line-height: 1.5; margin: 0.65rem 0 0; }
.widget-card .we-facts { margin: 0.85rem 0 0; display: grid; gap: 0.45rem; }
.widget-card .we-fact { display: flex; justify-content: space-between; gap: 1rem; border-top: 1px solid var(--quip-border); padding-top: 0.45rem; }
.widget-card .we-fact-label { font-size: 0.78rem; color: var(--quip-text-muted); }
.widget-card .we-fact-value { font-size: 0.82rem; font-weight: 600; color: var(--quip-text); margin: 0; text-align: right; }
.widget-card .we-links { display: flex; flex-wrap: wrap; gap: 0.85rem; margin-top: 0.85rem; padding-top: 0.75rem; border-top: 1px solid var(--quip-border); }
.widget-card .we-link { font-size: 0.82rem; font-weight: 600; color: var(--quip-link); text-decoration: none; }
.widget-card .we-link:hover { text-decoration: underline; }""",
}

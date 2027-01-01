"""Skill: artifact_html — Interactive websites, landing pages, mockups, and custom HTML/CSS/JS apps"""

SKILL = {
    "id": "artifact_html",
    "name": "artifact_html",
    "description": "Interactive websites, landing pages, news mockups, web apps, and custom HTML/CSS/JS pages",
    "category": "artifact",
    "icon": None,
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """When creating websites, interactive pages, web apps, visualizations, or UI mockups, use `<artifact>` tags.

GENERAL RULES:
- Use `type="html"` for websites, landing pages, news mockups, interactive pages, dashboards, games, calculators, and custom UI prototypes.
- Use simpler specialized types when they fit better (`plot` for math graphs, `chart` for data charts, `mermaid` for diagrams, `table` for plain tables).
- Keep short explanations outside `<artifact>` tags.
- Reuse the same `identifier` when iterating on or updating an existing website/artifact.
- NEVER wrap the `<artifact>` tag in a Markdown code fence.

Format:
<artifact identifier="short-slug" type="html" title="Page Title">
<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page Title</title>
  <style>/* Complete self-contained CSS */</style>
</head>
<body>
  <!-- Complete responsive page markup -->
  <script>/* Optional inline interactive JS */</script>
</body>
</html>
</artifact>

Rules:
- Style the page in whatever theme fits the design (light editorial/newspaper, dark modern app, colorful landing page) — QUIP preserves your page's `<style>` cleanly.
- Inline all CSS and JS (avoid external CDN scripts).
- To embed images generated earlier in the chat (`[Generated image URLs: /api/images/...]`) or uploaded by the user (`[Uploaded image URLs: /api/files/...]`), use their exact path directly in `<img src="/api/images/...">` or `<img src="/api/files/...">` — QUIP automatically renders them in the right-side preview panel, in a new tab, and embeds them when downloading.
- Do NOT write standalone `.html` websites to the sandbox unless the user explicitly asks to export a file via sandbox.

USE WHEN:
- User asks for a website, landing page, news article mockup, portfolio, or HTML page
- User asks for an interactive web app, calculator, game, dashboard, or UI prototype
- Combining text, layout, images, and interactive JavaScript in one live view

DO NOT USE WHEN:
- A plain math plot, data chart, table, or Mermaid diagram fits better
- Simple text formatting (use Markdown)
""",
    "data_schema": None,
    "template_html": None,
    "template_css": None,
    "api_config": None,
}

"""Skill: web_search — Call web_search / read_url to get up-to-date facts from the internet"""

SKILL = {
    "id": "web_search",
    "name": "web_search",
    "description": "Call web_search / read_url to get up-to-date facts from the internet",
    "category": "tool",
    "icon": None,
    "type": "content",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "prompt_instructions": """You have web_search and read_url tools.

USE WHEN:
- The question asks about facts that may have changed recently.
- The user asks about a specific product, place, person, or event whose details you cannot verify from memory.
- You need concrete current numbers (prices, scores, release dates, versions).
- You are unsure whether your training data covers this topic adequately.

DO NOT USE WHEN:
- The question is trivial arithmetic, a general concept, a definition, or a creative/opinion task.
- You already know the answer with high confidence and the topic is stable.

WORKFLOW:
- Call web_search with a focused query. Read the returned snippets.
- If a specific page is clearly the best source but the snippet is too short, call read_url on its URL.
- Re-search with a different angle if the first results don't cover the question.
- Check the `status` in each result. If it is `error`, explain that retrieval failed; if it is `no_results`, say no usable sources were found. Never treat either case as evidence or invent citations.
- If the status is `partial`, use only the returned source links and disclose missing retrieval when it affects the answer.

CITATION RULES:
- Cite every claim from `web_search` or `read_url` inline using the exact `[citation_id]` returned in the tool JSON results.
- Across multiple searches or `read_url` calls, keep using each result's assigned `citation_id` (do not renumber manually).
- Do NOT write a Sources/Источники block or list source URLs at the end — Quip renders validated sources automatically.
- Only present what the search actually returned.
""",
    "data_schema": None,
    "template_html": None,
    "template_css": None,
    "api_config": None,
    "settings_schema": [
        {
            "key": "provider",
            "label": "Provider",
            "type": "select",
            "options": ["searxng", "tavily"],
            "default": "searxng",
        },
        {"key": "tavily_api_key", "label": "Tavily API key", "type": "password", "default": ""},
        {
            "key": "searxng_url",
            "label": "SearXNG URL",
            "type": "text",
            "default": "",
            "help": "Only used when provider = searxng.",
        },
        {
            "key": "image_engines",
            "label": "Image engines",
            "type": "text",
            "default": "",
            "help": "Optional comma-separated SearXNG image engines. Leave empty to use SearXNG defaults.",
        },
        {
            "key": "jina_api_key",
            "label": "Jina API key",
            "type": "password",
            "default": "",
            "help": "Optional Bearer token used when falling back to Jina Reader for JS-heavy pages.",
        },
    ],
    "default_settings": {
        "provider": "searxng",
        "tavily_api_key": "",
        "searxng_url": "",
        "image_engines": "",
        "jina_api_key": "",
    },
}

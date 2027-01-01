"""Chat-title generation — short call to a cheap model after the first turn."""

from __future__ import annotations

import json
import logging
import re

import httpx

from quip.core.config import get_setting

logger = logging.getLogger(__name__)

_IMPLICIT_CHAT_TITLES = frozenset(
    {
        "telegram chat",
        "new chat",
        "новый чат",
        "новая тема",
        "new topic",
    }
)

_FALLBACK_EMOJIS = (
    ("погод|weather|дожд|температур|снег", "🌤"),
    ("код|программ|python|javascript|api|сервер", "💻"),
    ("рецепт|еда|готов|recipe|cook", "🍽"),
    ("путеше|отпуск|город|место|travel", "🧭"),
    ("спорт|матч|футбол", "🏆"),
    ("музык|песн|music", "🎵"),
    ("работ|план|проект|задач", "📋"),
)

_TITLE_FIELD_RE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.)*)"', re.IGNORECASE)
_EMOJI_FIELD_RE = re.compile(r'"emoji"\s*:\s*"((?:[^"\\]|\\.)*)"', re.IGNORECASE)
_QUOTED_STR_RE = re.compile(r'"((?:[^"\\]|\\.)*)"')
_EMOJI_CLUSTER_RE = re.compile(
    r"(?:[\U0001F1E6-\U0001F1FF]{2}"
    r"|[\U0001F000-\U0001FAFF\u2600-\u27BF](?:\uFE0F|\U0001F3FB-\U0001F3FF)?(?:\u200D[\U0001F000-\U0001FAFF\u2600-\u27BF]\uFE0F?)*)"
)


def _has_emoji_char(value: str) -> bool:
    return any(ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF for ch in value)


def _valid_emoji(candidate: object) -> str | None:
    text = str(candidate or "").strip()
    if not text or not _has_emoji_char(text):
        return None
    match = _EMOJI_CLUSTER_RE.search(text)
    if match:
        return match.group(0)[:8]
    return text[:8]


def _decode_json_string(raw_inner: str) -> str:
    try:
        return str(json.loads(f'"{raw_inner}"'))
    except (json.JSONDecodeError, TypeError, ValueError):
        return raw_inner.replace('\\"', '"').replace("\\\\", "\\")


def fallback_chat_emoji(message: str) -> str:
    lowered = message.lower()
    for pattern, emoji in _FALLBACK_EMOJIS:
        if re.search(pattern, lowered):
            return emoji
    return "💬"


def is_implicit_chat_title(title: str | None) -> bool:
    return bool(title and title.strip().casefold() in _IMPLICIT_CHAT_TITLES)


def _clean_title(value: object, message: str) -> str:
    title = str(value or "").strip().strip("`*#")
    if len(title) >= 2 and title[0] == title[-1] and title[0] in ('"', "'"):
        title = title[1:-1].strip()
    title = re.sub(r"\s+", " ", title).strip(" .,:;!?—–-")
    if title.startswith("{") and ("}" in title or '"title"' in title.lower()):
        title = ""
    return (title or message[:50] or "Новый чат")[:200]


def _extract_json_fields(text: str) -> tuple[str | None, str | None]:
    """Extract (title, emoji) from valid or mildly malformed JSON text."""
    candidates = [text]
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace >= 0 and last_brace > first_brace:
        sliced = text[first_brace : last_brace + 1]
        if sliced != text:
            candidates.append(sliced)

    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except (json.JSONDecodeError, TypeError, ValueError):
            continue
        if isinstance(payload, dict):
            raw_title = payload.get("title")
            title = str(raw_title).strip() if isinstance(raw_title, str) and raw_title.strip() else None
            emoji = _valid_emoji(payload.get("emoji"))
            if not emoji:
                for key, val in payload.items():
                    if key != "title":
                        emoji = _valid_emoji(val)
                        if emoji:
                            break
            return title, emoji

    # Malformed JSON recovery (e.g. `{ "title": "Изучение ключей", "🀄" }`).
    title_match = _TITLE_FIELD_RE.search(text)
    extracted_title = _decode_json_string(title_match.group(1)).strip() if title_match else None

    extracted_emoji = None
    emoji_match = _EMOJI_FIELD_RE.search(text)
    if emoji_match:
        extracted_emoji = _valid_emoji(_decode_json_string(emoji_match.group(1)))

    if not extracted_emoji:
        remainder = text
        if title_match:
            remainder = text[: title_match.start()] + text[title_match.end() :]
        for quoted in _QUOTED_STR_RE.findall(remainder):
            extracted_emoji = _valid_emoji(_decode_json_string(quoted))
            if extracted_emoji:
                break
        if not extracted_emoji:
            extracted_emoji = _valid_emoji(remainder)

    return extracted_title, extracted_emoji


def repair_broken_json_title(raw_title: str | None) -> tuple[str, str | None] | None:
    """Repair a persisted chat title that looks like a broken `{"title": ...}` JSON object."""
    if not raw_title:
        return None
    stripped = raw_title.strip()
    if not stripped.startswith("{") or not _TITLE_FIELD_RE.search(stripped):
        return None
    extracted_title, extracted_emoji = _extract_json_fields(stripped)
    if not extracted_title:
        return None
    cleaned = _clean_title(extracted_title, "")
    if not cleaned or cleaned == "Новый чат":
        return None
    return cleaned, extracted_emoji


def _parse_identity(raw: str, message: str) -> tuple[str, str]:
    cleaned = raw.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    emoji = fallback_chat_emoji(message)
    looks_like_json = cleaned.startswith("{") or ("{" in cleaned and "}" in cleaned)
    if looks_like_json:
        extracted_title, extracted_emoji = _extract_json_fields(cleaned)
        if extracted_emoji:
            emoji = extracted_emoji
        if extracted_title:
            return _clean_title(extracted_title, message), emoji
        return _clean_title("", message), emoji

    return _clean_title(cleaned, message), emoji


async def generate_chat_identity(message: str, model: str, api_key: str) -> tuple[str, str] | None:
    """Generate a short title and one emoji; return None only on provider failure."""
    prompt = (
        "Return ONLY strict JSON with exactly two fields: "
        '{"title":"3-5 word title in the same language","emoji":"one emoji"}. '
        "Choose one specific emoji that matches the topic. Do not use generic "
        "speech bubbles or smileys unless the topic is genuinely general. "
        "No markdown, no explanation, no quotes around the whole JSON.\n\n"
        f"Conversation opening message:\n{message[:300]}"
    )
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            if model.startswith("ollama/"):
                ollama_base = get_setting("ollama_url", "http://localhost:11434")
                payload = {
                    "model": model.removeprefix("ollama/"),
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                }
                r = await client.post(f"{ollama_base}/api/chat", json=payload)
                if r.status_code in (400, 422):
                    payload.pop("format", None)
                    r = await client.post(f"{ollama_base}/api/chat", json=payload)
                if r.is_success:
                    raw = r.json()["message"]["content"]
                    return _parse_identity(raw, message)
            else:
                headers = {"Authorization": f"Bearer {api_key}"}
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                }
                r = await client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)
                if r.status_code in (400, 422):
                    payload.pop("response_format", None)
                    r = await client.post(
                        "https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload
                    )
                if r.is_success:
                    raw = r.json()["choices"][0]["message"]["content"]
                    return _parse_identity(raw, message)
    except Exception:
        logger.exception("Chat identity generation failed")
    return None


async def generate_title(message: str, model: str, api_key: str) -> str | None:
    """Generate a short chat title using a cheap model. Returns None on failure."""
    identity = await generate_chat_identity(message, model, api_key)
    return identity[0] if identity else None

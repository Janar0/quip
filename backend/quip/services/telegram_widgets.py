"""Readable Telegram fallbacks for QUIP's WebUI-only HTML widgets."""

from __future__ import annotations

import json
from typing import Any

_WIDGET_LABELS = {
    "weather": "Погода",
    "sports": "Спорт",
    "poll": "Опрос",
    "places": "Место",
    "converter": "Конвертация",
    "recipe": "Рецепт",
    "entity": "Карточка",
    "comparison": "Сравнение",
    "finance": "Финансы",
    "timeline": "Хронология",
    "checklist": "Чек-лист",
    "custom": "Интерактивный виджет",
}
_WIDGET_ICONS = {
    "weather": "🌤",
    "sports": "🏆",
    "poll": "📊",
    "places": "📍",
    "converter": "🔄",
    "recipe": "🍽",
    "entity": "ℹ️",
    "comparison": "⚖️",
    "finance": "📈",
    "timeline": "🗓",
    "checklist": "☑️",
    "custom": "🧩",
}
_TIMELINE_MARKERS = {
    "done": "✅",
    "active": "▶️",
    "upcoming": "○",
}
_PRIORITY_LABELS = {
    "high": "высокий",
    "medium": "средний",
    "low": "низкий",
}


def _safe_http_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if url.startswith(("http://", "https://")):
        return url
    return None


def _value(value: Any) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "да" if value else "нет"
    return str(value)


def widget_to_markdown(name: str, data: dict[str, Any]) -> str:
    """Turn a widget result into a compact, readable Telegram message.

    Telegram cannot execute the WebUI widget's sandboxed HTML/JavaScript. The
    data itself is still useful, so every widget gets a native-text fallback.
    Unknown/admin-created widgets use a conservative JSON representation.
    """
    title = _WIDGET_LABELS.get(name, name.replace("_", " ").title())
    lines = [f"{_WIDGET_ICONS.get(name, '🧩')} **{title}**"]

    if data.get("error"):
        return f"{lines[0]}\n\n{data['error']}"

    if name == "weather":
        city = _value(data.get("city"))
        lines.append(f"**{city}** — {_value(data.get('condition'))} {_value(data.get('icon_emoji'))}")
        lines.extend(
            [
                f"Температура: **{_value(data.get('temp'))}°C** (ощущается как {_value(data.get('feels_like'))}°C)",
                f"Влажность: {_value(data.get('humidity'))}% · ветер: {_value(data.get('wind_speed'))} м/с {_value(data.get('wind_dir'))}",
                f"Давление: {_value(data.get('pressure'))} мм рт. ст.",
            ]
        )
        forecast = data.get("forecast") or []
        if forecast:
            lines.append("\n**Прогноз:**")
            lines.extend(
                f"• {_value(item.get('day'))} {_value(item.get('icon_emoji'))}: {_value(item.get('temp_min'))}…{_value(item.get('temp_max'))}°C — {_value(item.get('condition'))}"
                for item in forecast
                if isinstance(item, dict)
            )
        return "\n".join(lines)

    if name == "sports":
        if data.get("league"):
            lines.append(f"**{data['league']}**")
        if data.get("home") and data.get("away"):
            home, away = data["home"], data["away"]
            lines.append(
                f"{_value(home.get('name'))} **{_value(home.get('score'))} — {_value(away.get('score'))}** {_value(away.get('name'))}"
            )
            if data.get("status"):
                lines.append(f"Статус: {_value(data['status'])}")
            lines.extend(f"• {_value(event)}" for event in data.get("events") or [])
        for team in data.get("teams") or []:
            if isinstance(team, dict):
                lines.append(
                    f"{_value(team.get('pos'))}. **{_value(team.get('name'))}** — {_value(team.get('points'))} очк. ({_value(team.get('played'))} игр.)"
                )
        return "\n".join(lines)

    if name == "poll":
        if data.get("question"):
            lines.append(f"**{data['question']}**")
        for option in data.get("options") or []:
            if isinstance(option, dict):
                detail = f" — {option['description']}" if option.get("description") else ""
                lines.append(f"• **{_value(option.get('label'))}**: {_value(option.get('percent'))}%{detail}")
        if data.get("total_votes") is not None:
            lines.append(f"Всего голосов: {_value(data.get('total_votes'))}")
        return "\n".join(lines)

    if name == "places":
        if data.get("name"):
            lines.append(f"**{data['name']}**")
        for label, key in (
            ("Адрес", "address"),
            ("Категория", "category"),
            ("Рейтинг", "rating"),
            ("Часы", "hours"),
            ("Телефон", "phone"),
        ):
            if data.get(key):
                lines.append(f"{label}: {_value(data[key])}")
        if data.get("description"):
            lines.append(str(data["description"]))
        if data.get("website"):
            lines.append(f"[Сайт]({data['website']})")
        if data.get("lat") is not None and data.get("lon") is not None:
            url = f"https://www.openstreetmap.org/?mlat={data['lat']}&mlon={data['lon']}#map=16/{data['lat']}/{data['lon']}"
            lines.append(f"[Открыть на карте]({url})")
        return "\n".join(lines)

    if name == "converter":
        lines.append(
            f"**{_value(data.get('from_value'))} {_value(data.get('from_unit'))}** → **{_value(data.get('to_value'))} {_value(data.get('to_unit'))}**"
        )
        if data.get("from_label") or data.get("to_label"):
            lines.append(f"{_value(data.get('from_label'))} → {_value(data.get('to_label'))}")
        if data.get("formula"):
            lines.append(f"Формула: `{data['formula']}`")
        return "\n".join(lines)

    if name == "recipe":
        if data.get("title"):
            lines.append(f"**{data['title']}**")
        if data.get("description"):
            lines.append(str(data["description"]))
        meta = [f"порций: {data['servings']}" for _ in [0] if data.get("servings")]
        meta.extend(f"время: {data['cook_time']}" for _ in [0] if data.get("cook_time"))
        if meta:
            lines.append(" · ".join(meta))
        ingredients = data.get("ingredients") or []
        if ingredients:
            lines.append("\n**Ингредиенты:**")
            lines.extend(
                f"• {_value(item.get('amount'))} {_value(item.get('unit'))} — {_value(item.get('name'))}"
                for item in ingredients
                if isinstance(item, dict)
            )
        steps = data.get("steps") or []
        if steps:
            lines.append("\n**Шаги:**")
            lines.extend(f"{index}. {_value(step)}" for index, step in enumerate(steps, 1))
        if data.get("notes"):
            lines.append(f"\n**Заметки:**\n{data['notes']}")
        return "\n".join(lines)

    if name == "custom":
        custom_title = str(data.get("title") or "").strip()[:120]
        header = f"🧩 **{custom_title}**" if custom_title else lines[0]
        return f"{header}\n_Интерактивный виджет — откройте в веб-версии QUIP_"

    if name == "entity":
        if data.get("title"):
            lines.append(f"**{data['title']}**")
        meta = [str(data[k]).strip() for k in ("subtitle", "category") if data.get(k)]
        if meta:
            lines.append(" · ".join(meta))
        if data.get("description"):
            lines.append(str(data["description"]))
        facts = [f for f in data.get("facts") or [] if isinstance(f, dict)]
        if facts:
            lines.append("")
            lines.extend(f"• **{_value(f.get('label'))}:** {_value(f.get('value'))}" for f in facts)
        links = [lnk for lnk in data.get("links") or [] if isinstance(lnk, dict)]
        safe_links = []
        for lnk in links:
            url = _safe_http_url(lnk.get("url"))
            if url:
                safe_links.append(f"[{_value(lnk.get('label'))}]({url})")
        if safe_links:
            lines.append(" · ".join(safe_links))
        return "\n".join(lines)

    if name == "comparison":
        if data.get("title"):
            lines.append(f"**{data['title']}**")
        if data.get("subtitle"):
            lines.append(str(data["subtitle"]))
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            header_parts = [f"**{_value(item.get('name'))}**"]
            if item.get("badge"):
                header_parts.append(f"({item['badge']})")
            meta = [str(item[k]) for k in ("price", "score") if item.get(k) not in (None, "")]
            if meta:
                header_parts.append("— " + " · ".join(meta))
            lines.append("\n" + " ".join(header_parts))
            if item.get("subtitle"):
                lines.append(str(item["subtitle"]))
            for spec in item.get("specs") or []:
                if isinstance(spec, dict):
                    lines.append(f"• {_value(spec.get('label'))}: {_value(spec.get('value'))}")
            for pro in item.get("pros") or []:
                if pro not in (None, ""):
                    lines.append(f"+ {pro}")
            for con in item.get("cons") or []:
                if con not in (None, ""):
                    lines.append(f"- {con}")
        if data.get("verdict"):
            lines.append(f"\n**Вывод:** {data['verdict']}")
        return "\n".join(lines)

    if name == "finance":
        symbol = data.get("symbol")
        asset_name = data.get("name")
        if symbol and asset_name:
            lines.append(f"**{symbol}** — {asset_name}")
        elif symbol or asset_name:
            lines.append(f"**{symbol or asset_name}**")
        price_str = _value(data.get("price"))
        currency = str(data.get("currency") or "").strip()
        price_line = f"**{price_str} {currency}**".strip() if currency else f"**{price_str}**"
        direction = str(data.get("direction") or "").strip().lower()
        arrow = "▲" if direction == "up" else "▼" if direction == "down" else "•"
        delta_parts = [str(data[k]).strip() for k in ("change", "change_percent") if data.get(k) not in (None, "")]
        if delta_parts:
            price_line += f" {arrow} {' '.join(delta_parts)}"
        if data.get("period"):
            price_line += f" ({data['period']})"
        lines.append(price_line)
        metrics = [m for m in data.get("metrics") or [] if isinstance(m, dict)]
        if metrics:
            lines.extend(f"• **{_value(m.get('label'))}:** {_value(m.get('value'))}" for m in metrics)
        if data.get("updated_at"):
            lines.append(f"_Обновлено: {data['updated_at']}_")
        return "\n".join(lines)

    if name == "timeline":
        if data.get("title"):
            lines.append(f"**{data['title']}**")
        if data.get("subtitle"):
            lines.append(str(data["subtitle"]))
        for event in data.get("events") or []:
            if not isinstance(event, dict):
                continue
            status = str(event.get("status") or "").strip().lower()
            marker = _TIMELINE_MARKERS.get(status, "•")
            entry = f"{marker} **{_value(event.get('date'))}** — **{_value(event.get('title'))}**"
            if event.get("description"):
                entry += f"\n  {event['description']}"
            lines.append(entry)
        return "\n".join(lines)

    if name == "checklist":
        if data.get("title"):
            lines.append(f"**{data['title']}**")
        if data.get("description"):
            lines.append(str(data["description"]))
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            box = "☑" if item.get("checked") else "☐"
            priority_raw = str(item.get("priority") or "").strip().lower()
            priority = _PRIORITY_LABELS.get(priority_raw, "")
            suffix = f" _({priority})_" if priority else ""
            entry = f"{box} {_value(item.get('label'))}{suffix}"
            if item.get("detail"):
                entry += f" — {item['detail']}"
            lines.append(entry)
        return "\n".join(lines)

    visible = {key: value for key, value in data.items() if key not in {"widget", "template"}}
    return f"{lines[0]}\n```json\n{json.dumps(visible, ensure_ascii=False, indent=2, default=str)}\n```"

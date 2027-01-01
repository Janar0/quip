"""Skill: weather — Get current weather and forecast for any location. Use when user asks about weat"""

from datetime import datetime

import httpx

from quip.core.config import get_setting

_COMPASS_8 = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

_WMO_CODES: dict[int, tuple[str, str]] = {
    0: ("Clear sky", "☀️"),
    1: ("Mainly clear", "🌤️"),
    2: ("Partly cloudy", "⛅"),
    3: ("Overcast", "☁️"),
    45: ("Fog", "🌫️"),
    48: ("Depositing rime fog", "🌫️"),
    51: ("Light drizzle", "🌦️"),
    53: ("Moderate drizzle", "🌦️"),
    55: ("Dense drizzle", "🌧️"),
    56: ("Light freezing drizzle", "🌧️"),
    57: ("Dense freezing drizzle", "🌧️"),
    61: ("Slight rain", "🌦️"),
    63: ("Moderate rain", "🌧️"),
    65: ("Heavy rain", "🌧️"),
    66: ("Light freezing rain", "🌧️"),
    67: ("Heavy freezing rain", "🌧️"),
    71: ("Slight snow", "🌨️"),
    73: ("Moderate snow", "❄️"),
    75: ("Heavy snow", "❄️"),
    77: ("Snow grains", "🌨️"),
    80: ("Slight rain showers", "🌦️"),
    81: ("Moderate rain showers", "🌧️"),
    82: ("Violent rain showers", "⛈️"),
    85: ("Slight snow showers", "🌨️"),
    86: ("Heavy snow showers", "❄️"),
    95: ("Thunderstorm", "⛈️"),
    96: ("Thunderstorm with slight hail", "⛈️"),
    99: ("Thunderstorm with heavy hail", "⛈️"),
}


def _wmo_description(code) -> tuple[str, str]:
    try:
        return _WMO_CODES.get(int(code), ("Unknown", "\U0001f324"))
    except (TypeError, ValueError):
        return ("Unknown", "\U0001f324")


def _deg_to_compass(deg) -> str:
    if deg is None:
        return ""
    try:
        return _COMPASS_8[round(float(deg) / 45.0) % 8]
    except (TypeError, ValueError):
        return ""


async def _fetch_open_meteo(lat, lon, city_fallback: str) -> dict:
    """Fetch current weather + 5-day forecast from Open-Meteo (free, no API key)."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "wind_speed_10m,wind_direction_10m,surface_pressure,weather_code"
                ),
                "daily": "temperature_2m_max,temperature_2m_min,weather_code",
                "wind_speed_unit": "ms",
                "forecast_days": 5,
                "timezone": "auto",
            },
        )
        resp.raise_for_status()
        payload = resp.json()

    current = payload.get("current") or {}
    daily = payload.get("daily") or {}

    temp = current.get("temperature_2m")
    feels_like = current.get("apparent_temperature")
    humidity = current.get("relative_humidity_2m")
    wind_speed = current.get("wind_speed_10m")
    wind_dir = _deg_to_compass(current.get("wind_direction_10m"))
    pressure_hpa = current.get("surface_pressure")
    pressure = round(float(pressure_hpa) * 0.75006) if pressure_hpa is not None else "—"
    condition, icon_emoji = _wmo_description(current.get("weather_code"))

    times = daily.get("time") or []
    maxes = daily.get("temperature_2m_max") or []
    mins = daily.get("temperature_2m_min") or []
    codes = daily.get("weather_code") or []

    forecast = []
    for idx, date_str in enumerate(times[:5]):
        temp_max = maxes[idx] if idx < len(maxes) else None
        temp_min = mins[idx] if idx < len(mins) else None
        day_code = codes[idx] if idx < len(codes) else None
        day_condition, day_emoji = _wmo_description(day_code)

        day_name = ""
        if date_str:
            try:
                dt = datetime.fromisoformat(str(date_str).replace("Z", "+00:00"))
                day_name = dt.strftime("%a")
            except Exception:
                day_name = str(date_str)[:3]

        forecast.append(
            {
                "day": day_name,
                "temp_max": round(temp_max) if temp_max is not None else "—",
                "temp_min": round(temp_min) if temp_min is not None else "—",
                "condition": day_condition,
                "icon_emoji": day_emoji,
            }
        )

    return {
        "city": city_fallback or f"{lat}, {lon}",
        "temp": round(temp) if temp is not None else "—",
        "feels_like": round(feels_like) if feels_like is not None else "—",
        "humidity": humidity,
        "wind_speed": wind_speed,
        "wind_dir": wind_dir,
        "pressure": pressure,
        "condition": condition,
        "icon_emoji": icon_emoji,
        "forecast": forecast,
        "has_forecast": bool(forecast),
    }


async def _fetch_gismeteo(lat, lon, city_fallback: str, api_key: str) -> dict:
    """Fetch current weather + forecast from Gismeteo."""
    headers = {"X-Gismeteo-Token": api_key}

    async with httpx.AsyncClient(timeout=10) as client:
        r1 = await client.get(
            "https://api.gismeteo.net/v3/weather/current/",
            params={"latitude": lat, "longitude": lon},
            headers=headers,
        )
        r1.raise_for_status()
        current_raw = r1.json()

        r2 = await client.get(
            "https://api.gismeteo.net/v3/weather/forecast/h24/",
            params={"latitude": lat, "longitude": lon},
            headers=headers,
        )
        r2.raise_for_status()
        forecast_raw = r2.json()

    current = current_raw.get("data", {})
    forecast_list = forecast_raw.get("data", [])

    city = (current.get("city") or {}).get("name") or city_fallback
    temp = (current.get("temperature") or {}).get("air", {}).get("C")
    feels_like = (current.get("temperature") or {}).get("comfort", {}).get("C")
    humidity = (current.get("humidity") or {}).get("percent")
    wind_speed = (current.get("wind") or {}).get("speed", {}).get("m_s")
    wind_dir = (current.get("wind") or {}).get("direction", {}).get("scale_8", "")
    pressure = (current.get("pressure") or {}).get("mm_hg_atm")
    condition = (current.get("description") or {}).get("full", "")
    icon_emoji = (current.get("icon") or {}).get("emoji", "\U0001f324")

    forecast = []
    for item in forecast_list[:5]:
        temp_max = (item.get("temperature") or {}).get("air", {}).get("max", {}).get("C")
        temp_min = (item.get("temperature") or {}).get("air", {}).get("min", {}).get("C")
        day_condition = (item.get("description") or {}).get("full", "")
        day_emoji = (item.get("icon") or {}).get("emoji", "\U0001f324")
        date_str = (item.get("date") or {}).get("local", "")

        day_name = ""
        if date_str:
            try:
                dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
                day_name = dt.strftime("%a")
            except Exception:
                day_name = date_str[:3]

        forecast.append(
            {
                "day": day_name,
                "temp_max": round(temp_max) if temp_max is not None else "—",
                "temp_min": round(temp_min) if temp_min is not None else "—",
                "condition": day_condition,
                "icon_emoji": day_emoji,
            }
        )

    return {
        "city": city,
        "temp": round(temp) if temp is not None else "—",
        "feels_like": round(feels_like) if feels_like is not None else "—",
        "humidity": humidity,
        "wind_speed": wind_speed,
        "wind_dir": wind_dir,
        "pressure": pressure,
        "condition": condition,
        "icon_emoji": icon_emoji,
        "forecast": forecast,
        "has_forecast": bool(forecast),
    }


async def _geocode_city(city: str) -> tuple[float, float, str] | None:
    """Resolve a city name to (lat, lon, localized_name) via Open-Meteo's free geocoding API."""
    query = city.strip()
    if not query:
        return None
    has_cyrillic = any("\u0400" <= ch <= "\u04ff" for ch in query)
    lang = "ru" if has_cyrillic else "en"
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            resp = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": query, "count": 1, "language": lang, "format": "json"},
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
    except Exception:
        return None
    if not results or not isinstance(results[0], dict):
        return None
    first = results[0]
    lat = first.get("latitude")
    lon = first.get("longitude")
    if lat is None or lon is None:
        return None
    resolved_name = str(first.get("name") or query).strip() or query
    return float(lat), float(lon), resolved_name


async def _fetch_weather(params: dict) -> dict:
    """Fetch current weather + forecast via Open-Meteo (default) or Gismeteo (when key configured)."""
    from quip.services.skill_store import get_skill_setting

    if not isinstance(params, dict):
        unwrapped = {}
    elif "params" in params and isinstance(params["params"], dict):
        unwrapped = params["params"]
    elif "data" in params and isinstance(params["data"], dict) and not params.get("params"):
        unwrapped = params["data"]
    else:
        unwrapped = params

    lat = unwrapped.get("lat") if unwrapped.get("lat") is not None else unwrapped.get("latitude")
    lon = unwrapped.get("lon") if unwrapped.get("lon") is not None else unwrapped.get("longitude")
    city_fallback = str(unwrapped.get("city") or unwrapped.get("location") or unwrapped.get("q") or "").strip()

    if (lat is None or lon is None) and city_fallback:
        geocoded = await _geocode_city(city_fallback)
        if geocoded is None:
            return {"error": f"Could not find coordinates for city: {city_fallback}"}
        lat, lon, resolved_name = geocoded
        city_fallback = resolved_name or city_fallback

    if lat is None or lon is None:
        return {"error": "city or lat and lon are required for the weather widget"}

    api_key = get_skill_setting("weather", "gismeteo_api_key", "") or get_setting("gismeteo_api_key", "")
    if api_key:
        return await _fetch_gismeteo(lat, lon, city_fallback, api_key)
    return await _fetch_open_meteo(lat, lon, city_fallback)


async def _handler(payload: dict) -> dict:
    return await _fetch_weather(payload)


SKILL = {
    "id": "weather",
    "name": "Weather",
    "description": 'Get current weather and 5-day forecast for any city. Call use_widget(name="weather", params={"city": "Moscow"}) directly.',
    "category": "widget",
    "icon": "M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32l1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41M12 6a6 6 0 100 12 6 6 0 000-12z",
    "type": "api",
    "enabled": True,
    "is_builtin": True,
    "is_internal": False,
    "handler": _handler,
    "prompt_instructions": """Widget: weather — show current weather + forecast (Open-Meteo by default, or Gismeteo when configured).

Call: use_widget(name="weather", params={"city": "Москва"})
- city: city name (geocoded automatically when lat/lon are omitted). Always include `city` so the card displays the name instead of coordinates.
- lat/lon: optional geographic coordinates if you already know them.

The widget renders a card with current conditions + 5-day forecast.
After the widget, briefly summarize the weather in 1-2 sentences.""",
    "data_schema": {
        "city": "string — city name",
        "temp": "number — current temperature °C",
        "feels_like": "number — feels-like temperature °C",
        "humidity": "number — humidity %",
        "wind_speed": "number — wind speed m/s",
        "wind_dir": "string — wind direction (N/NE/E/SE/S/SW/W/NW)",
        "pressure": "number — pressure mmHg",
        "condition": "string — weather condition text",
        "icon_emoji": "string — weather emoji",
        "forecast": [
            {"day": "string", "temp_max": "number", "temp_min": "number", "condition": "string", "icon_emoji": "string"}
        ],
    },
    "api_config": {
        "url": "https://api.open-meteo.com/v1/forecast",
        "method": "GET",
        "_note": "Handled by weather._handler() — uses Open-Meteo by default, Gismeteo when gismeteo_api_key is configured.",
    },
    "template_html": """<div class="widget-weather">
  <div class="ww-header">
    <div class="ww-city">{{city}}</div>
    <div class="ww-condition">{{condition}}</div>
  </div>
  <div class="ww-current">
    <div class="ww-icon">{{icon_emoji}}</div>
    <div class="ww-temp">{{temp}}°C</div>
    <div class="ww-details">
      <div class="ww-detail-row"><span class="ww-label">Feels like</span> <span class="ww-val">{{feels_like}}°</span></div>
      <div class="ww-detail-row"><span class="ww-label">Humidity</span> <span class="ww-val">{{humidity}}%</span></div>
      <div class="ww-detail-row"><span class="ww-label">Wind</span> <span class="ww-val">{{wind_speed}} m/s {{wind_dir}}</span></div>
      <div class="ww-detail-row"><span class="ww-label">Pressure</span> <span class="ww-val">{{pressure}} mmHg</span></div>
    </div>
  </div>
  {{#has_forecast}}
  <div class="ww-forecast">
    {{#forecast}}
    <div class="ww-day">
      <div class="ww-day-name">{{day}}</div>
      <div class="ww-day-icon">{{icon_emoji}}</div>
      <div class="ww-day-temp">{{temp_max}}°</div>
      <div class="ww-day-min">{{temp_min}}°</div>
    </div>
    {{/forecast}}
  </div>
  {{/has_forecast}}
</div>""",
    "template_css": """.widget-card .widget-weather {
  padding: 1.5rem;
  font-family: system-ui, -apple-system, sans-serif;
  background: var(--quip-glass-bg, rgba(22,22,26,0.42));
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid var(--quip-glass-border, rgba(255,255,255,0.07));
  border-radius: var(--quip-radius, 12px);
}
.widget-card .ww-header {
  margin-bottom: 1rem;
  display: flex;
  align-items: baseline;
  gap: 0.6rem;
  flex-wrap: wrap;
}
.widget-card .ww-city {
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--quip-text, #f5f5f5);
}
.widget-card .ww-condition {
  font-size: 0.85rem;
  color: var(--quip-text-dim, #a3a3a3);
  text-transform: lowercase;
}
.widget-card .ww-current {
  display: flex;
  align-items: center;
  gap: 1.25rem;
  margin-bottom: 1rem;
  padding: 1rem;
  background: var(--quip-glass-highlight, rgba(255,255,255,0.08));
  border-radius: 10px;
}
.widget-card .ww-icon { font-size: 3.2rem; line-height: 1; }
.widget-card .ww-temp {
  font-size: 2.75rem;
  font-weight: 800;
  color: var(--quip-text, #f5f5f5);
  line-height: 1;
  letter-spacing: -0.02em;
}
.widget-card .ww-details {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  flex: 1;
}
.widget-card .ww-detail-row {
  display: flex;
  justify-content: space-between;
  font-size: 0.8rem;
  gap: 1rem;
}
.widget-card .ww-label { color: var(--quip-text-muted, #6b6b74); }
.widget-card .ww-val { color: var(--quip-text-dim, #a3a3a3); font-weight: 500; }
.widget-card .ww-forecast {
  display: flex;
  gap: 0;
  border-top: 1px solid var(--quip-glass-border-strong, rgba(255,255,255,0.12));
  padding-top: 0.75rem;
}
.widget-card .ww-day {
  flex: 1;
  text-align: center;
  padding: 0.6rem 0.25rem;
  border-radius: 8px;
  transition: background 0.15s;
}
.widget-card .ww-day:hover { background: var(--quip-glass-highlight, rgba(255,255,255,0.08)); }
.widget-card .ww-day-name {
  font-size: 0.75rem;
  color: var(--quip-text-muted, #6b6b74);
  margin-bottom: 0.3rem;
  font-weight: 500;
}
.widget-card .ww-day-icon { font-size: 1.5rem; line-height: 1; margin-bottom: 0.2rem; }
.widget-card .ww-day-temp { font-size: 0.95rem; font-weight: 700; color: var(--quip-text, #f5f5f5); }
.widget-card .ww-day-min { font-size: 0.75rem; color: var(--quip-text-muted, #6b6b74); }""",
    "settings_schema": [
        {
            "key": "gismeteo_api_key",
            "label": "Gismeteo API key",
            "type": "password",
            "default": "",
            "help": "Optional. Leave empty to use Open-Meteo (free, no key required). Get a Gismeteo key at https://gismeteo.ru/api/.",
        },
    ],
    "default_settings": {"gismeteo_api_key": ""},
}

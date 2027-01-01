"""Public models endpoint — returns available models for the model selector.

Models are cached server-side (5 min for OpenRouter, 30s for Ollama)
to avoid hitting external APIs on every page load.

Responses are ETag-tagged with a short SHA-256 digest of the payload so the
client can send `If-None-Match: <etag>` and get a 16-byte 304 when nothing
changed — cheap re-validation on every page load without resending the list.
"""

import hashlib
import json
import time

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse

from quip.core.config import get_bool_setting, get_setting
from quip.models.user import User
from quip.providers.ollama import list_models as ollama_list_models
from quip.providers.openrouter import list_models as or_list_models
from quip.services.permissions import get_current_user

router = APIRouter(prefix="/api/models", tags=["models"])

# Simple in-memory cache
_cache: dict[str, tuple[float, list]] = {}
OPENROUTER_TTL = 300  # 5 minutes
OLLAMA_TTL = 30  # 30 seconds


def _model_supports_tools(model_raw: dict) -> bool:
    """Derive tool/function-calling support from OpenRouter metadata.

    Prefer the authoritative ``supported_parameters`` list — OpenRouter
    advertises ``"tools"`` there for models that support function calling.
    When the field is absent we assume support: a false negative silently
    strips ALL tools from the request (StreamOrchestrator._build_tools returns
    [] when supports_tools is False), which is worse than occasionally sending
    tools to a model that ignores them.
    """
    supported = model_raw.get("supported_parameters")
    if isinstance(supported, list):
        return "tools" in supported
    return True


def _get_cached(key: str, ttl: float) -> list | None:
    if key in _cache:
        ts, data = _cache[key]
        if time.time() - ts < ttl:
            return data
    return None


def _set_cached(key: str, data: list) -> None:
    _cache[key] = (time.time(), data)


def invalidate_openrouter_models_cache() -> None:
    """Force the next model-list request to load the current OpenRouter catalog."""
    _cache.pop("openrouter", None)


def get_cached_models() -> list[dict]:
    """Return all currently cached models (from both OpenRouter and Ollama).

    Used by the completion service to validate model IDs and check capabilities
    before sending requests. Falls back to an empty list if nothing is cached.
    """
    models: list[dict] = []
    or_models = _get_cached("openrouter", OPENROUTER_TTL)
    if or_models:
        models.extend(or_models)

    from quip.core.config import get_setting as _gs

    ollama_url = _gs("ollama_url", "http://localhost:11434")
    ollama_models = _get_cached(f"ollama:{ollama_url}", OLLAMA_TTL)
    if ollama_models:
        models.extend(ollama_models)

    return models


def get_cached_model(model_id: str) -> dict | None:
    """Look up a single model by ID from the cache."""
    for m in get_cached_models():
        if m.get("id") == model_id:
            return m
    return None


def get_default_model() -> dict | None:
    """Return the configured default model, falling back to the first cached model."""
    configured = get_setting("default_model", "").strip()
    if configured:
        cached = get_cached_model(configured)
        if cached:
            return cached
        return {
            "id": configured,
            "name": configured,
            "context_length": 0,
            "supports_tools": True,
        }
    models = get_cached_models()
    return models[0] if models else None


@router.get("")
async def get_available_models(
    user: User = Depends(get_current_user),
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
):
    models = []

    # OpenRouter models (cached 5 min)
    key = get_setting("openrouter_api_key")
    if key:
        cached = _get_cached("openrouter", OPENROUTER_TTL)
        if cached is not None:
            models.extend(cached)
        else:
            raw = await or_list_models(key)
            or_models = []
            for m in raw:
                pricing = m.get("pricing", {})
                or_models.append(
                    {
                        "id": m.get("id", ""),
                        "name": m.get("name", ""),
                        "context_length": m.get("context_length", 0),
                        "max_completion_tokens": int((m.get("top_provider") or {}).get("max_completion_tokens") or 0),
                        "pricing": {
                            "prompt": pricing.get("prompt", "0"),
                            "completion": pricing.get("completion", "0"),
                        },
                        "provider": "openrouter",
                        "supports_tools": _model_supports_tools(m),
                    }
                )
            if or_models:
                _set_cached("openrouter", or_models)
            else:
                # A temporary provider outage must not erase the last known list
                # or poison the cache with an empty result for five minutes.
                or_models = _cache.get("openrouter", (0, []))[1]
            models.extend(or_models)

    # Ollama models (cached 30s)
    ollama_url = get_setting("ollama_url", "http://localhost:11434")
    cached = _get_cached(f"ollama:{ollama_url}", OLLAMA_TTL)
    if cached is not None:
        models.extend(cached)
    else:
        ollama_models = await ollama_list_models(ollama_url)
        _set_cached(f"ollama:{ollama_url}", ollama_models)
        models.extend(ollama_models)

    # Apply model whitelist filter
    whitelist_raw = get_setting("model_whitelist", "")
    if whitelist_raw:
        try:
            whitelist = json.loads(whitelist_raw)
            if whitelist:
                whitelist_set = set(whitelist)
                models = [m for m in models if m["id"] in whitelist_set]
        except json.JSONDecodeError:
            pass

    # Apply model aliases (display_name override)
    aliases: dict[str, str] = {}
    aliases_raw = get_setting("model_aliases", "")
    if aliases_raw:
        try:
            aliases = json.loads(aliases_raw)
        except json.JSONDecodeError:
            pass
    if aliases:
        models = [{**m, "display_name": aliases[m["id"]]} if m["id"] in aliases else m for m in models]

    payload = {"models": models, "default_model": get_setting("default_model") or None}
    etag = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]

    # Client sent a matching ETag — nothing changed, return 304 (empty body).
    if if_none_match and if_none_match.strip('"') == etag:
        return Response(status_code=304, headers={"ETag": f'"{etag}"'})

    return JSONResponse(
        content=payload,
        headers={"ETag": f'"{etag}"', "Cache-Control": "private, must-revalidate"},
    )


@router.get("/features")
async def get_features(user: User = Depends(get_current_user)):
    """Return feature flags visible to all authenticated users."""
    from quip.core.config import get_setting as _get_setting
    from quip.routers.roki import roki_enabled
    from quip.services.oidc import oidc_config
    from quip.services.voice.session import get_qwen_realtime_config

    research_enabled = (
        get_bool_setting("research_enabled", False)
        and _get_setting("research_runner_mode", "disabled").strip().lower() == "single_process"
    )
    return {
        "search_enabled": get_bool_setting("search_enabled", False),
        "research_enabled": research_enabled,
        "tool_gating_enabled": get_bool_setting("tool_gating_enabled", False),
        "voice_enabled": bool(get_qwen_realtime_config()),
        "roki_enabled": roki_enabled(),
        "rakazo_url": oidc.rakazo_url if (oidc := oidc_config()) else "",
    }

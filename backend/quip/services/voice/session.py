"""Server-only Qwen realtime configuration and WebRTC SDP exchange."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from quip.core.config import get_bool_setting, get_setting
from quip.models.voice import VoiceCall

DEFAULT_QWEN_REALTIME_ENDPOINT = "https://maas.qwencloudapi.com/api/v1/webrtc/realtime"
DEFAULT_QWEN_REALTIME_MODEL = "qwen-audio-3.1-realtime-plus"


class VoiceProviderError(Exception):
    """Sanitized provider signaling error; never carries provider response text."""


@dataclass(frozen=True)
class QwenRealtimeConfig:
    endpoint: str
    api_key: str
    model: str


def get_qwen_realtime_config() -> QwenRealtimeConfig | None:
    if not get_bool_setting("qwen_voice_enabled", False):
        return None

    endpoint = get_setting("qwen_realtime_endpoint").strip() or DEFAULT_QWEN_REALTIME_ENDPOINT
    api_key = get_setting("qwen_realtime_api_key").strip()
    model = get_setting("qwen_realtime_model").strip() or DEFAULT_QWEN_REALTIME_MODEL
    if not endpoint.startswith("https://") or not api_key or not model:
        return None
    return QwenRealtimeConfig(endpoint=endpoint, api_key=api_key, model=model)


def qwen_realtime_camera_supported(model: str) -> bool:
    """Require explicit capability enablement; Qwen Audio 3.1 is audio-only."""
    if model.startswith("qwen-audio-3.1-realtime"):
        return False
    return get_bool_setting("qwen_realtime_video_enabled", False)


def get_qwen_realtime_public_config() -> dict[str, str | bool]:
    model = get_setting("qwen_realtime_model").strip() or DEFAULT_QWEN_REALTIME_MODEL
    return {
        "enabled": get_qwen_realtime_config() is not None,
        "model": model,
        "camera_supported": qwen_realtime_camera_supported(model),
    }


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def reap_stale_voice_calls(
    db: AsyncSession,
    *,
    user_id: UUID | None = None,
    connecting_ttl_seconds: int = 120,
    active_ttl_seconds: int = 1800,
) -> int:
    """Close abandoned connecting/active voice calls so users cannot stay locked in 409."""
    stmt = select(VoiceCall).where(VoiceCall.status.in_(("connecting", "active")))
    if user_id is not None:
        stmt = stmt.where(VoiceCall.user_id == user_id)
    rows = list((await db.execute(stmt)).scalars().all())
    now = datetime.now(UTC)
    connecting_cutoff = now - timedelta(seconds=connecting_ttl_seconds)
    active_cutoff = now - timedelta(seconds=active_ttl_seconds)
    reaped = 0
    for call in rows:
        if call.status == "connecting":
            ref = _as_utc(call.started_at or call.created_at or call.updated_at)
            cutoff = connecting_cutoff
        else:
            ref = _as_utc(call.updated_at or call.connected_at or call.started_at or call.created_at)
            cutoff = active_cutoff
        if ref is not None and ref < cutoff:
            call.status = "ended"
            call.ended_at = now
            call.error_code = "stale_call_reaped"
            reaped += 1
    if reaped:
        await db.commit()
    return reaped


async def exchange_sdp(config: QwenRealtimeConfig, offer_sdp: str) -> str:
    """Forward SDP to the operator-configured fixed endpoint, keeping the key server-side."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
            response = await client.post(
                config.endpoint,
                params={"model": config.model},
                content=offer_sdp.encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {config.api_key}",
                    "Content-Type": "application/sdp",
                    "Accept": "application/sdp",
                },
            )
            response.raise_for_status()
            answer = response.text.strip()
            if not answer or len(answer) > 131_072:
                raise VoiceProviderError("Invalid SDP answer")
            return answer
    except VoiceProviderError:
        raise
    except (httpx.HTTPError, UnicodeError, ValueError) as exc:
        raise VoiceProviderError("Provider signaling failed") from exc

"""Request preparation: tenant-scoped attachments, model policy and provider history."""

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from quip.core.config import get_bool_setting, get_setting
from quip.models.budget import Budget
from quip.models.chat import Chat, Message
from quip.models.file import File
from quip.models.usage import UsageLog
from quip.models.user import User
from quip.models.workspace import Workspace
from quip.routers.models import get_cached_model, get_default_model
from quip.schemas.chat import CompletionRequest, RegenerateRequest
from quip.services.completion.prompt import PromptBuilder
from quip.services.multimodal import build_multimodal_message
from quip.services.sandbox import sandbox_manager
from quip.services.workspaces import ensure_personal_workspace, get_workspace_for_user

logger = logging.getLogger(__name__)
DEFAULT_MAX_TOKENS = 16384
MAX_AUTO_OUTPUT_TOKENS = 32768
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


def _message_contains_marker(content: object, needle: str) -> bool:
    if isinstance(content, str):
        return needle in content
    if isinstance(content, list):
        return any(isinstance(part, dict) and needle in str(part.get("text") or "") for part in content)
    return False


def _detect_context_signals(
    query: str,
    chain: list[Message],
    file_path_map: dict[str, str],
    system_prompt: str,
    history: list[dict],
) -> tuple[bool, bool, bool]:
    """Detect lightweight context flags for progressive tool selection."""
    recent_user_texts = [query or ""]
    for msg in reversed(chain):
        if msg.role == "user" and msg.content:
            recent_user_texts.append(msg.content)
            if len(recent_user_texts) >= 3:
                break
    has_urls = any(_URL_RE.search(text) for text in recent_user_texts if text)
    has_attachments = bool(file_path_map) or any(bool((m.meta or {}).get("attachments")) for m in chain)
    has_doc_images = "[image:" in system_prompt or any(
        _message_contains_marker(m.get("content"), "[image:") for m in history
    )
    return has_urls, has_attachments, has_doc_images


async def check_budget(user: User, db: AsyncSession, *, session_factory) -> None:
    has_budget = await db.execute(
        select(Budget.id).where((Budget.user_id == user.id) | (Budget.user_id.is_(None))).limit(1)
    )
    if has_budget.scalar_one_or_none() is None:
        return

    async with session_factory() as fresh_db:
        for user_filter in [Budget.user_id == user.id, Budget.user_id.is_(None)]:
            result = await fresh_db.execute(select(Budget).where(user_filter))
            budgets = result.scalars().all()
            if not budgets:
                continue
            now = datetime.now(UTC)
            for budget in budgets:
                if not budget or budget.limit_usd <= 0:
                    continue
                if budget.period == "daily":
                    since = now.replace(hour=0, minute=0, second=0, microsecond=0)
                else:
                    since = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                usage_result = await fresh_db.execute(
                    select(func.coalesce(func.sum(UsageLog.cost), 0)).where(
                        UsageLog.user_id == user.id, UsageLog.created_at >= since
                    )
                )
                current_cost = Decimal(usage_result.scalar() or 0)
                if current_cost >= budget.limit_usd:
                    raise HTTPException(
                        status_code=429,
                        detail={
                            "code": "budget_exceeded",
                            "current": float(current_cost),
                            "limit": float(budget.limit_usd),
                            "period": budget.period,
                        },
                    )


async def _load_attachments(
    file_ids: list[UUID],
    user_id: UUID,
    chat_id: UUID,
    workspace_id: UUID | None,
    db: AsyncSession,
) -> list[dict]:
    if not file_ids:
        return []

    unique_ids = list(dict.fromkeys(file_ids))
    result = await db.execute(
        select(File).where(
            File.id.in_(unique_ids),
            File.user_id == user_id,
            or_(File.chat_id == chat_id, File.chat_id.is_(None)),
            or_(File.workspace_id == workspace_id, File.workspace_id.is_(None)),
        )
    )
    files_by_id = {file.id: file for file in result.scalars().all()}
    if len(files_by_id) != len(unique_ids):
        # Do not disclose whether a rejected ID exists for another tenant or chat.
        raise HTTPException(status_code=404, detail="One or more files not found")

    files = [files_by_id[file_id] for file_id in unique_ids]
    return [
        {
            "file_id": str(f.id),
            "filename": f.filename,
            "file_type": f.file_type,
            "content_type": f.content_type,
            "storage_path": f.storage_path,
        }
        for f in files
    ]


def _short_text(value: object, limit: int = 140) -> str:
    text = str(value).strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def format_tool_history_summary(tool_calls: list[dict], max_chars: int = 1500) -> str:
    """Build a compact cross-turn summary of tool executions for provider history."""
    if not tool_calls or max_chars <= 0:
        return ""
    gen_urls: list[str] = []
    lines: list[str] = []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        name = tc.get("name") or "tool"
        status = tc.get("status") or ""
        result = tc.get("result")
        if name == "generate_image" and isinstance(result, dict):
            urls = result.get("urls") or []
            if isinstance(urls, list):
                gen_urls.extend(str(u) for u in urls if u)
            if not urls and result.get("url"):
                gen_urls.append(str(result["url"]))
            if not result.get("error"):
                continue
        details: list[str] = []
        if isinstance(result, dict):
            files_created = result.get("files_created")
            if isinstance(files_created, list) and files_created:
                details.append("files_created=" + ", ".join(str(f) for f in files_created[:10]))
            path = result.get("path")
            if path and not (isinstance(files_created, list) and path in files_created):
                details.append(f"path={_short_text(path, 80)}")
            exit_code = result.get("exit_code")
            if exit_code is not None and exit_code != 0:
                details.append(f"exit_code={exit_code}")
            error = result.get("error")
            if error:
                details.append(f"error={_short_text(error, 160)}")
            stdout = result.get("stdout")
            if stdout:
                details.append(f"stdout={_short_text(stdout, 140)}")
            stderr = result.get("stderr")
            if stderr and (exit_code not in (None, 0) or not stdout):
                details.append(f"stderr={_short_text(stderr, 120)}")
            results = result.get("results")
            if isinstance(results, list):
                details.append(f"results={len(results)}")
            url = result.get("url")
            if url and name != "generate_image":
                details.append(f"url={_short_text(url, 120)}")
            skill = result.get("skill")
            if skill:
                details.append(f"skill={_short_text(skill, 60)}")
            template = result.get("template")
            if template:
                details.append(f"widget={_short_text(template, 60)}")
            ref = result.get("ref")
            if ref:
                page = result.get("page")
                details.append(f"ref={_short_text(ref, 40)}" + (f" page={page}" if page is not None else ""))
        elif isinstance(result, str) and result.strip():
            details.append(_short_text(result, 140))

        header = f"{name} ({status})" if status else name
        lines.append(f"- {header}: {'; '.join(details)}" if details else f"- {header}")

    parts: list[str] = []
    if gen_urls:
        parts.append("[Generated image URLs: " + ", ".join(gen_urls) + "]")
    if lines:
        parts.append("[Tools used:\n" + "\n".join(lines) + "\n]")
    summary = "\n".join(parts)
    if len(summary) <= max_chars:
        return summary
    if max_chars <= 4:
        return summary[:max_chars]
    return summary[: max_chars - 4] + "...]"


async def _build_history_dicts(
    messages: list[Message],
    file_path_map: dict[str, str],
    is_ollama: bool,
    db: AsyncSession,
) -> tuple[list[dict], set[str]]:
    history = []
    inlined_doc_file_ids: set[str] = set()
    for m in messages:
        if m.role == "tool":
            continue
        msg_attachments = (m.meta or {}).get("attachments", [])
        has_tool_calls = m.role == "assistant" and bool(m.tool_calls)
        if not m.content and not msg_attachments and not has_tool_calls:
            continue
        msg_dict = {"role": m.role, "content": m.content or ""}
        if msg_attachments:
            enriched = [{**a, "storage_path": file_path_map.get(a.get("file_id", ""), "")} for a in msg_attachments]
            msg_dict, doc_ids = await build_multimodal_message(msg_dict, enriched, is_ollama, db=db)
            inlined_doc_file_ids.update(doc_ids)
        if has_tool_calls:
            summary = format_tool_history_summary(m.tool_calls)
            if summary:
                existing = msg_dict.get("content")
                if isinstance(existing, str):
                    msg_dict["content"] = f"{existing}\n{summary}" if existing else summary
                elif isinstance(existing, list):
                    msg_dict["content"] = [*existing, {"type": "text", "text": summary}]
        history.append(msg_dict)
    return history, inlined_doc_file_ids


def _resolve_model(model: str, *, search_mode: bool = False, research_mode: bool = False) -> str:
    """Resolve effective model — shared between chat_completion and regenerate.

    Applies research_mode / search_mode override from config, then falls back to
    cached model list if nothing selected.
    """
    effective = PromptBuilder.resolve_model(model, search_mode=search_mode, research_mode=research_mode)
    if not effective:
        default = get_default_model()
        if default:
            return default["id"]
        return model
    return effective


def _validate_model(model_id: str) -> dict:
    """Validate model ID exists in cache and has valid context_length.

    Returns model metadata dict. Never raises — always returns a usable dict.
    """
    cached = get_cached_model(model_id)
    if not cached:
        # Model not in cache — could be unsupported or (commonly) the model
        # list cache has expired (OpenRouter TTL 5 min, Ollama 30 s). The
        # context window is simply UNKNOWN here; context_length=0 signals
        # _truncate_history to skip truncation rather than assume a tiny 4096
        # window and shred the prompt (which drops the user's own message).
        logger.warning("Model %s not found in cache — allowing request to proceed", model_id)
        return {"id": model_id, "context_length": 0, "supports_tools": True}

    if cached.get("context_length", 0) <= 0:
        logger.warning(
            "Model %s has context_length=%s — may not work correctly",
            model_id,
            cached.get("context_length"),
        )
        # Don't block — just warn

    return cached


def validate_model_whitelist(model_id: str) -> None:
    """Reject models excluded by a non-empty administrator whitelist."""
    whitelist_raw = get_setting("model_whitelist", "")
    if not whitelist_raw:
        return
    try:
        whitelist = json.loads(whitelist_raw)
    except (json.JSONDecodeError, TypeError):
        return
    if isinstance(whitelist, list) and whitelist:
        whitelist_set = {str(item) for item in whitelist if item}
        if whitelist_set and model_id not in whitelist_set:
            raise HTTPException(
                status_code=403,
                detail="Model is not allowed by administrator policy",
            )


def _estimate_message_tokens(msg: dict) -> int:
    """Estimate tokens for plain-text or multimodal list message content."""
    content = msg.get("content")
    if isinstance(content, str):
        return len(content) // 4
    if isinstance(content, list):
        tokens = 0
        text_chars = 0
        for part in content:
            if isinstance(part, str):
                text_chars += len(part)
                continue
            if not isinstance(part, dict):
                continue
            part_type = part.get("type")
            if part_type == "text":
                text_chars += len(part.get("text") or "")
            elif part_type == "image_url":
                tokens += 1000
            elif part_type == "video_url":
                tokens += 4000
        return tokens + text_chars // 4
    return 0


def resolve_max_tokens(
    requested: int | None,
    model_info: dict,
    estimated_prompt_tokens: int = 0,
) -> int:
    """Resolve output token budget from request, model capability, and context headroom."""
    model_cap = int(model_info.get("max_completion_tokens") or 0)
    context_length = int(model_info.get("context_length") or 0)

    if requested is not None and requested > 0:
        target = int(requested)
    elif model_cap > 0:
        target = min(model_cap, MAX_AUTO_OUTPUT_TOKENS)
    else:
        target = DEFAULT_MAX_TOKENS

    if model_cap > 0:
        target = min(target, model_cap)

    if context_length > 0:
        headroom = max(context_length - max(estimated_prompt_tokens, 0), min(1024, context_length))
        target = min(target, headroom)

    return max(target, 1)


def _truncate_history(
    history: list[dict],
    model_info: dict,
    *,
    max_output_tokens: int = 4096,
) -> list[dict]:
    """Truncate oldest messages if estimated tokens exceed context_length.

    Uses a rough heuristic: chars / 4 ≈ tokens (plus fixed multimodal media costs).
    Preserves system prompt at the front and truncates from the oldest non-system message.
    """
    context_length = model_info.get("context_length", 0)
    if context_length <= 0:
        return history  # unknown context — skip truncation

    available = max(context_length - max_output_tokens, 1024)
    if available <= 0:
        return history

    estimated_tokens = sum(_estimate_message_tokens(m) for m in history)

    if estimated_tokens <= available:
        return history

    # Truncate from the front, keeping system prompt at position 0
    system_msgs = [m for m in history if m.get("role") == "system"]
    non_system = [m for m in history if m.get("role") != "system"]

    # Never drop the most recent turn — that's the user's current question.
    # Dropping it leaves the model with only the system prompt and produces
    # nonsense / unrelated output. Trim only the older turns ahead of it.
    pinned = non_system[-1:] if non_system else []
    trimmed = non_system[:-1]
    while trimmed:
        current_tokens = sum(_estimate_message_tokens(m) for m in system_msgs + trimmed + pinned)
        if current_tokens <= available:
            break
        trimmed.pop(0)  # remove oldest

    result = system_msgs + trimmed + pinned
    dropped = len(history) - len(result)
    if dropped > 0:
        logger.warning(
            "Truncated %d messages from history (%d → %d) to fit context_length=%d",
            dropped,
            len(history),
            len(result),
            context_length,
        )
    return result


@dataclass
class PreparedPrompt:
    history: list[dict]
    model: str
    model_info: dict
    api_key: str
    search_enabled: bool
    search_mode: bool
    tool_gating_enabled: bool
    locale: str
    location: str
    max_tokens: int = DEFAULT_MAX_TOKENS
    research_context: str = ""
    has_urls: bool = False
    has_attachments: bool = False
    has_doc_images: bool = False

    @property
    def is_ollama(self) -> bool:
        return self.model.startswith("ollama/")


async def prepare_prompt(
    *,
    chain: list[Message],
    file_path_map: dict[str, str],
    model: str,
    search_mode: bool,
    query: str,
    request,
    user: User,
    chat: Chat,
    workspace: Workspace,
    db: AsyncSession,
    regenerate: bool = False,
    max_tokens: int | None = None,
    research_mode: bool = False,
) -> PreparedPrompt:
    """Build the shared provider context before admitting any new chat turn."""
    effective_model = _resolve_model(model, search_mode=search_mode, research_mode=research_mode)
    validate_model_whitelist(effective_model)
    model_info = _validate_model(effective_model)
    api_key = get_setting("openrouter_api_key")
    is_ollama = effective_model.startswith("ollama/")
    if not is_ollama and not api_key:
        detail = "No OpenRouter API key configured."
        if not regenerate:
            detail += " Add one in Admin > Settings."
        raise HTTPException(status_code=400, detail=detail)
    history, inlined_doc_file_ids = await _build_history_dicts(chain, file_path_map, is_ollama, db)
    search_enabled = get_bool_setting("search_enabled", False)
    tool_gating_enabled = get_bool_setting("tool_gating_enabled", False)
    locale, location = PromptBuilder.resolve_runtime_context(request, user)
    system_prompt = PromptBuilder.build(
        tool_gating_enabled=tool_gating_enabled,
        locale=locale,
        location=location,
        search_enabled=search_enabled,
        search_mode=search_mode,
        sandbox_available=sandbox_manager.available,
    )
    base_system_prompt = system_prompt
    if workspace.instructions:
        system_prompt = (
            system_prompt + "\n\nWORKSPACE INSTRUCTIONS (apply throughout this workspace):\n" + workspace.instructions
        ).strip()
    rag_base = system_prompt
    # Regeneration historically retrieves all relevant documents afresh.
    if query or not regenerate:
        system_prompt = await PromptBuilder.inject_rag(
            system_prompt,
            query,
            chat.id,
            user.id,
            set() if regenerate else inlined_doc_file_ids,
            db,
            workspace_id=chat.workspace_id,
        )
    if system_prompt and system_prompt.startswith(base_system_prompt):
        research_context = system_prompt[len(base_system_prompt) :].strip()
    elif system_prompt and system_prompt != rag_base:
        research_context = system_prompt.strip()
    else:
        research_context = ""
    has_urls, has_attachments, has_doc_images = _detect_context_signals(
        query, chain, file_path_map, system_prompt, history
    )
    if system_prompt:
        history.insert(0, {"role": "system", "content": system_prompt})
    desired_max_tokens = resolve_max_tokens(max_tokens, model_info, 0)
    truncated = _truncate_history(history, model_info, max_output_tokens=desired_max_tokens)
    estimated_prompt_tokens = sum(_estimate_message_tokens(m) for m in truncated)
    effective_max_tokens = resolve_max_tokens(max_tokens, model_info, estimated_prompt_tokens)
    return PreparedPrompt(
        truncated,
        effective_model,
        model_info,
        api_key,
        search_enabled,
        search_mode,
        tool_gating_enabled,
        locale,
        location,
        effective_max_tokens,
        research_context,
        has_urls=has_urls,
        has_attachments=has_attachments,
        has_doc_images=has_doc_images,
    )


async def determine_parent(
    db: AsyncSession,
    chat: Chat,
    branch_from_message_id: UUID | None,
    explicit_parent_id: UUID | None = None,
) -> UUID | None:
    if branch_from_message_id:
        result = await db.execute(
            select(Message).where(
                Message.id == branch_from_message_id,
                Message.chat_id == chat.id,
            )
        )
        source_msg = result.scalar_one_or_none()
        return source_msg.parent_id if source_msg else None
    if explicit_parent_id is not None:
        result = await db.execute(
            select(Message.id).where(
                Message.id == explicit_parent_id,
                Message.chat_id == chat.id,
            )
        )
        parent_id = result.scalar_one_or_none()
        if parent_id is None:
            raise HTTPException(status_code=400, detail="Parent message not found in chat")
        return parent_id
    parent_ids_subq = select(Message.parent_id).where(
        Message.chat_id == chat.id,
        Message.parent_id.isnot(None),
    )
    leaf_result = await db.execute(
        select(Message.id)
        .where(Message.chat_id == chat.id, ~Message.id.in_(parent_ids_subq))
        .order_by(Message.created_at.desc())
        .limit(1)
    )
    return leaf_result.scalar_one_or_none()


async def load_chat_workspace(
    req: CompletionRequest | RegenerateRequest, user: User, db: AsyncSession
) -> tuple[Chat, Workspace]:
    """Resolve workspace ownership, leaving new chats private until admission."""
    if req.chat_id:
        result = await db.execute(select(Chat).where(Chat.id == req.chat_id, Chat.user_id == user.id))
        chat = result.scalar_one_or_none()
        if not chat:
            raise HTTPException(status_code=404, detail="Chat not found")
        if chat.workspace_id is None:
            chat.workspace_id = (await ensure_personal_workspace(user, db)).id
        if getattr(req, "workspace_id", None) and req.workspace_id != chat.workspace_id:
            raise HTTPException(status_code=404, detail="Chat not found in workspace")
        workspace = await get_workspace_for_user(chat.workspace_id, user.id, db)
    else:
        workspace = (
            await get_workspace_for_user(req.workspace_id, user.id, db)
            if req.workspace_id
            else await ensure_personal_workspace(user, db)
        )
        chat = Chat(
            id=uuid4(),
            user_id=user.id,
            workspace_id=workspace.id,
            title=req.message[:50] + ("..." if len(req.message) > 50 else ""),
            model=req.model or workspace.default_model,
        )
    return chat, workspace

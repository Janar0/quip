import json
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC

from quip.providers import ollama, openrouter
from quip.providers.openrouter import UsageInfo
from quip.routers.models import get_cached_model
from quip.services.completion.preparation import _estimate_message_tokens, resolve_max_tokens
from quip.services.completion.tool_executor import ToolExecutor
from quip.services.sandbox import sandbox_manager
from quip.services.tools import (
    SANDBOX_TOOL_NAMES,
    AccumulatedToolCall,
    accumulate_tool_calls,
    execute_tool_call,
)

logger = logging.getLogger(__name__)


async def _stream(session, messages, tools, tool_choice: str | dict | None = None):
    """Provider-agnostic streaming wrapper."""
    session.ensure_can_start_call()
    model_info = get_cached_model(session.model) or {}
    estimated_prompt_tokens = sum(_estimate_message_tokens(m) for m in messages)
    max_tokens = resolve_max_tokens(None, model_info, estimated_prompt_tokens)
    if session.is_ollama:
        ollama_model = session.model.removeprefix("ollama/")
        return ollama.stream_completion(
            messages=messages,
            model=ollama_model,
            base_url=session.ollama_url,
            tools=tools,
            max_tokens=max_tokens,
        )
    return openrouter.stream_completion(
        messages=messages,
        model=session.model,
        api_key=session.api_key,
        tools=tools,
        tool_choice=tool_choice,
        max_tokens=max_tokens,
    )


def _build_runtime_header(session) -> str:
    from datetime import datetime

    lines = [f"Current date: {datetime.now(UTC).date().isoformat()}."]
    if session.locale:
        lines.append(
            f"User interface language: {session.locale}. Answer in this language unless the user writes in another."
        )
    if session.location:
        lines.append(
            f"Approximate user location: {session.location}. Use local units, currency, and conventions when relevant."
        )
    return "\n".join(lines)


async def _run_sub_stream_loop(
    session,
    task_id: str,
    system_body: str,
    user_goal: str,
    tools: list[dict],
    max_rounds: int,
    progress_event_type: str,
    on_tool_call: Callable[[str, dict], Awaitable[str | None]] | None = None,
    seen_citation_ids: set[int] | None = None,
) -> tuple[str, UsageInfo]:
    """Run a nested stream_completion loop for a sub-agent.

    Streams content into ``progress_event_type`` SSE events so the UI can show
    per-sub-agent progress. Returns (full_content, usage). ``on_tool_call`` can
    intercept tool calls (e.g. to enforce the session web_search budget).
    """
    from quip.services.research.types import ResearchEvent

    messages = [
        {"role": "system", "content": system_body + "\n\n" + _build_runtime_header(session)},
        {"role": "user", "content": user_goal},
    ]
    full_content = ""
    sub_usage = UsageInfo()
    sandbox = None

    for _round in range(max_rounds):
        if session.cancel_scope.is_set():
            break

        round_content = ""
        accumulated: list[AccumulatedToolCall] = []

        async with session.admit_provider_call():
            stream = await _stream(session, messages, tools)
            async for chunk in stream:
                if session.cancel_scope.is_set():
                    break
                if chunk.error:
                    raise RuntimeError(chunk.error)
                if chunk.content:
                    round_content += chunk.content
                    await session.emit(
                        ResearchEvent(
                            progress_event_type,
                            {
                                "task_id": task_id,
                                "detail": chunk.content,
                            },
                        )
                    )
                if chunk.tool_calls:
                    accumulate_tool_calls(accumulated, chunk.tool_calls)
                if chunk.usage:
                    sub_usage.prompt_tokens += chunk.usage.prompt_tokens
                    sub_usage.completion_tokens += chunk.usage.completion_tokens
                    sub_usage.cached_tokens += chunk.usage.cached_tokens
                    sub_usage.cost += chunk.usage.cost or 0.0
                    if chunk.usage.generation_id:
                        sub_usage.generation_id = chunk.usage.generation_id
                    if chunk.usage.provider:
                        sub_usage.provider = chunk.usage.provider
                    session.add_usage(chunk.usage)
                if chunk.finish_reason:
                    break

        full_content += round_content

        if not accumulated:
            break

        # Append the assistant turn with tool calls, then execute them.
        messages.append(
            {
                "role": "assistant",
                "content": round_content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function_name, "arguments": tc.function_arguments},
                    }
                    for tc in accumulated
                ],
            }
        )

        # Lazy sandbox init for sandbox sub-agents.
        needs_sandbox = any(tc.function_name in SANDBOX_TOOL_NAMES for tc in accumulated)
        sandbox_chat_id = session.chat_id or task_id

        for tc in accumulated:
            if session.cancel_scope.is_set():
                break
            try:
                args = json.loads(tc.function_arguments) if tc.function_arguments else {}
            except json.JSONDecodeError:
                args = {}

            override: str | None = None
            if on_tool_call is not None:
                override = await on_tool_call(tc.function_name, args)

            if override is not None:
                result_str = override
            elif tc.function_name in SANDBOX_TOOL_NAMES and session.user_id is None:
                result_str = json.dumps({"error": "Sandbox requires a valid user_id on the research session"})
            else:
                session.ensure_can_start_call()
                if needs_sandbox and sandbox is None and sandbox_manager.available and session.user_id is not None:
                    try:
                        from quip.database import async_session

                        async with async_session() as sandbox_db:
                            sandbox = await sandbox_manager.get_or_create(session.user_id, sandbox_db)
                            await sandbox_manager.ensure_chat_dir(sandbox, sandbox_chat_id)
                    except Exception as e:  # noqa: BLE001
                        logger.warning("research sub-agent sandbox init failed: %s", e)
                try:
                    result_str = await execute_tool_call(
                        sandbox_manager,
                        sandbox,
                        sandbox_chat_id,
                        tc.function_name,
                        tc.function_arguments,
                        loaded_skills=session.loaded_skills,
                        user_id=session.user_id,
                    )
                except Exception as e:  # noqa: BLE001
                    result_str = json.dumps({"error": f"{type(e).__name__}: {e}"})

            if tc.function_name in {"web_search", "read_url"} and override is None:
                try:
                    parsed_result = json.loads(result_str)
                except (TypeError, ValueError):
                    parsed_result = None
                if isinstance(parsed_result, dict):
                    if tc.function_name == "web_search":
                        sources_changed = session.source_registry.annotate_web_search(parsed_result)
                        rows = parsed_result.get("results") or []
                        has_citations = False
                        for row in rows:
                            if isinstance(row, dict) and isinstance(row.get("citation_id"), int):
                                has_citations = True
                                if seen_citation_ids is not None:
                                    seen_citation_ids.add(row["citation_id"])
                        before_srcs = set(session.search_images.keys())
                        images_changed = ToolExecutor.register_search_images(
                            parsed_result, session.search_images, limit=10
                        )
                        if sources_changed or has_citations or images_changed:
                            result_str = json.dumps(parsed_result, ensure_ascii=False)
                        if sources_changed:
                            await session.emit(ResearchEvent("sources", {"sources": session.source_registry.to_list()}))
                        if images_changed:
                            new_imgs = [img for src, img in session.search_images.items() if src not in before_srcs]
                            if new_imgs:
                                await session.emit(ResearchEvent("search_images", {"images": new_imgs, "append": True}))
                    else:
                        sources_changed = session.source_registry.annotate_read_url(parsed_result)
                        cid = parsed_result.get("citation_id")
                        if isinstance(cid, int) and seen_citation_ids is not None:
                            seen_citation_ids.add(cid)
                        if sources_changed or isinstance(cid, int):
                            result_str = json.dumps(parsed_result, ensure_ascii=False)
                        if sources_changed:
                            await session.emit(ResearchEvent("sources", {"sources": session.source_registry.to_list()}))

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_str,
                }
            )

    return full_content, sub_usage

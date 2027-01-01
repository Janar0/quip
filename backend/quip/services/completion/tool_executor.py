"""Tool call dispatch and execution."""

import asyncio
import json
import logging

from quip.database import async_session
from quip.services.sandbox import sandbox_manager
from quip.services.tools import (
    SANDBOX_TOOL_NAMES,
    AccumulatedToolCall,
    run_tool_call,
)

logger = logging.getLogger(__name__)


class ToolExecutor:
    """Dispatches and executes tool calls from LLM responses."""

    @staticmethod
    async def ensure_sandbox(user_id, chat_id: str, sandbox=None):
        """Lazy-init sandbox container when a sandbox tool is requested."""
        if sandbox is not None:
            return sandbox
        try:
            async with async_session() as sandbox_db:
                sb = await sandbox_manager.get_or_create(user_id, sandbox_db)
                await sandbox_manager.ensure_chat_dir(sb, chat_id)
                return sb
        except Exception as e:
            logger.warning("Failed to get/create sandbox: %s", e)
            return None

    @staticmethod
    def _parse_raw_result(raw: str) -> dict:
        try:
            parsed_result = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            parsed_result = {
                "stdout": str(raw),
                "stderr": "",
                "exit_code": 0,
                "files_created": [],
            }
        return parsed_result

    @staticmethod
    async def execute_streaming(
        accumulated_tool_calls: list[AccumulatedToolCall],
        sandbox,
        chat_id: str,
        loaded_skills: set[str],
        user_id,
    ):
        """Execute tool calls concurrently, yielding (index, (name, parsed, raw), sandbox) as each finishes."""
        need_sandbox = any(tc.function_name in SANDBOX_TOOL_NAMES for tc in accumulated_tool_calls)
        if need_sandbox and not sandbox:
            sandbox = await ToolExecutor.ensure_sandbox(user_id, chat_id, sandbox)

        async def _indexed_run(index: int, tc: AccumulatedToolCall):
            raw = await run_tool_call(
                tc,
                sandbox_manager=sandbox_manager,
                sandbox=sandbox,
                chat_id=chat_id,
                loaded_skills=loaded_skills,
                user_id=user_id,
            )
            return index, (tc.function_name, ToolExecutor._parse_raw_result(raw), raw)

        tasks = [asyncio.create_task(_indexed_run(idx, tc)) for idx, tc in enumerate(accumulated_tool_calls)]
        try:
            for finished in asyncio.as_completed(tasks):
                index, item = await finished
                yield index, item, sandbox
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()

    @staticmethod
    async def execute(
        accumulated_tool_calls: list[AccumulatedToolCall],
        sandbox,
        chat_id: str,
        loaded_skills: set[str],
        user_id,
    ) -> tuple:
        """Execute tool calls concurrently. Returns (sandbox, list of (tc_name, parsed_result, raw_json))."""
        need_sandbox = any(tc.function_name in SANDBOX_TOOL_NAMES for tc in accumulated_tool_calls)
        if need_sandbox and not sandbox:
            sandbox = await ToolExecutor.ensure_sandbox(user_id, chat_id, sandbox)

        raw_results = await asyncio.gather(
            *(
                run_tool_call(
                    tc,
                    sandbox_manager=sandbox_manager,
                    sandbox=sandbox,
                    chat_id=chat_id,
                    loaded_skills=loaded_skills,
                    user_id=user_id,
                )
                for tc in accumulated_tool_calls
            )
        )

        parsed: list[tuple[str, dict, str]] = [
            (tc.function_name, ToolExecutor._parse_raw_result(raw), raw)
            for tc, raw in zip(accumulated_tool_calls, raw_results)
        ]
        return sandbox, parsed

    @staticmethod
    def register_search_images(
        parsed: dict,
        accumulated_images: dict[str, dict],
        limit: int = 10,
    ) -> bool:
        """Register unique search images and annotate 1-based image_index onto tool JSON."""
        if not isinstance(parsed, dict) or parsed.get("status") not in {"success", "partial"}:
            return False
        images = parsed.get("images")
        if not isinstance(images, list) or not images:
            return False

        index_by_src = {src: idx for idx, src in enumerate(accumulated_images, start=1)}
        annotated = False
        for img in images:
            if not isinstance(img, dict):
                continue
            src = img.get("img_src")
            if not isinstance(src, str) or not src:
                continue
            thumb = img.get("thumbnail_src") or ""
            if src in index_by_src:
                img["image_index"] = index_by_src[src]
                if thumb and not accumulated_images[src].get("thumbnail_src"):
                    accumulated_images[src]["thumbnail_src"] = thumb
                annotated = True
            elif len(accumulated_images) < limit:
                accumulated_images[src] = {
                    "img_src": src,
                    "thumbnail_src": thumb,
                    "source_url": img.get("source_url") or src,
                    "title": img.get("title") or "",
                }
                idx = len(accumulated_images)
                index_by_src[src] = idx
                img["image_index"] = idx
                annotated = True
        return annotated

    @staticmethod
    def accumulate_search_data(
        results: list[tuple[str, dict, str]],
        accumulated_images: dict[str, dict],
        accumulated_sources: list[dict],
    ) -> tuple[dict[str, dict], list[dict]]:
        """Collect image URLs and sources from web_search results."""
        for name, parsed, _raw in results:
            if (
                name != "web_search"
                or not isinstance(parsed, dict)
                or parsed.get("status") not in {"success", "partial"}
            ):
                continue
            for img in parsed.get("images") or []:
                if not isinstance(img, dict):
                    continue
                src = img.get("img_src")
                if src and src not in accumulated_images:
                    accumulated_images[src] = {
                        "img_src": src,
                        "thumbnail_src": img.get("thumbnail_src") or "",
                        "source_url": img.get("source_url") or src,
                        "title": img.get("title") or "",
                    }
            for r in parsed.get("results") or []:
                if isinstance(r, dict) and r.get("url"):
                    url = r["url"]
                    if not any(s.get("url") == url for s in accumulated_sources):
                        accumulated_sources.append(
                            {
                                "title": r.get("title", "") or url,
                                "url": url,
                            }
                        )
        return accumulated_images, accumulated_sources

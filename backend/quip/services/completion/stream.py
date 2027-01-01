"""SSE streaming orchestrator for chat completions."""

import json
import logging
from collections.abc import AsyncGenerator

from quip.providers import ollama, openrouter
from quip.services.completion.prompt import PromptBuilder
from quip.services.completion.search_sources import SourceRegistry
from quip.services.completion.tool_executor import ToolExecutor
from quip.services.streaming import (
    TextCoalescer,
    sse_event,
)
from quip.services.tools import accumulate_tool_calls

logger = logging.getLogger(__name__)
_REAL_TOOL_EXECUTE = ToolExecutor.execute
_SEARCH_TOOL_LIMITS = {"web_search": 5, "read_url": 2}
_MAX_TOOL_RESULT_CHARS = 24_000
_TOOL_HEAD_CHARS = 18_000
_TOOL_TAIL_CHARS = 5_000


def _cap_tool_content(content: str) -> str:
    """Keep intra-turn tool results bounded while preserving head and tail context."""
    if len(content) <= _MAX_TOOL_RESULT_CHARS:
        return content
    omitted = len(content) - (_TOOL_HEAD_CHARS + _TOOL_TAIL_CHARS)
    marker = f"\n...[truncated {omitted} chars]...\n"
    return content[:_TOOL_HEAD_CHARS] + marker + content[-_TOOL_TAIL_CHARS:]


class StreamOrchestrator:
    """Manages the SSE streaming loop for a single completion turn."""

    def __init__(
        self,
        messages: list[dict],
        model: str,
        base_url: str,
        api_key: str,
        tool_gating_enabled: bool,
        search_enabled: bool,
        search_mode: bool,
        sandbox_available: bool,
        loaded_skills: set[str],
        supports_tools: bool = True,
        context_length: int = 0,
        max_tokens: int | None = None,
        has_urls: bool = False,
        has_attachments: bool = False,
        has_doc_images: bool = False,
    ):
        self.messages = messages
        self.model = model
        self.base_url = base_url
        self.api_key = api_key
        self.tool_gating_enabled = tool_gating_enabled
        self.search_enabled = search_enabled
        self.search_mode = search_mode
        self.sandbox_available = sandbox_available
        self.loaded_skills = loaded_skills
        self.supports_tools = supports_tools
        self.context_length = context_length
        self.max_tokens = max_tokens
        self.has_urls = has_urls
        self.has_attachments = has_attachments
        self.has_doc_images = has_doc_images
        self.search_used = False

    def _build_tools(self) -> list[dict]:
        if not self.supports_tools:
            return []
        return PromptBuilder.build_tools(
            tool_gating_enabled=self.tool_gating_enabled,
            loaded_skills=self.loaded_skills,
            search_mode=self.search_mode,
            search_enabled=self.search_enabled,
            sandbox_available=self.sandbox_available,
            has_urls=self.has_urls,
            has_attachments=self.has_attachments,
            has_doc_images=self.has_doc_images,
            search_used=self.search_used,
        )

    @staticmethod
    def _filter_search_tools(tools: list[dict], searches_used: int, reads_used: int) -> list[dict]:
        remaining = {"web_search": searches_used < 5, "read_url": reads_used < 2}
        return [tool for tool in tools if remaining.get((tool.get("function") or {}).get("name"), True)]

    def _call_provider(self, tools: list[dict], tool_choice: str | dict | None = None):
        if self.model.startswith("ollama/"):
            return ollama.stream_completion(
                messages=self.messages,
                model=self.model.removeprefix("ollama/"),
                base_url=self.base_url or ollama.DEFAULT_OLLAMA_URL,
                tools=tools,
                context_length=self.context_length,
                max_tokens=self.max_tokens,
            )
        return openrouter.stream_completion(
            messages=self.messages,
            model=self.model,
            api_key=self.api_key,
            tools=tools,
            tool_choice=tool_choice,
            context_length=self.context_length,
            max_tokens=self.max_tokens,
        )

    async def _stream_chunks(
        self, tools: list[dict], tool_choice: str | dict | None = None
    ) -> AsyncGenerator[str | tuple, None]:
        """Stream one round of provider response. Yields SSE strings or (event, data) tuples."""
        coalescer = TextCoalescer()
        stream = (
            self._call_provider(tools) if tool_choice is None else self._call_provider(tools, tool_choice=tool_choice)
        )

        async for chunk in stream:
            if chunk.error:
                for ev in coalescer.flush():
                    yield ev
                yield ("error", {"message": chunk.error})
                return

            if chunk.reasoning:
                coalescer.add(reasoning=chunk.reasoning)

            if chunk.content:
                coalescer.add(content=chunk.content)

            if chunk.content or chunk.reasoning:
                for ev in coalescer.maybe_flush():
                    yield ev

            if chunk.tool_calls:
                yield ("tool_calls", chunk.tool_calls)

            if chunk.model:
                yield ("model_update", {"model": chunk.model})

            if chunk.finish_reason:
                for ev in coalescer.flush():
                    yield ev
                yield ("finish", {"reason": chunk.finish_reason})

            if chunk.usage:
                for ev in coalescer.flush():
                    yield ev
                yield ("usage", chunk.usage)

        for ev in coalescer.flush():
            yield ev

    async def stream_with_tools(self, tools: list[dict]) -> AsyncGenerator[str | tuple, None]:
        """Expose one provider-neutral streaming round to bounded task workers."""
        async for item in self._stream_chunks(tools):
            yield item

    async def run(
        self,
        chat_id: str,
        user_id,
        max_rounds: int = 20,
    ) -> AsyncGenerator[str, None]:
        """Main streaming loop. Yields SSE-formatted strings."""
        sandbox = None
        source_registry = SourceRegistry()
        accumulated_images: dict[str, dict] = {}
        emitted_image_count = 0
        searches_used = 0
        reads_used = 0
        force_synthesis = False

        for round_num in range(max_rounds):
            final_round = round_num == max_rounds - 1 or force_synthesis
            has_tool_history = any(m.get("role") == "tool" or m.get("tool_calls") for m in self.messages)
            tool_choice: str | dict | None = None
            if final_round:
                if has_tool_history:
                    if self.model.startswith("ollama/"):
                        tools = []
                        self.messages.append(
                            {
                                "role": "user",
                                "content": "Do not call any more tools. Provide the final answer now based on the tool results above.",
                            }
                        )
                    else:
                        tools = self._build_tools()
                        if tools:
                            tool_choice = "none"
                else:
                    tools = []
            else:
                tools = self._build_tools()
            if self.search_mode and not final_round:
                tools = self._filter_search_tools(tools, searches_used, reads_used)
            accumulated_tool_calls = []
            round_content = ""
            round_finish_reason: str | None = None

            async for item in self._stream_chunks(tools, tool_choice=tool_choice):
                if isinstance(item, str):
                    if item.startswith("event: content\n"):
                        data_line = next((ln[6:] for ln in item.splitlines() if ln.startswith("data: ")), "")
                        if data_line:
                            try:
                                round_content += json.loads(data_line).get("text", "")
                            except json.JSONDecodeError:
                                pass
                    yield item
                    continue

                ev_type, data = item

                if ev_type == "error":
                    yield sse_event(ev_type, data)
                    return

                if ev_type == "model_update":
                    continue

                if ev_type == "tool_calls":
                    accumulate_tool_calls(accumulated_tool_calls, data)
                    continue

                if ev_type == "usage":
                    yield sse_event(
                        "usage",
                        {
                            "prompt_tokens": data.prompt_tokens,
                            "completion_tokens": data.completion_tokens,
                            "cached_tokens": data.cached_tokens,
                            "cost": data.cost,
                            "provider": data.provider,
                            "generation_id": data.generation_id,
                        },
                    )
                    continue

                if ev_type == "finish":
                    round_finish_reason = data.get("reason")
                    yield sse_event(ev_type, data)
                    continue

            # No tool calls — complete
            if not accumulated_tool_calls:
                break

            if final_round:
                error_message = (
                    "Search answer requested another tool after synthesis began."
                    if self.search_mode
                    else "Tool round limit reached before the model produced a final response."
                )
                yield sse_event("error", {"error": error_message})
                return

            if round_finish_reason == "length":
                truncated_indexes: set[int] = set()
                for index, tc in enumerate(accumulated_tool_calls):
                    try:
                        json.loads(tc.function_arguments)
                    except (json.JSONDecodeError, TypeError):
                        truncated_indexes.add(index)
                if truncated_indexes:
                    truncated_names = ", ".join(
                        accumulated_tool_calls[i].function_name or "unknown" for i in sorted(truncated_indexes)
                    )
                    for index, tc in enumerate(accumulated_tool_calls):
                        is_truncated = index in truncated_indexes
                        safe_args = json.dumps({"_truncated": True}) if is_truncated else tc.function_arguments
                        yield sse_event(
                            "tool_executing",
                            {
                                "id": tc.id,
                                "name": tc.function_name,
                                "arguments": safe_args,
                            },
                        )
                        if is_truncated:
                            error_message = (
                                f"Tool call '{tc.function_name}' arguments were truncated before completing "
                                "(output token limit reached). Break the operation into smaller chunks and retry."
                            )
                        else:
                            error_message = (
                                f"Tool call '{tc.function_name}' was skipped because another tool call in the same "
                                "response was truncated (output token limit reached). Retry it in the next turn."
                            )
                        yield sse_event(
                            "tool_result",
                            {
                                "id": tc.id,
                                "name": tc.function_name,
                                "result": json.dumps({"error": error_message}),
                                "status": "error",
                            },
                        )
                    self.messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your previous tool call ({truncated_names}) was cut off because it hit the output "
                                "token limit, producing incomplete JSON arguments. Do not retry the same oversized "
                                "call. Instead, break the content into smaller chunks and write or update it "
                                "incrementally across multiple smaller tool calls."
                            ),
                        }
                    )
                    continue

            # Build assistant API message with tool_calls
            assistant_api_msg: dict = {"role": "assistant"}
            if round_content:
                assistant_api_msg["content"] = round_content
            assistant_api_msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function_name,
                        "arguments": tc.function_arguments,
                    },
                }
                for tc in accumulated_tool_calls
            ]
            self.messages.append(assistant_api_msg)

            # Emit all tool_executing events
            for tc in accumulated_tool_calls:
                yield sse_event(
                    "tool_executing",
                    {
                        "id": tc.id,
                        "name": tc.function_name,
                        "arguments": tc.function_arguments,
                    },
                )

            # Enforce limits even when one provider response batches too many
            # search/read calls. Excess calls receive error tool results only.
            allowed_calls = []
            allowed_indexes = []
            blocked_results: dict[int, tuple[str, dict, str]] = {}
            for index, tc in enumerate(accumulated_tool_calls):
                tool_name = tc.function_name
                limit = _SEARCH_TOOL_LIMITS.get(tool_name) if self.search_mode else None
                used = searches_used if tool_name == "web_search" else reads_used
                if limit is not None and used >= limit:
                    message = f"The per-answer limit of {limit} {tool_name} calls has been reached."
                    raw = json.dumps({"error": message})
                    blocked_results[index] = (tool_name, {"error": message}, raw)
                    continue
                if self.search_mode and tool_name == "web_search":
                    searches_used += 1
                elif self.search_mode and tool_name == "read_url":
                    reads_used += 1
                allowed_calls.append(tc)
                allowed_indexes.append(index)

            # Process results and stream each tool_result SSE event immediately
            # as soon as its call completes (while keeping self.messages ordered
            # deterministically by original tool-call index).
            pending_images: list[tuple[str, str]] = []
            tool_messages_by_index: dict[int, dict] = {}

            def _handle_one_result(index: int, tc, item: tuple[str, dict, str]) -> list[str]:
                nonlocal emitted_image_count
                frames_out: list[str] = []
                name, parsed, raw = item
                if name == "web_search":
                    self.search_used = True
                is_error = bool(parsed.get("error") or parsed.get("exit_code", 0) != 0)
                status = "error" if is_error else "completed"
                clean_raw = raw
                item_sources_changed = False
                if isinstance(parsed, dict) and not is_error:
                    mutated = False
                    if name == "web_search" and parsed.get("status") in {"success", "partial"}:
                        if source_registry.annotate_web_search(parsed):
                            item_sources_changed = True
                        if any(isinstance(row, dict) and "citation_id" in row for row in (parsed.get("results") or [])):
                            mutated = True
                        if ToolExecutor.register_search_images(parsed, accumulated_images, limit=10):
                            mutated = True
                    elif name == "read_url":
                        if source_registry.annotate_read_url(parsed):
                            item_sources_changed = True
                        if "citation_id" in parsed:
                            mutated = True
                    if mutated:
                        clean_raw = json.dumps(parsed)
                if isinstance(parsed, dict) and "_attach_image_data_url" in parsed:
                    parsed_copy = dict(parsed)
                    data_url = parsed_copy.pop("_attach_image_data_url")
                    if isinstance(data_url, str) and data_url.startswith("data:"):
                        page = parsed_copy.get("page")
                        label = f"{parsed_copy.get('ref') or name}" + (f" (page {page})" if page is not None else "")
                        pending_images.append((label, data_url))
                    clean_raw = json.dumps(parsed_copy)
                frames_out.append(
                    sse_event(
                        "tool_result",
                        {
                            "id": tc.id,
                            "name": name,
                            "result": clean_raw,
                            "status": status,
                        },
                    )
                )
                if item_sources_changed:
                    frames_out.append(sse_event("sources", {"sources": source_registry.to_list()}))
                new_imgs = list(accumulated_images.values())[emitted_image_count:10]
                if new_imgs:
                    frames_out.append(sse_event("search_images", {"images": new_imgs, "append": True}))
                    emitted_image_count = min(len(accumulated_images), 10)
                tool_messages_by_index[index] = {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": _cap_tool_content(clean_raw),
                }
                return frames_out

            for blocked_index in sorted(blocked_results):
                for frame in _handle_one_result(
                    blocked_index, accumulated_tool_calls[blocked_index], blocked_results[blocked_index]
                ):
                    yield frame

            if allowed_calls:
                if ToolExecutor.execute is _REAL_TOOL_EXECUTE:
                    async for rel_idx, item, sandbox in ToolExecutor.execute_streaming(
                        allowed_calls,
                        sandbox,
                        chat_id,
                        self.loaded_skills,
                        user_id,
                    ):
                        orig_index = allowed_indexes[rel_idx]
                        for frame in _handle_one_result(orig_index, accumulated_tool_calls[orig_index], item):
                            yield frame
                else:
                    sandbox, executed_results = await ToolExecutor.execute(
                        allowed_calls,
                        sandbox,
                        chat_id,
                        self.loaded_skills,
                        user_id,
                    )
                    for orig_index, item in zip(allowed_indexes, executed_results):
                        for frame in _handle_one_result(orig_index, accumulated_tool_calls[orig_index], item):
                            yield frame

            for index in range(len(accumulated_tool_calls)):
                self.messages.append(tool_messages_by_index[index])

            if pending_images:
                labels = ", ".join(label for label, _ in pending_images)
                if self.model.startswith("ollama/"):
                    images_b64 = [data_url.split(",", 1)[1] for _, data_url in pending_images if "," in data_url]
                    if images_b64:
                        self.messages.append(
                            {
                                "role": "user",
                                "content": f"Attached image(s) from tool results: {labels}",
                                "images": images_b64,
                            }
                        )
                else:
                    content_parts: list[dict] = [
                        {"type": "text", "text": f"Attached image(s) from tool results: {labels}"}
                    ]
                    for _, data_url in pending_images:
                        content_parts.append({"type": "image_url", "image_url": {"url": data_url}})
                    self.messages.append({"role": "user", "content": content_parts})

            force_synthesis = self.search_mode and searches_used >= 5 and reads_used >= 2

        # Emit final image grid
        if accumulated_images:
            top = list(accumulated_images.values())[:10]
            if top:
                yield sse_event("search_images", {"images": top})


async def fetch_generation_cost(api_key: str, last_usage) -> None:
    """Fetch generation cost from OpenRouter if not already in stream."""
    if isinstance(last_usage, dict):
        gen_id = last_usage.get("generation_id")
        has_cost = last_usage.get("cost")
    else:
        gen_id = getattr(last_usage, "generation_id", None)
        has_cost = getattr(last_usage, "cost", None)
    if not last_usage or not gen_id or has_cost:
        return
    try:
        gen = await openrouter.get_generation(gen_id, api_key)
        if gen:
            if isinstance(last_usage, dict):
                last_usage["cost"] = gen.get("total_cost", 0.0) or 0.0
                if gen.get("native_tokens_prompt"):
                    last_usage["prompt_tokens"] = last_usage.get("prompt_tokens") or gen["native_tokens_prompt"]
                if gen.get("native_tokens_completion"):
                    last_usage["completion_tokens"] = (
                        last_usage.get("completion_tokens") or gen["native_tokens_completion"]
                    )
                last_usage["cached_tokens"] = last_usage.get("cached_tokens") or gen.get("native_tokens_cached", 0)
                last_usage["provider"] = last_usage.get("provider") or gen.get("provider_name", "")
            else:
                last_usage.cost = gen.get("total_cost", 0.0) or 0.0
                if gen.get("native_tokens_prompt"):
                    last_usage.prompt_tokens = last_usage.prompt_tokens or gen["native_tokens_prompt"]
                if gen.get("native_tokens_completion"):
                    last_usage.completion_tokens = last_usage.completion_tokens or gen["native_tokens_completion"]
                last_usage.cached_tokens = last_usage.cached_tokens or gen.get("native_tokens_cached", 0)
                last_usage.provider = last_usage.provider or gen.get("provider_name", "")
    except Exception:
        pass

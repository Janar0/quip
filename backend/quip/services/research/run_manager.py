"""Research-specific worker adapter over the shared ChatRun manager."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from quip.services.chat_runs import ChatRunManager, ChatRunSpec, RunExecutionContext, RunOutcome, read_run
from quip.services.completion.search_sources import _strip_model_sources_block
from quip.services.research.limits import ResearchLimits
from quip.services.research.sources import validated_search_sources
from quip.services.research.types import ResearchEvent


@dataclass(frozen=True)
class ResearchRunSpec:
    run: ChatRunSpec
    query: str
    model: str
    api_key: str = ""
    is_ollama: bool = False
    ollama_url: str = ""
    locale: str | None = None
    location: str | None = None
    history: list[dict] | None = None
    rag_context: str = ""
    research_model_resolved: bool = False
    generate_title_query: str | None = None


ResearchRunner = Callable[..., Awaitable[Any]]


class ResearchRunManager:
    def __init__(
        self,
        task_manager: ChatRunManager,
        *,
        runner: ResearchRunner | None = None,
        limits: ResearchLimits | None = None,
    ):
        self.task_manager = task_manager
        self.runner = runner
        self.limits = limits or ResearchLimits.from_config()

    async def start(self, spec: ResearchRunSpec):
        run = replace(spec.run, timeout_seconds=self.limits.max_runtime_seconds)
        state: dict[str, Any] = {
            "progress": [],
            "subagents": {},
            "errors": [],
            "sources": [],
            "search_images": [],
            "usage": {},
        }
        report_errors: list[str] = []
        subagent_progress_meta: dict[str, tuple[float, int]] = {}
        subagent_detail_lens: dict[str, int] = {}

        async def worker(context: RunExecutionContext) -> RunOutcome:
            snapshot_lock = asyncio.Lock()

            async def persist_snapshot(patch: dict[str, Any] | None = None) -> dict[str, Any]:
                await context.update_snapshot(**(patch if patch is not None else state))
                persisted = await read_run(
                    self.task_manager.session_factory,
                    run_id=run.run_id,
                    chat_id=run.chat_id,
                    user_id=run.user_id,
                )
                return persisted.get("snapshot", {}) if persisted else {}

            async def publish_snapshot(snapshot: dict[str, Any]) -> None:
                await context.emit({"type": "research_snapshot", "data": {"snapshot": snapshot}})

            async with snapshot_lock:
                initial_snapshot = await persist_snapshot()
                await publish_snapshot(initial_snapshot)

            async def emit(event: ResearchEvent) -> None:
                event_type, data = event.type, event.data or {}
                if event_type == "content":
                    await context.append_result(str(data.get("text") or ""))
                    await context.emit(event)
                    return

                async with snapshot_lock:
                    snapshot_changed = False
                    patch_keys: set[str] = set()
                    if event_type == "status":
                        progress = list(state["progress"])
                        progress.append(
                            {
                                "phase": str(data.get("phase") or "working")[:80],
                                "detail": str(data.get("detail") or "")[:500],
                                "sub_queries": [str(q)[:500] for q in (data.get("sub_queries") or [])[:12]],
                                "sources_found": data.get("sources_found"),
                            }
                        )
                        state["progress"] = progress[-40:]
                        snapshot_changed = True
                        patch_keys.add("progress")
                    elif event_type == "subagent_spawned":
                        agents = dict(state["subagents"])
                        tid = str(data.get("task_id") or "")[:80]
                        if tid:
                            agents[tid] = {
                                "task_id": tid,
                                "kind": str(data.get("kind") or "agent")[:40],
                                "status": "running",
                                "goal": str(data.get("goal") or "")[:300],
                            }
                            state["subagents"] = dict(list(agents.items())[-8:])
                            snapshot_changed = True
                            patch_keys.add("subagents")
                    elif event_type == "subagent_progress":
                        tid = str(data.get("task_id") or "")[:80]
                        chunk_text = str(data.get("detail") or "")
                        if tid and chunk_text:
                            agents = dict(state["subagents"])
                            existing_agent = agents.get(tid)
                            if existing_agent is not None:
                                combined = str(existing_agent.get("detail") or "") + chunk_text
                                tail = combined.encode("utf-8")[-600:].decode("utf-8", errors="ignore")
                                agents[tid] = {**existing_agent, "detail": tail}
                                state["subagents"] = agents
                                total_len = subagent_detail_lens.get(tid, 0) + len(chunk_text)
                                subagent_detail_lens[tid] = total_len
                                now = asyncio.get_running_loop().time()
                                last_at, last_len = subagent_progress_meta.get(tid, (0.0, 0))
                                if (now - last_at) >= 1.0 or (total_len - last_len) >= 200:
                                    snapshot_changed = True
                                    patch_keys.add("subagents")
                                    subagent_progress_meta[tid] = (now, total_len)
                    elif event_type in {"subagent_result", "subagent_error"}:
                        agents = dict(state["subagents"])
                        tid = str(data.get("task_id") or "")[:80]
                        if tid and tid in agents:
                            updated = {**agents[tid], "status": "error" if event_type.endswith("error") else "done"}
                            if event_type == "subagent_result":
                                res = data.get("result")
                                if isinstance(res, dict):
                                    preview = res.get("summary") or res.get("artifact") or ""
                                    if preview:
                                        updated["result"] = (
                                            str(preview).encode("utf-8")[:600].decode("utf-8", errors="ignore")
                                        )
                            else:
                                msg = str(data.get("message") or "A research agent failed")
                                updated["error"] = msg.encode("utf-8")[:500].decode("utf-8", errors="ignore")
                            agents[tid] = updated
                            state["subagents"] = agents
                            snapshot_changed = True
                            patch_keys.add("subagents")
                        if event_type.endswith("error"):
                            message = str(data.get("message") or "A research agent failed")[:1000]
                            report_errors.append(message)
                            state["errors"] = (state["errors"] + [{"message": message}])[-20:]
                            snapshot_changed = True
                            patch_keys.add("errors")
                    elif event_type == "sources":
                        existing = list(state["sources"])
                        idx_by_url = {source.get("url"): i for i, source in enumerate(existing) if source.get("url")}
                        incoming = data.get("sources", [])
                        for source in incoming[:50] if isinstance(incoming, list) else []:
                            if not isinstance(source, dict) or not source.get("url"):
                                continue
                            url = source["url"]
                            if url in idx_by_url:
                                existing[idx_by_url[url]] = {**existing[idx_by_url[url]], **source}
                            elif len(existing) < 50:
                                idx_by_url[url] = len(existing)
                                existing.append(dict(source))
                        state["sources"] = existing[:50]
                        snapshot_changed = True
                        patch_keys.add("sources")
                    elif event_type == "search_images":
                        incoming = data.get("images") or []
                        if not data.get("append", True):
                            existing_imgs: list[dict[str, Any]] = []
                            seen_srcs: set[str] = set()
                        else:
                            existing_imgs = list(state["search_images"])
                            seen_srcs = {img.get("img_src") for img in existing_imgs if isinstance(img, dict)}
                        for img in incoming if isinstance(incoming, list) else []:
                            if not isinstance(img, dict):
                                continue
                            src = img.get("img_src")
                            if src and src not in seen_srcs and len(existing_imgs) < 10:
                                existing_imgs.append(dict(img))
                                seen_srcs.add(src)
                        state["search_images"] = existing_imgs[:10]
                    elif event_type == "usage":
                        state["usage"] = {
                            key: data.get(key)
                            for key in (
                                "prompt_tokens",
                                "completion_tokens",
                                "cached_tokens",
                                "cost",
                                "provider",
                                "generation_id",
                                "subagent_generations",
                            )
                            if data.get(key) is not None
                        }
                        snapshot_changed = True
                        patch_keys.add("usage")
                    elif event_type == "error":
                        message = str(data.get("message") or "Research encountered an error")[:1000]
                        report_errors.append(message)
                        state["errors"] = (state["errors"] + [{"message": message}])[-20:]
                        snapshot_changed = True
                        patch_keys.add("errors")

                    if snapshot_changed:
                        snapshot_patch = {key: state[key] for key in patch_keys}
                        snapshot = await persist_snapshot(snapshot_patch)
                        if event_type == "sources":
                            event = ResearchEvent("sources", {"sources": snapshot.get("sources", [])})
                        elif event_type == "status" and snapshot.get("progress"):
                            event = ResearchEvent("status", snapshot["progress"][-1])
                        await context.emit(event)
                        await publish_snapshot(snapshot)
                        return

                await context.emit(event)

            try:
                if self.runner is None:
                    from quip.services.research.orchestrator import run_deep_research

                    await run_deep_research(
                        query=spec.query,
                        emit=emit,
                        model=spec.model,
                        api_key=spec.api_key,
                        is_ollama=spec.is_ollama,
                        ollama_url=spec.ollama_url,
                        locale=spec.locale,
                        location=spec.location,
                        cancel_event=context.cancel_event,
                        limits=self.limits,
                        steering_reader=context.take_steering,
                        user_id=run.user_id,
                        chat_id=str(run.chat_id),
                        history=spec.history,
                        rag_context=spec.rag_context,
                    )
                else:
                    result = await self.runner(
                        context,
                        query=spec.query,
                        emit=emit,
                        model=spec.model,
                        limits=self.limits,
                    )
                    if isinstance(result, dict):
                        async with snapshot_lock:
                            if result.get("error"):
                                report_errors.append(str(result["error"])[:1000])
                            if result.get("status") in {"partial", "failed"} and result.get("error"):
                                state["errors"] = (state["errors"] + [{"message": result["error"][:1000]}])[-20:]
                                await publish_snapshot(await persist_snapshot({"errors": state["errors"]}))
            except asyncio.CancelledError:
                context.final_outcome = RunOutcome(
                    status="cancelled",
                    usage=state["usage"] or None,
                    subagent_generations=state["usage"].get("subagent_generations", []),
                    search_images=list(state["search_images"]) or None,
                    sources=list(state["sources"]) or None,
                )
                raise
            except Exception as exc:  # noqa: BLE001
                message = str(exc)[:1000]
                async with snapshot_lock:
                    report_errors.append(message)
                    state["errors"] = (state["errors"] + [{"message": message}])[-20:]
                    await publish_snapshot(await persist_snapshot({"errors": state["errors"]}))
                await context.emit({"type": "error", "data": {"message": message}})

            if context.report:
                cleaned = _strip_model_sources_block(context.report)
                if cleaned != context.report:
                    context.report = cleaned
                    await context.emit({"type": "content_replace", "data": {"text": cleaned}})

            has_report = bool(context.report.strip())
            status = (
                "partial"
                if report_errors and has_report
                else "failed"
                if report_errors and not has_report
                else "completed"
            )
            return RunOutcome(
                status=status,
                error="; ".join(report_errors[:3])[:4000] if report_errors else None,
                usage=state["usage"] or None,
                subagent_generations=state["usage"].get("subagent_generations", []),
                search_images=list(state["search_images"]) or None,
                sources=list(state["sources"]) or None,
            )

        return await self.task_manager.start(run, worker)


def collect_search_sources(result_json: str) -> list[dict[str, str]]:
    return validated_search_sources(result_json)

import asyncio
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

from quip.providers.openrouter import UsageInfo
from quip.services.completion.search_sources import SourceRegistry

_admitted_reservations: ContextVar[dict[int, float]] = ContextVar("research_admitted_reservations", default={})


class ResearchLimitReached(RuntimeError):
    """Raised before a new provider/tool call would cross a run bound."""


# --- Events ---


@dataclass
class ResearchEvent:
    """Queued event — either a status update or a content chunk."""

    type: str
    data: dict = field(default_factory=dict)


StatusCallback = Callable[[ResearchEvent], Awaitable[None]]


# --- Session state ---


@dataclass
class SubAgentHandle:
    task_id: str
    kind: str  # "search" | "sandbox" | "artifact"
    task: asyncio.Task
    status: str = "running"  # running | done | error | cancelled
    result: dict | None = None
    usage: UsageInfo | None = None
    started_at: float = field(default_factory=time.monotonic)


@dataclass
class ResearchSession:
    query: str
    emit: StatusCallback
    model: str
    is_ollama: bool
    api_key: str
    ollama_url: str
    locale: str | None = None
    location: str | None = None
    max_child_agents: int = 8
    max_concurrent_agents: int = 3
    max_runtime_seconds: int = 600
    max_cost_usd: float = 1.0
    max_orchestrator_rounds: int = 20
    max_subagent_rounds: int = 15
    max_web_searches: int = 100
    steering_reader: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None
    user_id: uuid.UUID | None = None
    chat_id: str | None = None
    reserved_cost: float = 0.0
    min_call_reservation_usd: float = 0.05
    source_registry: SourceRegistry = field(default_factory=SourceRegistry)
    search_images: dict[str, dict] = field(default_factory=dict)

    handles: dict[str, SubAgentHandle] = field(default_factory=dict)
    result_queue: asyncio.Queue = field(default_factory=asyncio.Queue)
    cancel_scope: asyncio.Event = field(default_factory=asyncio.Event)
    total_usage: UsageInfo = field(default_factory=UsageInfo)
    subagent_generations: list[str] = field(default_factory=list)
    web_search_count: int = 0
    loaded_skills: set[str] = field(default_factory=set)
    spawned_children: int = 0
    started_at: float = field(default_factory=time.monotonic)
    child_slots: asyncio.Semaphore = field(init=False)
    provider_call_lock: asyncio.Lock = field(default_factory=asyncio.Lock, init=False)
    _active_reservations: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.child_slots = asyncio.Semaphore(max(1, self.max_concurrent_agents))

    def ensure_can_start_call(self) -> None:
        if self.cancel_scope.is_set():
            raise asyncio.CancelledError
        if time.monotonic() - self.started_at >= self.max_runtime_seconds:
            raise ResearchLimitReached("research runtime limit reached")
        own_reservation = _admitted_reservations.get().get(id(self), 0.0)
        effective_reserved = max(0.0, self.reserved_cost - own_reservation)
        if self.total_usage.cost + effective_reserved >= self.max_cost_usd:
            raise ResearchLimitReached("research known-cost limit reached")

    @asynccontextmanager
    async def admit_provider_call(self, estimated_cost: float | None = None) -> AsyncIterator[None]:
        """Admit concurrent provider streams using bounded in-flight cost reservations."""
        async with self.provider_call_lock:
            self.ensure_can_start_call()
            remaining = max(0.0, self.max_cost_usd - (self.total_usage.cost + self.reserved_cost))
            reservation = min(max(estimated_cost or 0.0, self.min_call_reservation_usd), remaining)
            self.reserved_cost += reservation
            self._active_reservations += 1
        current = _admitted_reservations.get()
        token = _admitted_reservations.set({**current, id(self): current.get(id(self), 0.0) + reservation})
        try:
            yield
        finally:
            _admitted_reservations.reset(token)
            async with self.provider_call_lock:
                self._active_reservations = max(0, self._active_reservations - 1)
                if self._active_reservations == 0:
                    self.reserved_cost = 0.0
                else:
                    self.reserved_cost = max(0.0, self.reserved_cost - reservation)

    def reserve_child(self) -> bool:
        if self.cancel_scope.is_set() or self.spawned_children >= self.max_child_agents:
            return False
        self.spawned_children += 1
        return True

    def next_task_id(self, kind: str) -> str:
        return f"{kind}-{uuid.uuid4().hex[:8]}"

    def add_usage(self, u: UsageInfo | None) -> None:
        if not u:
            return
        self.total_usage.prompt_tokens += u.prompt_tokens
        self.total_usage.completion_tokens += u.completion_tokens
        self.total_usage.cached_tokens += u.cached_tokens
        self.total_usage.cost += u.cost or 0.0
        if u.generation_id:
            self.subagent_generations.append(u.generation_id)
        if u.provider and not self.total_usage.provider:
            self.total_usage.provider = u.provider

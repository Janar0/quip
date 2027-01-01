"""System prompt assembly: skills index, RAG context, locale, geo."""

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from quip.core.config import get_bool_setting, get_setting
from quip.models.user import User
from quip.services.geo import client_ip, format_location, resolve
from quip.services.rag import format_rag_context, retrieve_context
from quip.services.skill_store import (
    build_enabled_skills,
    build_gated_tools_for_api,
    build_tools_for_api,
    get_skill,
    list_skill_index,
)
from quip.services.tools import (
    GATED_TOOL_MAP,
    GENERATE_IMAGE_TOOL,
    GENERATE_MUSIC_TOOL,
    GET_DOCUMENT_IMAGE_TOOL,
    LOAD_SKILL_TOOL,
    READ_URL_TOOL,
    SANDBOX_TOOLS,
    SEARCH_TOOLS,
    WIDGET_TOOL,
)

logger = logging.getLogger(__name__)


class PromptBuilder:
    """Assembles the system prompt and resolves runtime context."""

    @staticmethod
    def resolve_runtime_context(request, user: User) -> tuple[str | None, str | None]:
        """Return (locale, location) for the current request."""
        header = request.headers.get("accept-language", "")
        locale: str | None = None
        user_settings = user.settings or {}
        locale = user_settings.get("locale")
        if not locale and header:
            first = header.split(",")[0].split(";")[0].strip()
            if first:
                locale = first.split("-")[0] or None
        ip = client_ip(request)
        location = format_location(resolve(ip)) if ip else None
        return locale, location

    @staticmethod
    def build(
        tool_gating_enabled: bool,
        locale: str | None,
        location: str | None,
        search_enabled: bool,
        search_mode: bool,
        sandbox_available: bool,
    ) -> str:
        """Assemble the system prompt with skills and runtime context."""
        enabled_skills = build_enabled_skills(
            search_mode=search_mode,
            search_enabled=search_enabled,
            sandbox_available=sandbox_available,
        )

        if tool_gating_enabled:
            role = (
                "You are QUIP, a helpful AI assistant. "
                "The `load_skill` tool is always available — use it to get detailed instructions "
                "and unlock heavy tools when needed. "
            )
            gated_capabilities = []
            if sandbox_available:
                gated_capabilities.append("sandbox")
            for cap in ("image_generation", "music_generation"):
                if cap in enabled_skills:
                    gated_capabilities.append(cap)
            if gated_capabilities:
                role += (
                    f"Some capabilities ({', '.join(gated_capabilities)}) require you to call "
                    "`load_skill` first — their tools appear only after you load the skill and "
                    "read its instructions. "
                )
            direct_parts = ["Artifacts", "widgets"]
            if search_enabled and "web_search" in enabled_skills:
                direct_parts.insert(0, "`web_search`")
            role += (
                f"{', '.join(direct_parts)} are available directly (no `load_skill` needed). "
                "When the user's message contains an http/https URL, call `read_url` on it "
                "to fetch its content before answering."
            )
        else:
            progressive_caps = []
            if sandbox_available:
                progressive_caps.append("`sandbox`")
            for cap in ("image_generation", "music_generation"):
                if cap in enabled_skills:
                    progressive_caps.append(f"`{cap}`")
            role = "You are QUIP, a helpful AI assistant. "
            if search_enabled and "web_search" in enabled_skills:
                role += (
                    "`web_search` is ready directly — do not call `load_skill('web_search')`. "
                    "`read_url` unlocks automatically when a URL is shared or after searching. "
                )
            if progressive_caps:
                role += (
                    f"Call `load_skill(name)` to unlock {', '.join(progressive_caps)} tools or fetch "
                    "widget/artifact instructions when needed. "
                )
            else:
                role += "Use `load_skill(name)` when you need detailed widget or artifact instructions. "
            role += (
                "When the user's message contains an http/https URL, call `read_url` on it "
                "to fetch its content before answering."
            )

        role += (
            " Prefer built-in widgets when they fit, or call "
            '`use_widget(name="custom", data={title, html, css, js})` '
            "for custom inline interactive cards. "
            "When the user asks to create a website, landing page, news mockup, web page, "
            "interactive web app, game, or UI prototype, output it directly as an HTML artifact: "
            '`<artifact identifier="short-slug" type="html" title="Descriptive Title"><!DOCTYPE html>...</artifact>` '
            "(never wrap `<artifact>` in a code fence, and do NOT save it as a sandbox download unless "
            "the user explicitly asks for a downloadable file). "
            "You can embed generated images (`/api/images/...` from `[Generated image URLs: ...]`) or "
            "uploaded images (`/api/files/...` from `[Uploaded image URLs: ...]`) directly in "
            '`<img src="...">` inside HTML artifacts — QUIP resolves them automatically in the side '
            "preview panel, new tab, and standalone downloads."
        )

        parts: list[str] = [role]

        if not search_enabled:
            parts.append(
                "Web search is disabled for this request. Do not claim or imply that you searched "
                "the web or verified current information."
            )

        if sandbox_available:
            file_rule = (
                "When the user asks to create or export a downloadable document/data file (docx, pdf, xlsx, pptx, "
                "csv, txt, md, zip, etc.), use the `sandbox` skill (call `load_skill('sandbox')` first "
                "if sandbox tools are not yet loaded) to generate the actual file in the workspace. "
                'For websites, landing pages, or interactive HTML pages, prefer `<artifact type="html" ...>` '
                "so the user can preview it live in the side panel and open/download it directly. "
                "Never fabricate `sandbox:/` or `/mnt/data/` download links for files you did not actually create with a tool."
            )
            parts.append(file_rule)
        else:
            parts.append(
                "Sandbox file execution is unavailable for this request. Do not claim you created "
                "a downloadable file and never output `sandbox:/` or `/mnt/data/` download links."
            )

        rt_lines = [f"Current date: {datetime.now(UTC).date().isoformat()}."]
        if locale:
            rt_lines.append(
                f"User interface language: {locale}. Answer in this language unless the user writes in another."
            )
        if location:
            rt_lines.append(
                f"Approximate user location: {location}. Use local units, currency, and conventions when relevant."
            )
        parts.append("\n".join(rt_lines))

        # Fast-search mode: inject full skill body directly (no lazy
        # load_skill round-trip) only when user explicitly asks search mode.
        # In normal mode, exclude `web_search` from the lazy index because the
        # tool is directly available on Round 1 (avoiding a wasted load_skill call).
        if search_mode and "fast_search" in enabled_skills:
            skill = get_skill("fast_search")
            if skill and skill.prompt_instructions:
                parts.append(skill.prompt_instructions)
            lazy_skills = enabled_skills - {"fast_search", "web_search"}
        else:
            lazy_skills = enabled_skills - ({"web_search"} if search_enabled else set())

        index = list_skill_index(lazy_skills)
        if index:
            parts.append("Available skills:\n" + index)

        if search_mode:
            parts.append(
                "SEARCH CITATIONS: Cite only claims supported by returned search results, using the exact "
                "numeric `citation_id` values ([1], [2], etc.) returned in `web_search` and `read_url` tool "
                "results. Search result links are evidence to evaluate, not proof of every claim; do not imply "
                "every returned page was opened or read. Do NOT write a Sources/Источники block or list source "
                "URLs yourself. Quip renders validated sources automatically."
            )
        elif "web_search" in enabled_skills or "fast_search" in enabled_skills:
            parts.append(
                "SEARCH CITATION RULE: When you use `web_search` or `read_url`, cite every non-obvious "
                "web-grounded claim inline using the exact `citation_id` numbers ([1], [2], etc.) returned in "
                "the tool JSON results. Do NOT write a Sources/Источники block or list source URLs at the end "
                "— Quip renders validated sources automatically. Only present what the tools actually returned.\n"
                "SEARCH IMAGES: Only set `include_images=true` on `web_search` when photos genuinely add visual "
                "value (places, landmarks, products, dishes, architecture, wildlife, portraits — NOT quotes, "
                "news briefs, code, or numbers). When images are returned, embed only 1–3 relevant ones inline "
                "with `![short caption](search-image:K)` beside the matching paragraph (or `![](search-image:all)` "
                "only for a multi-photo gallery). Skip off-topic or cropped screenshot images."
            )

        admin = get_setting("system_prompt", "").strip()
        if admin:
            parts.append(admin)

        return "\n\n".join(parts)

    @staticmethod
    async def inject_rag(
        system_prompt: str,
        user_message: str,
        chat_id,
        user_id,
        inlined_doc_file_ids: set[str],
        db: AsyncSession,
        workspace_id=None,
    ) -> str:
        """Append RAG context to system prompt if enabled and chunks available."""
        if not get_bool_setting("rag_enabled", True):
            return system_prompt
        try:
            rag_chunks = await retrieve_context(
                user_message,
                chat_id,
                user_id,
                db,
                workspace_id=workspace_id,
            )
            if inlined_doc_file_ids:
                rag_chunks = [c for c in rag_chunks if c.get("file_id") not in inlined_doc_file_ids]
            if rag_chunks:
                rag_context = format_rag_context(rag_chunks)
                prompt = (system_prompt + "\n\n" + rag_context).strip()
                logger.info(
                    "RAG: injected %d chunks (%d chars) into prompt for chat=%s",
                    len(rag_chunks),
                    len(rag_context),
                    str(chat_id)[:8],
                )
                return prompt
        except Exception as e:
            logger.warning(f"RAG retrieval failed: {e}")
        return system_prompt

    @staticmethod
    def resolve_model(
        model: str,
        search_mode: bool = False,
        research_mode: bool = False,
    ) -> str:
        """Resolve effective model with optional overrides."""
        if research_mode:
            _rm = get_setting("research_model", "")
            if _rm:
                return _rm
        if search_mode:
            _sm = get_setting("search_model", "")
            if _sm:
                return _sm
        return model

    @staticmethod
    def build_tools(
        tool_gating_enabled: bool,
        loaded_skills: set[str],
        search_mode: bool,
        search_enabled: bool,
        sandbox_available: bool,
        *,
        has_urls: bool = False,
        has_attachments: bool = False,
        has_doc_images: bool = False,
        search_used: bool = False,
    ) -> list[dict]:
        """Build the lean progressive tool list for API requests."""
        base_tools = [LOAD_SKILL_TOOL, WIDGET_TOOL]
        if has_urls or search_used or search_mode:
            base_tools.append(READ_URL_TOOL)
        if has_doc_images:
            base_tools.append(GET_DOCUMENT_IMAGE_TOOL)

        if tool_gating_enabled and not search_mode:
            return build_gated_tools_for_api(
                base_tools=base_tools,
                unlocked_gates=loaded_skills,
                gated_tool_map=GATED_TOOL_MAP,
                search_tools=SEARCH_TOOLS,
                search_enabled=search_enabled,
            )
        return build_tools_for_api(
            base_tools=base_tools,
            image_tool=GENERATE_IMAGE_TOOL,
            music_tool=GENERATE_MUSIC_TOOL,
            sandbox_tools=SANDBOX_TOOLS,
            search_tools=SEARCH_TOOLS,
            search_mode=search_mode,
            search_enabled=search_enabled,
            sandbox_available=sandbox_available,
            unlocked_skills=loaded_skills,
            has_attachments=has_attachments,
        )

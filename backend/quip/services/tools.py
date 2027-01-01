"""Tool definitions and dispatch for OpenRouter/Ollama function calling.

Tool descriptions are intentionally terse. Detailed usage instructions live in
the skill registry (services/skill_store.py) and are fetched on demand via the
`load_skill` tool. This keeps the default tool payload small.
"""

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from quip.providers.openrouter import ToolCallDelta
from quip.services.sandbox import SandboxManager

logger = logging.getLogger(__name__)


async def _record_media_usage(db, user_id, chat_id: str, model: str, cost) -> None:
    """Best-effort UsageLog persistence for media generation tool calls."""
    if db is None or user_id is None or not model:
        return
    try:
        numeric_cost = float(cost or 0)
    except (TypeError, ValueError):
        return
    if numeric_cost <= 0:
        return
    from quip.models.usage import UsageLog

    try:
        uid = UUID(user_id) if isinstance(user_id, str) else user_id
        cid = None
        if chat_id:
            try:
                cid = UUID(str(chat_id))
            except (ValueError, TypeError):
                cid = None
        db.add(
            UsageLog(
                user_id=uid,
                chat_id=cid,
                message_id=None,
                model=model,
                provider="openrouter",
                prompt_tokens=0,
                completion_tokens=0,
                cached_tokens=0,
                cost=Decimal(str(numeric_cost)),
            )
        )
        await db.commit()
    except Exception as exc:
        try:
            await db.rollback()
        except Exception:
            pass
        logger.warning("Failed to record media usage log for %s: %s", model, exc)


SANDBOX_TOOL_NAMES = {
    "sandbox_execute",
    "sandbox_install",
    "sandbox_write_file",
    "sandbox_read_file",
    "sandbox_list_files",
}


GET_DOCUMENT_IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "get_document_image",
        "description": (
            "Fetch and visually attach an image referenced in retrieved document context "
            "(e.g. when a chunk contains `[image: img_3]`). Use when visual content is needed "
            "beyond the OCR/extracted text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "ref": {"type": "string", "description": "Image ref like 'img_3' from the chunk text"},
                "file_id": {"type": "string", "description": "Source document file_id"},
            },
            "required": ["ref", "file_id"],
        },
    },
}


LOAD_SKILL_TOOL = {
    "type": "function",
    "function": {
        "name": "load_skill",
        "description": (
            "Fetch detailed instructions and unlock tools for a named skill from the skill registry "
            "(e.g. `sandbox`, `image_generation`, `music_generation`, `artifact_plot`, or a widget schema)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The skill name, from the 'Available skills' index in the system prompt.",
                },
            },
            "required": ["name"],
        },
    },
}


SANDBOX_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "sandbox_execute",
            "description": (
                "Run code in an isolated sandbox (Python/Node/bash). "
                "USE ONLY: real computation, file generation, data analysis, processing uploaded files. "
                "DO NOT USE: simple questions needing only text answers. "
                "Call load_skill('sandbox') for full usage instructions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "The code to execute"},
                    "language": {
                        "type": "string",
                        "enum": ["python", "javascript", "bash"],
                        "description": "Programming language",
                    },
                },
                "required": ["code", "language"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sandbox_install",
            "description": "Install packages in the sandbox. See load_skill('sandbox').",
            "parameters": {
                "type": "object",
                "properties": {
                    "packages": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Package names to install",
                    },
                    "manager": {
                        "type": "string",
                        "enum": ["pip", "npm"],
                        "default": "pip",
                        "description": "Package manager",
                    },
                },
                "required": ["packages"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sandbox_write_file",
            "description": "Write a file to the sandbox workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to workspace root"},
                    "content": {"type": "string", "description": "File content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sandbox_read_file",
            "description": "Read a file from the sandbox workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to workspace root"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sandbox_list_files",
            "description": "List files in the sandbox workspace directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path relative to workspace root",
                        "default": ".",
                    },
                },
            },
        },
    },
]

SEARCH_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the web for current or verifiable facts (news, weather, prices, versions, dates). "
                "For straightforward facts, 1 focused query is enough — answer directly from snippets "
                "unless a key detail is missing. Do not use for stable general knowledge or arithmetic."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query — specific and concise",
                    },
                    "include_images": {
                        "type": "boolean",
                        "default": False,
                        "description": (
                            "Set true ONLY when photos genuinely add visual value (places, landmarks, "
                            "products, dishes, architecture, wildlife, portraits). Leave false for "
                            "news summaries, quotes, code, prices, or text-only facts."
                        ),
                    },
                },
                "required": ["query"],
            },
        },
    },
]

READ_URL_TOOL = {
    "type": "function",
    "function": {
        "name": "read_url",
        "description": (
            "Fetch the full content of a web page. "
            "Use proactively when the user shares an http/https link in their message. "
            "Also use to read a specific page from search results."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "The URL to fetch",
                },
            },
            "required": ["url"],
        },
    },
}

GENERATE_MUSIC_TOOL = {
    "type": "function",
    "function": {
        "name": "generate_music",
        "description": (
            "Generate AI music or audio. "
            "USE ONLY: user explicitly asks for music, audio, or sound generation. "
            "Call load_skill('music_generation') for full usage instructions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Detailed description of the music: genre, instruments, BPM, mood, atmosphere",
                },
            },
            "required": ["prompt"],
        },
    },
}

GENERATE_IMAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "generate_image",
        "description": (
            "Generate or edit images with AI. "
            "USE ONLY: user explicitly asks to create, draw, visualize, edit, or transform an image. "
            "DO NOT USE: textual or data-only questions. "
            "Call load_skill('image_generation') for full usage instructions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "Text description of the image to generate or edit",
                },
                "image_urls": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional: URLs of reference images to edit or style-transfer from",
                },
                "aspect_ratio": {
                    "type": "string",
                    "enum": ["1:1", "16:9", "9:16", "4:3", "3:4"],
                    "description": "Aspect ratio of the output image (default: 1:1)",
                },
                "image_size": {
                    "type": "string",
                    "enum": ["0.5K", "1K", "2K", "4K"],
                    "description": "Resolution (default: 1K)",
                },
                "hidden": {
                    "type": "boolean",
                    "description": (
                        "If true, the generated image is NOT rendered as a standalone preview in the chat. "
                        "Use this when you plan to embed the image into a widget (e.g. recipe hero) or "
                        "insert it inline in your text yourself via markdown. Default: false."
                    ),
                },
            },
            "required": ["prompt"],
        },
    },
}

WIDGET_TOOL = {
    "type": "function",
    "function": {
        "name": "use_widget",
        "description": (
            "Render a visual widget card. Pass params for API widgets, data for built-in widgets "
            "(call load_skill(name) first if you need the schema), or name='custom' with "
            "data={title?, html, css?, js?} using QUIP CSS vars (--quip-bg, --quip-bg-raised, "
            "--quip-text, --quip-text-dim, --quip-border, --quip-link)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Widget template name from the skill index, or 'custom' for an inline ad-hoc widget",
                },
                "params": {
                    "type": "object",
                    "description": "Query parameters for API widgets",
                },
                "data": {
                    "type": "object",
                    "description": "Complete data object for content widgets, or {title?, html, css?, js?} when name='custom'",
                },
            },
            "required": ["name"],
        },
    },
}


# Mapping from skill ID to the list of tool dicts unlocked on demand via load_skill
# (or auto-unlocked by context, e.g. sandbox when files are attached).
# web_search is NEVER gated behind load_skill so searches start on Round 1 immediately.
GATED_TOOL_MAP: dict[str, list[dict]] = {
    "sandbox": list(SANDBOX_TOOLS),
    "image_generation": [dict(GENERATE_IMAGE_TOOL)],
    "music_generation": [dict(GENERATE_MUSIC_TOOL)],
}


@dataclass
class AccumulatedToolCall:
    """A complete tool call accumulated from streaming deltas."""

    index: int = 0
    id: str = ""
    function_name: str = ""
    function_arguments: str = ""


def accumulate_tool_calls(accumulated: list[AccumulatedToolCall], deltas: list[ToolCallDelta]) -> None:
    """Merge streaming tool call deltas into accumulated tool calls."""
    for delta in deltas:
        # Find or create the accumulated entry for this index
        existing = None
        for tc in accumulated:
            if tc.index == delta.index:
                existing = tc
                break

        if existing is None:
            existing = AccumulatedToolCall(index=delta.index)
            accumulated.append(existing)

        # Merge fields — id and name come once, arguments accumulate
        if delta.id:
            existing.id = delta.id
        if delta.function_name:
            existing.function_name = delta.function_name
        existing.function_arguments += delta.function_arguments


def _normalize_widget_strings(obj):
    """Convert literal backslash-n sequences into real newlines recursively.
    Models sometimes emit "\\n" inside JSON string values instead of "\n"."""
    if isinstance(obj, str):
        return obj.replace("\\n", "\n").replace("\\t", "\t")
    if isinstance(obj, list):
        return [_normalize_widget_strings(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _normalize_widget_strings(v) for k, v in obj.items()}
    return obj


async def execute_tool_call(
    manager: SandboxManager,
    sandbox,
    chat_id: str,
    tool_name: str,
    arguments_json: str,
    db=None,
    loaded_skills: set[str] | None = None,
    user_id=None,
) -> str:
    """Dispatch a tool call to the sandbox manager. Returns JSON result string."""
    try:
        args = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError:
        return json.dumps({"error": f"Invalid JSON arguments: {arguments_json[:200]}"})

    try:
        # Skill registry lookup — returns full skill body as tool result
        if tool_name == "load_skill":
            from quip.core.config import get_bool_setting
            from quip.services.skill_store import get_skill

            name = args.get("name", "").strip()
            if not name:
                return json.dumps({"error": "missing skill name"})
            if name in ("web_search", "fast_search") and not get_bool_setting("search_enabled", False):
                return json.dumps({"error": "web search is disabled"})
            if loaded_skills is not None and name in loaded_skills:
                return json.dumps(
                    {
                        "skill": name,
                        "already_loaded": True,
                        "hint": "You already loaded this skill earlier in the conversation — see the previous tool result.",
                    }
                )
            skill = get_skill(name)
            if not skill or not skill.enabled or skill.is_internal:
                return json.dumps({"error": f"unknown skill: {name}"})
            if name == "sandbox" and not getattr(manager, "available", True):
                return json.dumps({"error": "sandbox is currently unavailable"})
            if loaded_skills is not None:
                loaded_skills.add(name)
            result = {"skill": skill.id, "instructions": skill.prompt_instructions}
            if skill.category == "widget" and skill.data_schema:
                result["data_schema"] = skill.data_schema
                result["widget_type"] = skill.type
            return json.dumps(result)

        if tool_name == "get_document_image":
            import base64 as _b64
            from uuid import UUID as _UUID

            from sqlalchemy import select as _select

            from quip.models.file import DocumentImage, File
            from quip.routers.files import UPLOAD_DIR, _normalize_image

            ref = (args.get("ref") or "").strip()
            file_id_raw = (args.get("file_id") or "").strip()
            if not ref or not file_id_raw:
                return json.dumps({"error": "missing ref or file_id"})
            try:
                fid = _UUID(file_id_raw)
            except ValueError:
                return json.dumps({"error": "invalid file_id"})

            if db is None:
                return json.dumps({"error": "no db session"})
            if user_id is None:
                return json.dumps({"error": "user context required"})
            res = await db.execute(
                _select(DocumentImage)
                .join(File, DocumentImage.file_id == File.id)
                .where(
                    DocumentImage.file_id == fid,
                    DocumentImage.ref == ref,
                    File.user_id == user_id,
                )
            )
            img = res.scalar_one_or_none()
            if not img:
                return json.dumps({"error": f"image not found: {ref}"})
            try:
                blob = (UPLOAD_DIR / img.storage_path).read_bytes()
            except Exception as e:
                return json.dumps({"error": f"read failed: {e}"})
            mime = img.mime or "image/png"
            normalized = _normalize_image(blob, mime)
            data_url = f"data:{mime};base64,{_b64.b64encode(normalized).decode('ascii')}"
            return json.dumps(
                {
                    "status": "ok",
                    "ref": ref,
                    "file_id": file_id_raw,
                    "page": img.page,
                    "mime": mime,
                    "bytes": len(normalized),
                    "_attach_image_data_url": data_url,
                }
            )

        # Search tools (no sandbox needed)
        if tool_name == "web_search":
            from quip.core.config import get_bool_setting
            from quip.services.search import web_search
            from quip.services.skill_store import get_skill

            if not get_bool_setting("search_enabled", False):
                return json.dumps({"error": "web search is disabled"})
            ws_skill = get_skill("web_search")
            if not ws_skill or not ws_skill.enabled:
                return json.dumps({"error": "web_search skill is disabled"})

            query = args.get("query", "")
            include_images = bool(args.get("include_images", False))
            response = await web_search(query, include_images=include_images)
            result = {
                "status": response.status,
                "results": [
                    {"title": r.title, "url": r.url, "snippet": r.snippet, "content": r.content}
                    for r in response.results
                ],
                "images": [
                    {
                        "img_src": i.img_src,
                        "thumbnail_src": getattr(i, "thumbnail_src", "") or "",
                        "source_url": i.source_url,
                        "title": i.title,
                    }
                    for i in response.images
                ],
            }
            if response.error:
                result["error"] = response.error
            if response.warning:
                result["warning"] = response.warning
            if response.status == "no_results":
                result["message"] = f"No usable web results were found for: {query}"
            return json.dumps(result)

        elif tool_name == "read_url":
            from quip.services.scraper import read_url_with_meta

            result = await read_url_with_meta(args.get("url", ""))
            return json.dumps({"url": result.url, "title": result.title, "content": result.content})

        # Sandbox tools
        elif tool_name in SANDBOX_TOOL_NAMES:
            from quip.services.skill_store import get_skill

            sb_skill = get_skill("sandbox")
            if not sb_skill or not sb_skill.enabled:
                return json.dumps({"error": "sandbox skill is disabled"})

            if tool_name == "sandbox_execute":
                result = await manager.execute(
                    sandbox,
                    chat_id,
                    code=args.get("code", ""),
                    language=args.get("language", "python"),
                )
                return json.dumps(
                    {
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "exit_code": result.exit_code,
                        "files_created": result.files_created,
                    }
                )

            elif tool_name == "sandbox_install":
                result = await manager.install_packages(
                    sandbox,
                    packages=args.get("packages", []),
                    manager=args.get("manager", "pip"),
                    db=db,
                )
                return json.dumps(
                    {
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "exit_code": result.exit_code,
                    }
                )

            elif tool_name == "sandbox_write_file":
                raw_path = (args.get("path") or "").strip().lstrip("/")
                if not raw_path:
                    return json.dumps({"error": "missing file path"})
                content = args.get("content", "")
                await manager.write_file(sandbox, chat_id, raw_path, content.encode())
                return json.dumps({"status": "ok", "path": raw_path, "files_created": [raw_path]})

            elif tool_name == "sandbox_read_file":
                data = await manager.read_file(sandbox, chat_id, args["path"])
                # Try text, fall back to indicating binary
                try:
                    text = data.decode("utf-8")
                    if len(text) > 50000:
                        text = text[:50000] + "\n... (truncated)"
                    return json.dumps({"content": text, "path": args["path"]})
                except UnicodeDecodeError:
                    return json.dumps({"content": f"(binary file, {len(data)} bytes)", "path": args["path"]})

            elif tool_name == "sandbox_list_files":
                files = await manager.list_files(sandbox, chat_id, args.get("path", "."))
                return json.dumps(
                    {"files": [{"name": f.name, "path": f.path, "size": f.size, "is_dir": f.is_dir} for f in files]}
                )

        elif tool_name == "generate_image":
            from quip.core.config import get_setting
            from quip.services.image_gen import generate_image
            from quip.services.skill_store import get_skill, get_skill_setting

            img_skill = get_skill("image_generation")
            if not img_skill or not img_skill.enabled:
                return json.dumps({"error": "image_generation skill is disabled"})

            model = get_skill_setting("image_generation", "model", "") or "google/gemini-2.5-flash-image-preview"
            api_key = get_setting("openrouter_api_key", "")
            result = await generate_image(
                prompt=args.get("prompt", ""),
                image_urls=args.get("image_urls") or [],
                aspect_ratio=args.get("aspect_ratio", "1:1"),
                image_size=args.get("image_size", "1K"),
                model=model,
                api_key=api_key,
                db=db,
                user_id=user_id,
            )
            await _record_media_usage(db, user_id, chat_id, result.get("model") or model, result.get("cost"))
            if args.get("hidden"):
                result["hidden"] = True
            return json.dumps(result)

        elif tool_name == "generate_music":
            from quip.core.config import get_setting
            from quip.services.music_gen import generate_music
            from quip.services.skill_store import get_skill

            music_skill = get_skill("music_generation")
            if not music_skill or not music_skill.enabled:
                return json.dumps({"error": "music_generation skill is disabled"})

            api_key = get_setting("openrouter_api_key", "")
            result = await generate_music(
                prompt=args.get("prompt", ""),
                api_key=api_key,
            )
            await _record_media_usage(db, user_id, chat_id, result.get("model", ""), result.get("cost"))
            return json.dumps(result)

        elif tool_name == "use_widget":
            from quip.services.skill_store import get_skill
            from quip.services.widget_api import execute_widget_api
            from quip.skills import HANDLERS

            widget_name = args.get("name", "")
            if not isinstance(widget_name, str):
                return json.dumps({"error": "Widget name must be a string"})
            widget_name = widget_name.strip()

            if widget_name == "custom":
                raw_data = args.get("data")
                if not isinstance(raw_data, dict):
                    return json.dumps({"error": "Custom widget data must be an object with non-empty html"})
                html = raw_data.get("html")
                if not isinstance(html, str) or not html.strip():
                    return json.dumps({"error": "Custom widget requires non-empty string html"})
                title = raw_data.get("title", "")
                if title is None:
                    title = ""
                if not isinstance(title, str):
                    return json.dumps({"error": "Custom widget title must be a string"})
                title = title.strip()[:120]
                css = raw_data.get("css", "")
                if css is None:
                    css = ""
                if not isinstance(css, str):
                    return json.dumps({"error": "Custom widget css must be a string"})
                js = raw_data.get("js", "")
                if js is None:
                    js = ""
                if not isinstance(js, str):
                    return json.dumps({"error": "Custom widget js must be a string"})
                if len(html) + len(css) + len(js) > 64_000:
                    return json.dumps({"error": "Custom widget exceeds 64 KB size limit"})
                return json.dumps(
                    {
                        "widget": True,
                        "template": "custom",
                        "data": {
                            "title": title,
                            "html": html,
                            "css": css,
                            "js": js,
                        },
                    }
                )

            skill = get_skill(widget_name)
            if not skill or skill.category != "widget" or not skill.enabled or skill.is_internal:
                return json.dumps({"error": f"Unknown widget: {widget_name}"})

            handler = HANDLERS.get(widget_name)
            if handler:
                # Handler receives: {"params": ..., "data": ...}
                data = await handler({"params": args.get("params", {}), "data": args.get("data", {})})
            elif skill.type == "api":
                data = await execute_widget_api(skill, args.get("params", {}))
            else:
                data = args.get("data", {})

            data = _normalize_widget_strings(data)
            if isinstance(data, dict) and data.get("error"):
                return json.dumps({"error": data["error"]})

            return json.dumps(
                {
                    "widget": True,
                    "template": widget_name,
                    "data": data,
                }
            )

        else:
            return json.dumps({"error": f"Unknown tool: {tool_name}"})

    except ValueError as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"Execution error: {str(e)}"})


async def run_tool_call(
    tc: AccumulatedToolCall,
    *,
    sandbox_manager: SandboxManager,
    sandbox,
    chat_id: str,
    loaded_skills: set[str],
    user_id,
) -> str:
    """Execute one accumulated tool call inside its own DB session.

    Centralizes error wrapping so chat_completion and regenerate_message share
    one implementation instead of duplicating the nested helper.
    """
    from quip.database import async_session

    async with async_session() as tool_db:
        try:
            return await execute_tool_call(
                sandbox_manager,
                sandbox,
                chat_id,
                tc.function_name,
                tc.function_arguments,
                db=tool_db,
                loaded_skills=loaded_skills,
                user_id=user_id,
            )
        except Exception as e:
            return json.dumps({"error": f"{type(e).__name__}: {e}"})

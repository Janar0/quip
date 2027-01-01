"""Artifact parser — extracts <artifact> tags from model output."""

import hashlib
import re
from uuid import uuid4

# Regex to match <artifact ...attributes...>content</artifact>
# Uses a more flexible attribute parser
_ATTR_RE = re.compile(r'(\w+)="([^"]*)"')
_TAG_RE = re.compile(
    r"<artifact\s+([^>]*)>(.*?)</artifact>",
    re.DOTALL,
)


def _parse_attrs(attr_str: str) -> dict[str, str]:
    return dict(_ATTR_RE.findall(attr_str))


def extract_artifacts(
    content: str,
    existing_versions: dict[str, int] | None = None,
) -> tuple[list[dict], str]:
    """Extract <artifact> tags from content.

    Returns (artifacts, cleaned_content) where cleaned_content has
    artifact blocks removed (frontend renders them from the artifacts array).
    """
    artifacts: list[dict] = []
    versions = dict(existing_versions or {})

    def replacer(match: re.Match) -> str:
        attrs = _parse_attrs(match.group(1))
        body = match.group(2).strip()

        identifier = attrs.get("identifier") or hashlib.md5(body.encode()).hexdigest()[:12]
        art_type = attrs.get("type", "code")
        title = attrs.get("title", "Artifact")
        language = attrs.get("language")
        next_ver = versions.get(identifier, 0) + 1
        versions[identifier] = next_ver

        artifact: dict = {
            "id": str(uuid4()),
            "identifier": identifier,
            "type": art_type,
            "title": title,
            "content": body,
            "version": next_ver,
        }
        if language:
            artifact["language"] = language

        artifacts.append(artifact)
        return ""

    cleaned = _TAG_RE.sub(replacer, content).strip()
    # Collapse excessive blank lines left after tag removal
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    return artifacts, cleaned if artifacts else content

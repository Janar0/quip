"""Render the actual Compose files to verify deployment configuration."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VOICE_SETTINGS = {
    "QWEN_VOICE_ENABLED": "true",
    "QWEN_REALTIME_ENDPOINT": "https://voice.example.invalid/realtime",
    "QWEN_REALTIME_API_KEY": "configuration-test-key",
    "QWEN_REALTIME_MODEL": "configuration-test-model",
    "QWEN_REALTIME_VIDEO_ENABLED": "true",
}


@pytest.mark.skipif(shutil.which("docker") is None, reason="Docker Compose CLI is required")
@pytest.mark.parametrize(
    ("filename", "service"),
    [("docker-compose.yml", "app"), ("docker-compose.dev.yml", "backend")],
)
def test_compose_forwards_voice_configuration(filename, service):
    environment = {
        **os.environ,
        **VOICE_SETTINGS,
        "EXECUTOR_TOKEN": "configuration-test-executor-token",
        "QUIP_IMAGE_TAG": "1" * 40,
    }
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            str(ROOT / ".env.example"),
            "-f",
            str(ROOT / filename),
            "config",
            "--format",
            "json",
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=True,
        timeout=20,
    )
    forwarded = json.loads(result.stdout)["services"][service]["environment"]
    assert {key: forwarded.get(key) for key in VOICE_SETTINGS} == VOICE_SETTINGS


def test_sandbox_dockerfile_and_compose_include_doc_stack_and_resource_ceilings():
    dockerfile = (ROOT / "Dockerfile.sandbox").read_text(encoding="utf-8")
    for token in (
        "fonts-dejavu-core",
        "fonts-liberation",
        "fonts-noto-core",
        "fontconfig",
        "libcairo2",
        "libpango-1.0-0",
        "libpangocairo-1.0-0",
        "libgdk-pixbuf-2.0-0",
        "shared-mime-info",
        "libffi8",
        "fc-cache -f",
        "weasyprint",
        "fpdf2",
        "pypdf",
        "pymupdf",
        "pdfplumber",
        "markdown",
        "jinja2",
    ):
        assert token in dockerfile, f"Missing {token!r} in Dockerfile.sandbox"

    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    executor_section = compose_text.split("\n  executor:\n", 1)[1].split("\n  sandbox_build:\n", 1)[0]
    assert "SANDBOX_MEMORY_LIMIT" in executor_section
    assert "SANDBOX_CPU_LIMIT" in executor_section

    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "SANDBOX_MEMORY_LIMIT=2g" in env_example
    assert "SANDBOX_CPU_LIMIT=2.0" in env_example

    if shutil.which("docker") is not None:
        environment = {
            **os.environ,
            "EXECUTOR_TOKEN": "configuration-test-executor-token",
            "QUIP_IMAGE_TAG": "1" * 40,
        }
        result = subprocess.run(
            [
                "docker",
                "compose",
                "--env-file",
                str(ROOT / ".env.example"),
                "-f",
                str(ROOT / "docker-compose.yml"),
                "config",
                "--format",
                "json",
            ],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )
        executor_env = json.loads(result.stdout)["services"]["executor"]["environment"]
        assert executor_env.get("SANDBOX_MEMORY_LIMIT") == "2g"
        assert executor_env.get("SANDBOX_CPU_LIMIT") == "2.0"

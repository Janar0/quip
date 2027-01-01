import os
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

os.environ.setdefault("EXECUTOR_TOKEN", "test-executor-token-long-enough")
os.environ.setdefault("QUIP_HOST_SANDBOX_DIR", "/tmp/quip-executor-tests")

from quip import executor_app


def test_workspace_paths_cannot_escape():
    assert executor_app._validate_workspace_path("/workspace/chat/file.txt") == "/workspace/chat/file.txt"
    with pytest.raises(HTTPException, match="Path escapes workspace"):
        executor_app._validate_workspace_path("/workspace/../../etc/shadow")


def test_container_identity_is_fixed_to_user_key():
    executor_app._validate_name("quip-sandbox-deadbeef", "deadbeef")
    with pytest.raises(HTTPException, match="Invalid sandbox identity"):
        executor_app._validate_name("postgres", "deadbeef")
    with pytest.raises(HTTPException, match="Invalid sandbox identity"):
        executor_app._validate_name("quip-sandbox-deadbeef", "cafebabe")


def test_unlabelled_host_container_is_rejected(monkeypatch):
    container = SimpleNamespace(
        id="host-container",
        name="quip-sandbox-deadbeef",
        attrs={"Config": {"Labels": {}}, "NetworkSettings": {"Networks": {}}},
        reload=lambda: None,
    )
    monkeypatch.setattr(
        executor_app,
        "client",
        SimpleNamespace(containers=SimpleNamespace(get=lambda _reference: container)),
    )

    with pytest.raises(HTTPException, match="not managed"):
        executor_app._managed_container("host-container")


def test_created_container_has_fixed_image_mount_and_isolation(monkeypatch, tmp_path):
    captured = {}
    chown_calls = []
    fake_container = SimpleNamespace(id="sandbox-id", start=lambda: None)
    fake_client = SimpleNamespace(
        containers=SimpleNamespace(create=lambda **kwargs: captured.update(kwargs) or fake_container)
    )
    monkeypatch.setattr(executor_app, "client", fake_client)
    monkeypatch.setattr(executor_app, "MOUNTED_SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(executor_app, "HOST_SANDBOX_DIR", "/srv/quip-sandbox")
    monkeypatch.setattr(
        executor_app.os,
        "chown",
        lambda path, uid, gid: chown_calls.append((path, uid, gid)),
    )

    executor_app._create_container("quip-sandbox-deadbeef", "deadbeef")

    assert chown_calls == [(tmp_path / "deadbeef", 1000, 1000)]
    assert captured["image"] == executor_app.SANDBOX_IMAGE
    assert captured["volumes"] == {"/srv/quip-sandbox/deadbeef": {"bind": "/workspace", "mode": "rw"}}
    assert captured["network_mode"] == "none"
    assert captured["read_only"] is True
    assert captured["cap_drop"] == ["ALL"]
    assert captured["labels"][executor_app.MANAGED_LABEL] == "true"


def test_install_rejects_package_options():
    with pytest.raises(HTTPException, match="Invalid package specifier"):
        executor_app._validated_packages(["--index-url=https://example.invalid"])


def test_existing_unmanaged_container_is_never_deleted(monkeypatch):
    removed = False

    def remove(*, force):
        nonlocal removed
        removed = force

    container = SimpleNamespace(
        id="host-container",
        name="quip-sandbox-deadbeef",
        status="running",
        attrs={
            "Config": {"Labels": {}},
            "HostConfig": {"NetworkMode": "bridge"},
        },
        reload=lambda: None,
        remove=remove,
    )
    monkeypatch.setattr(
        executor_app,
        "client",
        SimpleNamespace(containers=SimpleNamespace(get=lambda _reference: container)),
    )

    with pytest.raises(HTTPException, match="Conflicting container"):
        executor_app.ensure_container(executor_app.ContainerRequest(name="quip-sandbox-deadbeef", user_key="deadbeef"))
    assert removed is False


def test_install_uses_ephemeral_container_mounting_only_deps_and_never_disconnects_none(monkeypatch, tmp_path):
    events = []
    created = {}
    removed_ids = []

    class FakeNotFound(Exception):
        pass

    main_container = SimpleNamespace(
        id="main-sandbox-id",
        name="quip-sandbox-deadbeef",
        attrs={
            "Config": {"Labels": {executor_app.MANAGED_LABEL: "true", "dev.quip.user_key": "deadbeef"}},
            "NetworkSettings": {"Networks": {"none": {}}},
        },
        reload=lambda: None,
    )

    def make_installer(**kwargs):
        created.update(kwargs)
        events.append("create")

        def start():
            events.append("start")

        def wait(timeout):
            events.append(("wait", timeout))
            return {"StatusCode": 0}

        def logs(*, stdout=False, stderr=False):
            return b"installed ok" if stdout else b""

        def remove(*, force=False):
            removed_ids.append(("installer-id", force))
            events.append("remove")

        return SimpleNamespace(id="installer-id", start=start, wait=wait, logs=logs, remove=remove)

    class Networks:
        def get(self, name):
            if name == "none":

                def fail_disconnect(*_args, **_kwargs):
                    raise AssertionError("networks.get('none').disconnect must never be called")

                return SimpleNamespace(disconnect=fail_disconnect, connect=lambda *_a, **_k: None)
            if name == executor_app.INSTALL_NETWORK:
                return SimpleNamespace(name=name)
            raise FakeNotFound(name)

        def create(self, name, driver="bridge"):
            events.append(("network_create", name, driver))
            return SimpleNamespace(name=name)

    fake_client = SimpleNamespace(
        containers=SimpleNamespace(get=lambda _ref: main_container, create=make_installer),
        networks=Networks(),
    )
    chown_calls = []
    monkeypatch.setattr(executor_app, "client", fake_client)
    monkeypatch.setattr(executor_app, "NotFound", FakeNotFound)
    monkeypatch.setattr(executor_app, "MOUNTED_SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(executor_app, "HOST_SANDBOX_DIR", "/srv/quip-sandbox")
    monkeypatch.setattr(executor_app.os, "chown", lambda path, uid, gid: chown_calls.append((path, uid, gid)))

    result = executor_app.install_packages(
        executor_app.InstallRequest(container_id="main-sandbox-id", manager="pip", packages=["httpx>=0.28"])
    )

    assert result["exit_code"] == 0
    assert result["stdout"] == "installed ok"
    assert created["network"] == executor_app.INSTALL_NETWORK
    assert created["volumes"] == {
        "/srv/quip-sandbox/deadbeef/.quip/deps": {"bind": "/workspace/.quip/deps", "mode": "rw"}
    }
    assert created["read_only"] is True
    assert created["cap_drop"] == ["ALL"]
    assert created["security_opt"] == ["no-new-privileges"]
    assert created["user"] == "sandbox"
    assert "size=512m" in created["tmpfs"]["/tmp"]
    assert "--no-cache-dir" in " ".join(created["command"])
    assert removed_ids == [("installer-id", True)]
    assert (tmp_path / "deadbeef" / ".quip" / "deps" / "python", 1000, 1000) in chown_calls
    assert (tmp_path / "deadbeef" / ".quip" / "deps" / "node", 1000, 1000) in chown_calls
    assert events[-1] == "remove"


def test_install_removes_ephemeral_container_on_failure(monkeypatch, tmp_path):
    removed = []
    main_container = SimpleNamespace(
        id="main-sandbox-id",
        name="quip-sandbox-deadbeef",
        attrs={
            "Config": {"Labels": {executor_app.MANAGED_LABEL: "true", "dev.quip.user_key": "deadbeef"}},
            "NetworkSettings": {"Networks": {"none": {}}},
        },
        reload=lambda: None,
    )

    def make_installer(**_kwargs):
        return SimpleNamespace(
            id="installer-fail",
            start=lambda: None,
            wait=lambda timeout: (_ for _ in ()).throw(executor_app.APIError("boom")),
            logs=lambda **_k: b"",
            remove=lambda *, force=False: removed.append(force),
        )

    fake_client = SimpleNamespace(
        containers=SimpleNamespace(get=lambda _ref: main_container, create=make_installer),
        networks=SimpleNamespace(get=lambda _name: SimpleNamespace(name=_name)),
    )
    monkeypatch.setattr(executor_app, "client", fake_client)
    monkeypatch.setattr(executor_app, "MOUNTED_SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(executor_app, "HOST_SANDBOX_DIR", "/srv/quip-sandbox")
    monkeypatch.setattr(executor_app.os, "chown", lambda *_args: None)

    with pytest.raises(HTTPException) as exc_info:
        executor_app.install_packages(
            executor_app.InstallRequest(container_id="main-sandbox-id", manager="npm", packages=["lodash"])
        )
    assert exc_info.value.status_code == 409
    assert removed == [True]


def test_ensure_container_clamps_admin_limits_against_env_ceiling_and_recreates_on_change(monkeypatch, tmp_path):
    created_configs = []
    removed = []
    monkeypatch.setenv("SANDBOX_MEMORY_LIMIT", "2g")
    monkeypatch.setenv("SANDBOX_CPU_LIMIT", "2.0")
    monkeypatch.setattr(executor_app, "MOUNTED_SANDBOX_DIR", tmp_path)
    monkeypatch.setattr(executor_app, "HOST_SANDBOX_DIR", "/srv/quip-sandbox")
    monkeypatch.setattr(executor_app.os, "chown", lambda *_args: None)

    gib = 1024 * 1024 * 1024
    existing_attrs = {
        "Config": {"Labels": {executor_app.MANAGED_LABEL: "true", "dev.quip.user_key": "deadbeef"}},
        "HostConfig": {"NetworkMode": "none", "Memory": 512 * 1024 * 1024, "CpuQuota": 100000},
        "NetworkSettings": {"Networks": {"none": {}}},
    }
    existing = SimpleNamespace(
        id="old-id",
        name="quip-sandbox-deadbeef",
        status="running",
        attrs=existing_attrs,
        reload=lambda: None,
        remove=lambda *, force=False: removed.append(("old-id", force)),
    )

    def create_container(**kwargs):
        created_configs.append(kwargs)
        return SimpleNamespace(
            id=f"new-id-{len(created_configs)}",
            status="running",
            start=lambda: None,
        )

    fake_client = SimpleNamespace(containers=SimpleNamespace(get=lambda _ref: existing, create=create_container))
    monkeypatch.setattr(executor_app, "client", fake_client)

    # Admin requests 8g / 8.0 -> clamped to env ceiling (2g / 2.0) and recreates old 512m / 1.0 container.
    resp_clamped = executor_app.ensure_container(
        executor_app.ContainerRequest(
            name="quip-sandbox-deadbeef",
            user_key="deadbeef",
            memory_limit="8g",
            cpu_limit=8.0,
        )
    )
    assert resp_clamped["container_id"] == "new-id-1"
    assert removed == [("old-id", True)]
    assert created_configs[0]["mem_limit"] == 2 * gib
    assert created_configs[0]["cpu_quota"] == 200000
    assert created_configs[0]["volumes"] == {"/srv/quip-sandbox/deadbeef": {"bind": "/workspace", "mode": "rw"}}
    assert "size=512m" in created_configs[0]["tmpfs"]["/tmp"]

    # Admin requests 1g / 1.0 (below ceiling) -> honored.
    existing_attrs["HostConfig"] = {"NetworkMode": "none", "Memory": 2 * gib, "CpuQuota": 200000}
    resp_honored = executor_app.ensure_container(
        executor_app.ContainerRequest(
            name="quip-sandbox-deadbeef",
            user_key="deadbeef",
            memory_limit="1g",
            cpu_limit=1.0,
        )
    )
    assert resp_honored["container_id"] == "new-id-2"
    assert created_configs[1]["mem_limit"] == gib
    assert created_configs[1]["cpu_quota"] == 100000

    # Absolute cap: even if env asks for 16g / 16.0, executor caps at 4g / 4.0.
    monkeypatch.setenv("SANDBOX_MEMORY_LIMIT", "16g")
    monkeypatch.setenv("SANDBOX_CPU_LIMIT", "16.0")
    existing_attrs["HostConfig"] = {"NetworkMode": "none", "Memory": gib, "CpuQuota": 100000}
    executor_app.ensure_container(
        executor_app.ContainerRequest(
            name="quip-sandbox-deadbeef",
            user_key="deadbeef",
            memory_limit="16g",
            cpu_limit=16.0,
        )
    )
    assert created_configs[2]["mem_limit"] == 4 * gib
    assert created_configs[2]["cpu_quota"] == 400000

    # Floor clamp: tiny requests clamp up to 128m / 0.25.
    assert executor_app._parse_memory_bytes("1g") == gib
    assert executor_app._resolve_memory_bytes("32m") == 128 * 1024 * 1024
    assert executor_app._resolve_cpu_quota(0.05) == 25000

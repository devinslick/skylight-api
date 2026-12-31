"""The wire spec is executable: every request the library makes is an
operation in skylight-community/skylight-openapi's openapi.yaml, and every
public SkylightAPI method maps to a modelled operation.

Set SKYLIGHT_SPEC_PATH to a local skylight-openapi checkout directory or
openapi.yaml file to test against local edits. Otherwise the pinned revision
is fetched once, SHA-256 verified, and cached.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest
import yaml

from skylight_api import SkylightAPI

REPO = Path(__file__).resolve().parents[2]
SPEC_REPO = "skylight-community/skylight-openapi"
SPEC_REF = "d49b5da8af2520fdb8aa83b4b403765091fb127f"  # tag 2026.12.31
SPEC_SHA256 = "6dede23835bbce3c27ffaa05b49a86104a653cd9908d44dd5e0ae7ba4aa3c7dd"
SPEC_URL = f"https://raw.githubusercontent.com/{SPEC_REPO}/{SPEC_REF}/openapi.yaml"
METHODS = ("get", "post", "put", "patch", "delete")

_CALL = re.compile(
    r"""_(?:request|request_json|request_list)\(\s*["']([A-Z]+)["']\s*,\s*f?["'](/api[^"']*?)["']"""
)
_ASSIGN = re.compile(r"""path = f"(/api[^"]*)\"""")


def _normalize(template: str) -> str:
    """Collapse ids and interpolations to {} so sources compare with the spec."""
    template = template.split("?", 1)[0]
    template = re.sub(r"\$\{[^}]*\}|\{[^}]*\}", "{}", template)
    template = re.sub(r"/\d+", "/{}", template)
    return re.sub(r"/\{\}", "/{}", template)


def _cache_dir() -> Path:
    preferred = REPO / ".pytest_cache"
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / f".write-probe-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
        return preferred
    except OSError:
        uid = getattr(os, "getuid", lambda: 0)()
        fallback = Path(tempfile.gettempdir()) / f"skylight-openapi-cache-{uid}"
        try:
            fallback.mkdir(mode=0o700, parents=True, exist_ok=True)
            if hasattr(os, "getuid") and (
                fallback.is_symlink() or fallback.stat().st_uid != os.getuid()
            ):
                return Path(tempfile.mkdtemp(prefix="skylight-openapi-"))
            return fallback
        except OSError:
            return Path(tempfile.mkdtemp(prefix="skylight-openapi-"))


def _download_verified(url: str, expected_sha256: str, attempts: int = 3) -> bytes:
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:
                data: bytes = resp.read()
            digest = hashlib.sha256(data).hexdigest()
            if digest != expected_sha256:
                raise ValueError(
                    f"SHA-256 mismatch for {url}: expected {expected_sha256}, got {digest}"
                )
            return data
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
        ) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                time.sleep(0.5 * (attempt + 1))
    raise RuntimeError(
        f"Failed to fetch pinned OpenAPI spec from {url} after {attempts} attempts. "
        "For offline runs, set SKYLIGHT_SPEC_PATH to a local skylight-openapi checkout "
        "or openapi.yaml file."
    ) from last_exc


def _spec_path() -> Path:
    override = os.environ.get("SKYLIGHT_SPEC_PATH")
    if override:
        path = Path(override)
        return path / "openapi.yaml" if path.is_dir() else path
    cache_dir = _cache_dir()
    cached = cache_dir / f"skylight-openapi-{SPEC_REF[:12]}.yaml"
    if cached.is_symlink():
        cached.unlink(missing_ok=True)
    elif cached.is_file():
        try:
            if hashlib.sha256(cached.read_bytes()).hexdigest() == SPEC_SHA256:
                return cached
        except FileNotFoundError:
            pass
        cached.unlink(missing_ok=True)
    data = _download_verified(SPEC_URL, SPEC_SHA256)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache_dir, prefix=".spec-", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, cached)
    except BaseException:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
    return cached


def _load_spec_ops() -> set[tuple[str, str]]:
    doc: dict[str, Any] = yaml.safe_load(_spec_path().read_text(encoding="utf-8"))
    ops: set[tuple[str, str]] = set()
    for path_, item in doc["paths"].items():
        for verb in METHODS:
            if verb in item:
                ops.add((verb, _normalize(path_)))
    return ops


def _python_operations(source: str) -> dict[tuple[str, str], set[str]]:
    """Map (verb, path-template) to enclosing method names in Python client source."""
    out: dict[tuple[str, str], set[str]] = {}
    defs: list[tuple[int, str]] = []
    for m in re.finditer(r"^\s+(?:async )?def ([A-Za-z_][A-Za-z0-9_]*)\(", source, re.M):
        defs.append((m.start(), m.group(1)))
    for m in re.finditer(r"^(?:async )?def ([A-Za-z_][A-Za-z0-9_]*)\(", source, re.M):
        defs.append((m.start(), m.group(1)))
    defs.sort()

    def enclosing(offset: int) -> str:
        name = "<module>"
        for start, n in defs:
            if start <= offset:
                name = n
            else:
                break
        return name

    for m in _CALL.finditer(source):
        verb, tpl = m.group(1).lower(), _normalize(m.group(2))
        out.setdefault((verb, tpl), set()).add(enclosing(m.start()))
    for m in _ASSIGN.finditer(source):
        tpl = _normalize(m.group(1))
        tail = source[m.end() : m.end() + 800]
        v = re.search(
            r"""_(?:request|request_json|request_list)\(\s*["']([A-Z]+)["']\s*,\s*path""",
            tail,
        )
        if v:
            out.setdefault((v.group(1).lower(), tpl), set()).add(enclosing(m.start()))
    for m in re.finditer(r"\.post\(\s*OAUTH_URL", source):
        out.setdefault(("post", "/oauth/token"), set()).add(enclosing(m.start()))
    if "OAUTH_AUTHORIZE_URL" in source or "authorize_url" in source:
        out.setdefault(("get", "/oauth/authorize"), set()).add("password_login")
    return out


_VARIABLE_EXPANSIONS: dict[tuple[str, str], frozenset[tuple[str, str]]] = {
    ("post", "/api/frames/{}/devices/{}/{}"): frozenset(
        {
            ("post", "/api/frames/{}/devices/{}/start_sleep"),
            ("post", "/api/frames/{}/devices/{}/end_sleep"),
        }
    ),
}


def _modelled(client_key: tuple[str, str], spec: Iterable[tuple[str, str]]) -> bool:
    """Return True if client_key is in spec or all of its known expansions are."""
    spec_set = spec if isinstance(spec, (set, frozenset)) else set(spec)
    if client_key in spec_set:
        return True
    expanded = _VARIABLE_EXPANSIONS.get(client_key)
    return expanded is not None and expanded <= spec_set


@pytest.fixture(scope="module")
def spec_ops() -> set[tuple[str, str]]:
    return _load_spec_ops()


def test_spec_path_override_accepts_directory_or_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec_file = tmp_path / "openapi.yaml"
    spec_file.write_text("openapi: 3.1.0\npaths: {}\n", encoding="utf-8")
    monkeypatch.setenv("SKYLIGHT_SPEC_PATH", str(tmp_path))
    assert _spec_path() == spec_file
    monkeypatch.setenv("SKYLIGHT_SPEC_PATH", str(spec_file))
    assert _spec_path() == spec_file


def test_download_verified_rejects_sha256_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResp:
        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return b"<html>captive portal</html>"

    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=15: _FakeResp())
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        _download_verified("https://example.invalid/openapi.yaml", "0" * 64, attempts=1)


def test_every_library_request_is_an_operation_in_the_spec(
    spec_ops: set[tuple[str, str]],
) -> None:
    """The spec leads: a library method the spec does not model is the failure."""
    pkg = REPO / "skylight_api"
    source = "\n".join(
        (pkg / n).read_text(encoding="utf-8") for n in ("client.py", "auth.py", "password_login.py")
    )
    library = _python_operations(source)
    unmodelled = sorted(k for k in library if not _modelled(k, spec_ops))
    assert unmodelled == [], unmodelled
    # and the inventory saw the real client at all
    assert any("get_frames" in names for names in library.values())
    assert any("exchange_authorization_code" in names for names in library.values())


def test_every_public_api_method_makes_a_modelled_request(
    spec_ops: set[tuple[str, str]],
) -> None:
    """Stricter than the operation set: each public method name maps to an operation."""
    source = (REPO / "skylight_api" / "client.py").read_text(encoding="utf-8")
    library = _python_operations(source)
    owners = {name for key, names in library.items() if _modelled(key, spec_ops) for name in names}
    public = {
        n
        for n in dir(SkylightAPI)
        if not n.startswith("_") and callable(getattr(SkylightAPI, n, None))
    }
    public -= {"access_token", "refresh_token"}  # properties
    # upload_media's one Skylight call is notify_media_upload (modelled); its other request
    # is the SigV4 PUT to S3, which is off this server.
    public -= {"upload_media"}
    missing = sorted(public - owners)
    assert missing == [], missing


def test_modelled_restricts_device_action_template_to_sleep_routes() -> None:
    action_key = ("post", "/api/frames/{}/devices/{}/{}")
    start_sleep = ("post", "/api/frames/{}/devices/{}/start_sleep")
    end_sleep = ("post", "/api/frames/{}/devices/{}/end_sleep")
    create_alarm = ("post", "/api/frames/{}/devices/{}/alarms")
    create_block = ("post", "/api/frames/{}/devices/{}/sleep_schedule_blocks")

    assert _modelled(action_key, {start_sleep, end_sleep})
    assert _modelled(action_key, iter((start_sleep, end_sleep)))
    assert not _modelled(action_key, {start_sleep})
    assert not _modelled(action_key, {end_sleep})
    assert not _modelled(action_key, {create_alarm, create_block})
    assert not _modelled(
        ("post", "/api/frames/{}/devices/{}/unknown_action"), {start_sleep, end_sleep}
    )
    assert not _modelled(("post", "/api/frames/{}/devices/{}/foo/{}"), {create_alarm})
    assert not _modelled(("post", "/api/frames/{}/other/{}"), {("post", "/api/frames/{}/other/x")})
    assert not _modelled(("get", "/api/frames/{}/devices/{}/{}"), {start_sleep, end_sleep})
    assert _modelled(create_alarm, {create_alarm})
    assert not _modelled(create_alarm, {start_sleep, end_sleep})

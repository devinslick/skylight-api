"""Shared inventory helpers for the wire spec's tooling.

Maps each client's source onto (verb, path-template) operations so the spec
can be checked against what the clients actually call. Pure text/AST work —
no imports of the clients themselves, so the Blood CLI is as inventorable as
the two Python clients.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

METHODS = ("get", "post", "put", "patch", "delete")
REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "skills" / "skylight-api" / "references" / "openapi.yaml"


def normalize(template: str) -> str:
    """Collapse ids and interpolations to {} so sources compare with the spec."""
    template = template.split("?", 1)[0]
    template = re.sub(r"\$\{[^}]*\}|\{[^}]*\}", "{}", template)
    template = re.sub(r"/\d+", "/{}", template)
    return re.sub(r"/\{\}", "/{}", template)


def load_spec(
    path: Path = SPEC_PATH,
) -> tuple[dict[str, Any], dict[tuple[str, str], dict[str, Any]]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    ops: dict[tuple[str, str], dict[str, Any]] = {}
    for path_, item in doc["paths"].items():
        for verb in METHODS:
            if verb in item:
                ops[(verb, normalize(path_))] = item[verb]
    return doc, ops


# ── Python clients ────────────────────────────────────────────────────────

_CALL = re.compile(
    r"""_(?:request|request_json|request_list)\(\s*["']([A-Z]+)["']\s*,\s*f?["'](/api[^"']*?)["']"""
)
_ASSIGN = re.compile(r"""path = f"(/api[^"]*)\"""")


def python_operations(source: str) -> dict[tuple[str, str], set[str]]:
    """(verb, template) -> enclosing method names, from a Python client's source.

    Reads the `self._request*(\"VERB\", f\"/api/...\")` calls and the
    `path = f\"/api/...\"` assignments followed by a request on `path`.
    A trailing variable segment (`{action}`) normalizes to {} and is left for
    the caller to expand.
    """
    out: dict[tuple[str, str], set[str]] = {}
    # map offset -> enclosing def name
    defs: list[tuple[int, str]] = []
    for m in re.finditer(r"^\s+(?:async )?def ([A-Za-z_][A-Za-z0-9_]*)\(", source, re.M):
        defs.append((m.start(), m.group(1)))
    # also module-level functions (exchange_*)
    for m in re.finditer(r"^(?:async )?def ([A-Za-z_][A-Za-z0-9_]*)\(", source, re.M):
        defs.append((m.start(), m.group(1)))

    def enclosing(offset: int) -> str:
        name = "<module>"
        for start, n in defs:
            if start <= offset:
                name = n
            else:
                break
        return name

    for m in _CALL.finditer(source):
        verb, tpl = m.group(1).lower(), normalize(m.group(2))
        out.setdefault((verb, tpl), set()).add(enclosing(m.start()))
    for m in _ASSIGN.finditer(source):
        tpl = normalize(m.group(1))
        tail = source[m.end() : m.end() + 800]
        v = re.search(
            r"""_(?:request|request_json|request_list)\(\s*["']([A-Z]+)["']\s*,\s*path""", tail
        )
        if v:
            out.setdefault((v.group(1).lower(), tpl), set()).add(enclosing(m.start()))
    # The OAuth routes bypass _request: the token grant is a session.post(OAUTH_URL…)
    # in client.py, and the authorize GET is password_login's sign-in start.
    for m in re.finditer(r"\.post\(\s*OAUTH_URL", source):
        out.setdefault(("post", "/oauth/token"), set()).add(enclosing(m.start()))
    if "OAUTH_AUTHORIZE_URL" in source or "authorize_url" in source:
        out.setdefault(("get", "/oauth/authorize"), set()).add("password_login")
    return out


# ── the Blood CLI ─────────────────────────────────────────────────────────

_VERB_FN = {
    "get_json": "get",
    "post_json": "post",
    "put_json": "put",
    "patch_json": "patch",
    "delete_json": "delete",
    # lists.blood's thin local wrappers around the api.* helpers
    "api_get": "get",
    "api_post": "post",
    "api_put": "put",
    "api_patch": "patch",
    "api_delete": "delete",
}
_VERB_RE = re.compile(
    r"(?<!fn )(?<!fn_)\b("
    r"get_json|post_json|put_json|patch_json|delete_json|"
    r"api_get|api_post|api_put|api_patch|api_delete)\("
)
_LITERAL = re.compile(r"""["'](/api[^"'?]*)[^"']*["']""")
_FRAME_PATH = re.compile(r"""frame_path\(\s*[A-Za-z_.]+\s*,\s*["'](/[^"'?]*)[^"']*["']""")
_VARIABLE_SEGMENT = "/api/frames/{}/devices/{}/{}"

# Routes a client assembles in a helper or issues outside the verb helpers, so
# no literal sits next to a verb to infer from. Keyed (verb, template) -> module.
# skylight-cli: frames.blood fetches GET /api/frames against a full-URL constant
# with its own request; rewards.blood builds /rewards/{id}(\/redeem|\/unredeem)
# through reward_path() and a byte builder.
BUILDER_ROUTES: dict[tuple[str, str], set[str]] = {
    ("get", "/api/frames"): {"frames.blood"},
    ("patch", "/api/frames/{}/rewards/{}"): {"rewards.blood"},
    ("delete", "/api/frames/{}/rewards/{}"): {"rewards.blood"},
    ("post", "/api/frames/{}/rewards/{}/redeem"): {"rewards.blood"},
    ("post", "/api/frames/{}/rewards/{}/unredeem"): {"rewards.blood"},
    # signin.blood drives the hosted sign-in and the token endpoint with its own http client
    ("get", "/oauth/authorize"): {"signin.blood"},
    ("post", "/oauth/token"): {"signin.blood"},
}


def blood_operations(root: Path) -> dict[tuple[str, str], set[str]]:
    """(verb, template) -> module names, from a skylight-cli work tree.

    Each path literal's verb is the nearest verb helper around it: the call
    that encloses a JsonWrite's `path:` field or follows a `delete_json(`
    lies before it; a `let path = ...` assignment is followed by its verb.
    """
    out: dict[tuple[str, str], set[str]] = {}
    files = [
        f
        for f in sorted(root.rglob("*.blood"))
        if f.is_file()
        and not f.name.endswith("_tests.blood")
        and not any(p in (".git", "zig-cache", "zig-out") for p in f.parts)
    ]
    for f in files:
        src = f.read_text(encoding="utf-8", errors="replace")
        hits: list[tuple[int, str]] = []  # (offset, template)
        for m in _LITERAL.finditer(src):
            hits.append((m.start(), normalize(m.group(1))))
        for m in _FRAME_PATH.finditer(src):
            hits.append((m.start(), normalize("/api/frames/{}" + m.group(1))))
        for offset, tpl in hits:
            if tpl == "/api/frames" or tpl == "/api/frames/":
                tpl = "/api/frames"
            before = [
                (offset - v.start(), v.group(1))
                for v in _VERB_RE.finditer(src, max(0, offset - 600), offset)
            ]
            after = [
                (v.start() - offset, v.group(1))
                for v in _VERB_RE.finditer(src, offset, min(len(src), offset + 1000))
            ]
            candidates = before + after
            if not candidates:
                continue
            _, fn = min(candidates)
            out.setdefault((_VERB_FN[fn], tpl), set()).add(f.name)
    for key, modules in BUILDER_ROUTES.items():
        out.setdefault(key, set()).update(modules)
    return out


# ── matching against the spec ─────────────────────────────────────────────


def spec_keys(ops: dict[tuple[str, str], Any]) -> set[tuple[str, str]]:
    return set(ops)


def covers(client_ops: Iterable[tuple[str, str]], key: tuple[str, str]) -> bool:
    """Does a client's operation set cover a spec operation?

    A client's trailing-variable path (the sleep/wake action) covers each
    concrete route the spec spells out under it.
    """
    if key in client_ops:
        return True
    verb, tpl = key
    if (verb, _VARIABLE_SEGMENT) in client_ops and tpl.startswith(
        _VARIABLE_SEGMENT.rsplit("/", 1)[0] + "/"
    ):
        return True
    return False


def modelled(client_key: tuple[str, str], spec: Iterable[tuple[str, str]]) -> bool:
    """Is an operation a client performs modelled by the spec?

    The reverse of covers(): a client's trailing-variable path is modelled
    when the spec spells out concrete routes under it.
    """
    if client_key in spec:
        return True
    verb, tpl = client_key
    prefix = tpl.rsplit("/", 1)[0] + "/"
    return tpl.endswith("/{}") and any(v == verb and p.startswith(prefix) for v, p in spec)


def git_head(path: Path) -> str:
    import subprocess

    try:
        return subprocess.run(
            ["git", "-C", str(path), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, OSError):
        return "no-git"

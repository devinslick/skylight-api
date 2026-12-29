"""The wire spec is executable: every request the library makes is an
operation in skills/skylight-api/references/openapi.yaml, every operation the
spec marks verified-live or captured is dated, and the committed conformance
matrix matches the library's source.

A method with no operation means the spec is behind the code; the spec leads.
"""

import importlib.util
import re
from pathlib import Path

import pytest
import yaml

from skylight_api import SkylightAPI

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"skylight_{name}", SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


ss = _load_script("skylight_spec")
gc = _load_script("gen_conformance")


@pytest.fixture(scope="module")
def spec():
    doc, ops = ss.load_spec()
    return doc, ops


def test_the_document_parses_as_openapi_31(spec):
    doc, _ = spec
    assert doc["openapi"] == "3.1.0"
    assert doc["servers"][0]["url"] == "https://app.ourskylight.com"


def test_every_operation_carries_a_status_and_the_dated_ones_a_date(spec):
    _, ops = spec
    allowed = {"verified-live", "captured", "inferred", "disputed"}
    for key, op in ops.items():
        assert op.get("x-skylight-status") in allowed, key
        if op["x-skylight-status"] == "verified-live":
            assert re.search(r"\d{4}-\d{2}-\d{2}", str(op.get("x-skylight-verified", ""))), key
        elif op["x-skylight-status"] == "captured":
            # a capture may be known to the month only
            assert re.search(r"\d{4}-\d{2}(-\d{2})?", str(op.get("x-skylight-verified", ""))), key
        assert op["operationId"] and op.get("summary"), key
        assert op.get("x-skylight-notes") or op["x-skylight-status"] == "verified-live", key


def test_every_reference_resolves(spec):
    doc, _ = spec
    text = yaml.safe_dump(doc)
    refs = set(re.findall(r"\$ref: '#/components/([a-zA-Z]+)/([A-Za-z0-9_]+)'", text))
    for kind, name in refs:
        assert name in doc["components"][kind], f"$ref #{kind}/{name} does not resolve"


def test_operation_ids_are_unique(spec):
    _, ops = spec
    ids = [op["operationId"] for op in ops.values()]
    assert len(ids) == len(set(ids))


def test_the_messages_gate_is_declared_on_exactly_the_messages_routes(spec):
    _, ops = spec
    gated = {
        key
        for key, op in ops.items()
        if any(
            isinstance(p, dict) and p.get("$ref", "").endswith("/GateUserAgent")
            for p in op.get("parameters", [])
        )
    }
    messages = {key for key in ops if "nudge" in key[1]}
    assert gated == messages, sorted(gated ^ messages)
    params = yaml.safe_dump(doc_params(spec[0]))
    assert "SkylightMobile (web)" in params and "2026-12-14" in params


def doc_params(doc):
    return doc["components"]["parameters"]


def test_every_library_request_is_an_operation_in_the_spec(spec):
    """The spec leads: a library method the spec does not model is the failure."""
    _, ops = spec
    pkg = REPO / "skylight_api"
    source = "".join(
        (pkg / n).read_text(encoding="utf-8") for n in ("client.py", "auth.py", "password_login.py")
    )
    library = ss.python_operations(source)
    spec_keys = set(ops)
    unmodelled = sorted(k for k in library if not ss.modelled(k, spec_keys))
    assert unmodelled == [], unmodelled
    # and the inventory saw the real client at all
    assert any("get_frames" in names for names in library.values())
    assert any("exchange_authorization_code" in names for names in library.values())


def test_every_public_api_method_makes_a_modelled_request(spec):
    """Stricter than the operation set: each public method name maps to an operation."""
    _, ops = spec
    source = (REPO / "skylight_api" / "client.py").read_text(encoding="utf-8")
    library = ss.python_operations(source)
    owners = {name for names in library.values() for name in names}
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


def test_the_committed_conformance_matrix_matches_the_library():
    existing = (REPO / "docs" / "conformance.md").read_text(encoding="utf-8")
    _, ops = ss.load_spec()
    pkg = REPO / "skylight_api"
    source = "".join(
        (pkg / n).read_text(encoding="utf-8") for n in ("client.py", "auth.py", "password_login.py")
    )
    assert gc.check(existing, ops, ss.python_operations(source)) == []


def test_the_matrix_declares_no_unmodelled_client_operations():
    text = (REPO / "docs" / "conformance.md").read_text(encoding="utf-8")
    line = next(
        ln for ln in text.splitlines() if ln.startswith("Client operations the spec does not model")
    )
    assert line.endswith("none"), line

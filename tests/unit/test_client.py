"""Tests for the SkylightAPI client: request flow, auth cascade, endpoints.

The hardening classes port the integration's fake-server suite (v3.5.1):
path-id validation, typed response parsing, OAuth token-leak rules, the
ETag parse-before-cache rule, transport mapping and the upload-credential
validation — asserted against aioresponses mocks at the aiohttp boundary.
"""

import asyncio
import json as _json
import re
from typing import Any

import aiohttp
import pytest
from aioresponses import aioresponses
from yarl import URL

from skylight_api import BASE_URL, OAUTH_URL, SkylightAPI, SkylightAPIError, SkylightAuthError
from skylight_api.client import (
    _PATH_RE,
    _id,
    exchange_authorization_code,
    exchange_refresh_token,
)

FRAMES_BODY = {
    "data": [
        {
            "id": "111",
            "attributes": {
                "name": "byrd-malone-7772",
                "household_name": "Byrd & Malone",
                "plus": True,
                "trialing": False,
                "trial_expires_at": "2026-12-31T00:00:00Z",
                "plus_trial_offers": [{"id": "offer"}],
            },
        },
        {"id": 222, "attributes": {}},
        "not-an-object",
    ]
}


def last_kwargs(m: aioresponses, method: str, url: str) -> dict:
    """Return the request kwargs of the most recent call aioresponses saw."""
    calls = m.requests[(method, URL(url))]
    return calls[-1][1]


def last_json(m: aioresponses, method: str, url: str) -> Any:
    """Return the JSON body of the most recent request aioresponses saw."""
    kwargs = last_kwargs(m, method, url)
    if "json" in kwargs:
        return kwargs["json"]
    data = kwargs["data"]
    return _json.loads(data) if isinstance(data, (str, bytes)) else dict(data)


def last_form(m: aioresponses, method: str, url: str) -> dict:
    """Return the form body of the most recent request aioresponses saw."""
    data = last_kwargs(m, method, url)["data"]
    return (
        dict(data) if not isinstance(data, str) else dict(p.split("=", 1) for p in data.split("&"))
    )


def request_kwargs_for(m: aioresponses, method: str, url_match: str) -> dict:
    """Request kwargs of the most recent call, matched by substring (regex-
    registered URLs are recorded under the request's own URL string)."""
    key = next(k for k in m.requests if k[0] == method and url_match in str(k[1]))
    return m.requests[key][-1][1]


# A token document that does not parse (each variant), holding live tokens.
# No branch of any error message may ever echo it.
SECRET_DOC = '{"access_token": "SECRET-ACCESS", "refresh_token": "SECRET-REFRESH"}'
SECRET_BODIES = {
    "junk": SECRET_DOC + "<br/>Notice: undefined index",
    "leading": "Notice: undefined index<br/>" + SECRET_DOC,
    "bom": "﻿" + SECRET_DOC,
}


class TestRequestFlow:
    async def test_get_sends_auth_headers(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", payload=FRAMES_BODY)
            data = await client._request("GET", "/api/frames")
        assert data == FRAMES_BODY

    async def test_get_frames_prefers_household_name_and_carries_plus(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", payload=FRAMES_BODY)
            frames = await client.get_frames()
        assert frames == [
            {
                "id": "111",
                "name": "Byrd & Malone",
                "plus": True,
                "trialing": False,
                "trial_expires_at": "2026-12-31T00:00:00Z",
                "plus_trial_offers": [{"id": "offer"}],
            },
            {
                "id": "222",
                "name": "Skylight Frame 222",
                "plus": False,
                "trialing": False,
                "trial_expires_at": None,
                "plus_trial_offers": [],
            },
        ]

    async def test_frame_plus_reads_the_frames_payload_defensively(
        self, client: SkylightAPI
    ) -> None:
        from skylight_api import frame_plus

        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", payload=FRAMES_BODY)
            rows = await client._request("GET", "/api/frames")
        # not a list at all → unknown, never a traceback
        assert frame_plus(None, "111") is None
        assert frame_plus("x", "111") is None
        # a frame missing from the list → unknown, not "off"
        assert frame_plus(rows["data"], "999") is None
        # odd member shapes read defensively
        odd = [{"id": "111", "plus": "yes", "trialing": 1, "plus_trial_offers": "x"}]
        status = frame_plus(odd, "111")
        assert status == {
            "active": False,
            "trialing": False,
            "trial_expires_at": None,
            "trial_offers": [],
        }

    async def test_none_params_are_dropped(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames/1/calendar_events?date_min=2026-01-01",
                payload={"data": []},
            )
            await client._request(
                "GET",
                "/api/frames/1/calendar_events",
                params={"date_min": "2026-01-01", "date_max": None, "timezone": None},
            )

    async def test_empty_body_returns_empty_dict_and_is_never_cached(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.delete(
                f"{BASE_URL}/api/frames/1/chores/2",
                body="",
                headers={"ETag": '"v1"'},
            )
            assert await client._request("DELETE", "/api/frames/1/chores/2") == {}
        assert client._etags == {}

    async def test_delete_chore_returns_none(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.delete(f"{BASE_URL}/api/frames/1/chores/2", body="")
            assert await client.delete_chore("1", "2") is None

    async def test_transport_errors_become_api_errors(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", exception=aiohttp.ClientError("reset"))
            with pytest.raises(SkylightAPIError, match="GET /api/frames failed"):
                await client._request("GET", "/api/frames")

    async def test_http_400_raises_api_error_with_status(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/lists", body='{"error": "bad"}', status=400)
            with pytest.raises(SkylightAPIError) as exc:
                await client.create_list("1", "Groceries", kind="shopping", color="#A8D4D3")
        assert exc.value.status_code == 400


class TestAuthCascade:
    async def test_401_triggers_refresh_and_retry(self, session: aiohttp.ClientSession) -> None:
        rotated: dict[str, str] = {}

        async def persist(access: str, refresh: str, fp: str | None) -> None:
            rotated.update(access=access, refresh=refresh, fp=fp or "")

        api = SkylightAPI(
            session,
            access_token="stale",
            refresh_token="r1",
            device_fingerprint="fp1",
            token_update_cb=persist,
        )
        with aioresponses() as m:
            # First call: stale token -> 401
            m.get(f"{BASE_URL}/api/frames", status=401)
            # Refresh exchange succeeds and rotates both tokens
            m.post(
                OAUTH_URL,
                payload={"access_token": "fresh", "refresh_token": "r2"},
            )
            # Retry with fresh token succeeds
            m.get(f"{BASE_URL}/api/frames", payload=FRAMES_BODY)
            frames = await api.get_frames()

        assert frames[0]["name"] == "Byrd & Malone"
        assert api.access_token == "fresh"
        assert api.refresh_token == "r2"
        assert rotated == {"access": "fresh", "refresh": "r2", "fp": "fp1"}

    async def test_401_after_refresh_raises_auth_error(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", status=401)
            m.post(OAUTH_URL, status=401, body="invalid_grant")
            with pytest.raises(SkylightAuthError):
                await client.get_frames()

    async def test_refresh_missing_access_token_raises(
        self, session: aiohttp.ClientSession
    ) -> None:
        api = SkylightAPI(session, "a", "r")
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"error": "server_error"})
            with pytest.raises(SkylightAuthError, match="no access_token"):
                await api._refresh_access_token()
        assert api.access_token == "a"  # unchanged

    async def test_a_present_but_null_refresh_token_keeps_the_old_one(
        self, session: aiohttp.ClientSession
    ) -> None:
        seen: list[tuple[str, str]] = []

        async def persist(access: str, refresh: str, fp: str | None) -> None:
            seen.append((access, refresh))

        api = SkylightAPI(session, "a", "r1", token_update_cb=persist)
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "new-access", "refresh_token": None})
            await api._refresh_access_token()
        assert api.access_token == "new-access"
        assert api.refresh_token == "r1"  # not None
        assert seen == [("new-access", "r1")]

    async def test_non_string_tokens_are_an_auth_error_not_a_stored_header(
        self, session: aiohttp.ClientSession
    ) -> None:
        api = SkylightAPI(session, "a", "r")
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": {"a": 1}, "refresh_token": 7})
            with pytest.raises(SkylightAuthError, match="no access_token"):
                await api._refresh_access_token()
        assert api.access_token == "a"

    async def test_a_json_list_from_oauth_is_an_auth_error(
        self, session: aiohttp.ClientSession
    ) -> None:
        api = SkylightAPI(session, "a", "r")
        with aioresponses() as m:
            m.post(OAUTH_URL, payload=[])
            with pytest.raises(SkylightAuthError, match="unexpected response shape"):
                await api._refresh_access_token()

    async def test_an_oauth_error_never_echoes_a_token(
        self, session: aiohttp.ClientSession
    ) -> None:
        """Token JSON that does not parse holds live tokens; the error must
        describe the body, never print it, on every OAuth path."""
        api = SkylightAPI(session, "a", "r")
        for shape, body in SECRET_BODIES.items():
            with aioresponses() as m:
                m.post(OAUTH_URL, body=body, content_type="text/html")
                with pytest.raises(SkylightAuthError) as exc:
                    await api._refresh_access_token()
            assert "non-JSON" in str(exc.value)
            assert "SECRET" not in str(exc.value)
            assert "access_token" not in str(exc.value)

    async def test_refresh_transport_failure_is_an_api_error(
        self, session: aiohttp.ClientSession
    ) -> None:
        """A network failure while refreshing is not an auth failure."""
        api = SkylightAPI(session, "a", "r")
        with aioresponses() as m:
            m.post(OAUTH_URL, exception=aiohttp.ClientError("reset"))
            with pytest.raises(SkylightAPIError, match="OAuth refresh failed"):
                await api._refresh_access_token()

    async def test_concurrent_refreshes_post_exactly_once(
        self, session: aiohttp.ClientSession
    ) -> None:
        """Two callers whose tokens went stale together must produce exactly
        ONE OAuth POST: the single-flight lock exists so a refresh stampede
        on a rotating refresh token cannot strand the entry with consumed
        tokens."""
        api = SkylightAPI(session, "stale", "r1")
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "fresh", "refresh_token": "r2"})
            await asyncio.gather(
                api._refresh_access_token(stale_token="stale"),
                api._refresh_access_token(stale_token="stale"),
            )
        assert len(m.requests[(("POST", URL(OAUTH_URL)))]) == 1
        assert api.access_token == "fresh"
        assert api.refresh_token == "r2"

    async def test_a_refresh_token_that_was_already_rotated_is_not_refreshed_again(
        self, session: aiohttp.ClientSession
    ) -> None:
        """The 401 handler passes the token it went out with: if a concurrent
        caller already refreshed, the second refresh is skipped entirely."""
        api = SkylightAPI(session, "current", "r")
        with aioresponses():
            # Nothing registered: any HTTP attempt would raise ClientConnectionError.
            await api._refresh_access_token(stale_token="older-than-current")
        assert api.access_token == "current"

    async def test_token_callback_failure_is_swallowed(
        self, session: aiohttp.ClientSession
    ) -> None:
        calls: list[int] = []

        async def boom(access: str, refresh: str, fp: str | None) -> None:
            calls.append(1)
            raise RuntimeError("persistence down")

        api = SkylightAPI(session, "a", "r", token_update_cb=boom)
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "x", "refresh_token": "y"})
            await api._refresh_access_token()
        assert api.access_token == "x"
        assert calls == [1]


class TestPathSafety:
    """Ids are refused before they become URL segments; the finished path is
    checked at the one boundary every request goes through."""

    @pytest.mark.parametrize("value", ["1962469057", "12345-2026-11-11-1400", "abc_DEF-9", 42])
    async def test_valid_ids_pass_through_unchanged(self, value: Any) -> None:
        assert _id(value) == str(value)

    @pytest.mark.parametrize(
        "value",
        (
            "..",
            "../lists/42",
            "../../../frames/other/messages/1",
            "1/../..",
            "1?x=1",
            "1#frag",
            "a/b",
            "a.b",
            "a b",
            "",
            "123\n",
        ),
    )
    async def test_anything_that_could_shape_a_path_is_refused(self, value: str) -> None:
        with pytest.raises(SkylightAPIError, match="not an identifier"):
            _id(value)

    @pytest.mark.parametrize("value", (None, True, False))
    async def test_none_and_booleans_are_not_ids(self, value: Any) -> None:
        with pytest.raises(SkylightAPIError):
            _id(value)

    @pytest.mark.parametrize(
        "bad",
        ("../chores/1", "../../../frames/other/calendar_events/1", "..", "1?x=1"),
    )
    async def test_a_traversal_id_never_becomes_a_request(
        self, client: SkylightAPI, bad: str
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="not an identifier"):
                await client.delete_list("1", bad)
        assert not m.requests

    @pytest.mark.parametrize(
        "bad",
        (
            "/api/frames/1/lists/../chores/1",
            "/api/frames/1/lists?x=1",
            "/api/frames/1/lists#f",
            "/api/frames/1//lists",
            "/api/frames/1/lists/",
            "/api/frames/../../other",
            "/auth/session",
            "/api/frames/1/lists/a.b",
        ),
    )
    async def test_the_request_boundary_refuses_any_unsafe_path(
        self, client: SkylightAPI, bad: str
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="id-safe segments"):
                await client._request("DELETE", bad)
        assert not m.requests

    async def test_an_id_smuggled_in_through_an_alias_is_still_refused(
        self, client: SkylightAPI
    ) -> None:
        # The static guard cannot see aliases; the boundary can.
        lid = "../chores/1"
        path = f"/api/frames/{_id('1')}/lists/{lid}"
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="id-safe segments"):
                await client._request("DELETE", path)
        assert not m.requests

    @pytest.mark.parametrize(
        "good",
        (
            "/api/frames/1",
            "/api/frames/1/devices",
            "/api/frames/1/chores/create_multiple",
            "/api/frames/1/meals/recipes/12345-2026-11-11-1400/add_to_grocery_list",
            "/api/frames/1/nudges/555001",
            "/api/frames/1/nudge_deliveries",
        ),
    )
    async def test_every_real_path_shape_passes_the_boundary(self, good: str) -> None:
        assert _PATH_RE.fullmatch(good)

    @pytest.mark.parametrize(
        "good",
        (
            "/api/frames/1/lists",
            "/api/frames/1/chores/create_multiple",
            "/api/frames/1/meals/recipes/12345-2026-11-11-1400/add_to_grocery_list",
        ),
    )
    async def test_real_paths_reach_the_server_through_the_boundary(
        self, client: SkylightAPI, good: str
    ) -> None:
        # The fake has no such POST routes, so a 4xx proves the request went
        # out — the boundary would have refused with a different message.
        with aioresponses() as m:
            m.post(f"{BASE_URL}{good}", status=404, body="{}")
            with pytest.raises(SkylightAPIError, match=r"→ 4\d\d:"):
                await client._request("POST", good)


class TestParseHardening:
    """A 200 with a non-JSON or mis-shaped body is an API/auth error, never a
    traceback. Statuses lie — captive portals, maintenance pages and WAF
    interstitials all answer 200 with HTML."""

    async def test_a_non_json_200_is_an_api_error_describing_not_echoing(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames",
                body="<html>maintenance</html>",
                content_type="text/html",
            )
            with pytest.raises(SkylightAPIError) as exc:
                await client._request("GET", "/api/frames")
        assert "GET /api/frames" in str(exc.value)
        assert "non-JSON" in str(exc.value)
        assert "an HTML page" in str(exc.value)
        assert "<html>" not in str(exc.value)  # described, never echoed

    async def test_a_non_json_200_is_never_cached_for_a_later_304(
        self, client: SkylightAPI
    ) -> None:
        for _ in range(2):
            with aioresponses() as m:
                m.get(
                    f"{BASE_URL}/api/frames",
                    body="<html>maintenance</html>",
                    content_type="text/html",
                    headers={"ETag": '"portal-v1"'},
                )
                with pytest.raises(SkylightAPIError):
                    await client._request("GET", "/api/frames", cacheable=True)
                # the request must be unconditional both times: no validator kept
                headers = last_kwargs(m, "GET", f"{BASE_URL}/api/frames")["headers"]
                assert headers.get("If-None-Match") is None
        assert client._etags == {}

    async def test_bytes_outside_the_declared_charset_are_still_only_an_api_error(
        self, client: SkylightAPI
    ) -> None:
        # A portal page with one Windows-1252 byte declared as utf-8: resp.text()
        # itself would raise UnicodeDecodeError before any handling ran.
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames",
                body=b"<html>maintenance \x92 page</html>",
                content_type="text/html",
            )
            with pytest.raises(SkylightAPIError, match="an HTML page"):
                await client._request("GET", "/api/frames")

    async def test_an_undecodable_s3_error_body_is_an_api_error(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        class FakeResponse:
            status = 403
            headers: dict[str, str] = {}

            async def text(self, encoding: str | None = None, errors: str = "strict") -> str:
                if errors != "replace":
                    raise UnicodeDecodeError("utf-8", b"\x92", 0, 1, "invalid start byte")
                return "<html>\ufffd AccessDenied</html>"

        class FakePut:
            async def __aenter__(self) -> FakeResponse:
                return FakeResponse()

            async def __aexit__(self, *exc: object) -> bool:
                return False

        def fake_put(*args: Any, **kwargs: Any) -> FakePut:
            return FakePut()  # session.put returns a context manager, not a coroutine

        async def ok_creds() -> dict[str, Any]:
            return await client._request("GET", "/api/messages/cloud_upload_credentials")

        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/messages/cloud_upload_credentials",
                payload={
                    "data": {
                        "credentials": {
                            "access_key_id": "a",
                            "secret_access_key": "s",
                            "session_token": "t",
                        },
                        "bucket": "b",
                        "region": "r",
                        "key_prefix": "p/",
                    }
                },
            )
            monkeypatch.setattr(client._session, "put", fake_put)
            with pytest.raises(SkylightAPIError, match="S3 upload failed 403"):
                await client.upload_media(["1"], b"bytes", "jpg", "image/jpeg")

    async def test_a_collection_200_of_the_wrong_shape_is_an_api_error(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def list_body(method: str, p: str, **kw: Any) -> list[dict[str, Any]]:
            return []

        calls = [
            client.get_frames,
            lambda: client.get_devices("1"),
            lambda: client.get_alarms("1", "2"),
        ]
        for call in calls:
            monkeypatch.setattr(client, "_request", list_body)
            with pytest.raises(SkylightAPIError, match="unexpected shape"):
                await call()
        monkeypatch.undo()

    async def test_a_document_endpoint_receiving_a_non_object_200_is_an_api_error(
        self, client: SkylightAPI
    ) -> None:
        """_request_json narrows honestly: a list body on a document endpoint
        raises instead of the old silent {} swallow."""
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/lists", payload=[])
            with pytest.raises(SkylightAPIError, match="unexpected shape"):
                await client.get_lists("1")

    async def test_rows_that_are_not_objects_are_dropped_not_tracebacks(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def odd_rows(method: str, p: str, **kw: Any) -> dict[str, Any]:
            return {
                "data": [
                    "x",
                    42,
                    None,
                    {"id": "ok", "attributes": "bright"},
                    {"id": "ok2", "attributes": ["a"]},
                ]
            }

        monkeypatch.setattr(client, "_request", odd_rows)
        devices = await client.get_devices("1")
        alarms = await client.get_alarms("1", "2")
        assert [d["id"] for d in devices] == ["ok", "ok2"]
        assert all(d["attributes"] == {} for d in devices)
        assert all(a["attributes"] == {} for a in alarms)


class TestEtagCache:
    async def test_304_replays_a_parsed_cached_body(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames",
                payload=FRAMES_BODY,
                headers={"ETag": 'W/"v1"'},
            )
            first = await client._request("GET", "/api/frames", cacheable=True)
            assert first == FRAMES_BODY

        with aioresponses() as m:
            # 304 with the matching validator: replay from cache. No plain
            # replay is registered, so a second real request would raise.
            m.get(
                f"{BASE_URL}/api/frames",
                status=304,
                headers={"ETag": 'W/"v1"'},
            )
            second = await client._request("GET", "/api/frames", cacheable=True)
            headers = last_kwargs(m, "GET", f"{BASE_URL}/api/frames")["headers"]
            assert headers.get("If-None-Match") == 'W/"v1"'
        assert second == FRAMES_BODY

    async def test_304_without_cache_raises(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", status=304)
            with pytest.raises(SkylightAPIError):
                await client._request("GET", "/api/frames", cacheable=True)

    async def test_cache_is_not_used_on_uncacheable_gets(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/chores", payload={"data": []})
            await client._request("GET", "/api/frames/1/chores")
            # Second call must hit the wire again — register another response.
            m.get(f"{BASE_URL}/api/frames/1/chores", payload={"data": []})
            await client._request("GET", "/api/frames/1/chores")


class TestChoreEndpoints:
    async def test_create_chores_sends_flat_fanout_body(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/chores/create_multiple", payload={"data": {}})
            await client.create_chores(
                "1",
                "Take out trash",
                "2026-10-06",
                category_ids=["10", 20],  # type: ignore[list-item]  # int ID is coerced to str
                description="Weekly",
                up_for_grabs=True,
            )

        body: dict[str, Any] = last_json(
            m, "POST", f"{BASE_URL}/api/frames/1/chores/create_multiple"
        )
        assert body["summary"] == "Take out trash"
        assert body["start"] == "2026-10-06"
        assert body["category_ids"] == ["10", "20"]
        assert body["up_for_grabs"] is True
        # Every key present, nulls included — the known-good payload.
        assert "start_time" in body
        assert "recurrence_set" in body
        assert "status" not in body

    async def test_an_undated_chore_sends_a_null_start(self, client: SkylightAPI) -> None:
        """Wire-verified 2026-12-22: start=None creates an undated chore."""
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/chores/create_multiple", payload={"data": {}})
            await client.create_chores("1", "Water the plants", None, category_ids=["10"])

        body = last_json(m, "POST", f"{BASE_URL}/api/frames/1/chores/create_multiple")
        assert body["start"] is None
        assert body["summary"] == "Water the plants"

    async def test_complete_chore_omits_absent_instance_date(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/chores/5/completions", payload={"meta": {}})
            await client.complete_chore("1", "5", "2026-10-06")

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/chores/5/completions")
        assert body == {"status": "complete", "completed_on": "2026-10-06"}
        assert "instance_date" not in body
        assert "instance_time" not in body

    async def test_complete_chore_with_occurrence_date_and_time(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/chores/5/completions", payload={"meta": {}})
            await client.complete_chore(
                "1",
                "5",
                "2026-11-11",
                instance_date="2026-11-11",
                instance_time="14:00",
            )

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/chores/5/completions")
        assert body["instance_date"] == "2026-11-11"
        assert body["instance_time"] == "14:00"

    async def test_complete_chore_credits_an_explicit_member(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/chores/5/completions", payload={"meta": {}})
            await client.complete_chore("1", "5", "2026-10-06", category_id="77")

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/chores/5/completions")
        assert body["category_id"] == "77"

    async def test_uncomplete_chore_sends_pending(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/chores/5/completions", payload={})
            await client.uncomplete_chore("1", "5")

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/chores/5/completions")
        assert body == {"status": "pending"}

    async def test_uncomplete_chore_carries_the_occurrence(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/chores/5/completions", payload={})
            await client.uncomplete_chore("1", "5", "2026-11-11", instance_time="07:30")

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/chores/5/completions")
        assert body == {
            "status": "pending",
            "instance_date": "2026-11-11",
            "instance_time": "07:30",
        }

    async def test_get_chores_includes_late_and_up_for_grabs(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames/1/chores?after=2026-10-01&before=2026-10-08"
                "&include_late=true&include_up_for_grabs=true",
                payload={"data": []},
            )
            await client.get_chores("1", "2026-10-01", "2026-10-08")


class TestDeviceEndpoints:
    async def test_get_devices_normalizes_ids(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames/1/devices",
                payload={"data": [{"id": 7, "attributes": {"role": "buddy"}}, {"id": None}]},
            )
            devices = await client.get_devices("1")
        assert devices == [{"id": "7", "attributes": {"role": "buddy"}}]

    async def test_patch_device_flat_body(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.patch(f"{BASE_URL}/api/frames/1/devices/7", payload={"data": {"attributes": {}}})
            await client.patch_device("1", "7", {"brightness": 200})

        body = last_json(m, "PATCH", f"{BASE_URL}/api/frames/1/devices/7")
        assert body == {"brightness": 200}
        assert "data" not in body  # no JSON:API envelope

    async def test_sleep_now_is_a_bodyless_post_to_start_sleep(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/devices/7/start_sleep", payload={"data": {}})
            await client.set_device_sleeping("1", "7", True)

        kwargs = request_kwargs_for(m, "POST", "/api/frames/1/devices/7/start_sleep")
        assert kwargs.get("json") is None  # bodyless, like the app's request

    async def test_wake_is_a_bodyless_post_to_end_sleep(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/devices/7/end_sleep", body="")
            assert await client.set_device_sleeping("1", "7", False) == {}


class TestWireShapeCorrections:
    """Shapes the library shipped that the integration later corrected on the
    wire — the JSON:API envelope for lists is the big one (S1)."""

    async def test_create_list_sends_a_flat_body_with_all_three_fields(
        self, client: SkylightAPI
    ) -> None:
        """Wire-verified 2026-12-15: the envelope reads as blank fields (422)."""
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/lists", payload={"data": {}})
            await client.create_list("1", "Groceries", kind="shopping", color="#A8D4D3")

        body = last_json(m, "POST", f"{BASE_URL}/api/frames/1/lists")
        assert body == {"label": "Groceries", "kind": "shopping", "color": "#A8D4D3"}
        assert "data" not in body  # flat, no envelope

    async def test_update_list_sends_a_flat_body(self, client: SkylightAPI) -> None:
        """With the envelope the server answered 200 and changed nothing."""
        with aioresponses() as m:
            m.put(f"{BASE_URL}/api/frames/1/lists/2", payload={"data": {}})
            await client.update_list("1", "2", {"label": "Renamed"})

        body = last_json(m, "PUT", f"{BASE_URL}/api/frames/1/lists/2")
        assert body == {"label": "Renamed"}

    async def test_adjust_reward_points_sends_signed_delta(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/reward_points", payload={"data": {}})
            await client.adjust_reward_points("1", ["77", 88], -5)  # type: ignore[list-item]

        body = last_json(m, "POST", f"{BASE_URL}/api/frames/1/reward_points")
        assert body == {"category_ids": ["77", "88"], "points": -5}

    async def test_create_task_box_item_sends_the_flat_body(self, client: SkylightAPI) -> None:
        # Verified live 2026-12-29: the JSON:API envelope answers 422
        # "Summary can't be blank"; the flat body answers 201. Nulls go as
        # nulls — the proven shape — and the stars key is reward_points.
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/task_box/items", payload={"data": {}})
            await client.create_task_box_item("1", "Dishes", reward_points=5)

        body = last_json(m, "POST", f"{BASE_URL}/api/frames/1/task_box/items")
        assert body == {
            "summary": "Dishes",
            "emoji_icon": None,
            "routine": False,
            "reward_points": 5,
        }

    async def test_get_reward_points_reads_the_bare_array(self, client: SkylightAPI) -> None:
        # Live 2026-12-29: one plain object per family member, no envelope.
        # 0.3.0 read this route as a document and raised on every real reply.
        rows = [
            {"category_id": 1234567, "current_point_balance": 12, "lifetime_points_earned": 40},
            {"category_id": 1234568, "current_point_balance": 0, "lifetime_points_earned": 3},
        ]
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/reward_points", payload=rows)
            assert await client.get_reward_points("1") == rows

    async def test_get_reward_points_refuses_a_document(self, client: SkylightAPI) -> None:
        # The narrowing cuts the other way too: a document where the array
        # belongs is an API error, not a list with one dict in it.
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/reward_points", payload={"data": []})
            with pytest.raises(SkylightAPIError, match="unexpected shape \\(dict\\)"):
                await client.get_reward_points("1")

    def test_data_rows_is_public_and_the_old_name_still_binds(self) -> None:
        from skylight_api import data_rows
        from skylight_api.client import _data_rows

        assert _data_rows is data_rows
        assert data_rows({"data": [{"id": 1}]}, "GET x") == [{"id": 1}]
        with pytest.raises(SkylightAPIError, match="unexpected shape \\(list\\)"):
            data_rows([{"id": 1}], "GET x")

    def test_the_error_text_does_not_announce_the_status_twice(self) -> None:
        sent = SkylightAPIError("PUT /api/frames/1/calendar_events/5 → 422: nope", status_code=422)
        assert str(sent) == "PUT /api/frames/1/calendar_events/5 → 422: nope"
        bare = SkylightAPIError("nope", status_code=502)
        assert str(bare) == "nope (HTTP 502)"


class TestPhotoEndpoints:
    """The photo stream is `photos` here even though its wire resource is
    /messages — nouns follow the app's labels (skylight-cli made the same
    cut in v0.5.0). The app's Messages feature is the /nudges resource:
    tests/unit/test_messages.py."""

    async def test_get_photos_reads_the_wire_message_feed(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames/1/messages?page_token=__START__",
                payload={"data": []},
            )
            assert await client.get_photos("1") == {"data": []}
        assert len(m.requests) == 1

    async def test_delete_photo_deletes_the_wire_message_resource(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.delete(f"{BASE_URL}/api/frames/1/messages/42", body="")
            assert await client.delete_photo("1", "42") is None

    @pytest.mark.parametrize("bad", ("../frames/other/messages/1", "..", "1?x=1"))
    async def test_a_traversal_photo_id_never_becomes_a_request(
        self, client: SkylightAPI, bad: str
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="not an identifier"):
                await client.delete_photo("1", bad)
        assert not m.requests

    async def test_get_photo_returns_the_rows_attributes(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/frames/1/messages/42",
                payload={
                    "data": {
                        "id": "42",
                        "type": "message_status",
                        "attributes": {"caption": "Sunday brunch", "sender_name": "Grandma"},
                    }
                },
            )
            attrs = await client.get_photo("1", "42")
        assert attrs == {"caption": "Sunday brunch", "sender_name": "Grandma"}

    @pytest.mark.parametrize(
        "doc",
        (
            {"data": None},
            {"data": "x"},
            {"data": {"attributes": "x"}},
            {"data": {"attributes": None}},
            {},
        ),
    )
    async def test_a_200_without_an_attributes_object_is_an_api_error(
        self, client: SkylightAPI, doc: dict[str, Any]
    ) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/messages/42", payload=doc)
            with pytest.raises(SkylightAPIError, match="unexpected shape"):
                await client.get_photo("1", "42")


class TestUploadCredentialValidation:
    """A 200 with an unexpected credentials shape must not surface as a bare
    KeyError/TypeError, and must not steer the signed PUT to another host."""

    async def _run(
        self,
        client: SkylightAPI,
        monkeypatch: pytest.MonkeyPatch,
        creds: dict[str, Any],
        extra: dict[str, Any],
    ) -> None:
        async def shaped() -> dict[str, Any]:
            return {"data": {"credentials": creds, **extra}}

        monkeypatch.setattr(client, "get_cloud_upload_credentials", shaped)
        with pytest.raises(SkylightAPIError, match="malformed"):
            await client.upload_media(["1"], b"bytes", "jpg", "image/jpeg")

    async def test_missing_credential_keys(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._run(
            client,
            monkeypatch,
            {"access_key_id": "a"},
            {"bucket": "b", "region": "r", "key_prefix": "p/"},
        )

    async def test_null_key_prefix(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._run(
            client,
            monkeypatch,
            {"access_key_id": "a", "secret_access_key": "s", "session_token": "t"},
            {"bucket": "b", "region": "r", "key_prefix": None},
        )

    async def test_a_bracketed_bucket_is_an_api_error_not_a_signer_traceback(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._run(
            client,
            monkeypatch,
            {"access_key_id": "a", "secret_access_key": "s", "session_token": "t"},
            {"bucket": "a[b", "region": "r", "key_prefix": "p"},
        )

    async def test_empty_credentials_object(
        self, client: SkylightAPI, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await self._run(client, monkeypatch, {}, {"bucket": "b", "region": "r", "key_prefix": "p/"})

    async def test_a_junk_credentials_body_is_not_echoed(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/messages/cloud_upload_credentials",
                body=f"Notice: x{SECRET_DOC}",
                content_type="text/html",
            )
            with pytest.raises(SkylightAPIError) as exc:
                await client.upload_media(["1"], b"bytes", "jpg", "image/jpeg")
        assert "non-JSON" in str(exc.value)
        assert "SECRET" not in str(exc.value)
        assert "access_key_id" not in str(exc.value)

    async def test_happy_path_signs_off_loop_and_registers_the_upload(
        self, client: SkylightAPI
    ) -> None:
        put_url_re = re.compile(r"https://b\.s3\.r\.amazonaws\.com/.+")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/api/messages/cloud_upload_credentials",
                payload={
                    "data": {
                        "credentials": {
                            "access_key_id": "a",
                            "secret_access_key": "s",
                            "session_token": "t",
                        },
                        "bucket": "b",
                        "region": "r",
                        "key_prefix": "p/",
                    }
                },
            )
            m.put(put_url_re, status=200, headers={"ETag": '"abc123"'})
            m.post(
                f"{BASE_URL}/api/messages/uploads",
                payload={"data": {"message_ids": ["m1"]}},
            )
            result = await client.upload_media(["1"], b"bytes", "jpg", "image/jpeg")

        assert result == {"data": {"message_ids": ["m1"]}}
        notify = last_json(m, "POST", f"{BASE_URL}/api/messages/uploads")
        assert notify["file_upload"]["etag"] == '"abc123"'  # re-quoted for Skylight
        assert notify["frame_ids"] == ["1"]
        put_headers = request_kwargs_for(m, "PUT", "amazonaws.com")["headers"]
        assert put_headers["x-amz-content-sha256"] != "UNSIGNED-PAYLOAD"  # really signed


class TestOAuthExchanges:
    async def test_exchange_refresh_token(self, session: aiohttp.ClientSession) -> None:
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "a2", "refresh_token": "r2"})
            tokens = await exchange_refresh_token(session, "r1", "fp")
        assert tokens == {"access_token": "a2", "refresh_token": "r2"}

    async def test_exchange_refresh_token_failure(self, session: aiohttp.ClientSession) -> None:
        with aioresponses() as m:
            m.post(OAUTH_URL, status=400, body="invalid_grant")
            with pytest.raises(SkylightAuthError):
                await exchange_refresh_token(session, "r1")

    async def test_exchange_refresh_token_never_echoes_a_body(
        self, session: aiohttp.ClientSession
    ) -> None:
        for shape, body in SECRET_BODIES.items():
            with aioresponses() as m:
                m.post(OAUTH_URL, body=body, content_type="text/html")
                with pytest.raises(SkylightAuthError) as exc:
                    await exchange_refresh_token(session, "r1")
            assert "non-JSON" in str(exc.value)
            assert "SECRET" not in str(exc.value)

    async def test_exchange_refresh_token_null_refresh_keeps_the_old(
        self, session: aiohttp.ClientSession
    ) -> None:
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "a2", "refresh_token": None})
            tokens = await exchange_refresh_token(session, "r1")
        assert tokens == {"access_token": "a2", "refresh_token": "r1"}

    async def test_exchange_authorization_code(self, session: aiohttp.ClientSession) -> None:
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": "a2", "refresh_token": "r2"})
            tokens = await exchange_authorization_code(session, "code1", "verifier1")
        assert tokens == {"access_token": "a2", "refresh_token": "r2"}
        body = last_form(m, "POST", OAUTH_URL)
        assert body["grant_type"] == "authorization_code"
        assert body["code_verifier"] == "verifier1"

    async def test_code_exchange_never_echoes_a_token(self, session: aiohttp.ClientSession) -> None:
        for shape, body in SECRET_BODIES.items():
            with aioresponses() as m:
                m.post(OAUTH_URL, body=body, content_type="text/html")
                with pytest.raises(SkylightAuthError) as exc:
                    await exchange_authorization_code(session, "code1", "verifier1")
            assert "Code exchange" in str(exc.value)
            assert "SECRET" not in str(exc.value)

    async def test_code_exchange_missing_tokens_is_keys_only(
        self, session: aiohttp.ClientSession
    ) -> None:
        with aioresponses() as m:
            m.post(OAUTH_URL, payload={"access_token": {"a": 1}, "refresh_token": 7})
            with pytest.raises(SkylightAuthError, match="missing tokens") as exc:
                await exchange_authorization_code(session, "code1", "verifier1")
        assert "SECRET" not in str(exc.value)


class TestRecipeEndpoints:
    """Ported from the integration's v3.6.0 wire tests (tests/test_recipes.py and
    the recipes routes in tests/test_api_http.py): the list row as the web app
    receives it (2026-12-27) and the create reply (wire-verified 2026-12-28)."""

    async def test_get_recipes_asks_for_the_slot_included_and_returns_the_raw_document(
        self, client: SkylightAPI
    ) -> None:
        doc = {
            "data": [
                {
                    "id": "7654321",
                    "type": "meal_recipe",
                    "attributes": {"summary": "Tomato soup", "description": None},
                    "relationships": {
                        "meal_category": {"data": {"id": "1234567", "type": "meal_category"}}
                    },
                }
            ],
            "included": [
                {"id": "1234567", "type": "meal_category", "attributes": {"label": "Dinner"}}
            ],
        }
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames/1/meals/recipes?include=meal_category", payload=doc)
            out = await client.get_recipes("1")
        assert out == doc  # raw document, `included` intact — the slot label lives there

    async def test_create_recipe_sends_a_flat_body_with_description_always_present(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/meals/recipes", payload={"data": {}}, status=201)
            await client.create_recipe("1", "Rice", meal_category_id="1234567")
        body = last_json(m, "POST", f"{BASE_URL}/api/frames/1/meals/recipes")
        assert body == {"summary": "Rice", "description": None, "meal_category_id": "1234567"}
        assert "data" not in body  # flat, no envelope

    async def test_a_201_single_object_echo_is_returned_as_is(self, client: SkylightAPI) -> None:
        """The live reply to a create: a JSON:API document with ONE data object."""
        echo = {"data": {"id": "7654322", "type": "meal_recipe", "attributes": {"summary": "Rice"}}}
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/meals/recipes", payload=echo, status=201)
            out = await client.create_recipe("1", "Rice")
        assert out == echo

    async def test_a_list_shaped_echo_passes_through_like_meal_sittings(
        self, client: SkylightAPI
    ) -> None:
        # POST …/meals/sittings answers {"data": [<sitting>]} — the raw document
        # comes back either way; a caller reads the shape it expects.
        echo = {"data": [{"id": "7", "type": "meal_sitting"}]}
        with aioresponses() as m:
            m.post(f"{BASE_URL}/api/frames/1/meals/sittings", payload=echo, status=201)
            out = await client.create_meal_sitting("1", "2026-12-30", "1234567")
        assert out == echo

    async def test_a_blank_summary_surfaces_the_field_keyed_422(self, client: SkylightAPI) -> None:
        """Recipe validation errors come back as an object keyed by field —
        not the array the Messages routes answer with."""
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/api/frames/1/meals/recipes",
                status=422,
                payload={"errors": {"summary": ["can't be blank"]}},
            )
            with pytest.raises(SkylightAPIError) as exc:
                await client.create_recipe("1", " ")
        assert exc.value.status_code == 422
        assert "can't be blank" in str(exc.value)

"""Messages — the app's text messages (wire resource: nudges) — against the
wire contract of 2026-12-28.

Every trap the contract names is pinned here: the two delivery-gate headers
(and that other routes keep their own), the flat request body beside a
JSON:API echo, the integer/string id split, the always-present targeting
flags, the offset-aware ``deliver_at``, the voice enum, and the single-
object decode of a create/edit echo beside the array of a list.
"""

import datetime as dt
import re
from typing import Any

import pytest
from aioresponses import aioresponses

from skylight_api import (
    BASE_URL,
    OAUTH_URL,
    SkylightAPI,
    SkylightAPIError,
    SkylightAuthError,
    message_row,
)
from skylight_api.const import (
    API_VERSION,
    MESSAGE_ORIGIN,
    MESSAGE_REFERER,
    MESSAGE_USER_AGENT,
    USER_AGENT,
)

AFTER = "2026-12-28T00:00:00-06:00"
BEFORE = "2026-12-29T00:00:00-06:00"
# The app's Messages, on the wire. (The wire's /messages is the photo feed.)
MESSAGES = f"{BASE_URL}/api/frames/1/nudges"
DELIVERIES = f"{BASE_URL}/api/frames/1/nudge_deliveries"
WINDOW_RE = re.compile(re.escape(MESSAGES) + r"\?after=.+&before=.+")
LEDGER_RE = re.compile(re.escape(DELIVERIES) + r"\?after=.+&before=.+")
AWARE = "2026-12-28T17:18:52.276-06:00"
# The gate, spelled exactly as the contract spells it.
GATE = {
    "User-Agent": "SkylightMobile (web)",
    "Skylight-Api-Version": "2026-12-14",
    "Origin": "https://ourskylight.com",
    "Referer": "https://ourskylight.com/",
}


def echo(
    *,
    devices: tuple[str, ...] = ("7654321",),
    categories: tuple[int, ...] = (1234567,),
    sender: int | None = None,
    **attrs: Any,
) -> dict[str, Any]:
    """A create/edit echo in the contract's exact shape (synthetic ids)."""
    return {
        "data": {
            "id": "555001",
            "type": "nudge",
            "attributes": {
                "id": 555001,
                "body": "Test message",
                "deliver_at": "2026-12-28T23:37:59.694Z",
                "rrule": None,
                "recurring_until": None,
                "recurring": False,
                "voice_kind": "kirk_voice",
                "all_profiles": True,
                "all_devices": True,
                "audio_url": None,
                **attrs,
            },
            "relationships": {
                "categories": {"data": [{"id": str(c), "type": "category"} for c in categories]},
                "sender_category": {
                    "data": None if sender is None else {"id": str(sender), "type": "category"}
                },
                "devices": {"data": [{"id": d, "type": "device"} for d in devices]},
            },
        }
    }


def calls(m: aioresponses, method: str, needle: str) -> list[dict[str, Any]]:
    """Request kwargs of every recorded call whose URL contains ``needle``."""
    out: list[dict[str, Any]] = []
    for (req_method, url), entries in m.requests.items():
        if req_method == method and needle in str(url):
            out.extend(kwargs for _, kwargs in entries)
    return out


def last_headers(m: aioresponses, method: str, needle: str) -> dict[str, str]:
    return calls(m, method, needle)[-1]["headers"]


def last_body(m: aioresponses, method: str, needle: str) -> dict[str, Any]:
    return calls(m, method, needle)[-1]["json"]


def register_all(m: aioresponses) -> None:
    m.get(WINDOW_RE, payload={"data": []})
    m.post(MESSAGES, payload=echo())
    m.patch(f"{MESSAGES}/555001", payload=echo())
    m.delete(f"{MESSAGES}/555001", body="")
    m.get(LEDGER_RE, payload={"data": []})


ROUTES = {
    "list": ("GET", "/nudges", lambda c: c.get_messages("1", AFTER, BEFORE)),
    "create": ("POST", "/nudges", lambda c: c.create_message("1", "Dinner in 10", AWARE)),
    "edit": (
        "PATCH",
        "/nudges/",
        lambda c: c.update_message("1", "555001", {"body": "Edited"}),
    ),
    "delete": ("DELETE", "/nudges/", lambda c: c.delete_message("1", "555001")),
    "ledger": (
        "GET",
        "/nudge_deliveries",
        lambda c: c.get_message_deliveries("1", AFTER, BEFORE),
    ),
}


class TestDeliveryGate:
    @pytest.mark.parametrize("label", list(ROUTES))
    async def test_every_messages_route_carries_the_gate_headers(
        self, client: SkylightAPI, label: str
    ) -> None:
        method, needle, call = ROUTES[label]
        with aioresponses() as m:
            register_all(m)
            await call(client)
            headers = last_headers(m, method, needle)
            sent = len(calls(m, method, needle))
        assert sent == 1
        for key, value in GATE.items():
            assert headers[key] == value, key
        assert headers["Authorization"] == "Bearer test-access"
        assert headers["Accept"] == "application/json"

    def test_the_gate_is_spelled_exactly_as_the_contract_spells_it(self) -> None:
        from skylight_api.client import _MESSAGE_HEADERS

        assert dict(_MESSAGE_HEADERS) == GATE
        assert (MESSAGE_USER_AGENT, MESSAGE_ORIGIN, MESSAGE_REFERER) == (
            GATE["User-Agent"],
            GATE["Origin"],
            GATE["Referer"],
        )

    async def test_other_routes_keep_their_own_client_identity(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(f"{BASE_URL}/api/frames", payload={"data": []})
            await client.get_frames()
            headers = last_headers(m, "GET", "/api/frames")
        assert headers["User-Agent"] == USER_AGENT != MESSAGE_USER_AGENT
        assert headers["Skylight-Api-Version"] == API_VERSION == "2026-05-01"
        assert "Origin" not in headers
        assert "Referer" not in headers

    async def test_the_gate_headers_survive_the_401_refresh_retry(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.get(WINDOW_RE, status=401, repeat=True)  # consumed once per call otherwise
            m.post(OAUTH_URL, payload={"access_token": "fresh", "refresh_token": "r2"})
            with pytest.raises(SkylightAuthError):
                await client.get_messages("1", AFTER, BEFORE)
            sent = [c["headers"] for c in calls(m, "GET", "/nudges")]
        assert len(sent) == 2
        for headers in sent:
            assert {k: headers[k] for k in GATE} == GATE
        assert [h["Authorization"] for h in sent] == ["Bearer test-access", "Bearer fresh"]


class TestCreateMessage:
    async def test_everyone_on_every_screen_sends_the_app_schema_exactly(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message("1", "Dinner in 10", AWARE)
        assert last_body(m, "POST", "/nudges") == {
            "body": "Dinner in 10",
            "all_profiles": True,
            "all_devices": True,
            "sender_category_id": None,
            "deliver_at": AWARE,
            "rrule": None,
            "voice_kind": "kirk_voice",
        }

    async def test_person_targeted_sends_integer_category_ids_and_no_device_array(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message(
                "1", "Chores time", AWARE, all_profiles=False, category_ids=[1234567, "2222222"]
            )
        body = last_body(m, "POST", "/nudges")
        assert body["category_ids"] == [1234567, 2222222]
        assert body["all_profiles"] is False
        assert "device_ids" not in body
        assert body["all_devices"] is True

    async def test_device_ids_are_strings_even_when_given_as_ints(
        self, client: SkylightAPI
    ) -> None:
        """The wire silently drops numeric device ids: 200, nothing renders."""
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message(
                "1", "Bedtime", AWARE, all_devices=False, device_ids=[7654321, "1111111"]
            )
        body = last_body(m, "POST", "/nudges")
        assert body["device_ids"] == ["7654321", "1111111"]
        assert body["all_devices"] is False
        assert "category_ids" not in body
        assert body["all_profiles"] is True

    async def test_recurring_sender_and_voice_carry_through(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message(
                "1",
                "Bedtime",
                AWARE,
                rrule="FREQ=DAILY",
                recurring_until="2027-01-31",
                voice_kind="silent",
                sender_category_id="3333333",
            )
        body = last_body(m, "POST", "/nudges")
        assert body["rrule"] == "FREQ=DAILY"
        assert body["recurring_until"] == "2027-01-31"
        assert body["voice_kind"] == "silent"
        assert body["sender_category_id"] == 3333333

    async def test_create_returns_the_flattened_row_with_the_binding_proof(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(
                MESSAGES,
                payload=echo(
                    devices=("7654321", "1111111"),
                    categories=(1234567, 2222222),
                    sender=3333333,
                    audio_url="https://cdn.example/x.mp3",
                ),
            )
            row = await client.create_message(
                "1", "Bedtime", AWARE, all_devices=False, device_ids=["7654321", "1111111"]
            )
        assert row["id"] == "555001"
        assert row["device_ids"] == ["7654321", "1111111"]
        assert row["category_ids"] == ["1234567", "2222222"]
        assert row["sender_category_id"] == "3333333"
        assert row["body"] == "Test message"
        assert row["audio_url"] == "https://cdn.example/x.mp3"
        assert row["recurring"] is False
        for envelope_key in ("attributes", "relationships", "type"):
            assert envelope_key not in row

    async def test_an_echo_without_the_devices_relationship_reads_as_unbound(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo(devices=()))
            row = await client.create_message(
                "1", "Bedtime", AWARE, all_devices=False, device_ids=["7654321"]
            )
        assert row["device_ids"] == []  # the targeting did not take

    @pytest.mark.parametrize("recipients", [None, []])
    async def test_all_profiles_false_requires_a_recipient(
        self, client: SkylightAPI, recipients: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="category_ids"):
                await client.create_message(
                    "1", "Chores", AWARE, all_profiles=False, category_ids=recipients
                )
            assert not m.requests

    @pytest.mark.parametrize("screens", [None, []])
    async def test_all_devices_false_requires_a_screen(
        self, client: SkylightAPI, screens: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="device_ids"):
                await client.create_message(
                    "1", "Bedtime", AWARE, all_devices=False, device_ids=screens
                )
            assert not m.requests

    @pytest.mark.parametrize(
        ("field", "flag"), [("category_ids", "all_profiles"), ("device_ids", "all_devices")]
    )
    async def test_an_array_beside_the_flag_that_replaces_it_is_refused(
        self, client: SkylightAPI, field: str, flag: str
    ) -> None:
        """The flag would silently win: a message meant for one person would
        go to everyone."""
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match=f"refusing {field} beside"):
                await client.create_message("1", "Chores", AWARE, **{flag: True, field: [1234567]})
            assert not m.requests

    @pytest.mark.parametrize(
        "value",
        [
            "2026-12-28T17:18:52",
            "2026-12-28",
            "2026-12-28T17:18:52.276",
            dt.datetime(2026, 12, 28, 17, 18),
        ],
    )
    async def test_a_naive_deliver_at_is_refused_before_the_request(
        self, client: SkylightAPI, value: Any
    ) -> None:
        """The wire stores a naive timestamp as UTC — almost never the intent."""
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="naive"):
                await client.create_message("1", "Dinner", value)
            assert not m.requests

    @pytest.mark.parametrize("value", ["tomorrow", "", 1769361532, None, True])
    async def test_an_unparseable_deliver_at_is_refused(
        self, client: SkylightAPI, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="deliver_at"):
                await client.create_message("1", "Dinner", value)
            assert not m.requests

    async def test_an_aware_string_is_sent_byte_exact(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message("1", "Dinner", AWARE)
        assert last_body(m, "POST", "/nudges")["deliver_at"] == AWARE

    async def test_a_zulu_timestamp_passes(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message("1", "Dinner", "2026-12-29T00:00:00Z")
        assert last_body(m, "POST", "/nudges")["deliver_at"] == "2026-12-29T00:00:00Z"

    async def test_an_aware_datetime_is_serialized_with_its_offset(
        self, client: SkylightAPI
    ) -> None:
        tz = dt.timezone(dt.timedelta(hours=-6))
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message(
                "1", "Dinner", dt.datetime(2026, 12, 28, 17, 18, 52, tzinfo=tz)
            )
        assert last_body(m, "POST", "/nudges")["deliver_at"] == "2026-12-28T17:18:52-06:00"

    @pytest.mark.parametrize("value", [None, "none", "off", "KIRK_VOICE", "", 0])
    async def test_a_voice_kind_the_wire_would_500_on_is_refused_here(
        self, client: SkylightAPI, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="voice_kind"):
                await client.create_message("1", "Dinner", AWARE, voice_kind=value)
            assert not m.requests

    @pytest.mark.parametrize("value", ["kirk_voice", "parent_voice", "silent"])
    async def test_every_voice_mode_the_wire_accepts_is_sent(
        self, client: SkylightAPI, value: str
    ) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, payload=echo())
            await client.create_message("1", "Dinner", AWARE, voice_kind=value)
        assert last_body(m, "POST", "/nudges")["voice_kind"] == value

    @pytest.mark.parametrize("field", ["all_profiles", "all_devices"])
    @pytest.mark.parametrize("value", [1, 0, "true", None])
    async def test_the_targeting_flags_must_be_json_booleans(
        self, client: SkylightAPI, field: str, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match=f"refusing {field}="):
                await client.create_message("1", "Dinner", AWARE, **{field: value})
            assert not m.requests

    @pytest.mark.parametrize("value", [["abc"], [None], [True], [1.5], 1234567, "1234567"])
    async def test_category_ids_that_are_not_an_array_of_numbers_are_refused(
        self, client: SkylightAPI, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="category_ids"):
                await client.create_message(
                    "1", "Dinner", AWARE, all_profiles=False, category_ids=value
                )
            assert not m.requests

    @pytest.mark.parametrize("value", ["7654321", 7654321, [None], [False]])
    async def test_device_ids_that_are_not_an_array_of_ids_are_refused(
        self, client: SkylightAPI, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="device"):
                await client.create_message(
                    "1", "Dinner", AWARE, all_devices=False, device_ids=value
                )
            assert not m.requests

    @pytest.mark.parametrize("value", ["../chores/1", 1.5, True, "abc"])
    async def test_a_sender_category_that_is_not_an_id_is_refused(
        self, client: SkylightAPI, value: Any
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="sender_category_id"):
                await client.create_message("1", "Dinner", AWARE, sender_category_id=value)
            assert not m.requests

    @pytest.mark.parametrize("kwargs", [{"rrule": 5}, {"recurring_until": 7}])
    async def test_rrule_and_recurring_until_are_text_or_null(
        self, client: SkylightAPI, kwargs: dict[str, Any]
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match=next(iter(kwargs))):
                await client.create_message("1", "Dinner", AWARE, **kwargs)
            assert not m.requests

    @pytest.mark.parametrize(
        "doc", [{"data": [{"id": "555001"}]}, {"data": None}, {"data": "x"}, [], {}]
    )
    async def test_a_create_echo_that_is_not_one_object_is_an_api_error(
        self, client: SkylightAPI, doc: Any
    ) -> None:
        """The list wraps an array; the echo is one object. One decoder for
        both would hand a list back where a row is expected."""
        with aioresponses() as m:
            m.post(MESSAGES, payload=doc)
            with pytest.raises(SkylightAPIError, match="unexpected shape"):
                await client.create_message("1", "Dinner", AWARE)

    async def test_a_business_rule_error_surfaces_verbatim_with_its_status(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.post(MESSAGES, status=422, payload={"errors": ["Body can't be blank"]})
            with pytest.raises(SkylightAPIError) as exc:
                await client.create_message("1", "Dinner", AWARE)
        assert exc.value.status_code == 422
        assert "Body can't be blank" in str(exc.value)


class TestListAndLedger:
    async def test_get_messages_sends_both_bounds_and_returns_the_raw_document(
        self, client: SkylightAPI
    ) -> None:
        doc = {"data": [{"id": "555001", "type": "nudge", "attributes": {}}]}
        with aioresponses() as m:
            m.get(WINDOW_RE, payload=doc)
            out = await client.get_messages("1", AFTER, BEFORE)
            params = calls(m, "GET", "/nudges")[-1]["params"]
        assert out == doc
        assert params == {"after": AFTER, "before": BEFORE}

    async def test_the_ledger_sends_both_bounds(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.get(LEDGER_RE, payload={"data": []})
            out = await client.get_message_deliveries("1", AFTER, BEFORE)
            params = calls(m, "GET", "/nudge_deliveries")[-1]["params"]
        assert out == {"data": []}
        assert params == {"after": AFTER, "before": BEFORE}


class TestUpdateMessage:
    async def test_clearing_a_repeat_sends_both_nulls(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.patch(
                f"{MESSAGES}/555001",
                payload=echo(rrule=None, recurring_until=None, recurring=False),
            )
            row = await client.update_message(
                "1", "555001", {"rrule": None, "recurring_until": None}
            )
            body = last_body(m, "PATCH", "/nudges/")
        assert body == {"rrule": None, "recurring_until": None}
        assert row["recurring"] is False

    async def test_update_normalizes_the_typed_fields_like_create(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.patch(f"{MESSAGES}/555001", payload=echo())
            await client.update_message(
                "1",
                "555001",
                {
                    "body": "Edited",
                    "device_ids": [7654321],
                    "category_ids": ["1234567"],
                    "voice_kind": "silent",
                    "deliver_at": AWARE,
                    "sender_category_id": "3333333",
                    "all_devices": False,
                    "all_profiles": False,
                },
            )
            body = last_body(m, "PATCH", "/nudges/")
        assert body == {
            "body": "Edited",
            "device_ids": ["7654321"],
            "category_ids": [1234567],
            "voice_kind": "silent",
            "deliver_at": AWARE,
            "sender_category_id": 3333333,
            "all_devices": False,
            "all_profiles": False,
        }

    async def test_untouched_keys_pass_through_unchanged(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.patch(f"{MESSAGES}/555001", payload=echo(body="Edited"))
            row = await client.update_message("1", "555001", {"body": "Edited"})
            body = last_body(m, "PATCH", "/nudges/")
        assert body == {"body": "Edited"}
        assert row["id"] == "555001"

    @pytest.mark.parametrize(
        "attributes",
        [
            {"voice_kind": None},
            {"voice_kind": "off"},
            {"device_ids": 7654321},
            {"category_ids": "1234567"},
            {"deliver_at": "2026-12-28T19:30:00"},
            {"all_devices": "yes"},
        ],
    )
    async def test_update_refuses_what_create_refuses(
        self, client: SkylightAPI, attributes: dict[str, Any]
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError):
                await client.update_message("1", "555001", attributes)
            assert not m.requests

    async def test_an_edit_echo_whose_data_is_an_array_is_an_api_error(
        self, client: SkylightAPI
    ) -> None:
        with aioresponses() as m:
            m.patch(f"{MESSAGES}/555001", payload={"data": [{"id": "555001"}]})
            with pytest.raises(SkylightAPIError, match="unexpected shape"):
                await client.update_message("1", "555001", {"body": "Edited"})


class TestDeleteMessage:
    async def test_delete_removes_the_message_and_returns_none(self, client: SkylightAPI) -> None:
        with aioresponses() as m:
            m.delete(f"{MESSAGES}/555001", body="")
            assert await client.delete_message("1", "555001") is None
            assert len(calls(m, "DELETE", "/nudges/")) == 1

    @pytest.mark.parametrize("bad", ["../frames/other/nudges/1", "..", "1?x=1"])
    async def test_a_traversal_message_id_never_becomes_a_request(
        self, client: SkylightAPI, bad: str
    ) -> None:
        with aioresponses() as m:
            with pytest.raises(SkylightAPIError, match="not an identifier"):
                await client.delete_message("1", bad)
        assert not m.requests


class TestMessageRow:
    def test_the_id_is_a_string_and_the_relationships_become_id_lists(self) -> None:
        row = message_row(echo()["data"])
        assert row["id"] == "555001"
        assert row["category_ids"] == ["1234567"]
        assert row["device_ids"] == ["7654321"]
        assert row["sender_category_id"] is None
        assert row["voice_kind"] == "kirk_voice"

    def test_attributes_carry_through_including_ones_this_library_does_not_know(
        self,
    ) -> None:
        row = message_row(echo(some_future_field={"x": 1})["data"])
        assert row["some_future_field"] == {"x": 1}
        assert row["audio_url"] is None

    def test_a_bare_row_without_relationships(self) -> None:
        assert message_row({"id": 555001, "attributes": {"body": "x"}}) == {
            "id": "555001",
            "body": "x",
            "category_ids": [],
            "device_ids": [],
            "sender_category_id": None,
        }

    def test_a_row_without_an_id_reads_as_none(self) -> None:
        assert message_row({"attributes": {}})["id"] is None

    @pytest.mark.parametrize(
        "relationships",
        [
            None,
            "x",
            [],
            {},
            {"categories": None},
            {"categories": "x"},
            {"categories": {"data": "x"}},
            {"categories": {"data": [1, None, {"id": None}, {"type": "category"}]}},
            {"devices": {"data": None}},
            {"sender_category": "x"},
            {"sender_category": {"data": "x"}},
            {"sender_category": {"data": None}},
        ],
    )
    def test_odd_relationships_read_as_no_members_never_a_traceback(
        self, relationships: Any
    ) -> None:
        out = message_row({"id": "555001", "attributes": {}, "relationships": relationships})
        assert out["category_ids"] == []
        assert out["device_ids"] == []
        assert out["sender_category_id"] is None

    @pytest.mark.parametrize("row", [None, "x", 42, []])
    def test_a_non_object_row_is_an_api_error(self, row: Any) -> None:
        with pytest.raises(SkylightAPIError, match="unexpected shape"):
            message_row(row)

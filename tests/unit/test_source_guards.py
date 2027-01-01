"""Two source-level guards the integration's HACS review pinned on this
library, re-homed here from skylight_calendar (review 6585197210) — the
client repo owns assertions about the client's own sources.

1. Token redaction: reply payloads must never be interpolated into
   exception text. The integration logs exception text verbatim, so a
   token inside a message is a token inside the log. The three guarded
   sites raise with a redacted ``(keys: {sorted(data)})`` summary, and no
   ``{data}`` f-string survives anywhere in the module.
2. Signing offload: SHA-256 of the complete upload body is CPU-bound and
   must not run on the event loop — ``upload_media`` offloads it with
   ``asyncio.to_thread``.
"""

from pathlib import Path

import skylight_api.client as client_mod

SOURCE = Path(client_mod.__file__).read_text(encoding="utf-8")


def test_no_reply_payload_is_interpolated_into_exception_text():
    assert "{data}" not in SOURCE
    assert SOURCE.count("(keys: {sorted(data)") == 3  # one per guarded site


def test_upload_media_offloads_signing_to_a_worker_thread():
    start = SOURCE.index("async def upload_media")
    nxt = SOURCE.find("async def ", start + 1)
    body = SOURCE[start : nxt if nxt != -1 else len(SOURCE)]
    assert "put_headers = _sigv4_sign(" not in body
    i = body.index("await asyncio.to_thread(")
    assert "sigv4_sign" in body[i : i + 80]

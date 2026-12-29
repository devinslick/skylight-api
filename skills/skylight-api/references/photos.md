# Photos — wire digest

The app's **Photos** tab — a paged feed of uploaded photos and videos — and
the three-step media upload. The wire resource for both is `messages` (not
the app's Messages, wire `nudges`). Spec operations: `listAlbums`,
`listPhotos`, `getPhoto`, `deletePhoto`, `getCloudUploadCredentials`,
`notifyMediaUpload` (`openapi.yaml`, tag `photos`).

Status: every operation here is **verified-live** — the feed, the details and
the credentials 2026-12-15 (the page token and albums 2026-12-26 via
skylight-cli); the upload sequence performed live June 2026 (HAR-derived) and
again 2026-12-15. `deletePhoto` is stamped verified-live with a capture as its
method (2026-12-14, from the website, answered 200); live deletes ran in the
June 2026 upload tests.

## What the server does

**The stream is wire `messages`.** `GET /api/frames/{fid}/messages?page_token=…`
returns a page of upload rows: `asset_type` (`photo` or `video`),
`asset_url`, `thumbnail_url`, `created_at`, `sender_id`, `sender_name` — and,
in the June 2026 capture, `destroyed_at`, `id`, `status`, `updated_at`. The
feed carries NO caption (verified 2026-12-15; captured June 2026). Uploads
admit videos, so a client picking "the newest photo" must filter `asset_type`
to `photo` (verified 2026-12-15).

**The caption lives only on the details route.**
`GET /api/frames/{fid}/messages/{id}` (document type `message_status`) carries
`caption`, `sender_name`, `comments_count` and — per the June 2026 capture —
`from_email`; `meta.plus_gated_content.caption` is the gate. The web app
fetches it per photo (captured June 2026; verified 2026-12-15).

**Signed CDN urls are publicly fetchable** — auth gates the listing, not the
bytes (verified 2026-12-15). The web app does NOT revalidate this feed — do
not cache it (verified 2026-12-15). Nothing reports which photo is on screen
(probed 2026-12-27); never infer it from the feed.

**The upload is three steps** (verified 2026-12-15; HAR-derived June 2026):

1. `GET /api/messages/cloud_upload_credentials` — short-lived STS
   credentials (`access_key_id`, `secret_access_key`, `session_token`) plus
   `bucket`, `region`, `key_prefix`; about an hour of life, with a
   `credentials_expire_at` in the capture (captured June 2026).
2. A SigV4-signed `PUT` to
   `https://{bucket}.s3.{region}.amazonaws.com/{key_prefix}/{uuid}.{ext}?x-id=PutObject`
   — off the Skylight server, to AWS. The bucket policy requires ALL of these
   in `SignedHeaders`, and omitting any one is `403 AccessDenied` even with a
   correct signature: `amz-sdk-invocation-id` (a fresh uuid4 per request),
   `amz-sdk-request` (`attempt=1; max=3`), `content-type`, `host`,
   `if-none-match` (`*`), `x-amz-content-sha256` (the body's SHA-256),
   `x-amz-date` (`YYYYMMDDTHHMMSSZ`), `x-amz-security-token` (the STS
   session token), `x-amz-user-agent`. These are bucket-policy conditions,
   not signature correctness — boto3 signs correctly and still 403s if it
   omits any (captured June 2026). A `200 OK` carries the `ETag` header (the
   MD5 hex, in quotes).
3. `POST /api/messages/uploads` with the bucket, the key and the re-quoted
   ETag — creates the `message_status` records. The photo appears on the
   frame immediately after this step (verified June 2026).

**Nothing on the Skylight side states a size limit.** The credentials
response has no limit field and S3 accepts whatever the signed PUT carries;
the app enforces its own constant (`MAX_UPLOAD_SIZE_MB`) whose value was not
recovered statically, and the `] (5MB)` string beside it is the AWS
multipart minimum part size, not an app limit (captured from the app bundle
2026-12-14). **The 50 MB cap is the integration's own decision** (spec).

## Request shapes

Step 3 — register the upload (verified 2026-12-15; shape from the June 2026
capture, values synthetic):

    POST /api/messages/uploads
    {"file_upload": {"bucket": "skylight-example-uploads-bucket",
                     "etag": "\"<md5 hex>\"",
                     "key": "uploads/8888888/<uuid>.png"},
     "frame_ids": ["9999999"], "caption": "", "ext": "png"}

`etag` is double-quoted inside the JSON string — the outer string wraps one
that itself contains quotes (captured June 2026). `frame_ids` are strings;
`caption` defaults to `""`; `ext` is the lowercase extension.

The feed (verified 2026-12-26):

    GET /api/frames/9999999/messages?page_token=MESSAGES_START
    GET /api/frames/9999999/messages?page_token=<meta.next_page_token>

Delete — a plain DELETE, no request body, no bulk route (captured 2026-12-14;
live 2026-12-29 through skylight_api):

    DELETE /api/frames/9999999/messages/8888888

The 200 is NOT empty: it carries the deleted photo's `message_detail` document
(932 bytes live — `{data: {id, type: message_detail, attributes: {asset_type,
asset_key, thumbnail_key, asset_bucket, created_at, …}}}`). While an upload is
still `processing` the feed already lists it, but a DELETE on it answers 404
`{"errors":["Record not found"]}` — addressable only once `downloaded`. The
upload reply's `message_ids[0]` is the feed row's id.

## Response shapes

Credentials (verified 2026-12-15; keys from the June 2026 capture):

    {"data": {"credentials": {"access_key_id": "<ASIA…>",
                              "secret_access_key": "***",
                              "session_token": "***"},
              "region": "us-east-1",
              "bucket": "skylight-example-uploads-bucket",
              "key_prefix": "uploads/8888888/",
              "credentials_expire_at": "<ISO 8601>"}}

A 200 whose shape is off — a missing key, a bracketed bucket, a null prefix —
is a failure BEFORE signing anything: a tampered response must not steer the
signed PUT to another host (spec). `credentials_expire_at` is observed but
not modelled.

Notify result (verified 2026-12-15): `{"data": {"message_ids": [8888888]}}`
— integer ids in the capture; treat every id as text.

Feed page: `{data: [rows], meta: {next_page_token: <string or null>}}`.
Details: `{data: {id, type: "message_status", attributes: {caption,
sender_name, comments_count, from_email, …}}, meta: {plus_gated_content:
{caption: …}}}` (captured June 2026). A details 200 without a
`data.attributes` object is an API error, never an empty caption.

Albums: `GET /api/frames/{fid}/albums` lists the photo albums configured on
the frame, rows under `data` (verified 2026-12-26); the device document
carries `current_album_id` (verified 2026-12-26).

## Traps that fail silently

| Field / rule | Failure if broken |
|---|---|
| `page_token` | `MESSAGES_START` on the first page; an empty token serves a DIFFERENT page (verified 2026-12-26) |
| `asset_type` | Picking the newest row without filtering to `photo` returns a video (verified 2026-12-15) |
| `caption` on the feed | Absent entirely — a reader that looks there concludes "no caption" for every photo (verified 2026-12-15) |
| Details 200 without `data.attributes` | Read as an empty caption instead of an API error |
| The nine SignedHeaders on the S3 PUT | `403 AccessDenied` with a valid signature (captured June 2026) |
| Credentials shape | A bracketed bucket or null prefix crashes inside the signer's URL parser or steers the PUT to another host — validate before signing |
| Credentials lifetime | About an hour; an upload begun after expiry fails at S3 — re-fetch (captured June 2026) |
| `asset_url` / `thumbnail_url` | Publicly fetchable by anyone holding them — a shareable link, not a secret |
| Feed caching | The web app never revalidates it; an ETag cache serves stale photos (verified 2026-12-15) |
| Delete | No undo, no bulk route; a 404 on a repeat is "already gone" — verify a round-trip by re-reading, never by a second delete (June 2026) |
| Inferring the on-screen photo | No route reports it; every `current_photo`-shaped path 404s (probed 2026-12-27) |

## Behaviour

- The photo appears on the frame immediately after step 3 (verified June 2026).
- Caption: stored from the notify body, rendered on the frame of a Plus
  household (visual check June 2026), readable only per photo.
- Tested media (verified June 2026): PNG at 27 KB and 40 KB, JPEG at 4.5 KB,
  a one-second H.264 mp4 at 3.4 KB — the feed lists the video with
  `asset_type: video`, and it does not replace the newest photo in a reader
  that filters to `photo`. Extensions the app allows: gif, heic, heif, jpeg,
  jpg, m4v, mov, mp4, png, webp (June 2026).
- After the test uploads were deleted the feed was empty again (June 2026).
- A 50 MB cap is a client decision, not a wire limit (spec).

## Testing this domain

1. Reads first: list one page, note the ids; read one detail to see where
   the caption is.
2. Net-zero upload: upload a small, clearly labelled image (caption
   `PROBE …`), confirm the id in the notify result, confirm the row in the
   feed, read its detail, delete it, re-read the feed to confirm it is gone
   (the June 2026 sequence).
3. Delete only records the test created: a real photo deleted is gone — no
   undo, no bulk restore.
4. Redact the signed urls from any artifact; they are public links.
5. An upload is family-visible at once — tell the household, and when a
   person must watch the frame, one upload per turn.

## Open questions

- The first-page token: the spec (2026-12-26, skylight-cli) says
  `MESSAGES_START` is required; the skylight-cli `reading.md` (undated in
  source) says the first page needs no token and walks 30 rows per page; the
  library's default is `__START__` (`skylight_api/client.py`). Which literal
  the server expects, and whether an omitted token equals `MESSAGES_START`, is
  unsettled; row ordering is not pinned by a probe.
- The server's answer to an unquoted ETag in the notify body is unrecorded
  (422 is the modelled failure).
- `credentials_expire_at` is observed but not modelled; who enforces the
  expiry — S3 or Skylight — and with what margin, is unproven.
- The app's own size constant was not recovered statically (2026-12-14); no
  server cap is stated on the wire and none has been probed.
- Album writes are not modelled; the device's `current_album_id` is the only
  album-related write in the spec.
- `deletePhoto` is marked verified-live with a capture as its recorded
  method; a dated live delete probe would settle the stamp.

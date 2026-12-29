# Auth — wire digest

Sign-in and tokens: the OAuth2 token endpoint's two grants, the authorization
endpoint that sends a browser into Skylight's hosted sign-in, and the HTML
sign-in and email-verification forms behind it. Spec operations: `oauthToken`,
`oauthAuthorize` (`openapi.yaml`, tag `auth`); the HTML form flow lives here.

Status: both operations are **verified-live** (the token endpoint 2026-12-15 to
2026-12-26 across integration and skylight-cli sign-ins and refreshes; the
authorize endpoint 2026-12-15); the hosted form flow and the held-challenge
rule are wire-proven 2026-12-15. Facts from the vault's `oauth-migration.md`,
`credential-helper-contract.md` and skylight-cli `auth.md`/`troubleshooting.md`
carry no date and say so.

## What the server does

**No password grant.** Skylight's only sign-in is the hosted page the
authorize URL sends a browser to; `POST /api/sessions` (email + password) was
retired in 2025 and answers a misleading "This version of Skylight is no
longer supported…" whatever the headers or credentials, as does the old Basic
auth (captured from the web app, undated in source; vault `oauth-migration.md`).

`POST /oauth/token` takes `application/x-www-form-urlencoded` with two grants
— `refresh_token` and `authorization_code` (PKCE) — under `client_id
`skylight-mobile`, `scope everything`; `GET /oauth/authorize` is PKCE S256 with
`prompt=login` and ONE registered redirect URI,
`https://ourskylight.com/welcome`, which a headless client passes back and
never requests (verified 2026-12-15 to 2026-12-26). **Refresh tokens rotate**
— every refresh invalidates the token it consumed — and renew the access
token silently after login; the emailed code fires only on a fresh password
sign-in. **Enrolling email verification REVOKES the account's existing refresh
tokens** — `invalid_grant` at the next refresh (verified 2026-12-15).

A 401 means refresh once and retry; a second 401 is a re-authentication (spec).
Default client identity on every route: `Skylight-Api-Version: 2026-05-01`, a
browser-grade User-Agent, `Accept: application/json`; the WAF answers 403 to
generic library user agents on some routes, intermittently (spec;
skylight-cli `troubleshooting.md`, undated in source) — `python-urllib` draws
Cloudflare error 1010 "browser signature banned" (vault `oauth-migration.md`,
undated in source).

## Request shapes

**The two grant bodies differ — port each from a working client, never from
the other grant** (verified 2026-12-15 to 2026-12-26). Both are form-encoded
to `POST /oauth/token` with `client_id skylight-mobile`, `scope everything`,
platform `web`, `app_version unknown` and `hardware 3`; the fields that
differ (values are the library's, the web app's capture noted):

| Field | Code exchange | Refresh |
|---|---|---|
| `grant_type` | `authorization_code` | `refresh_token` |
| `code` / `refresh_token` | the code read from the redirect | the stored refresh token |
| `redirect_uri`, `code_verifier` | `https://ourskylight.com/welcome`, the PKCE verifier | not sent |
| `source` | `js-mobile` | `web` |
| `skylight_api_client_device_fingerprint` | generated at authorization | the SAME value, every time |
| `skylight_api_client_device_name` | `home-assistant` | `home-assistant` (`unknown` in the web app's capture, undated in source) |
| `skylight_api_client_device_os_version` | `unknown` | `10` |

Every client generates the fingerprint (`secrets.token_hex(16)`) at
authorization and threads it through the code exchange AND every refresh; a
refresh without it is a 400 — a client that does not persist it dies at its
first token expiry (verified 2026-12-15 to 2026-12-26). Authorize URL:

    GET /oauth/authorize?client_id=skylight-mobile&response_type=code
        &scope=everything&redirect_uri=https%3A%2F%2Fourskylight.com%2Fwelcome
        &code_challenge=<S256 challenge>&code_challenge_method=S256&prompt=login

## Response shapes

Token document (verified 2026-12-15 to 2026-12-26; field set from the web app
capture, undated in source):

    {"access_token": "***", "token_type": "Bearer", "expires_in": <seconds>,
     "refresh_token": "***", "scope": "everything", "created_at": <epoch>}

- `refresh_token` present-but-null means keep the stored one; a missing or
  non-string `access_token` is an auth failure, never a stored header
  (verified 2026-12-15 to 2026-12-26).
- A 200 that is not a JSON object — a captive portal, a maintenance page, a
  list — is an auth failure; describe such a body by length and character
  class only, it can hold live tokens. A 400 is `invalid_grant` or a
  malformed grant with `errors` as an OBJECT keyed by field — surface it.

## The hosted sign-in (HTML — not in the spec)

The chain (wire-proven 2026-12-15): GET the authorize URL → 302 to
`/auth/session/new`, a Rails form with a CSRF `authenticity_token` → POST the
full form to `/auth/session` (credentials alone are CSRF-rejected and
masquerade as "wrong email or password" — skylight-cli `auth.md`, undated in
source) → back through `/oauth/authorize` until a 302 points at the redirect
URI; read `code` there and stop.

**Email verification: the challenge is HELD on the sign-in session and is
answered on the same session** (wire-proven 2026-12-15):

- After the password POST the chain runs 302 → `GET /auth/mfa_challenge/start`
  → `GET /auth/mfa_challenge/new`; the challenge is a plain POST to
  `/auth/mfa_challenge` with `authenticity_token` and a 6-digit `code`. Find
  the form by SHAPE — a POST form with no password field on an `mfa` page,
  with somewhere to type the code (verified 2026-12-15).
- A fresh `GET /oauth/authorize?prompt=login` on the same cookies lands on
  `/auth/session/new` — the sign-in restarts, the pending challenge is NOT
  re-served; the code step must never re-fetch the authorize URL or re-post
  credentials it lacks (a password prompt before the code means the challenge
  is gone). After a good code the server's redirect hops through authorize
  again and issues the code — that GET is the server's, not the client's.
- A wrong or expired code 302s back to the challenge with the form re-served —
  on the wire indistinguishable from any other refusal, so a re-shown form
  means a stale code as often as a mis-typed one; the code expires in minutes,
  restart for a fresh email (vault `credential-helper-contract.md`, undated in
  source).

**Origin pin rules** for a client that posts the password itself (the
library's `password_login.py`; the vault skylight skill, undated in source):

- Credentials go only to Skylight's own page: scheme `https`, host
  `ourskylight.com` or a dot-subdomain, no userinfo; the refusal names the
  hostname and reason, never what would have been sent.
- The pin must be TOTAL and resolver-honest — a textual suffix check is not
  the resolver's view: refuse any control character anywhere in the URL (a
  NUL in the authority passes `endswith('.ourskylight.com')` while the
  resolver truncates at it and dials another host), fullmatch the host
  against `[a-z0-9]([a-z0-9.-]*[a-z0-9])?`, refuse every `urlparse` failure,
  and check the RAW `form.action` — `urljoin` strips TAB/CR/LF first.
- Redirects by hand: REFUSE a 307/308 that leaves the origin while the
  request carries a body; a 301/302/303 after a POST becomes a GET without
  the body, as browsers do; detect the callback with the code first and never
  request it; an unparseable action or `Location` is a sign-in error.

## Traps that fail silently

| Field / rule | Failure if broken |
|---|---|
| `skylight_api_client_device_fingerprint` on BOTH grants; empty is a 400 | A client that does not persist it dies at its first token expiry (verified 2026-12-15) |
| `refresh_token` present-but-null | Storing `None` kills the next refresh — keep the stored one |
| A 200 that is not a JSON object | A portal page parsed as tokens; quoting it leaks live tokens |
| Two clients on one refresh chain, or a rotated token not written back | The loser holds a dead token → `invalid_grant`; only a fresh sign-in recovers (skylight-cli `auth.md` and the vault's `credential-helper-contract.md`, undated in source) |
| Enrolling email verification | Every existing refresh token revoked — `invalid_grant` at the next refresh (verified 2026-12-15) |
| The code step on a NEW authorize request | The sign-in restarts, the challenge is gone, the code is never accepted (verified 2026-12-15) |
| Repeated `/auth/session` POSTs from one IP | Soft-lock with Rails 500s (no rate-limit status) after about 6 attempts; stop for minutes (skylight-cli `troubleshooting.md`, undated in source) |

## Behaviour

- Access-token lifetime: read `expires_in` — 7200 seconds in the web app
  capture against about an hour per skylight-cli (both undated in source).
- The emailed code is required once per sign-in; refreshes are silent
  afterwards. The first sign-in after enrolling email verification IS the
  live test; a failed code attempt rotates nothing (verified 2026-12-15).
- `invalid_grant` on one command and success on the next is a shared-chain
  race; persisting across machines, the chain is dead; stored tokens can be
  DEAD even when freshly read — another holder rotates the chain. One sign-in
  per device gives independent chains (skylight-cli `auth.md` and the vault's
  `credential-helper-contract.md`, undated in source).
- **What a client must persist** (verified 2026-12-15 to 2026-12-26): access
  token, refresh token, fingerprint and the device descriptor fields; write
  the rotated pair back at once so every refresh presents the same identity.

## Testing this domain

1. Never print tokens — fingerprint only (sha256 prefix + length): changed
   means the flow ran and rotated, unchanged means it never did (verified
   2026-12-15). A refresh is a write to the chain: once, persisted, with the
   other holders known. Trust a 200 from `/oauth/token` only once
   `access_token` is a non-empty string.
2. Exercise the sign-in with an email-verification account AND a plain one —
   they share the password step but not the finish (the vault skylight skill,
   undated in source) — answering the challenge in the one process that
   holds its session; a code round-tripped elsewhere expires in the gap
   (vault `credential-helper-contract.md`, undated in source).

## Open questions

- The fingerprint's origin: the spec says every client generates one; the
  library's docstring says "issued at authorization"; the web app capture
  copied a UUID from its own request. Whether the server binds a fingerprint
  to an account — and refuses a never-seen one on refresh — is unproven.
- Whether `skylight_api_client_device_name` or the other descriptor fields
  matter to the server is unproven; `home-assistant` and `unknown` both work.
  `scope` and `created_at` in the token reply are not modelled in `OAuthToken`.

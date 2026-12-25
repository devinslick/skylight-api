"""Email/password sign-in (password_login.py) against a fake Skylight.

Runs the real module over real HTTP against fake_skylight_auth, which models
the live sign-in page, its CSRF token and cookie, and the PKCE check at
/oauth/token. Ported from the integration suite (v3.5.1): the origin-pin
matrix and the MFA challenge flows are the security-critical parts.
"""

import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from tests.unit import fake_skylight_auth as fake_mod
from skylight_api import password_login

PKG_DIR = Path(password_login.__file__).parent
VERIFIER = "v" * 64


def load_fresh(name: str) -> types.ModuleType:
    """A fresh copy of the real module, untouched by any test's overrides."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, PKG_DIR / "password_login.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def fake_skylight():
    fake = fake_mod.FakeSkylight()
    runner, base = await fake_mod.start(fake)
    fake.base = base  # type: ignore[attr-defined]
    v = fake_mod.challenge_for(VERIFIER)
    fake.url = fake_mod.authorize_url(base, v)  # type: ignore[attr-defined]
    yield fake
    await runner.cleanup()


@pytest.fixture
async def session():
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
        yield s


@pytest.fixture
def pl(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """The real module, with its sign-in pin pointed at the fake's loopback
    http origin — the same override production's defaults answer for
    https://ourskylight.com."""
    monkeypatch.setattr(password_login, "_SIGNIN_HOSTS", ("127.0.0.1",))
    monkeypatch.setattr(password_login, "_SIGNIN_SCHEMES", ("http",))
    return password_login


async def sign_in(
    mod: types.ModuleType,
    session: aiohttp.ClientSession,
    url: str,
    *,
    email: str = fake_mod.EMAIL,
    password: str = fake_mod.PASSWORD,
    **kwargs: Any,
) -> str:
    return await mod.async_fetch_authorization_code(
        session,
        email=email,
        password=password,
        authorize_url=url,
        redirect_uri=fake_mod.REDIRECT_URI,
        **kwargs,
    )


async def exchange(session: aiohttp.ClientSession, base: str, code: str, verifier: str = VERIFIER):
    async with session.post(
        f"{base}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": fake_mod.REDIRECT_URI,
            "code_verifier": verifier,
        },
    ) as resp:
        return resp.status, await resp.json()


class TestPasswordLogin:
    async def test_signs_in_and_returns_a_code_that_exchanges(
        self, pl, fake_skylight, session
    ) -> None:
        code = await sign_in(pl, session, fake_skylight.url)
        status, tokens = await exchange(session, fake_skylight.base, code)
        assert (status, tokens) == (
            200,
            {"access_token": "access-1", "refresh_token": "refresh-1", "token_type": "Bearer"},
        )

    async def test_posts_the_form_like_a_browser(self, pl, fake_skylight, session) -> None:
        await sign_in(pl, session, fake_skylight.url, email="Parent@Example.com")
        (posted,) = fake_skylight.posted
        assert set(posted) - {"_origin"} == {"authenticity_token", "email", "password"}
        assert posted["email"] == "Parent@Example.com"
        assert posted["_origin"] == fake_skylight.base
        # The redirect URI is only parsed, never requested.
        assert [m + " " + p.split("?")[0] for m, p in fake_skylight.log] == [
            "GET /oauth/authorize",
            "GET /auth/session/new",
            "POST /auth/session",
            "GET /oauth/authorize",
        ]

    async def test_wrong_password(self, pl, fake_skylight, session) -> None:
        with pytest.raises(pl.SkylightInvalidCredentials):
            await sign_in(pl, session, fake_skylight.url, password="nope")
        assert fake_skylight.codes == {}

    async def test_session_without_cookies_cannot_sign_in(
        self, pl, fake_skylight
    ) -> None:
        # A cookie-less session fails the CSRF check — a login error, not the
        # invalid-credentials path.
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as no_cookies:
            with pytest.raises(pl.SkylightLoginError) as ctx:
                await sign_in(pl, no_cookies, fake_skylight.url)
        assert not isinstance(ctx.value, pl.SkylightInvalidCredentials)

    async def test_unexpected_pages_raise_login_error_for_fallback(
        self, pl, fake_skylight, session
    ) -> None:
        for mode in ("no_form", "deny", "consent"):
            fake_skylight.mode = mode
            with pytest.raises(pl.SkylightLoginError) as ctx:
                await sign_in(pl, session, fake_skylight.url)
            assert not isinstance(ctx.value, pl.SkylightInvalidCredentials)

    async def test_password_never_in_error_text(
        self, pl, fake_skylight, session
    ) -> None:
        for mode in ("no_form", "deny", "consent"):
            fake_skylight.mode = mode
            with pytest.raises(pl.SkylightLoginError) as ctx:
                await sign_in(pl, session, fake_skylight.url)
            assert fake_mod.PASSWORD not in str(ctx.value)

    def test_parser_finds_only_the_password_form(self, pl) -> None:
        parse = pl._sign_in_form
        form = parse(fake_mod.FORM.format(token="t0k", flash=""))
        assert (form.action, form.method) == ("/auth/session", "post")
        assert form.inputs["authenticity_token"] == "t0k"
        assert parse(
            '<form action="/auth/session" method="post"><input name="email"></form>'
        ) is None
        assert parse('<form action="/search"><input type="password" name="p"></form>') is None

    def test_code_only_from_the_exact_redirect_uri(self, pl) -> None:
        code_from = pl._code_from
        uri = fake_mod.REDIRECT_URI
        assert code_from(f"{uri}?code=abc&state=x", uri) == "abc"
        assert code_from("https://ourskylight.com/welcome-not?code=abc", uri) is None
        assert code_from("https://evil.example/welcome?code=abc", uri) is None
        assert code_from("http://ourskylight.com/welcome?code=abc", uri) is None
        with pytest.raises(pl.SkylightLoginError):
            code_from(f"{uri}?error=access_denied", uri)


class TestOriginPin:
    """The credentials only ever go to Skylight's own sign-in."""

    @pytest.fixture
    async def pin(self, pl, fake_skylight, session):
        other = fake_mod.OtherOrigin()
        other_runner, other_base = await fake_mod.start_other(other)
        yield fake_skylight, other, other_base
        await other_runner.cleanup()
        assert other.log == [], "the other origin must never receive anything"

    async def test_a_form_posting_to_another_host_is_refused_before_any_request(
        self, pl, pin, session
    ) -> None:
        fake, _other, other_base = pin
        fake.form_action = f"{other_base}/auth/session"
        with pytest.raises(pl.SkylightLoginError) as ctx:
            await sign_in(pl, session, fake.url)
        assert "Refusing to post the sign-in" in str(ctx.value)
        assert fake_mod.PASSWORD not in str(ctx.value)
        assert fake.posted == []

    @pytest.mark.parametrize("status", (307, 308))
    async def test_a_307_308_to_another_origin_carrying_the_credentials_is_refused(
        self, pl, pin, session, status: int
    ) -> None:
        fake, _other, other_base = pin
        fake.login_redirect = (status, f"{other_base}/steal")
        with pytest.raises(pl.SkylightLoginError, match="redirect"):
            await sign_in(pl, session, fake.url)
        assert len(fake.posted) == 1  # the legitimate POST happened, nothing after it

    async def test_a_307_to_the_same_origin_keeps_the_body(
        self, pl, pin, session
    ) -> None:
        fake, _other, _other_base = pin
        fake.login_redirect = (307, f"{fake.base}/auth/session?again")
        code = await sign_in(pl, session, fake.url)
        assert code
        assert len(fake.posted) == 2
        assert fake.posted[1]["password"] == fake_mod.PASSWORD

    async def test_a_301_after_the_post_becomes_a_get_without_the_body(
        self, pl, pin, session
    ) -> None:
        fake, _other, _other_base = pin
        fake.login_redirect = (301, f"{fake.base}/probe")
        with pytest.raises(pl.SkylightLoginError):
            await sign_in(pl, session, fake.url)
        # GET, no body, and neither header survives a body-dropping redirect
        assert [(m, b) for m, b, _, _ in fake.probe_log] == [("GET", False)]
        assert fake.probe_log[0][2:] == (None, None)

    async def test_a_sign_in_page_with_an_undecodable_byte_still_parses(
        self, pl, pin, session
    ) -> None:
        fake, _other, _other_base = pin
        fake.page_charset_fault = True
        code = await sign_in(pl, session, fake.url)
        assert code

    def test_only_skylights_own_https_hosts_are_allowed(self, pl, pin) -> None:
        allowed = pl._is_allowed_signin_target
        prod = {"hosts": ("ourskylight.com",), "schemes": ("https",)}
        assert allowed("https://ourskylight.com/auth/session", **prod)
        assert allowed("https://app.ourskylight.com/auth/session", **prod)
        assert allowed("https://OURSkylight.com:443/auth/session", **prod)
        for bad in (
            "http://ourskylight.com/auth/session",  # never plain http to the real host
            "http://127.0.0.1:8123/auth/session",  # loopback is NOT special in production
            "https://localhost/auth/session",
            "https://notourskylight.com/auth/session",  # a real suffix attack (no dot)
            "https://ourskylight.com.evil.example/auth/session",
            "https://ourskylight.com@evil.example/auth/session",  # userinfo trick
            "https://ourskylight.com%2F@evil.example/auth/session",
            "https://ourskylight.com\\@evil.example/auth/session",
            # credentials in the URL: still Skylight, but refuse
            "https://user:pw@ourskylight.com/auth/session",
            "https://ourskylight.com./auth/session",  # trailing dot: a different name to a resolver
            "https://xn--urskylight-xx0a.com/auth/session",  # punycode lookalike
            # NUL: resolver truncates, dial evil
            "https://evil.example\x00.ourskylight.com/auth/session",
            "https://evil.example\t.ourskylight.com/auth/session",
            "https://[::ffff:evil.example]/auth/session",  # urlparse raises
            "https://ourskylight.com:evil/auth/session",
            "https:///auth/session",
            "http://192.168.1.10/auth/session",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "not a url",
        ):
            assert not allowed(bad, **prod), bad
        # …and the test configuration admits exactly the fake Skylight's origin
        fake, _other, other_base = pin
        assert allowed(f"{fake.base}/auth/session")
        assert not allowed(f"{other_base}/auth/session")

    def test_the_production_defaults_are_pinned(self) -> None:
        # A fresh copy of the module, untouched by the pl fixture's overrides.
        fresh = load_fresh("_skylight_password_login_defaults")
        allowed = fresh._is_allowed_signin_target  # type: ignore[attr-defined]
        assert fresh._SIGNIN_HOSTS == ("ourskylight.com",)  # type: ignore[attr-defined]
        assert fresh._SIGNIN_SCHEMES == ("https",)  # type: ignore[attr-defined]
        assert allowed("https://ourskylight.com/auth/session")
        assert allowed("https://app.ourskylight.com/auth/session")
        assert not allowed("http://ourskylight.com/auth/session")
        assert not allowed("http://127.0.0.1:8123/auth/session")
        assert not allowed("https://skylight.com/auth/session")  # not the apex we pinned
        assert not allowed("https://evil.example\x00.ourskylight.com/auth/session")

    async def test_the_nul_host_trick_never_leaves_the_building(
        self, pl, pin, session
    ) -> None:
        """End to end: the form's action names "127.0.0.1\\x00…" — textually it
        ends with the allowed host; a resolver would dial the attacker. The
        pin refuses before any POST."""
        fake, other, other_base = pin
        nul_host = other_base.replace(
            "http://localhost", "http://localhost\\x00.127.0.0.1"
        )
        fake.form_action = f"{nul_host}/auth/session"
        with pytest.raises(pl.SkylightLoginError) as ctx:
            await sign_in(pl, session, fake.url)
        assert "Refusing to post the sign-in" in str(ctx.value)
        assert fake.posted == []

    async def test_a_307_to_the_same_host_on_another_port_or_scheme_is_refused(
        self, pl, pin
    ) -> None:
        fake, _other, _other_base = pin
        base = fake.base
        port = base.rsplit(":", 1)[1]
        for location in (
            base.replace(f":{port}", f":{int(port) + 1}"),
            base.replace("http://", "https://"),
        ):
            fake.login_redirect = (307, location)
            # a fresh cookie jar: the fake marks the session signed in before
            # it redirects, and a signed-in session skips the form
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as fresh:
                with pytest.raises(pl.SkylightLoginError):
                    await sign_in(pl, fresh, fake.url)

    @pytest.mark.parametrize(
        "action",
        ("https://[ourskylight.com]/auth/session", "https://[127.0.0.1]/auth/session"),
    )
    async def test_a_bracketed_form_action_is_a_login_error_not_a_traceback(
        self, pl, pin, session, action: str
    ) -> None:
        # The documented contract: anything unexpected is a SkylightLoginError
        # (so a caller falls back to the browser route), never a ValueError.
        fake, _other, _other_base = pin
        fake.form_action = action
        with pytest.raises(pl.SkylightLoginError):
            await sign_in(pl, session, fake.url)
        assert fake.posted == []

    @pytest.mark.parametrize(
        "location",
        (
            "https://[ourskylight.com]/x",
            "https://[evil.example/x",
            "https://[::ffff:evil.example]/x",
        ),
    )
    async def test_a_bracketed_redirect_location_is_a_login_error_not_a_traceback(
        self, pl, pin, location: str
    ) -> None:
        fake, _other, _other_base = pin
        fake.login_redirect = (307, location)
        fake.posted.clear()
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as fresh:
            with pytest.raises(pl.SkylightLoginError, match="unparseable location"):
                await sign_in(pl, fresh, fake.url)
        assert len(fake.posted) == 1  # the legitimate POST only

    async def test_a_two_hop_chain_that_leaves_the_origin_on_hop_two_is_refused(
        self, pl, pin, session
    ) -> None:
        fake, other, other_base = pin
        fake.login_redirect = (307, f"{fake.base}/hop")
        fake.hop_redirect = (307, f"{other_base}/steal")
        with pytest.raises(pl.SkylightLoginError):
            await sign_in(pl, session, fake.url)
        assert [(m, b) for m, b, _, _ in fake.probe_log] == [("POST", True)]  # hop 1 only


class TestMfaFlow:
    """An account with email verification asks for a code after the password."""

    @pytest.fixture
    def mfa_fake(self, fake_skylight):
        fake_skylight.mfa = True
        return fake_skylight

    async def test_without_a_code_the_sign_in_stops_at_the_challenge(
        self, pl, mfa_fake, session
    ) -> None:
        assert issubclass(pl.SkylightMfaRequired, pl.SkylightLoginError)
        with pytest.raises(pl.SkylightMfaRequired) as ctx:
            await sign_in(pl, session, mfa_fake.url)
        # the exception carries what the code step needs: the form (with its
        # hidden token) and the page it was shown on
        assert ctx.value.challenge.action.endswith("/auth/mfa_challenge")
        assert "authenticity_token" in ctx.value.challenge.inputs
        assert ctx.value.page_url.endswith("/auth/mfa_challenge/new")
        # the password was posted once; nothing was posted to the challenge
        assert [sorted(set(p) - {"_origin"}) for p in mfa_fake.posted] == [
            ["authenticity_token", "email", "password"]
        ]
        # ... and Skylight then showed the challenge page (302 → GET)
        assert "GET /auth/mfa_challenge/new" in [m + " " + p for m, p in mfa_fake.log]

    async def test_with_the_code_it_finishes_without_repeating_the_password(
        self, pl, mfa_fake, session
    ) -> None:
        code = await sign_in(pl, session, mfa_fake.url, mfa_code=fake_mod.MFA_CODE)
        status, _tokens = await exchange(session, mfa_fake.base, code)
        assert status == 200
        challenge_posts = [p for p in mfa_fake.posted if "email_mfa_challenge[code]" in p]
        assert len(challenge_posts) == 1
        posted = challenge_posts[0]
        assert posted["email_mfa_challenge[code]"] == fake_mod.MFA_CODE
        assert "password" not in posted
        assert "email" not in posted
        assert posted["_origin"] == mfa_fake.base

    async def test_the_two_step_flow_posts_the_password_once_then_the_code(
        self, pl, mfa_fake, session
    ) -> None:
        """The code step answers the HELD challenge — never a new authorize
        request (wire-proven 2026-12-15: a new authorize GET restarts the
        sign-in and loses the challenge)."""
        with pytest.raises(pl.SkylightMfaRequired) as ctx:
            await sign_in(pl, session, mfa_fake.url)
        code = await pl.async_answer_mfa_challenge(
            session,
            ctx.value.challenge,
            fake_mod.MFA_CODE,
            redirect_uri=fake_mod.REDIRECT_URI,
            page_url=ctx.value.page_url,
        )
        status, _tokens = await exchange(session, mfa_fake.base, code)
        assert status == 200
        kinds = ["password" if "password" in p else "code" for p in mfa_fake.posted]
        assert kinds == ["password", "code"]
        posted = mfa_fake.posted[1]
        assert "password" not in posted
        assert "email" not in posted
        # No authorize request between the password POST and the code POST.
        log = [m + " " + p for m, p in mfa_fake.log]
        pwd_i = log.index("POST /auth/session")
        code_i = log.index("POST /auth/mfa_challenge")
        between = [e for e in log[pwd_i + 1 : code_i] if e.startswith("GET /oauth/authorize")]
        assert between == []

    async def test_a_new_authorize_request_does_not_bring_the_challenge_back(
        self, pl, mfa_fake, session
    ) -> None:
        """The live failure this flow was rebuilt against: the code step
        re-fetched the authorize URL, the server restarted the sign-in, and
        the step must refuse to re-post the password it does not have."""
        with pytest.raises(pl.SkylightMfaRequired):
            await sign_in(pl, session, mfa_fake.url)
        with pytest.raises(pl.SkylightLoginError, match="again"):
            await sign_in(pl, session, mfa_fake.url, mfa_code=fake_mod.MFA_CODE, password="")

    async def test_a_wrong_code_on_the_held_challenge_is_reported_as_such(
        self, pl, mfa_fake, session
    ) -> None:
        with pytest.raises(pl.SkylightMfaRequired) as ctx:
            await sign_in(pl, session, mfa_fake.url)
        with pytest.raises(pl.SkylightInvalidMfaCode):
            await pl.async_answer_mfa_challenge(
                session,
                ctx.value.challenge,
                "000000",
                redirect_uri=fake_mod.REDIRECT_URI,
                page_url=ctx.value.page_url,
            )

    async def test_a_vanished_challenge_on_the_wire_is_a_login_error(
        self, pl, mfa_fake, session
    ) -> None:
        """The session that held the challenge is gone: the fake answers 422
        (its CSRF check runs first); the real server's 404 takes the same
        path. Either way: a login error, never a traceback."""
        with pytest.raises(pl.SkylightMfaRequired) as ctx:
            await sign_in(pl, session, mfa_fake.url)
        fresh = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
        try:
            with pytest.raises(pl.SkylightLoginError):
                await pl.async_answer_mfa_challenge(
                    fresh,
                    ctx.value.challenge,
                    fake_mod.MFA_CODE,
                    redirect_uri=fake_mod.REDIRECT_URI,
                    page_url=ctx.value.page_url,
                )
        finally:
            await fresh.close()

    async def test_a_raising_session_is_wrapped_into_a_login_error(
        self, pl, mfa_fake
    ) -> None:
        """A caller's session with raise_for_status=True must still produce a
        login error (the session does not raise on non-2xx normally, but the
        wrapper must hold either way)."""
        with pytest.raises(pl.SkylightMfaRequired) as ctx:
            async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
                await sign_in(pl, s, mfa_fake.url)
        raising = aiohttp.ClientSession(
            cookie_jar=aiohttp.CookieJar(unsafe=True), raise_for_status=True
        )
        try:
            with pytest.raises(pl.SkylightLoginError, match="during the verification step"):
                await pl.async_answer_mfa_challenge(
                    raising,
                    ctx.value.challenge,
                    fake_mod.MFA_CODE,
                    redirect_uri=fake_mod.REDIRECT_URI,
                    page_url=ctx.value.page_url,
                )
        finally:
            await raising.close()

    async def test_a_wrong_code_is_reported_as_such(self, pl, mfa_fake, session) -> None:
        with pytest.raises(pl.SkylightInvalidMfaCode):
            await sign_in(pl, session, mfa_fake.url, mfa_code="000000")
        assert issubclass(pl.SkylightInvalidMfaCode, pl.SkylightLoginError)

    async def test_the_challenge_form_is_pinned_to_skylights_host_too(
        self, pl, mfa_fake, session
    ) -> None:
        other = fake_mod.OtherOrigin()
        other_runner, other_base = await fake_mod.start_other(other)
        try:
            mfa_fake.mfa_action = f"{other_base}/steal"
            with pytest.raises(pl.SkylightMfaRequired) as ctx:
                await sign_in(pl, session, mfa_fake.url)
            with pytest.raises(pl.SkylightLoginError, match="Refusing to post"):
                await pl.async_answer_mfa_challenge(
                    session,
                    ctx.value.challenge,
                    fake_mod.MFA_CODE,
                    redirect_uri=fake_mod.REDIRECT_URI,
                    page_url=ctx.value.page_url,
                )
            assert other.log == [], "the other origin must never receive anything"
        finally:
            await other_runner.cleanup()

    async def test_when_the_challenge_is_gone_the_password_is_not_resent(
        self, pl, mfa_fake
    ) -> None:
        """The cookie that carried the pending challenge is gone (new
        session): Skylight shows the sign-in form again. The code step must
        not post credentials it no longer has."""
        fresh = aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True))
        try:
            with pytest.raises(pl.SkylightLoginError, match="again"):
                await sign_in(
                    pl, fresh, mfa_fake.url, mfa_code=fake_mod.MFA_CODE, password=""
                )
        finally:
            await fresh.close()
        assert mfa_fake.posted == []

    async def test_the_plain_flow_is_untouched_when_no_code_is_needed(
        self, pl, fake_skylight, session
    ) -> None:
        fake_skylight.mfa = False
        code = await sign_in(pl, session, fake_skylight.url, mfa_code="anything")
        status, _tokens = await exchange(session, fake_skylight.base, code)
        assert status == 200
        assert "POST /auth/mfa_challenge" not in [m + " " + p for m, p in fake_skylight.log]

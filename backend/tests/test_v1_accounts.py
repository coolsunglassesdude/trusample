"""Accounts, sessions and emailed links under /api/v1."""

import random
import re
import smtplib
import ssl
from datetime import timedelta
from threading import BoundedSemaphore
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event, func, select, update
from test_v1_datasets import at_once

from app.accounts import emails, passwords
from app.accounts import limits as accounts_limits
from app.accounts.limits import network_of
from app.api.v1.auth_schemas import EmailInput
from app.assign_projects import assign_projects
from app.config import Settings
from app.database.models import (
    Account,
    AccountAttempt,
    AccountDevice,
    AccountEmail,
    AccountSession,
    utc_now,
)
from app.jobs.worker import JobWorker

ANA, BEN = "ana@example.org", "ben@example.org"
PASSWORD, OTHER = "correct horse", "battery staple"
FRONTEND = "http://localhost:3000"
COOKIE, DEVICE = "trusample_session", "trusample_device"
PUBLIC = {
    "api_url": "https://api.example.org",
    "frontend_url": "https://app.example.org",
}
WRONG = {
    "code": "unauthenticated",
    "message": "The email address or password is not correct, or the address is not"
    " confirmed yet.",
}
OLD_LINK = {
    "code": "invalid",
    "message": "This link has been used already or is too old.",
}
TOO_MANY = "Too many attempts. Try again in {} minutes."


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    """The real cost would only make the tests slow."""
    monkeypatch.setattr(passwords, "_LOG_N", 4)


class Accounts:
    def __init__(self, env, sent):
        self.env = env
        self.sent = sent
        self.sessions = env.app.state.session_factory
        self.worker = JobWorker(self.sessions, env.app.state.jobs)
        self.client = self.browser()

    def browser(self, address="testclient"):
        return TestClient(self.env.app, client=(address, 1))

    def post(self, path, status=204, client=None, headers=None, **body):
        response = (client or self.client).post(
            f"/api/v1/auth/{path}", json=body, headers=headers
        )
        assert response.status_code == status, response.text
        return response.json() if response.content else None

    def work(self):
        while self.worker.run_next():
            pass

    def link(self):
        """The token in the latest email."""
        self.work()
        page = f"{self.env.settings.frontend_url}/"
        return re.search(rf"{page}[\w-]+#([\w-]{{43}})\n", self.sent[-1].text)[1]

    def sign_up(self, email=ANA, password=PASSWORD, status=204, name="Ana", **options):
        body = {"name": name, "email": email, "password": password, "termsVersion": 1}
        return self.post("sign-up", status, **{**body, **options})

    def account(self, email=ANA, password=PASSWORD):
        self.sign_up(email, password)
        self.confirm(self.link(), password)

    def confirm(self, token, password=PASSWORD, status=204, **options):
        return self.post(
            "confirm-email", status, token=token, password=password, **options
        )

    def sign_in(self, email=ANA, password=PASSWORD, status=204, **options):
        return self.post("sign-in", status, email=email, password=password, **options)

    def reset_link(self, email=ANA):
        self.post("request-password-reset", email=email)
        return self.link()

    def projects(self, client=None, **options):
        return (client or self.client).get("/api/v1/projects", **options)

    def count(self, model):
        with self.sessions() as session:
            return session.scalar(select(func.count()).select_from(model))

    def change(self, model, **values):
        with self.sessions() as session:
            session.execute(update(model).values(**values))
            session.commit()


@pytest.fixture
def make_accounts(make_env, monkeypatch):
    def build(**settings):
        sent = []
        monkeypatch.setattr(
            emails,
            "deliver",
            lambda _, to, subject, text: sent.append(
                SimpleNamespace(to=to, subject=subject, text=text)
            ),
        )
        options = {"auth_mode": "accounts", "email_mode": "log", **settings}
        return Accounts(make_env(**options), sent)

    return build


@pytest.fixture
def accounts(make_accounts):
    return make_accounts()


# From signing up to signing out


def test_from_signing_up_to_signing_out(accounts):
    assert accounts.sign_up(" Ana@Example.org ") is None
    assert accounts.sent == []  # the answer does not wait for the email
    accounts.work()
    [email] = accounts.sent
    assert (email.to, email.subject) == (ANA, "Confirm your email address")
    assert f"{FRONTEND}/verify-email#" in email.text
    assert accounts.count(Account) == 0

    accounts.confirm(accounts.link())
    assert accounts.projects().status_code == 401  # confirming does not sign in
    accounts.sign_in("ANA@example.org")
    assert accounts.projects().json() == []
    body = {
        "name": "Wheat", "description": "", "category": "Biology", "status": "active",
    }  # fmt: skip
    created = accounts.client.post("/api/v1/projects", json=body)
    assert created.status_code == 201
    assert [p["name"] for p in accounts.projects().json()] == ["Wheat"]

    token = accounts.client.cookies[COOKIE]
    accounts.post("sign-out")
    assert COOKIE not in accounts.client.cookies
    stolen = {"Cookie": f"{COOKIE}={token}"}  # also ended on the server
    response = accounts.projects(headers=stolen)
    assert (response.status_code, response.json()) == (
        401, {"code": "unauthenticated", "message": "Sign-in is required."},
    )  # fmt: skip
    accounts.post("sign-out")  # harmless


def test_everyone_sees_only_their_own_projects(accounts):
    accounts.account(ANA)
    accounts.account(BEN)
    ana, ben = accounts.browser(), accounts.browser()
    accounts.sign_in(ANA, client=ana)
    accounts.sign_in(BEN, client=ben)
    older = ana.post("/api/projects", json={"name": "Older"}).json()  # the first API
    assert accounts.projects(ana).json()[0]["id"] == older["id"]
    assert accounts.projects(ben).json() == []
    assert ben.get(f"/api/v1/projects/{older['id']}").status_code == 404
    assert ben.get(f"/api/projects/{older['id']}/files").status_code == 403


def test_every_endpoint_needs_a_session(accounts):
    """The development header, made-up cookies and nothing at all are refused."""
    open_to_all = {
        f"/api/v1/auth/{path}"
        for path in (
            "sign-up", "resend-verification", "confirm-email", "sign-in", "sign-out",
            "request-password-reset", "reset-password",
        )
    }  # fmt: skip
    schema = accounts.env.app.openapi()["paths"]
    assert open_to_all < set(schema)
    checked = 0
    for path, methods in schema.items():
        if path in open_to_all:
            continue
        assert path.startswith("/api/"), path
        url = re.sub(r"\{(\w+)\}", lambda m: _value_of(m[1], accounts.env), path)
        for method in methods:
            for headers in ({}, {"X-User-Id": "alice"}, {"Cookie": f"{COOKIE}=x"}):
                answer = accounts.client.request(method, url, headers=headers)
                assert answer.status_code == 401, (method, url, answer.text)
                checked += 1
    assert checked > 150


def _value_of(parameter, env):
    if parameter == "project_id":
        return str(env.project_id)
    if parameter == "version":
        return "1"
    return "00000000-0000-0000-0000-000000000001"


# Nobody learns whether an address has an account


def test_answers_are_the_same_with_and_without_an_account(accounts):
    accounts.account()
    for path in ("request-password-reset", "resend-verification"):
        assert accounts.post(path, email=ANA) == accounts.post(path, email=BEN)
    accounts.work()
    # Only the owner of the address gets to know.
    assert [e.to for e in accounts.sent[1:]] == [ANA]

    assert accounts.sign_up(ANA, OTHER) == accounts.sign_up(BEN, OTHER)
    accounts.work()
    already, confirm = accounts.sent[-2:]
    assert (already.to, already.subject) == (ANA, "You already have an account")
    assert f"{FRONTEND}/sign-in" in already.text
    assert "#" not in already.text
    assert (confirm.to, confirm.subject) == (BEN, "Confirm your email address")

    assert accounts.sign_in(ANA, OTHER, 401) == WRONG  # signing up changed nothing
    assert accounts.sign_in("nobody@example.org", OTHER, 401) == WRONG
    accounts.sign_in(ANA)


def test_a_request_does_the_same_work_with_and_without_an_account(accounts):
    accounts.account()
    statements = []
    engine = accounts.env.app.state.engine
    event.listen(
        engine, "before_cursor_execute", lambda *a: statements.append(a[2]), named=False
    )
    for path in ("request-password-reset", "resend-verification"):
        done = []
        for address in (ANA, BEN):
            statements.clear()
            accounts.post(path, email=address)
            done.append(list(statements))
        assert done[0] == done[1] != []
    accounts.work()
    assert accounts.count(AccountEmail) == 1  # only the reset for Ana


def test_a_password_is_always_compared(accounts, monkeypatch):
    accounts.account()
    compared = []
    real = passwords._scrypt
    monkeypatch.setattr(
        passwords, "_scrypt", lambda *a: compared.append(a[2:]) or real(*a)
    )
    accounts.sign_in(ANA, OTHER, 401)
    accounts.sign_in(BEN, OTHER, 401)
    assert len(compared) == 2


def test_signing_up_does_not_tell_whether_an_address_has_an_account(accounts):
    """Sign up with someone's address and one's own password, and sign in with it."""
    accounts.account(ANA)
    accounts.sign_up(ANA, OTHER)
    accounts.sign_up(BEN, OTHER)
    accounts.work()
    assert accounts.sign_in(ANA, OTHER, 401) == WRONG
    assert accounts.sign_in(BEN, OTHER, 401) == WRONG  # not confirmed
    assert COOKIE not in accounts.client.cookies


# Emailed links


def test_a_link_works_once(accounts):
    accounts.sign_up()
    token = accounts.link()
    accounts.confirm(token)
    assert accounts.confirm(token, status=422) == OLD_LINK
    token = accounts.reset_link()
    accounts.post("reset-password", token=token, password=OTHER)
    error = accounts.post("reset-password", 422, token=token, password="another one")
    assert error == OLD_LINK
    accounts.sign_in(password=OTHER)


def test_links_expire_and_are_not_interchangeable(accounts):
    accounts.sign_up()
    confirm = accounts.link()
    error = accounts.post("reset-password", 422, token=confirm, password=OTHER)
    assert error == OLD_LINK
    with accounts.sessions() as session:
        [left] = session.scalars(select(AccountEmail.expires_at))
        assert timedelta(hours=23) < left - utc_now().replace(tzinfo=None)
    accounts.change(AccountEmail, expires_at=utc_now() - timedelta(seconds=1))
    assert accounts.confirm(confirm, status=422) == OLD_LINK

    accounts.post("resend-verification", email=ANA)  # still possible
    accounts.confirm(accounts.link())
    reset = accounts.reset_link()
    assert accounts.confirm(reset, status=422) == OLD_LINK
    accounts.change(AccountEmail, expires_at=utc_now() - timedelta(seconds=1))
    error = accounts.post("reset-password", 422, token=reset, password=OTHER)
    assert error == OLD_LINK
    for nonsense in ("", "x"):
        assert accounts.confirm(nonsense, status=422) == OLD_LINK
    accounts.sign_in()


def test_a_link_only_confirms_ones_own_sign_up(accounts):
    """A stranger signs up with the same address, hoping that its owner confirms it."""
    accounts.sign_up(password=PASSWORD)
    own = accounts.link()
    accounts.sign_up(password=OTHER, name="Mallory")
    others = accounts.link()
    accounts.post("resend-verification", email=ANA)  # repeats the stranger's
    for token in (others, accounts.link()):
        error = accounts.confirm(token, PASSWORD, 422)
        assert error["message"].startswith("This is not the password")
    assert accounts.count(Account) == 0

    accounts.confirm(own)
    assert accounts.confirm(others, OTHER, 422) == OLD_LINK
    assert accounts.sign_in(password=OTHER, status=401) == WRONG
    accounts.sign_in(password=PASSWORD)
    with accounts.sessions() as session:
        assert session.scalar(select(Account.name)) == "Ana"


def test_guessing_the_password_of_a_link_is_limited(accounts):
    accounts.sign_up()
    token = accounts.link()
    for _ in range(10):
        accounts.confirm(token, OTHER, 422)
    accounts.confirm(token, status=429)


def test_an_old_sign_up_is_forgotten(accounts):
    accounts.sign_up()
    accounts.work()
    accounts.change(AccountEmail, created_at=utc_now() - timedelta(days=8))
    accounts.post("resend-verification", email=ANA)
    accounts.work()
    assert len(accounts.sent) == 1
    assert accounts.sign_in(status=401) == WRONG
    accounts.sign_up(BEN)
    assert accounts.count(AccountEmail) == 1


def test_simultaneous_uses_of_a_link(accounts):
    accounts.sign_up()
    token = accounts.link()
    post = accounts.client.post
    url = "/api/v1/auth/confirm-email"
    answers = at_once(4, lambda: post(url, json={"token": token, "password": PASSWORD}))
    statuses = [a.status_code for a in answers]
    assert statuses.count(204) == 1
    assert set(statuses) <= {204, 409, 422}
    assert accounts.count(Account) == 1

    token = accounts.reset_link()
    body = {"token": token, "password": OTHER}
    answers = at_once(4, lambda: post("/api/v1/auth/reset-password", json=body))
    statuses = [a.status_code for a in answers]
    assert statuses.count(204) == 1
    assert set(statuses) <= {204, 409, 422}


def test_a_new_password_signs_out_everywhere(accounts):
    accounts.account()
    laptop, phone = accounts.browser(), accounts.browser()
    accounts.sign_in(client=laptop)
    accounts.sign_in(client=phone)
    earlier = accounts.reset_link()
    accounts.post("reset-password", token=accounts.reset_link(), password=OTHER)
    assert accounts.projects(laptop).status_code == 401
    assert accounts.projects(phone).status_code == 401
    # Other links that were sent stop working too.
    error = accounts.post("reset-password", 422, token=earlier, password=PASSWORD)
    assert error == OLD_LINK
    assert accounts.sign_in(status=401) == WRONG
    accounts.sign_in(password=OTHER)


def test_a_password_changed_during_the_sign_in(accounts, monkeypatch):
    accounts.account()

    def slowly(password, stored):
        accounts.change(Account, password_hash=passwords.hash_password(OTHER))
        return True

    monkeypatch.setattr("app.accounts.service.is_password", slowly)
    assert accounts.sign_in(status=401) == WRONG
    assert accounts.count(AccountSession) == 0


# Sessions


def test_the_cookie_can_not_be_read_or_sent_by_other_websites(make_accounts):
    accounts = make_accounts()
    accounts.account()
    body = {"email": ANA, "password": PASSWORD}
    response = accounts.client.post("/api/v1/auth/sign-in", json=body)
    cookie, device = response.headers.get_list("set-cookie")
    name, *options = cookie.split("; ")
    assert re.fullmatch(COOKIE + r"=[\w-]{43}", name)
    assert set(options) == {"HttpOnly", "Max-Age=1209600", "Path=/", "SameSite=lax"}
    assert device.startswith(DEVICE)
    assert {"HttpOnly", "Path=/", "SameSite=lax"} < set(device.split("; "))

    secure = make_accounts(
        api_url="https://api.example.org", frontend_url="https://app.example.org",
        email_mode="smtp", smtp_host="mail.example.org", email_from="a@example.org",
        environment="production", legacy_api_enabled=False,
    )  # fmt: skip
    secure.client = TestClient(secure.env.app, base_url="https://api.example.org")
    secure.account()
    response = secure.client.post("/api/v1/auth/sign-in", json=body)
    cookie, device = response.headers.get_list("set-cookie")
    assert cookie.startswith("__Host-trusample_session=")
    assert "; Secure" in cookie
    assert device.startswith("__Host-trusample_device=")
    assert "; Secure" in device
    assert secure.projects().status_code == 200
    # The unprotected name, which another website could have set, does not count.
    token = secure.client.cookies["__Host-trusample_session"]
    secure.client.cookies.clear()
    headers = {"Cookie": f"{COOKIE}={token}"}
    assert secure.projects(headers=headers).status_code == 401


def test_sessions_expire_and_are_replaced(accounts):
    accounts.account()
    accounts.sign_in()
    first = accounts.client.cookies[COOKIE]
    accounts.sign_in()
    assert accounts.client.cookies[COOKIE] != first
    assert accounts.count(AccountSession) == 1
    accounts.change(AccountSession, expires_at=utc_now() - timedelta(seconds=1))
    assert accounts.projects().status_code == 401
    accounts.sign_in(client=accounts.browser())
    assert accounts.count(AccountSession) == 1  # the old one was cleared away


@pytest.mark.parametrize(
    "origin, allowed",
    [
        (FRONTEND, True),
        ("http://localhost:8080", True),  # listed in cors_origins
        ("http://testserver", True),  # the API's own pages
        ("https://evil.example", False),
        ("http://localhost:3001", False),
        ("null", False),
    ],
)
def test_other_websites_can_not_act_for_someone(make_accounts, origin, allowed):
    accounts = make_accounts(cors_origins=["http://localhost:8080"])
    accounts.account()
    accounts.sign_in()
    headers = {"Origin": origin}
    body = {"name": "P", "description": "", "category": "Other", "status": "active"}
    created = accounts.client.post("/api/v1/projects", json=body, headers=headers)
    assert created.status_code == (201 if allowed else 403)
    status = 204 if allowed else 403
    accounts.sign_in(status=status, headers=headers)
    accounts.post("sign-out", status, headers=headers)
    if not allowed:
        assert created.json()["code"] == "forbidden"
        assert accounts.projects().json() == []


def test_the_browser_may_send_the_cookie_from_the_frontend(make_accounts):
    accounts = make_accounts(cors_origins=[FRONTEND])
    response = accounts.projects(headers={"Origin": FRONTEND})
    assert response.headers["access-control-allow-origin"] == FRONTEND
    assert response.headers["access-control-allow-credentials"] == "true"
    response = accounts.projects(headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


# Limits


def test_guessing_a_password_is_limited(accounts):
    accounts.account()
    for _ in range(10):
        assert accounts.sign_in(password=OTHER, status=401) == WRONG
    error = accounts.sign_in(status=429)  # even with the right password
    assert error == {"code": "unavailable", "message": TOO_MANY.format(15)}
    accounts.sign_in(BEN, status=401)  # others are not affected

    elsewhere = accounts.browser("203.0.113.9")
    accounts.sign_in(client=elsewhere)  # nor is the owner, in another place
    accounts.change(AccountAttempt, created_at=utc_now() - timedelta(minutes=16))
    accounts.sign_in()


def test_only_failed_sign_ins_count(accounts):
    accounts.account()
    for _ in range(12):
        accounts.sign_in()
    for _ in range(9):
        accounts.sign_in(password=OTHER, status=401)
    accounts.sign_in()
    for _ in range(9):
        accounts.sign_in(password=OTHER, status=401)


def test_strangers_can_not_lock_someone_out(accounts):
    accounts.account()
    accounts.sign_in()  # this browser is known from now on
    accounts.post("sign-out")
    accounts.change(AccountAttempt, created_at=utc_now() - timedelta(hours=2))
    for n in range(5):
        stranger = accounts.browser(f"203.0.113.{n}")
        for _ in range(10):
            accounts.sign_in(password=OTHER, status=401, client=stranger)
        for _ in range(4):
            accounts.post("request-password-reset", email=ANA, client=stranger)
    new = accounts.browser("198.51.100.1")
    accounts.sign_in(status=429, client=new)
    accounts.post("request-password-reset", 429, email=ANA, client=new)

    accounts.sign_in()
    accounts.post("request-password-reset", email=ANA)


def test_one_stranger_can_not_use_up_the_emails_of_someone(accounts):
    accounts.account()
    stranger = accounts.browser("203.0.113.1")
    for _ in range(5):
        accounts.post("request-password-reset", email=ANA, client=stranger)
    accounts.post("request-password-reset", 429, email=ANA, client=stranger)
    owner = accounts.browser("198.51.100.1")
    accounts.post("request-password-reset", email=ANA, client=owner)


def test_a_new_password_lets_the_owner_in_despite_strangers(accounts):
    accounts.account()
    for n in range(5):
        for _ in range(10):
            stranger = accounts.browser(f"203.0.113.{n}")
            accounts.sign_in(password=OTHER, status=401, client=stranger)
    accounts.sign_in(status=429)
    accounts.post("reset-password", token=accounts.reset_link(), password=OTHER)
    accounts.sign_in(password=OTHER)


def test_a_known_browser_is_limited_too_and_only_for_its_account(accounts):
    accounts.account(ANA)
    accounts.account(BEN)
    accounts.sign_in(ANA)
    for _ in range(10):
        accounts.sign_in(ANA, OTHER, 401)
    accounts.sign_in(ANA, status=429)

    for _ in range(10):  # nothing special for another account
        accounts.sign_in(BEN, OTHER, 401)
    accounts.sign_in(BEN, status=429)
    device = accounts.client.cookies[DEVICE]
    accounts.sign_in(ANA, client=accounts.browser("203.0.113.1"))
    accounts.post("reset-password", token=accounts.reset_link(ANA), password=OTHER)
    assert accounts.client.cookies[DEVICE] != device
    with accounts.sessions() as session:  # the earlier ones are forgotten
        assert session.scalar(select(func.count()).select_from(AccountDevice)) == 1


def test_a_known_browser_is_not_signed_in(accounts):
    accounts.account()
    accounts.sign_in()
    accounts.post("sign-out")
    device = accounts.client.cookies[DEVICE]
    assert accounts.projects().status_code == 401
    headers = {"Cookie": f"{COOKIE}={device}"}
    assert accounts.projects(headers=headers).status_code == 401


def test_only_the_newest_browsers_are_remembered(accounts, monkeypatch):
    monkeypatch.setattr("app.accounts.service._MAX_DEVICES", 3)
    accounts.account()
    for _ in range(5):
        accounts.sign_in(client=accounts.browser())
    assert accounts.count(AccountDevice) == 3
    accounts.sign_in()
    accounts.sign_in()  # known already
    assert accounts.count(AccountDevice) == 3
    accounts.change(AccountDevice, expires_at=utc_now() - timedelta(seconds=1))
    accounts.sign_in()
    assert accounts.count(AccountDevice) == 1


def test_successful_sign_ins_are_limited_too(accounts):
    accounts.account()
    for _ in range(31):  # the first one makes the browser known
        accounts.sign_in()
    accounts.sign_in(status=429)
    key = accounts_limits.sign_in_limits(BEN, "203.0.113.1", None)[-1].key
    with accounts.sessions() as session:
        session.add_all(AccountAttempt(key=key) for _ in range(200))
        session.commit()
    accounts.sign_in(status=429, client=accounts.browser("203.0.113.1"))


def test_too_many_passwords_at_once_are_refused_and_not_counted(accounts, monkeypatch):
    accounts.account()
    before = accounts.count(AccountAttempt)
    monkeypatch.setattr(passwords, "_places", BoundedSemaphore(1))
    with passwords._places:
        for _ in range(12):
            error = accounts.sign_in(status=503)
        assert error["code"] == "unavailable"
        accounts.sign_up(BEN, status=503)
        accounts.projects()  # others are answered
    assert accounts.count(AccountAttempt) == before
    accounts.sign_in()
    with pytest.raises(ValueError):  # every place was given back
        passwords._places.release()


def test_simultaneous_guesses_are_limited_too(accounts):
    accounts.account()
    body = {"email": ANA, "password": OTHER}
    post = accounts.client.post
    answers = at_once(20, lambda: post("/api/v1/auth/sign-in", json=body))
    statuses = [a.status_code for a in answers]
    assert set(statuses) <= {401, 429}
    assert statuses.count(401) <= 10


def test_emails_to_one_address_are_limited(accounts):
    message = {"code": "unavailable", "message": TOO_MANY.format(60)}
    for address in (ANA, BEN):  # with an account and without one
        if address == ANA:
            accounts.account()
            accounts.change(AccountAttempt, created_at=utc_now() - timedelta(hours=2))
        for _ in range(5):
            accounts.post("request-password-reset", email=address)
        for path in ("request-password-reset", "resend-verification"):
            assert accounts.post(path, 429, email=address) == message
        assert accounts.sign_up(address, status=429) == message


def test_one_place_can_not_flood_many_addresses(accounts):
    for n in range(50):
        accounts.post("request-password-reset", email=f"u{n}@example.org")
    accounts.post("request-password-reset", 429, email="u50@example.org")
    assert accounts.count(AccountAttempt) == 150  # refused ones are not kept
    accounts.change(AccountAttempt, created_at=utc_now() - timedelta(hours=2))
    accounts.post("request-password-reset", email="u50@example.org")
    assert accounts.count(AccountAttempt) == 3


def test_an_ipv6_network_counts_as_one_place():
    assert network_of("2001:db8::1") == network_of("2001:db8::ffff:2")
    assert network_of("2001:db8::1") != network_of("2001:db8:0:1::1")
    assert network_of("203.0.113.9") == "203.0.113.9"
    assert network_of(None) == network_of("testclient") == "unknown"


# What is accepted and what is kept


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"name": " "}, "Enter a name."),
        ({"password": "1234567"}, "Use at least 8 characters."),
        ({"password": "x" * 1001}, "Use at most 1,000 characters."),
        ({"email": "ana"}, "Enter a full email address, such as name@example.org."),
        ({"email": "a,b@example.org"}, None),
        ({"email": "Ana <ana@example.org>"}, None),
        ({"email": "ana@example.org\nBcc: x@example.org"}, None),
        ({"email": "añá@example.org"}, None),
        ({"role": "admin"}, None),
    ],
)
def test_what_can_not_be_registered(accounts, changes, message):
    body = {"name": "Ana", "email": ANA, "password": PASSWORD, **changes}
    error = accounts.post("sign-up", 422, **body)
    assert error["code"] == "invalid"
    assert message in (None, error["message"])
    assert body["password"] not in error["message"]
    assert accounts.count(AccountEmail) == 0


def test_the_accepted_terms_are_recorded(accounts):
    accounts.sign_up()
    with accounts.sessions() as session:
        [sign_up] = session.scalars(select(AccountEmail))
        accepted = sign_up.terms_accepted_at
    assert sign_up.terms_version == 1
    # The account is confirmed with a second link, later than the terms were accepted.
    accounts.post("resend-verification", email=ANA)
    accounts.confirm(accounts.link())
    with accounts.sessions() as session:
        [account] = session.scalars(select(Account))
    assert (account.terms_version, account.terms_accepted_at) == (1, accepted)
    assert account.created_at > accepted


@pytest.mark.parametrize("version", [0, 2])
def test_nobody_accepts_terms_they_have_not_seen(accounts, version):
    error = accounts.sign_up(termsVersion=version, status=409)
    assert error == {
        "code": "invalid",
        "message": "The terms have changed. Reload the page and read them again.",
    }
    body = {"name": "Ana", "email": ANA, "password": PASSWORD}
    accounts.post("sign-up", 422, **body)
    accounts.post("sign-up", 422, **body, termsVersion=None)
    accounts.work()
    assert accounts.sent == []
    assert accounts.count(AccountEmail) == accounts.count(AccountAttempt) == 0


def test_a_sign_up_from_before_there_were_terms(accounts):
    accounts.sign_up()
    accounts.change(AccountEmail, terms_version=None, terms_accepted_at=None)
    accounts.confirm(accounts.link())
    accounts.sign_in()


def test_unusual_passwords_work_and_malformed_ones_are_refused(accounts):
    accounts.account(password=" pä ss\u200dwörd\t")
    accounts.sign_in(password=" pa\u0308 ss\u200dwo\u0308rd\t")  # typed on a Mac
    accounts.sign_in(password="pä ss\u200dwörd", status=401)  # spaces count
    url = "/api/v1/auth/sign-in"
    content = b'{"email": "ana@example.org", "password": "\\ud800aaaaaaaa"}'
    headers = {"Content-Type": "application/json"}
    response = accounts.client.post(url, content=content, headers=headers)
    assert response.status_code == 422


def test_no_address_reaches_a_second_recipient():
    generator = random.Random(1)
    for _ in range(3000):
        local = "".join(generator.choices("ab.,;:<>()[]\"\\ @'+%\t\n", k=6))
        try:
            email = EmailInput(email=f"{local}@example.org").email
        except ValidationError:
            continue
        assert re.fullmatch(r"[ab.'+%]+@example\.org", email)


def test_nothing_secret_is_stored_or_logged(accounts, caplog):
    caplog.set_level("DEBUG")
    accounts.sign_up()
    confirm = accounts.link()
    accounts.confirm(confirm)
    accounts.sign_in()
    reset = accounts.reset_link()
    secrets = [PASSWORD, confirm, reset, accounts.client.cookies[COOKIE]]
    path = accounts.env.app.state.engine.url.database
    accounts.env.app.state.engine.dispose()
    with open(path, "rb") as file:
        stored = file.read()
    for secret in secrets:
        assert secret.encode() not in stored
        assert secret not in caplog.text
    assert ANA not in caplog.text


def test_equal_passwords_have_different_hashes(monkeypatch):
    monkeypatch.undo()  # the real cost, once
    first, second = passwords.hash_password("same"), passwords.hash_password("same")
    assert first != second
    assert first.startswith("scrypt$15$8$3$")
    assert passwords.is_password("same", first)
    assert not passwords.is_password("other", first)
    assert not passwords.is_password("", passwords.NO_PASSWORD)
    # Raising the cost later keeps older passwords working.
    monkeypatch.setattr(passwords, "_LOG_N", 4)
    assert passwords.is_password("same", second)


def test_large_requests_are_refused_before_they_are_read(accounts):
    error = accounts.sign_in(password="x" * 30_000, status=413)
    assert error["code"] == "invalid"


# Sending


def test_without_email_nobody_is_told_that_one_was_sent(make_accounts):
    accounts = make_accounts(email_mode="disabled")
    error = accounts.sign_up(status=503)
    assert error["code"] == "unavailable"
    assert "Email is not set up" in error["message"]
    accounts.post("request-password-reset", 503, email=ANA)
    accounts.post("resend-verification", 503, email=ANA)
    assert accounts.sign_in(status=401) == WRONG


def test_an_interrupted_email_is_sent_again_with_a_new_link(accounts, monkeypatch):
    accounts.sign_up()
    with accounts.sessions() as session:
        email_id = session.scalar(select(AccountEmail.id))
        emails.send(session, accounts.env.settings, email_id)
    accounts.work()
    first, second = accounts.sent
    assert first.text != second.text
    accounts.confirm(accounts.link())
    with accounts.sessions() as session:  # used, so there is nothing to send
        emails.send(session, accounts.env.settings, email_id)
    assert len(accounts.sent) == 2


def test_a_failed_email_can_be_asked_for_again(accounts, monkeypatch, caplog):
    def fail(*_):
        raise smtplib.SMTPRecipientsRefused({ANA: (550, b"secret")})

    working = emails.deliver
    monkeypatch.setattr(emails, "deliver", fail)
    accounts.sign_up()
    accounts.work()
    assert ANA not in caplog.text
    monkeypatch.setattr(emails, "deliver", working)
    accounts.post("resend-verification", email=ANA)
    accounts.confirm(accounts.link())
    accounts.sign_in()


@pytest.mark.parametrize("security", ["starttls", "tls"])
def test_smtp(monkeypatch, security):
    calls = []

    class Server:
        def __init__(self, host, port, timeout, context=None):
            calls.append(("connect", host, port, context is not None))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            calls.append("quit")

        def starttls(self, context):
            assert context.check_hostname
            calls.append("starttls")

        def login(self, user, password):
            calls.append(("login", user, password))

        def send_message(self, message, to_addrs):
            calls.append((message["To"], message["From"], message["Subject"], to_addrs))
            assert message["Date"].endswith("-0000")
            assert message["Message-ID"].endswith("@example.org>")  # not the computer's
            calls.append(message.get_content())

    name = "SMTP_SSL" if security == "tls" else "SMTP"
    monkeypatch.setattr(emails.smtplib, name, Server)
    settings = Settings(
        _env_file=None, email_mode="smtp", smtp_host="mail", smtp_port=1,
        smtp_security=security, smtp_user="u", smtp_password="p",
        email_from="TruSample <no-reply@example.org>",
    )  # fmt: skip
    emails.deliver(settings, ANA, "Hello", "Text\n")
    expected = [
        ("connect", "mail", 1, security == "tls"),
        ("login", "u", "p"),
        (ANA, "TruSample <no-reply@example.org>", "Hello", [ANA]),
        "Text\n",
        "quit",
    ]
    if security == "starttls":
        expected.insert(1, "starttls")  # before the password
    assert calls == expected


class MailServer:
    """Fails with each error in turn, then accepts everything."""

    def __init__(self, monkeypatch, *errors, goodbye=None):
        self.errors, self.goodbye = list(errors), goodbye
        self.messages, self.waits, self.clock = [], [], 0.0
        self.slowness = 0
        monkeypatch.setattr(emails.smtplib, "SMTP", lambda *_, **__: self)
        monkeypatch.setattr(
            emails,
            "time",
            SimpleNamespace(monotonic=lambda: self.clock, sleep=self.waits.append),
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.goodbye:
            raise self.goodbye

    def starttls(self, context):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message, to_addrs):
        self.clock += self.slowness
        if self.errors:
            raise self.errors.pop(0)
        self.messages.append(message)


BUSY = smtplib.SMTPRecipientsRefused({ANA: (451, b"try ana@example.org later")})
SMTP = {
    "email_mode": "smtp", "smtp_host": "mail", "smtp_user": "u",
    "smtp_password": "SECRET", "email_from": "TruSample <no-reply@example.org>",
}  # fmt: skip
real_deliver = emails.deliver


@pytest.fixture
def mailing(make_accounts, monkeypatch):
    accounts = make_accounts(**SMTP)
    monkeypatch.setattr(emails, "deliver", real_deliver)
    return accounts


@pytest.mark.parametrize(
    "error",
    [
        BUSY,
        smtplib.SMTPAuthenticationError(454, b""),
        smtplib.SMTPConnectError(421, b""),
        smtplib.SMTPServerDisconnected(""),
        ConnectionRefusedError(),
        TimeoutError(),
    ],
)
def test_temporary_errors_are_tried_again(mailing, monkeypatch, caplog, error):
    server = MailServer(monkeypatch, error, error)
    mailing.sign_up()
    mailing.work()
    [message] = server.messages
    assert server.waits == [1, 4]
    assert caplog.text.count("Email not sent") == 2
    assert ANA not in caplog.text
    assert "SECRET" not in caplog.text
    token = re.search(r"#([\w-]{43})\n", message.get_content())[1]
    assert token not in caplog.text
    assert mailing.count(Account) == 0  # an email that was sent confirms nothing
    mailing.confirm(token)
    mailing.sign_in()


@pytest.mark.parametrize(
    "error, code",
    [
        (smtplib.SMTPAuthenticationError(535, b"SECRET"), 535),
        (smtplib.SMTPRecipientsRefused({ANA: (550, b"ana@example.org")}), 550),
        (smtplib.SMTPSenderRefused(553, b"", "x"), 553),
        (smtplib.SMTPNotSupportedError(), None),
        (ssl.SSLCertVerificationError(), None),
    ],
)
def test_permanent_errors_are_not(mailing, monkeypatch, caplog, error, code):
    server = MailServer(monkeypatch, error)
    mailing.sign_up()
    mailing.work()
    assert server.messages == server.waits == []
    assert f"error={type(error).__name__} code={code}" in caplog.text
    assert ANA not in caplog.text
    assert "SECRET" not in caplog.text
    assert mailing.count(Account) == 0
    assert mailing.sign_in(status=401) == WRONG

    mailing.post("resend-verification", email=ANA)  # still possible
    mailing.work()
    assert len(server.messages) == 1


def test_a_failing_server_is_given_up(mailing, monkeypatch):
    server = MailServer(monkeypatch, *[BUSY] * 4)
    mailing.sign_up()
    mailing.work()
    assert len(server.errors) == 1  # three attempts
    server = MailServer(monkeypatch, *[BUSY] * 4)
    server.slowness = 20  # so that others don't wait for a server that hangs
    mailing.post("resend-verification", email=ANA)
    mailing.work()
    assert len(server.errors) == 3
    assert server.messages == server.waits == []
    assert mailing.count(Account) == 0


def test_an_email_that_was_accepted_is_not_sent_twice(mailing, monkeypatch, caplog):
    goodbye = smtplib.SMTPResponseException(421, b"")
    server = MailServer(monkeypatch, goodbye=goodbye)
    mailing.sign_up()
    mailing.work()
    assert len(server.messages) == 1
    assert "not sent" not in caplog.text


@pytest.mark.parametrize("path", ["resend-verification", "request-password-reset"])
def test_links_open_the_frontend(make_accounts, path):
    accounts = make_accounts(
        **PUBLIC, environment="production", legacy_api_enabled=False, **SMTP
    )
    accounts.client = TestClient(accounts.env.app, base_url=PUBLIC["api_url"])
    accounts.sign_up()
    if path == "request-password-reset":
        accounts.confirm(accounts.link())
    accounts.post(path, email=ANA)
    accounts.work()
    page = "verify-email" if path == "resend-verification" else "reset-password"
    assert f"https://app.example.org/{page}#" in accounts.sent[-1].text
    assert PUBLIC["api_url"] not in accounts.sent[-1].text


@pytest.mark.parametrize(
    "options",
    [
        {"cors_origins": ["*"]},
        {"api_url": "http://api.example.org"},
        {"frontend_url": "example.org"},
        {"frontend_url": "https://example.org/?a=1"},
        {**PUBLIC, "email_mode": "log"},
        {**PUBLIC, "auth_mode": "dev_header"},
        {**PUBLIC, "legacy_api_enabled": True},
        {**PUBLIC, "api_docs_enabled": True},
        {**PUBLIC, "api_url": "http://localhost:8000"},
        {"auth_mode": "dev_header", "cors_origins": ["https://app.example.org"]},
        {"cors_origins": ["https://app.example.org"]},  # api_url was forgotten
        {**PUBLIC, "cors_origins": ["http://app.example.org"]},
        {**PUBLIC, "cors_origins": ["null"]},
        {**PUBLIC, "cors_origins": ["https://app.example.org/"]},
        {"email_mode": "smtp"},
        {"email_mode": "smtp", "smtp_host": "m", "email_from": "a@b.c", "smtp_user": "u"},
        {
            "email_mode": "smtp", "smtp_host": "m", "email_from": "a@b.c",
            "smtp_security": "none",
        },
    ],
)  # fmt: skip
@pytest.mark.parametrize("environment", ["production", "development"])
def test_unsafe_settings_are_refused(environment, options):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment=environment, **options)


def test_public_and_local_settings_are_accepted():
    origins = ["https://app.example.org"]
    Settings(_env_file=None, **PUBLIC, cors_origins=origins)
    for mode in ("accounts", "dev_header"):
        origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
        Settings(
            _env_file=None, environment="development", auth_mode=mode, email_mode="log",
            cors_origins=origins,
        )  # fmt: skip


@pytest.mark.parametrize("wrong", [{"EMAIL_MODE": "smtp"}, {"SMTP_PORT": "SECRET-4"}])
def test_errors_in_settings_show_no_secrets(monkeypatch, wrong):
    values = {
        "DATABASE_URL": "postgresql+psycopg://app:SECRET-1@db/x",
        "SMTP_PASSWORD": "SECRET-2",
        "ANTHROPIC_API_KEY": "SECRET-3",
    }
    for name, value in values.items():
        monkeypatch.setenv(f"TRUSAMPLE_{name}", value)
    assert "SECRET" not in repr(Settings(_env_file=None, smtp_user="u"))
    for name, value in wrong.items():
        monkeypatch.setenv(f"TRUSAMPLE_{name}", value)
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)
    assert "SECRET" not in str(error.value)


# Large requests


def in_pieces(body):
    return (body[i : i + 5000] for i in range(0, len(body), 5000))


@pytest.mark.parametrize("chunked", [False, True])
@pytest.mark.parametrize("path", ["/api/v1/projects", "/api/projects"])
def test_nothing_large_is_read_without_a_session(accounts, path, chunked):
    received = 0

    def pieces():
        nonlocal received
        for _ in range(1000):
            received += 5000
            yield b" " * 5000

    for kind in ("application/json", "multipart/form-data; boundary=X"):
        headers = {"Content-Type": kind, "X-User-Id": "alice"}
        content = pieces() if chunked else b" " * 30_000
        response = accounts.client.post(path, content=content, headers=headers)
        assert response.status_code == 401
        assert "Sign-in is required." in response.text


def test_only_uploads_may_be_large(accounts):
    accounts.account()
    accounts.sign_in()
    body = {"name": "P", "description": "", "category": "Other", "status": "active"}
    project = accounts.client.post("/api/v1/projects", json=body).json()
    json = {"Content-Type": "application/json"}
    for size, status in ((500_000, 422), (1_000_001, 413)):
        for content in (b" " * size, in_pieces(b" " * size)):
            url = "/api/v1/projects"
            response = accounts.client.post(url, content=content, headers=json)
            assert response.status_code == status

    url = f"/api/projects/{project['id']}/files"
    files = [("files", ("a.csv", b"a,b\n" + b"1,2\n" * 300_000, "text/csv"))]
    assert accounts.client.post(url, files=files).status_code == 201
    headers = {"Origin": "https://evil.example"}
    response = accounts.client.post(url, files=files, headers=headers)
    assert (response.status_code, response.json()["detail"]["code"]) == (
        403, "other_website",
    )  # fmt: skip


# The rest


def test_accounts_are_the_default_and_need_the_right_mode(make_env):
    assert Settings(_env_file=None).auth_mode == "accounts"
    for mode in ("disabled", "dev_header"):
        client = make_env(auth_mode=mode).client
        body = {"email": ANA, "password": PASSWORD}
        response = client.post("/api/v1/auth/sign-in", json=body)
        assert (response.status_code, response.json()["code"]) == (503, "unavailable")


def test_the_pages_behind_older_links(accounts):
    for path, action in (
        ("verify-email", "confirm-email"),
        ("reset-password", "reset-password"),
    ):
        response = accounts.client.get(f"/account/{path}")
        assert response.status_code == 200
        policy = response.headers["content-security-policy"]
        assert "default-src 'none'" in policy
        assert "unsafe" not in policy
        assert response.headers["referrer-policy"] == "no-referrer"
        assert f'data-url="../api/v1/auth/{action}"' in response.text
        assert f'href="{FRONTEND}/sign-in"' in response.text
        assert "$" not in response.text


def test_projects_of_a_development_user_can_be_assigned(accounts):
    accounts.account()
    accounts.sign_in()
    assert accounts.projects().json() == []
    with accounts.sessions() as session:
        with pytest.raises(SystemExit):
            assign_projects(session, "alice", BEN)
        assert assign_projects(session, "alice", "Ana@example.org") == 1
        session.commit()
    assert [p["name"] for p in accounts.projects().json()] == ["Plants"]
    with accounts.sessions() as session:
        assert assign_projects(session, "alice", ANA) == 0

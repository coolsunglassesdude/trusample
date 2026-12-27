"""Accounts, sessions and emailed links under /api/v1."""

import random
import re
import smtplib
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event, func, select, update
from test_v1_datasets import at_once

from app.accounts import emails, limits, passwords
from app.accounts.limits import network_of
from app.api.v1.auth_schemas import EmailInput
from app.assign_projects import assign_projects
from app.config import Settings
from app.database.models import (
    Account,
    AccountAttempt,
    AccountEmail,
    AccountSession,
    utc_now,
)
from app.jobs.worker import JobWorker

ANA, BEN = "ana@example.org", "ben@example.org"
PASSWORD, OTHER = "correct horse", "battery staple"
FRONTEND = "http://localhost:3000"
COOKIE = "trusample_session"
WRONG = {
    "code": "unauthenticated",
    "message": "The email address or password is not correct.",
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

    def browser(self):
        return TestClient(self.env.app)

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
        return re.search(r"/account/[\w-]+#([\w-]{43})\n", self.sent[-1].text)[1]

    def sign_up(self, email=ANA, password=PASSWORD, status=204, name="Ana", **options):
        return self.post(
            "sign-up", status, name=name, email=email, password=password, **options
        )

    def account(self, email=ANA, password=PASSWORD):
        self.sign_up(email, password)
        self.post("confirm-email", token=self.link())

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
    assert "http://localhost:8000/account/verify-email#" in email.text
    assert accounts.count(Account) == 0

    accounts.post("confirm-email", token=accounts.link())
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


def test_an_unconfirmed_address_can_not_sign_in(accounts):
    accounts.sign_up()
    assert accounts.sign_in(password=OTHER, status=401) == WRONG
    error = accounts.sign_in(status=403)  # knows the password, so it may be told
    assert error["code"] == "forbidden"
    assert error["message"].startswith("Confirm your email address first")
    assert COOKIE not in accounts.client.cookies


# Emailed links


def test_a_link_works_once(accounts):
    accounts.sign_up()
    token = accounts.link()
    accounts.post("confirm-email", token=token)
    assert accounts.post("confirm-email", 422, token=token) == OLD_LINK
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
    assert accounts.post("confirm-email", 422, token=confirm) == OLD_LINK

    accounts.post("resend-verification", email=ANA)  # still possible
    accounts.post("confirm-email", token=accounts.link())
    reset = accounts.reset_link()
    assert accounts.post("confirm-email", 422, token=reset) == OLD_LINK
    accounts.change(AccountEmail, expires_at=utc_now() - timedelta(seconds=1))
    error = accounts.post("reset-password", 422, token=reset, password=OTHER)
    assert error == OLD_LINK
    for nonsense in ("", "x"):
        assert accounts.post("confirm-email", 422, token=nonsense) == OLD_LINK
    accounts.sign_in()


def test_a_link_confirms_the_password_it_was_sent_for(accounts):
    """Whoever signs up later with the same address can't change that."""
    accounts.sign_up(password=PASSWORD)
    own = accounts.link()
    accounts.sign_up(password=OTHER, name="Mallory")
    others = accounts.link()
    accounts.post("confirm-email", token=own)
    assert accounts.post("confirm-email", 422, token=others) == OLD_LINK
    assert accounts.sign_in(password=OTHER, status=401) == WRONG
    accounts.sign_in(password=PASSWORD)
    with accounts.sessions() as session:
        assert session.scalar(select(Account.name)) == "Ana"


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
    answers = at_once(4, lambda: post(url, json={"token": token}))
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
    [cookie] = response.headers.get_list("set-cookie")
    name, *options = cookie.split("; ")
    assert re.fullmatch(COOKIE + r"=[\w-]{43}", name)
    assert set(options) == {"HttpOnly", "Max-Age=1209600", "Path=/", "SameSite=lax"}

    secure = make_accounts(
        api_url="https://api.example.org", frontend_url="https://app.example.org",
        email_mode="smtp", smtp_host="mail.example.org", email_from="a@example.org",
    )  # fmt: skip
    secure.client = TestClient(secure.env.app, base_url="https://api.example.org")
    secure.account()
    response = secure.client.post("/api/v1/auth/sign-in", json=body)
    [cookie] = response.headers.get_list("set-cookie")
    assert cookie.startswith("__Host-trusample_session=")
    assert "; Secure" in cookie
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
        ("https://other.example.org", True),  # listed in cors_origins
        ("http://testserver", True),  # the API's own pages
        ("https://evil.example", False),
        ("http://localhost:3001", False),
        ("null", False),
    ],
)
def test_other_websites_can_not_act_for_someone(make_accounts, origin, allowed):
    accounts = make_accounts(cors_origins=["https://other.example.org"])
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

    elsewhere = TestClient(accounts.env.app, client=("203.0.113.9", 1))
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
    assert accounts.count(AccountAttempt) == 100  # refused ones are not kept
    accounts.change(AccountAttempt, created_at=utc_now() - timedelta(hours=2))
    accounts.post("request-password-reset", email="u50@example.org")
    assert accounts.count(AccountAttempt) == 2


def test_an_ipv6_network_counts_as_one_place():
    assert network_of("2001:db8::1") == network_of("2001:db8::ffff:2")
    assert network_of("2001:db8::1") != network_of("2001:db8:0:1::1")
    assert network_of("203.0.113.9") == "203.0.113.9"
    assert network_of(None) == network_of("testclient") == "unknown"
    assert limits.sign_in_limits(ANA, "1") != limits.sign_in_limits(ANA, "2")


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
    accounts.post("confirm-email", token=confirm)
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
    accounts.post("confirm-email", token=accounts.link())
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
    accounts.post("confirm-email", token=accounts.link())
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


@pytest.mark.parametrize(
    "options",
    [
        {"cors_origins": ["*"]},
        {"api_url": "http://api.example.org"},
        {"frontend_url": "example.org"},
        {"frontend_url": "https://example.org/?a=1"},
        {"api_url": "https://api.example.org", "email_mode": "log"},
        {"email_mode": "smtp"},
        {"email_mode": "smtp", "smtp_host": "m", "email_from": "a@b.c", "smtp_user": "u"},
        {
            "email_mode": "smtp", "smtp_host": "m", "email_from": "a@b.c",
            "smtp_security": "none",
        },
    ],
)  # fmt: skip
def test_unsafe_settings_are_refused(options):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **options)


# The rest


def test_accounts_are_the_default_and_need_the_right_mode(make_env):
    assert Settings(_env_file=None).auth_mode == "accounts"
    for mode in ("disabled", "dev_header"):
        client = make_env(auth_mode=mode).client
        body = {"email": ANA, "password": PASSWORD}
        response = client.post("/api/v1/auth/sign-in", json=body)
        assert (response.status_code, response.json()["code"]) == (503, "unavailable")


def test_the_pages_behind_the_links(accounts):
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

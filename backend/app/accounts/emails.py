"""Writes and sends the emails about accounts, in a background job."""

import logging
import secrets
import smtplib
import ssl
import time
import uuid
from datetime import timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from sqlalchemy.orm import Session

from app.accounts.service import SEND_EMAIL, find_account, find_sign_up, hash_token
from app.config import Settings
from app.database.models import AccountEmail, AccountEmailKind, utc_now
from app.jobs.queue import JobFailure, JobKind, JobQueue

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 20
# Before the second and the third attempt.
_RETRY_SECONDS = (1, 4)
_VALID_FOR = {
    AccountEmailKind.CONFIRM: timedelta(hours=24),
    AccountEmailKind.RESET: timedelta(hours=1),
}
# Never the name that was typed: anyone can enter any address and name.
_TEXTS = {
    AccountEmailKind.CONFIRM: (
        "Confirm your email address",
        (
            "Someone signed up for TruSample with this address. If it was you, open this link "
            "to confirm it with the password that you chose. The link works once, within 24 "
            "hours.\n\n{link}\n\n"
            "If it was not you, ignore this email. No account is created without the link."
        ),
    ),
    AccountEmailKind.RESET: (
        "Choose a new password",
        (
            "Someone asked for a new password for your TruSample account. If it was you, open "
            "this link to choose one. The link works once, within 1 hour.\n\n{link}\n\n"
            "If it was not you, ignore this email. Your password stays the same."
        ),
    ),
    AccountEmailKind.ALREADY_REGISTERED: (
        "You already have an account",
        (
            "Someone signed up for TruSample with this address, but it has an account "
            "already. If it was you, sign in here:\n\n{sign_in}\n\n"
            'Choose "Forgot password?" there if you don\'t remember your password. If it was '
            "not you, ignore this email. Nothing has changed."
        ),
    ),
}
# Of the frontend.
_PAGES = {
    AccountEmailKind.CONFIRM: "verify-email",
    AccountEmailKind.RESET: "reset-password",
}


def send(session: Session, settings: Settings, email_id: uuid.UUID) -> None:
    record = session.get(AccountEmail, email_id)
    if record is None:  # already used, or too old
        return
    if not _is_wanted(session, record):
        session.delete(record)
        session.commit()
        return
    link = ""
    if record.kind in _VALID_FOR:
        # Made here, so that it is never stored. After an interruption there is a new one.
        token = secrets.token_urlsafe(32)
        record.token_hash = hash_token(token)
        record.expires_at = utc_now() + _VALID_FOR[record.kind]
        # Behind "#", which browsers do not send, so that no server logs it.
        link = f"{settings.frontend_url}/{_PAGES[record.kind]}#{token}"
    recipient, kind = record.email, record.kind
    session.commit()
    subject, text = _TEXTS[kind]
    text = text.format(link=link, sign_in=f"{settings.frontend_url}/sign-in")
    deliver(settings, recipient, subject, text)
    if kind not in _VALID_FOR:
        session.delete(record)
        session.commit()


def _is_wanted(session: Session, record: AccountEmail) -> bool:
    """Whether the address has what was asked for. A repeated confirmation is completed
    from the sign-up it is for."""
    has_account = find_account(session, record.email) is not None
    if record.kind is not AccountEmailKind.CONFIRM:
        return has_account
    if has_account:
        return False
    if record.password_hash is None:
        sign_up = find_sign_up(session, record.email)
        if sign_up is None:
            return False
        for field in ("name", "password_hash", "terms_version", "terms_accepted_at"):
            setattr(record, field, getattr(sign_up, field))
    return True


def deliver(settings: Settings, recipient: str, subject: str, text: str) -> None:
    if settings.email_mode == "log":  # only in local development; see Settings
        logger.warning("Email to %s: %s\n%s", recipient, subject, text)
        return
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.email_from
    message["To"] = recipient
    message["Date"] = formatdate()
    # Without a domain, it would hold the name of this computer.
    sender = parseaddr(settings.email_from)[1]
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2])
    message.set_content(text)
    started = time.monotonic()
    for wait in (*_RETRY_SECONDS, None):
        try:
            return _send_by_smtp(settings, recipient, message)
        except OSError as error:  # includes every error of smtplib
            # Never the text of the error: it may hold the address.
            logger.warning(
                "Email not sent error=%s code=%s", type(error).__name__, _code_of(error)
            )
            # A server that takes long to fail must not hold up the other emails.
            is_slow = time.monotonic() - started >= _TIMEOUT_SECONDS
            if wait is None or is_slow or not _is_temporary(error):
                raise
        time.sleep(wait)


def _code_of(error: OSError) -> int | None:
    """The mail server's answer, such as 535 for a wrong password."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return next(iter(error.recipients.values()))[0]  # there is only one
    return getattr(error, "smtp_code", None)


def _is_temporary(error: OSError) -> bool:
    if code := _code_of(error):
        return 400 <= code < 500
    if isinstance(error, smtplib.SMTPException):
        return isinstance(error, smtplib.SMTPServerDisconnected)
    return not isinstance(error, ssl.SSLCertVerificationError)


def _send_by_smtp(settings: Settings, recipient: str, message: EmailMessage) -> None:
    options = {"timeout": _TIMEOUT_SECONDS}
    context = ssl.create_default_context()
    if settings.smtp_security == "tls":
        server = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, context=context, **options
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, **options)
    is_sent = False
    try:
        with server:
            if settings.smtp_security == "starttls":
                server.starttls(context=context)
            if settings.smtp_user:
                password = settings.smtp_password.get_secret_value()
                server.login(settings.smtp_user, password)
            server.send_message(message, to_addrs=[recipient])
            is_sent = True
    except OSError:
        if not is_sent:  # otherwise only saying goodbye failed
            raise


def register_account_jobs(jobs: JobQueue, settings: Settings) -> None:
    def run(session: Session, payload: dict) -> None:
        send(session, settings, uuid.UUID(payload["email_id"]))

    def on_failure(session: Session, payload: dict, failure: JobFailure) -> None:
        """Nothing to mark. The researcher can ask for another email."""

    jobs.register(SEND_EMAIL, JobKind(run, on_failure, lane="email"))

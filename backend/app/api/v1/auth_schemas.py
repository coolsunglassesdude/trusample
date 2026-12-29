"""Accounts, as in the frontend's ``AuthService``."""

import re
from email.errors import MessageError
from email.headerregistry import Address
from typing import Annotated

from pydantic import AfterValidator, Field, SecretStr

from app.api.v1.schemas import Name, Schema

_NOT_AN_EMAIL = "Enter a full email address, such as name@example.org."


def _check_email(value: str) -> str:
    value = value.strip()
    # The first rule is the frontend's. The others keep a second recipient out.
    if (
        len(value) > 254
        or not value.isascii()
        or not value.isprintable()
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value)
        or re.search(r"[()<>\[\]:;,\\\"]", value)
    ):
        raise ValueError(_NOT_AN_EMAIL)
    try:
        Address(addr_spec=value)
    except (ValueError, IndexError, AttributeError, MessageError):
        raise ValueError(_NOT_AN_EMAIL) from None
    return value.lower()


def _check_password(value: SecretStr) -> SecretStr:
    password = value.get_secret_value()
    if len(password) > 1000:
        raise ValueError("Use at most 1,000 characters.")
    try:
        password.encode()
    except UnicodeEncodeError:
        raise ValueError("The password has characters that can't be used.") from None
    return value


def _check_new_password(value: SecretStr) -> SecretStr:
    if len(value.get_secret_value()) < 8:
        raise ValueError("Use at least 8 characters.")
    return value


EmailAddress = Annotated[str, AfterValidator(_check_email)]
Password = Annotated[SecretStr, AfterValidator(_check_password)]
NewPassword = Annotated[Password, AfterValidator(_check_new_password)]
Token = Annotated[str, Field(max_length=200)]


class CredentialsInput(Schema):
    email: EmailAddress
    password: Password


class RegistrationInput(Schema):
    name: Name
    email: EmailAddress
    password: NewPassword
    # Which terms were accepted, so that nobody accepts some that they have not seen.
    terms_version: int


class EmailInput(Schema):
    email: EmailAddress


class ConfirmationInput(Schema):
    token: Token
    password: Password


class NewPasswordInput(Schema):
    token: Token
    password: NewPassword


class AccountOut(Schema):
    name: str
    email: str
    # What deleting the account does: the first are deleted, the second stay.
    own_projects: int
    shared_projects: int


class AccountDeletionInput(Schema):
    password: Password
    # As they were shown, so that nothing else is deleted than the person agreed to.
    own_projects: Annotated[int, Field(ge=0)]
    shared_projects: Annotated[int, Field(ge=0)]

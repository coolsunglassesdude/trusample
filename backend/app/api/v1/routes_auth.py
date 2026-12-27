"""Accounts and sessions: the frontend's ``AuthService``, and what its emails lead to.

No answer tells whether an address has an account. The session is an HttpOnly cookie, so
the frontend must send requests with ``credentials: "include"``.
"""

from fastapi import APIRouter, Depends, Request, Response

from app.accounts import cookies
from app.api.dependencies import AccountDep, ClientAddress, SettingsDep, allow_accounts
from app.api.v1.auth_schemas import (
    ConfirmationInput,
    CredentialsInput,
    EmailInput,
    NewPasswordInput,
    RegistrationInput,
)

router = APIRouter(
    prefix="/auth", tags=["v1 accounts"], dependencies=[Depends(allow_accounts)]
)


@router.post("/sign-up", status_code=204)
def sign_up(accounts: AccountDep, address: ClientAddress, body: RegistrationInput):
    """The account exists once the link in the email is confirmed."""
    accounts.sign_up(
        name=body.name,
        email=body.email,
        password=body.password.get_secret_value(),
        address=address,
    )


@router.post("/resend-verification", status_code=204)
def resend_verification(accounts: AccountDep, address: ClientAddress, body: EmailInput):
    accounts.resend_confirmation(email=body.email, address=address)


@router.post("/confirm-email", status_code=204)
def confirm_email(accounts: AccountDep, body: ConfirmationInput):
    accounts.confirm(body.token)


@router.post("/sign-in", status_code=204)
def sign_in(
    request: Request,
    response: Response,
    settings: SettingsDep,
    accounts: AccountDep,
    address: ClientAddress,
    body: CredentialsInput,
):
    """Sets the session cookie."""
    token = accounts.sign_in(
        email=body.email, password=body.password.get_secret_value(), address=address
    )
    if earlier := cookies.read_session(request, settings):
        accounts.sign_out(earlier)
    cookies.set_session(response, settings, token)


@router.post("/sign-out", status_code=204)
def sign_out(
    request: Request, response: Response, settings: SettingsDep, accounts: AccountDep
):
    """Ends the session of this browser, if there is one."""
    if token := cookies.read_session(request, settings):
        accounts.sign_out(token)
    cookies.clear_session(response, settings)


@router.post("/request-password-reset", status_code=204)
def request_password_reset(
    accounts: AccountDep, address: ClientAddress, body: EmailInput
):
    accounts.request_password_reset(email=body.email, address=address)


@router.post("/reset-password", status_code=204)
def reset_password(
    accounts: AccountDep, address: ClientAddress, body: NewPasswordInput
):
    accounts.reset_password(
        token=body.token, password=body.password.get_secret_value(), address=address
    )

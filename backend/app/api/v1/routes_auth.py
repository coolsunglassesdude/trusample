"""Accounts and sessions: the frontend's ``AuthService``, and what its emails lead to.

No answer tells whether an address has an account. The session is an HttpOnly cookie, so
the frontend must send requests with ``credentials: "include"``.
"""

from fastapi import APIRouter, Depends, Request, Response

from app.accounts import cookies
from app.accounts.deletion import ProjectCounts
from app.api.dependencies import (
    AccountDeletionDep,
    AccountDep,
    ClientDep,
    CurrentUserId,
    SettingsDep,
    allow_accounts,
)
from app.api.v1.auth_schemas import (
    AccountDeletionInput,
    AccountOut,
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
def sign_up(accounts: AccountDep, client: ClientDep, body: RegistrationInput):
    """The account exists once the link in the email is confirmed."""
    accounts.sign_up(
        name=body.name,
        email=body.email,
        password=body.password.get_secret_value(),
        terms_version=body.terms_version,
        client=client,
    )


@router.post("/resend-verification", status_code=204)
def resend_verification(accounts: AccountDep, client: ClientDep, body: EmailInput):
    accounts.resend_confirmation(email=body.email, client=client)


@router.post("/confirm-email", status_code=204)
def confirm_email(accounts: AccountDep, client: ClientDep, body: ConfirmationInput):
    """Takes the password from the sign-up too, because a stranger may have signed up."""
    accounts.confirm(
        token=body.token, password=body.password.get_secret_value(), client=client
    )


@router.post("/sign-in", status_code=204)
def sign_in(
    request: Request,
    response: Response,
    settings: SettingsDep,
    accounts: AccountDep,
    client: ClientDep,
    body: CredentialsInput,
):
    """Sets the session cookie."""
    signed_in = accounts.sign_in(
        email=body.email, password=body.password.get_secret_value(), client=client
    )
    if earlier := cookies.read_session(request, settings):
        accounts.sign_out(earlier)
    cookies.set_session(response, settings, signed_in.session)
    if signed_in.device:
        cookies.set_device(response, settings, signed_in.device)


@router.post("/sign-out", status_code=204)
def sign_out(
    request: Request, response: Response, settings: SettingsDep, accounts: AccountDep
):
    """Ends the session of this browser, if there is one."""
    if token := cookies.read_session(request, settings):
        accounts.sign_out(token)
    cookies.clear_session(response, settings)


@router.post("/request-password-reset", status_code=204)
def request_password_reset(accounts: AccountDep, client: ClientDep, body: EmailInput):
    accounts.request_password_reset(email=body.email, client=client)


@router.post("/reset-password", status_code=204)
def reset_password(
    response: Response,
    settings: SettingsDep,
    accounts: AccountDep,
    body: NewPasswordInput,
):
    device = accounts.reset_password(
        token=body.token, password=body.password.get_secret_value()
    )
    cookies.set_device(response, settings, device)


@router.get("/account")
def get_account(user_id: CurrentUserId, deletion: AccountDeletionDep) -> AccountOut:
    """Who is signed in, and what deleting the account would do."""
    account = deletion.details(user_id)
    return AccountOut(
        name=account.name,
        email=account.email,
        own_projects=account.projects.own,
        shared_projects=account.projects.shared,
    )


@router.post("/delete-account", status_code=204)
def delete_account(
    response: Response,
    settings: SettingsDep,
    user_id: CurrentUserId,
    deletion: AccountDeletionDep,
    body: AccountDeletionInput,
):
    """Needs the password again. Not DELETE, whose body some servers drop."""
    deletion.delete(
        user_id=user_id,
        password=body.password.get_secret_value(),
        expected=ProjectCounts(own=body.own_projects, shared=body.shared_projects),
    )
    cookies.clear_session(response, settings)
    cookies.clear_device(response, settings)

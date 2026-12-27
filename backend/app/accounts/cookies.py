"""The session cookie, and which websites may use it."""

from urllib.parse import urlsplit

from fastapi import Request, Response

from app.accounts.errors import NotAllowedError
from app.config import Settings

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _is_secure(settings: Settings) -> bool:
    return settings.api_url.startswith("https:")


def _name(settings: Settings) -> str:
    # Browsers only accept this prefix from the site itself, over https.
    return ("__Host-" if _is_secure(settings) else "") + "trusample_session"


def read_session(request: Request, settings: Settings) -> str | None:
    return request.cookies.get(_name(settings))


def set_session(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        _name(settings),
        token,
        max_age=settings.session_days * 24 * 60 * 60,
        **_options(settings),
    )


def clear_session(response: Response, settings: Settings) -> None:
    response.delete_cookie(_name(settings), **_options(settings))


def _options(settings: Settings) -> dict:
    return {
        "path": "/",
        "secure": _is_secure(settings),
        "httponly": True,
        "samesite": "lax",
    }


def check_origin(request: Request, settings: Settings) -> None:
    """Refuse changes that another website asks the browser to make.

    Browsers name the website in every such request. Programs that are not browsers do
    not, and nobody can trick them into sending someone's cookie.
    """
    origin = request.headers.get("origin")
    if request.method in _SAFE_METHODS or origin is None:
        return
    if urlsplit(origin).netloc == request.headers.get("host") and origin != "null":
        return
    url = urlsplit(settings.frontend_url)
    if origin not in (f"{url.scheme}://{url.netloc}", *settings.cors_origins):
        raise NotAllowedError("other_website", "This website may not do that.")

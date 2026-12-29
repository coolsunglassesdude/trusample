"""The two pages behind emailed links, as they were before the frontend had its own.

They only serve links that were sent before then. Opening a link changes nothing until
the button is pressed, because mail programs open links to check them.
"""

import base64
import hashlib
from html import escape
from string import Template

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

router = APIRouter(prefix="/account", include_in_schema=False)

_STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; color: #1f2937; background: #f6f8f6;
  margin: 0; padding: 12vh 16px; }
main { max-width: 24rem; margin: auto; padding: 28px; background: #fff;
  border: 1px solid #dfe5df; border-radius: 12px; }
h1 { font-size: 1.35rem; margin: 0 0 8px; }
label { display: block; font-weight: 600; margin-top: 16px; }
input { box-sizing: border-box; width: 100%; font: inherit; padding: 8px 10px;
  margin-top: 4px; border: 1px solid #9ca3af; border-radius: 8px; }
button { font: inherit; font-weight: 600; color: #fff; background: #176633; border: 0;
  border-radius: 8px; padding: 9px 16px; margin-top: 16px; cursor: pointer; }
button:disabled { opacity: .6; cursor: default; }
a { color: #176633; font-weight: 600; }
"""
# The addresses are relative, so that the API can also be served below another path.
_SCRIPT = """
const form = document.querySelector("form");
const status = document.querySelector("[role=status]");
const button = document.querySelector("button");
const password = document.querySelector("input");
const token = location.hash.slice(1);
if (!token) {
  form.hidden = true;
  status.textContent = "This link is not complete. Copy all of it from the email.";
}
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  button.disabled = true;
  status.textContent = "";
  const body = { token, password: password.value };
  try {
    const response = await fetch(form.dataset.url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (response.ok) {
      form.hidden = true;
      history.replaceState(null, "", location.pathname);
      status.textContent = form.dataset.done;
    } else {
      status.textContent = (await response.json()).message;
    }
  } catch {
    status.textContent = "The service did not respond. Try again.";
  }
  button.disabled = false;
});
"""
_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>$title - TruSample</title>
<style>$style</style>
</head>
<body>
<main>
<h1>$title</h1>
<p>$text</p>
<form data-url="$url" data-done="$done">
$field
<button>$button</button>
</form>
<p role="status"></p>
<p><a href="$sign_in">Go to sign in</a></p>
<noscript><p>This page needs JavaScript.</p></noscript>
</main>
<script>$script</script>
</body>
</html>
""")
_PASSWORD_FIELD = """<label for="password">Password</label>
<input id="password" type="password" autocomplete="current-password"
 maxlength="1000" required>"""
_NEW_PASSWORD_FIELD = """<label for="password">New password</label>
<input id="password" type="password" autocomplete="new-password" minlength="8"
 maxlength="1000" required>"""


def _hash(text: str) -> str:
    return (
        f"'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'"
    )


_HEADERS = {
    "Content-Security-Policy": (
        f"default-src 'none'; script-src {_hash(_SCRIPT)}; style-src {_hash(_STYLE)}; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def _page(request: Request, *, field: str, **texts: str) -> HTMLResponse:
    sign_in = f"{request.app.state.settings.frontend_url}/sign-in"
    values = {name: escape(text) for name, text in texts.items()}
    return HTMLResponse(
        _PAGE.substitute(
            values, field=field, sign_in=escape(sign_in), style=_STYLE, script=_SCRIPT
        ),
        headers=_HEADERS,
    )


@router.get("/verify-email")
def verify_email_page(request: Request) -> HTMLResponse:
    return _page(
        request,
        title="Confirm your email address",
        text="Enter the password that you chose when you signed up.",
        field=_PASSWORD_FIELD,
        button="Confirm Address",
        url="../api/v1/auth/confirm-email",
        done="Your address is confirmed. You can sign in now.",
    )


@router.get("/reset-password")
def reset_password_page(request: Request) -> HTMLResponse:
    return _page(
        request,
        title="Choose a new password",
        text="Use at least 8 characters. You will be signed out everywhere.",
        field=_NEW_PASSWORD_FIELD,
        button="Save Password",
        url="../api/v1/auth/reset-password",
        done="Your password is changed. You can sign in now.",
    )

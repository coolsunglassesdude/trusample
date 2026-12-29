"""Sends one request to the Claude API and returns its structured answer."""

import logging
from dataclasses import dataclass

import anthropic
from pydantic import ValidationError

from app.config import Settings
from app.explanation.checks import Answer
from app.explanation.consent import Consent
from app.explanation.request_size import MAX_REQUEST_CHARACTERS

# Log codes and request IDs only: requests and answers hold research content.
logger = logging.getLogger(__name__)

_MAX_TOKENS = 16_000  # includes Claude's thinking
_TIMEOUT_SECONDS = 240.0
# By the SDK. It would send the same findings again, also after a timeout, and without
# looking whether the consent was withdrawn meanwhile.
_MAX_RETRIES = 0
# If a safety filter wrongly stops harmless research, another model is tried.
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeError(Exception):
    """Claude gave no usable answer. The code and message are safe to show."""

    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Reply:
    answer: Answer
    model: str  # the model that answered


class ClaudeClient:
    def __init__(
        self,
        settings: Settings,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ):
        self._model = settings.claude_model
        self._client = None
        # Only this setting counts, so research data is never sent by accident with
        # credentials that happen to be on the computer.
        if settings.anthropic_api_key:
            self._client = anthropic.Anthropic(
                api_key=settings.anthropic_api_key.get_secret_value(),
                timeout=_TIMEOUT_SECONDS,
                max_retries=_MAX_RETRIES,
                http_client=http_client,
            )

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def ask(self, instructions: str, content: str, *, consent: Consent) -> Reply:
        """``consent`` is that of the person who asked. See ``consent.py``."""
        if not isinstance(consent, Consent):
            raise TypeError("Nothing may be sent to Claude without consent")
        # Whoever wrote the request should have shortened it. This is the last chance.
        length = len(instructions) + len(content)
        if length > MAX_REQUEST_CHARACTERS:
            logger.error("Request to Claude is too long characters=%d", length)
            raise ClaudeError(
                "claude_request_too_long",
                "There is too much information about this to send to Claude, so nothing "
                "was sent.",
            )
        try:
            message = self._client.beta.messages.create(
                model=self._model,
                max_tokens=_MAX_TOKENS,
                system=instructions,
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": "medium",
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(Answer),
                    },
                },
                betas=[_FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.AnthropicError as error:
            raise _translate(error) from error

        if message.stop_reason != "end_turn":
            logger.warning(
                "Claude stopped reason=%s request=%s",
                message.stop_reason,
                message._request_id,
            )
            if message.stop_reason == "refusal":
                raise ClaudeError(
                    "claude_declined", "Claude declined to explain these issues."
                )
            raise ClaudeError(
                "claude_incomplete", "Claude did not finish its answer. Try again."
            )
        texts = [block.text for block in message.content if block.type == "text"]
        try:
            answer = Answer.model_validate_json(texts[-1] if texts else "")
        except ValidationError as error:
            logger.warning("Claude answer unreadable request=%s", message._request_id)
            raise ClaudeError(
                "claude_invalid_answer", "Claude's answer could not be read. Try again."
            ) from error
        return Reply(answer, message.model)


def _translate(error: anthropic.AnthropicError) -> ClaudeError:
    status = getattr(error, "status_code", None)
    logger.warning(
        "Claude request failed error=%s status=%s request=%s",
        type(error).__name__,
        status,
        getattr(error, "request_id", None),
    )
    if isinstance(error, anthropic.APITimeoutError):
        return ClaudeError("claude_timeout", "Claude took too long. Try again.")
    if status == 429:
        return ClaudeError(
            "claude_rate_limited", "Claude's usage limit was reached. Try again later."
        )
    if isinstance(error, anthropic.APIConnectionError) or (status or 0) >= 500:
        return ClaudeError(
            "claude_unavailable", "Claude could not be reached. Try again later."
        )
    # Such as a wrong key, no credit or an unknown model.
    return ClaudeError(
        "claude_request_rejected",
        "Claude did not accept the request. Check the server's Claude settings.",
    )

"""The AI chat in Vocab: Claude or ChatGPT, with the user's own API key.

The key is kept in the computer's password store (Windows Credential Manager, macOS
Keychain), never in the database or a deck file. Nothing is sent before the user
asks something; what is sent is the conversation about the card."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

SERVICE = "Vocab"                        # the name in the password store
MODEL_KEY = "ai_model"                   # 'provider:model', in the user's database
MAX_TOKENS = 16000
TIMEOUT = 90.0                           # seconds without anything arriving

SYSTEM = """You help a student who learns to read and understand Biblical Hebrew, Biblical Aramaic \
or New Testament Greek with the vocabulary program Vocab. The student has just answered a card \
and asks about it.

Answer in two or three short sentences, about 40 words: the student reads this between two cards \
and can ask for more. Give only the point that settles the question. Leave out what the student \
got right, side remarks, repetition of the question and the meaning of the word unless it is \
asked for. Go longer only when the student asks for more detail. Write for a beginner, with \
Hebrew and Greek in their own scripts. \
The correct answer, the lexeme and the parsing in the first message come from a scholarly \
database: explain them rather than questioning them. Say so when you are unsure. Use plain \
sentences, without headings, lists or tables."""


@dataclass(frozen=True)
class Provider:
    name: str
    models: tuple[tuple[str, str], ...]   # (id, name); the first is the default
    key_page: str
    note: str


PROVIDERS = {
    "anthropic": Provider(
        "Claude (Anthropic)",
        (("claude-opus-5-6", "Claude Opus 5.6 (best)"), ("claude-sonnet-5-6", "Claude Sonnet 5.6"),
         ("claude-haiku-5-5", "Claude Haiku 5.5 (cheapest)")),
        "https://platform.claude.com/settings/keys",
        "Anthropic may keep what is sent for 30 days."),
    "openai": Provider(
        "ChatGPT (OpenAI)",
        (("gpt-6.2-sol", "GPT-6.2 Sol"), ("gpt-6.3-astra", "GPT-6.3 Astra (best)"),
         ("gpt-6-luna", "GPT-6 Luna (cheapest)")),
        "https://platform.openai.com/api-keys",
        "OpenAI may keep what is sent for a limited time to detect misuse."),
}
# Models known to take these settings; others (typed by the user) get a plain request.
_WITH_FALLBACK = ("claude-opus-5-6", "claude-sonnet-5-6")
_WITH_EFFORT = (*_WITH_FALLBACK, "claude-haiku-5-5")

BASE_URLS: dict[str, str] = {}            # for tests


class AiError(Exception):
    """Something to tell the user, in plain words."""


# --- the key and the model ------------------------------------------------------

_session_keys: dict[str, str] = {}        # if the computer has no password store


def get_key(provider: str) -> str | None:
    if provider in _session_keys:
        return _session_keys[provider]
    try:
        import keyring
        return keyring.get_password(SERVICE, provider)
    except Exception:                      # no password store, or access refused
        return None


def set_key(provider: str, key: str) -> bool:
    """Save a key ('' removes it). False if it can only be kept until Vocab closes."""
    _session_keys.pop(provider, None)
    try:
        import keyring
        if key:
            keyring.set_password(SERVICE, provider, key)
        elif keyring.get_password(SERVICE, provider) is not None:
            keyring.delete_password(SERVICE, provider)
        return True
    except Exception:
        if key:
            _session_keys[provider] = key
        return False


def get_model(store) -> tuple[str, str]:
    """(provider, model) chosen by the user, or the default."""
    provider, _, model = (store.get_meta(MODEL_KEY) or "").partition(":")
    if provider in PROVIDERS and model:
        return provider, model
    return "anthropic", PROVIDERS["anthropic"].models[0][0]


def set_model(store, provider: str, model: str) -> None:
    store.set_meta(MODEL_KEY, f"{provider}:{model}")


def model_name(provider: str, model: str) -> str:
    return dict(PROVIDERS[provider].models).get(model, model).split(" (")[0]


# --- asking ----------------------------------------------------------------------

def stream(provider: str, model: str, key: str, messages: list[dict[str, str]]) -> Iterator[str]:
    """The answer to a conversation, piece by piece. `messages` alternate between
    {'role': 'user'} and {'role': 'assistant'}, with 'content'. Raises AiError."""
    ask = _claude if provider == "anthropic" else _chatgpt
    yield from ask(model, key, messages)


def _claude(model: str, key: str, messages: list[dict[str, str]]) -> Iterator[str]:
    import anthropic
    client = anthropic.Anthropic(api_key=key, timeout=TIMEOUT, max_retries=1,
                                 base_url=BASE_URLS.get("anthropic", "https://api.anthropic.com"))
    options: dict = {}
    if model in _WITH_EFFORT:
        options["output_config"] = {"effort": "low"}    # short explanations of given facts
    if model in _WITH_FALLBACK:            # another model answers if this one declines
        options |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        with client, client.beta.messages.stream(
                model=model, max_tokens=MAX_TOKENS, system=SYSTEM, messages=messages, **options) as s:
            yield from s.text_stream
            final = s.get_final_message()
    except anthropic.APIError as e:
        raise _error(anthropic, e, "Claude", model) from e
    if final.stop_reason == "refusal":
        raise AiError("Claude declined to answer this question.")
    if final.stop_reason == "max_tokens":
        raise AiError("The answer was too long and was cut off.")


def _chatgpt(model: str, key: str, messages: list[dict[str, str]]) -> Iterator[str]:
    import openai
    client = openai.OpenAI(api_key=key, timeout=TIMEOUT, max_retries=1,
                           base_url=BASE_URLS.get("openai", "https://api.openai.com/v1"))
    try:
        with client, client.responses.create(
                model=model, instructions=SYSTEM, input=messages, max_output_tokens=MAX_TOKENS,
                store=False, stream=True) as events:
            for event in events:
                if event.type in ("response.output_text.delta", "response.refusal.delta"):
                    yield event.delta
                elif event.type == "error":
                    raise AiError(f"ChatGPT could not answer: {event.message}")
                elif event.type == "response.failed":
                    reason = event.response.error.message if event.response.error else "unknown error"
                    raise AiError(f"ChatGPT could not answer: {reason}")
                elif event.type == "response.incomplete":
                    raise AiError("The answer was cut off.")
    except openai.APIError as e:
        raise _error(openai, e, "ChatGPT", model) from e


def _error(sdk, e: Exception, name: str, model: str) -> AiError:
    """A provider's error in plain words. Both SDKs use the same names."""
    text = getattr(e, "message", "") or str(e)
    if isinstance(e, sdk.AuthenticationError):
        return AiError(f"{name} doesn't accept the key. Check it in the AI chat settings.")
    if isinstance(e, sdk.PermissionDeniedError):
        return AiError(f"The key may not be used for this: {text}")
    if isinstance(e, sdk.NotFoundError):
        return AiError(f"The model {model} is not available. Choose another in the AI chat settings.")
    if "credit balance" in text or getattr(e, "code", None) == "insufficient_quota" \
            or getattr(e, "status_code", None) == 402:
        return AiError(f"Your {name} API account has no credit left.")
    if isinstance(e, sdk.RateLimitError):
        return AiError(f"Too many questions to {name} just now. Try again in a minute.")
    if isinstance(e, sdk.APITimeoutError):
        return AiError(f"{name} took too long to answer. Try again.")
    if isinstance(e, sdk.APIConnectionError):
        return AiError(f"No connection to {name}. Are you online?")
    if (getattr(e, "status_code", None) or 0) >= 500:
        return AiError(f"{name} has a problem just now. Try again later.")
    return AiError(f"{name} could not answer: {text}")

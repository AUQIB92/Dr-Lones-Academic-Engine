"""Shared OpenAI-compatible LLM client with deterministic quota rotation.

Rotation policy:

    * Start at the configured model.
    * For canonical models, only move toward cheaper/lower fallbacks.
    * For each model, try every configured API key exactly once.
    * A rate-limited key is exhausted for this process/session.
    * A NOT_FOUND model is skipped permanently for this process.
    * Non-quota failures are raised immediately.
    * When a whole pass over every model/key hits only rate limits,
      complete() waits (bounded by P2R_QUOTA_WAIT_SECONDS) for the
      earliest cooldown window to recover and retries, instead of
      failing outright on a transient per-minute quota bump.
    * When one full sweep proves a model's entire key ring rate-
      limited, the model itself is cooled off the chain for the
      cooldown window (server hint honored when present): later calls
      skip it outright instead of re-sweeping every key, and rotate
      straight to a model that can actually answer.

The module remains compatible with older Prompt2Render callers that expect:
keys(), model_chain(), client(), and complete().

Two providers are configured: Gemini (the default) and DeepSeek, both over
OpenAI-compatible endpoints. ``P2R_LLM_PROVIDER`` selects one; an unknown
name falls back to Gemini. Each provider owns its own model pool env var
(``P2R_GEMINI_MODELS`` / ``P2R_DEEPSEEK_MODELS``, strongest first), and an
explicit ``model_env`` override (e.g. ``P2R_SCENE_MODEL``) still always wins
when it names a known id of the active provider.
"""

from __future__ import annotations

import os
import random
import re
import sys
import threading
from dataclasses import dataclass, field
from typing import Any

from . import cfg
from . import llm_cache


@dataclass(frozen=True)
class Provider:
    """One OpenAI-compatible LLM backend's connection/model configuration."""

    name: str
    endpoint: str
    #: Primary API key env var, e.g. "GEMINI_API_KEY".
    key_env: str
    #: Prefix for numbered failover keys, e.g. "GEMINI_API_KEY_BACKUP" ->
    #: GEMINI_API_KEY_BACKUP1, _BACKUP_2, etc. (any suffix, per keys()).
    key_backup_prefix: str
    #: Strongest -> cheapest fallback chain for this provider.
    canonical_models: tuple[str, ...]
    #: Used when no model_env override is set for a call site.
    default_model: str
    #: Env var for a user-supplied ordered model list overriding
    #: canonical_models, e.g. "P2R_GEMINI_MODELS" (JSON array or CSV).
    models_env: str
    #: Whether this provider accepts the `reasoning_effort` extra_body
    #: param. Gemini's reasoning-capable models do; kept as a gate (rather
    #: than sending unconditionally) so a strict endpoint 400s on an
    #: unrecognized field instead of ignoring it.
    supports_reasoning_effort: bool = True
    #: The ``reasoning_effort`` value that *disables* thinking on this
    #: provider, or None when it has no such value. DeepSeek enables
    #: thinking by default (default effort ``high``) and bills reasoning
    #: tokens against ``max_tokens``: on a tight budget the thinking can
    #: consume the whole cap and leave visible content empty with
    #: ``finish_reason=length``. ``"none"`` is DeepSeek's documented
    #: off-switch; Gemini has no equivalent (omitting the field lets it
    #: pick its own budget), so it stays None there.
    no_thinking_effort: str | None = None
    #: Whether this provider accepts the `seed` param. DeepSeek documents
    #: no seed support (unknown params risk a 400), so the gate keeps
    #: P2R_LLM_SEED from bricking a DeepSeek run.
    supports_seed: bool = True
    #: Per-request client timeout, in seconds. Override with
    #: P2R_LLM_TIMEOUT_SECONDS.
    timeout_seconds: float = 300.0
    #: Whether this provider needs no API key at all (a local server).
    #: Without this, ``keys()`` exits when the key env var is unset, and
    #: SystemExit escapes the verifiers' ``except Exception`` -- so a
    #: keyless local endpoint could not be reached even though it is the
    #: whole point of having one.
    keyless: bool = False
    #: Whether the endpoint is on this machine. Used by the
    #: ``P2R_LLM_OFFLINE`` tripwire to refuse a remote call.
    is_local: bool = False


#: The provider active before P2R_LLM_PROVIDER existed at all -- every
#: existing .env, test, and call site assumes this without setting the var.
DEFAULT_PROVIDER_NAME = "gemini"

#: The local OpenAI-compatible server: Ollama, llama.cpp's server, vLLM,
#: LM Studio, text-generation-webui -- anything speaking
#: ``/v1/chat/completions`` on this machine. This is the zero-marginal-cost
#: path: no key, no quota, no network, no bill.
#:
#: Opt-in (``P2R_LLM_PROVIDER=local``) and never selected implicitly,
#: because a wrong model id here would degrade every stage at once. Point it
#: with ``P2R_LOCAL_LLM_ENDPOINT`` (default: Ollama) and
#: ``P2R_LOCAL_LLM_MODEL``; list several with ``P2R_LOCAL_MODELS``.
_LOCAL_PROVIDER_TEMPLATE = Provider(
    name="local",
    endpoint="http://127.0.0.1:11434/v1",
    key_env="P2R_LOCAL_LLM_KEY",
    key_backup_prefix="P2R_LOCAL_LLM_KEY_BACKUP",
    canonical_models=("qwen3:8b",),
    default_model="qwen3:8b",
    models_env="P2R_LOCAL_MODELS",
    # Local chat templates vary wildly in how they accept an OpenAI-style
    # reasoning_effort pass-through; sending it risks a 400 on servers that
    # validate unknown fields.
    supports_reasoning_effort=False,
    supports_seed=True,
    keyless=True,
    is_local=True,
    timeout_seconds=1800.0,
)

PROVIDERS: dict[str, Provider] = {
    "gemini": Provider(
        name="gemini",
        endpoint="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_env="GEMINI_API_KEY",
        key_backup_prefix="GEMINI_API_KEY_BACKUP",
        canonical_models=(
            "gemini-3.6-flash",
            "gemini-3.7-flash",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
            "gemini-3.5-flash-lite",
        ),
        default_model="gemini-3.6-flash",
        models_env="P2R_GEMINI_MODELS",
        supports_reasoning_effort=True,
    ),
    # DeepSeek V4.1 Flash: same OpenAI ChatCompletions wire format as the
    # Gemini entry, so keys()/client()/model_chain() need no special cases.
    # ``deepseek-flash`` is the current id (V4.1 Flash); the retired
    # ``deepseek-v4-flash`` / ``deepseek-v4-flash-vision-exp`` names still
    # route there and are kept as aliases below. V4.1 Flash is natively
    # multimodal, so the vision verifiers' base64 PNG payloads work on this
    # provider too (images must sit in a *user* message -- llm._completion
    # already builds them that way).
    "deepseek": Provider(
        name="deepseek",
        endpoint="https://api.deepseek.com",
        key_env="DEEPSEEK_API_KEY",
        key_backup_prefix="DEEPSEEK_API_KEY_BACKUP",
        canonical_models=("deepseek-flash",),
        default_model="deepseek-flash",
        models_env="P2R_DEEPSEEK_MODELS",
        supports_reasoning_effort=True,
        no_thinking_effort="none",
        supports_seed=False,
    ),
    # A local OpenAI-compatible server: Ollama, llama.cpp's server, vLLM,
    # LM Studio, text-generation-webui -- anything that speaks
    # /v1/chat/completions on this machine. This is the zero-marginal-cost
    # path: no key, no quota, no network, no bill.
    #
    # Point it at your server with P2R_LOCAL_LLM_ENDPOINT (default is
    # Ollama's) and name the model with P2R_LOCAL_LLM_MODEL; list several
    # with P2R_LOCAL_MODELS. It is opt-in (P2R_LLM_PROVIDER=local) and is
    # never selected implicitly, because a wrong model id here would
    # degrade every stage at once.
    "local": _LOCAL_PROVIDER_TEMPLATE,
    # Claude via the official anthropic SDK (Messages API). client() returns
    # prompt2render.claude_llm.ClaudeClient, an OpenAI-shaped facade, so the
    # rest of this module and every call site stay unchanged. Opus 5.5 first
    # ($4/$20 per MTok), Sonnet 5.5 ($2/$10) as the fallback. Effort is set
    # by P2R_CLAUDE_EFFORT inside the adapter, not via reasoning_effort.
    "claude": Provider(
        name="claude",
        endpoint="https://api.anthropic.com",
        key_env="ANTHROPIC_API_KEY",
        key_backup_prefix="ANTHROPIC_API_KEY_BACKUP",
        canonical_models=("claude-opus-5-5", "claude-sonnet-5-5"),
        default_model="claude-opus-5-5",
        models_env="P2R_CLAUDE_MODELS",
        supports_reasoning_effort=False,
        supports_seed=False,
        timeout_seconds=900.0,
    ),
}


#: Static defaults for the local server. The endpoint and model are resolved
#: from the environment at *call* time (``_local_provider``) rather than at
#: import time, because ``cfg.load_env()`` runs from the CLI's ``main()`` and
#: this module may already have been imported by then -- an import-time read
#: would silently ignore an endpoint set in ``.env``.
def _local_provider() -> Provider:
    """The ``local`` provider with its endpoint/model read from the env."""
    import dataclasses

    endpoint = (
        os.environ.get("P2R_LOCAL_LLM_ENDPOINT", "").strip()
        or _LOCAL_PROVIDER_TEMPLATE.endpoint
    )
    model = (
        os.environ.get("P2R_LOCAL_LLM_MODEL", "").strip()
        or _LOCAL_PROVIDER_TEMPLATE.default_model
    )

    if (
        endpoint == _LOCAL_PROVIDER_TEMPLATE.endpoint
        and model == _LOCAL_PROVIDER_TEMPLATE.default_model
    ):
        return _LOCAL_PROVIDER_TEMPLATE

    canonical = _LOCAL_PROVIDER_TEMPLATE.canonical_models
    if model not in canonical:
        canonical = (model,) + canonical

    return dataclasses.replace(
        _LOCAL_PROVIDER_TEMPLATE,
        endpoint=endpoint,
        default_model=model,
        canonical_models=canonical,
    )


def active_provider() -> Provider:
    """The provider every LLM call in this process should use.

    Resolved fresh on every call (not cached) so a test/tool can flip
    ``P2R_LLM_PROVIDER`` mid-process. ``"gemini"`` and ``"deepseek"``
    resolve to their entries; any other name falls back to the Gemini
    default.
    """

    name = (
        os.environ.get("P2R_LLM_PROVIDER", "").strip().lower()
        or DEFAULT_PROVIDER_NAME
    )

    if name == "local":
        return _local_provider()

    return PROVIDERS.get(name, PROVIDERS[DEFAULT_PROVIDER_NAME])


#: Backward-compat: the Gemini endpoint, unchanged in meaning for any
#: caller that still reads this directly. Prefer active_provider().endpoint
#: for anything provider-aware.
ENDPOINT = PROVIDERS["gemini"].endpoint


# Backward-compat: these named the Gemini provider's own config before
# Provider/PROVIDERS existed. Nothing internal reads them anymore (see
# model_chain() below, which reads active_provider() instead) -- kept only
# because nothing guarantees an external caller never imported them
# directly. Prefer PROVIDERS["gemini"].canonical_models for anything new.
CANONICAL_MODELS = list(PROVIDERS["gemini"].canonical_models)

# Keep explicit legacy aliases that should map to canonical without being
# treated as "unknown" (e.g. gemini-2.5-flash-preview). DeepSeek's retired
# V4-Flash ids are aliased too: they still route to V4.1 Flash upstream, but
# the chain should present them under the current canonical name.
_MODEL_ALIASES = {
    "gemini-2.5-flash": "gemini-2.5-flash",
    "gemini-3.6-flash":"gemini-3.6-flash",
        "gemini-3.5-flash":"gemini-3.5-flash",
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4.1-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
}

MODEL_FALLBACKS = CANONICAL_MODELS.copy()


# --------------------------------------------------------- script stage ----
#
# The script-preparation stage (section titles + ANIM briefs in ``outline``,
# then the narration in ``draft``) is the one place where output quality
# compounds through every later stage, so it resolves its model from its own
# env var instead of the shared ``P2R_SCENE_MODEL`` used by scene generation,
# planning and the verifiers. Defaults to the strongest Gemini flash model
# with high reasoning; every other stage is untouched.

#: Env var selecting the script stage's model.
SCRIPT_MODEL_ENV = "P2R_SCRIPT_MODEL"
#: Model used for the script stage when ``P2R_SCRIPT_MODEL`` is unset.
SCRIPT_DEFAULT_MODEL = "gemini-3.6-flash"

#: Env var selecting the script stage's reasoning effort.
SCRIPT_REASONING_ENV = "P2R_SCRIPT_REASONING"
#: Reasoning effort for the script stage when unset: unlike code generation
#: (where ``P2R_REASONING=low`` keeps latency down), the script is a single
#: high-leverage pass, so it spends reasoning budget by default.
SCRIPT_DEFAULT_REASONING = "high"


def script_model() -> str:
    """Model id for the script stage (``P2R_SCRIPT_MODEL`` overrides)."""

    return (
        os.environ.get(SCRIPT_MODEL_ENV, "").strip()
        or SCRIPT_DEFAULT_MODEL
    )


def script_reasoning() -> str:
    """Reasoning effort for the script stage (``P2R_SCRIPT_REASONING``
    overrides)."""

    return (
        os.environ.get(SCRIPT_REASONING_ENV, "").strip()
        or SCRIPT_DEFAULT_REASONING
    )


def script_model_config() -> tuple[str, str, str]:
    """Return ``(model_env, default_model, reasoning_effort)`` for the script
    stage, ready to splat into :func:`complete`.

    Pins ``P2R_SCRIPT_MODEL`` to :data:`SCRIPT_DEFAULT_MODEL` when the user
    has not set it: ``model_chain``'s env-chain path prefers an explicit
    model pin over the caller's ``default_model``, so without this the stage
    would silently run on the first entry of ``P2R_GEMINI_MODELS`` instead of
    the intended 3.8 model. Idempotent and confined to this stage.
    """

    if not os.environ.get(SCRIPT_MODEL_ENV, "").strip():
        os.environ[SCRIPT_MODEL_ENV] = SCRIPT_DEFAULT_MODEL

    return (
        SCRIPT_MODEL_ENV,
        SCRIPT_DEFAULT_MODEL,
        script_reasoning(),
    )


def _parse_models_env(env_var: str) -> list[str] | None:
    """Parse ``env_var`` (a provider's ``models_env``) if set: JSON array
    or comma-separated."""

    raw = os.environ.get(env_var, "").strip()
    if not raw:
        return None
    # Try JSON
    try:
        import json
        val = json.loads(raw)
        if isinstance(val, list):
            cleaned = [str(x).strip() for x in val if str(x).strip()]
            if cleaned:
                return cleaned
    except Exception:
        pass
    # Fallback: comma-separated
    parts = [p.strip().strip('"').strip("'") for p in raw.strip("[]").split(",")]
    cleaned = [p for p in parts if p]
    return cleaned or None


def _explicit_override_matches_provider(model: str, provider: Provider) -> bool:
    """Whether an explicit ``model_env`` value looks like it was written
    for ``provider``.

    Membership against the active provider's catalog (plus its aliases):
    the model is usable when it is (or aliases to) a known id of *this*
    provider. Anything else -- a Gemini pin while DeepSeek is active, a
    slash-shaped id from another gateway, a preview id the catalog never
    had -- is ignored so a typo, a stale pin, or a deprecated name falls
    back to the configured chain instead of bricking the run (or sending
    the wrong vendor's model id to the wrong endpoint).
    """

    if model in provider.canonical_models:
        return True

    if model == provider.default_model:
        return True

    alias = _MODEL_ALIASES.get(model)
    if alias is not None and (
        alias in provider.canonical_models
        or alias == provider.default_model
    ):
        return True

    return False


def model_chain(
    model_env: str,
    default_model: str,
) -> list[str]:
    """Return a monotonic model fallback chain for the active provider.

    Known canonical model for this provider:
        start -> progressively lower models

    The provider's models_env (JSON array or CSV) overrides canonical when
    set:
        explicit ordered list from env

    Unknown/custom model:
        primary + full canonical fallback (so a NOT_FOUND primary still
        recovers to a known good model instead of exhausting immediately).

    This preserves the old "no silent jump to stronger" for truly custom
    models only when the env override is not set, while ensuring a typo or
    deprecated model does not brick the whole harness.

    ``default_model`` is every existing call site's own hardcoded Gemini
    model name; it is only used when Gemini is the active provider (any
    other provider substitutes its own ``default_model``). ``_explicit_override_matches_provider()``
    gates an explicit ``model_env`` override (e.g. ``P2R_SCENE_MODEL``) on
    being a known id of the active provider; an unknown or deprecated name
    is ignored in favor of the configured chain so a stale pin cannot brick
    the run.
    """

    provider = active_provider()

    # Env override takes precedence (user explicitly configured ordered list)
    env_chain = _parse_models_env(provider.models_env)
    explicit_model_env = os.environ.get(model_env, "").strip()
    if explicit_model_env and not _explicit_override_matches_provider(
        explicit_model_env, provider
    ):
        explicit_model_env = ""

    if env_chain is not None:
        # An explicit ordered list from the provider's models_env is used
        # verbatim -- it is the operator's declared model set (see
        # ``_parse_models_env`` and this function's docstring: "explicit
        # ordered list from env"). It is deliberately NOT prefixed with
        # ``provider.default_model``: doing so calls a model the operator
        # did not list, which silently defeats the only mechanism that
        # restricts a run to a cheaper/zero-cost model set, and re-orders
        # a list whose order is load-bearing (it is the fallback order).
        # The one exception is an explicit ``model_env`` pin that the
        # operator asks for and that the list does not already contain;
        # that pin goes first because it is the most specific instruction.
        if explicit_model_env and explicit_model_env not in env_chain:
            return [explicit_model_env] + list(env_chain)

        return list(env_chain)

    if explicit_model_env:
        primary_raw = explicit_model_env
    elif provider.name == DEFAULT_PROVIDER_NAME:
        primary_raw = default_model
    else:
        primary_raw = provider.default_model

    primary = _MODEL_ALIASES.get(primary_raw, primary_raw)

    if primary in provider.canonical_models:
        index = provider.canonical_models.index(primary)
        return list(provider.canonical_models[index:])

    # Unknown: try primary first, then fallback to canonical (so NOT_FOUND
    # does not exhaust immediately). Keep order deterministic.
    return [primary] + list(provider.canonical_models)


def _backup_key_sort(prefix: str, item: tuple[str, str]) -> tuple[int, str]:
    """Numerically sort ``<prefix><N>`` / ``<prefix>_<N>``."""
    name, _ = item

    match = re.fullmatch(
        re.escape(prefix) + r"_?(\d+)",
        name,
    )

    if match:
        return (
            int(match.group(1)),
            name,
        )

    return (
        10**9,
        name,
    )


def keys() -> list[str]:
    """Return unique API keys for the active provider, in deterministic
    priority order."""

    provider = active_provider()

    assert_offline_compatible(provider)

    values: list[str] = []
    seen: set[str] = set()

    primary = os.environ.get(
        provider.key_env,
        "",
    ).strip()

    if primary:
        values.append(primary)
        seen.add(primary)

    backups = sorted(
        (
            (name, value.strip())
            for name, value in os.environ.items()
            if name.startswith(provider.key_backup_prefix)
            and value
            and value.strip()
        ),
        key=lambda item: _backup_key_sort(provider.key_backup_prefix, item),
    )

    for _, value in backups:
        if value not in seen:
            values.append(value)
            seen.add(value)

    if not values:
        if provider.keyless:
            # A local server with no authentication configured. The OpenAI
            # client still requires *a* string, so hand it a placeholder
            # rather than exiting: this is the one provider where an absent
            # key is the normal, documented configuration.
            return [""]

        sys.exit(
            f"[prompt2render] {provider.key_env} not set "
            "(it lives in .env)"
        )

    return values


#: Hosts that count as "this machine" for the offline tripwire.
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "[::1]"}


def offline_only() -> bool:
    """Whether ``P2R_LLM_OFFLINE`` forbids remote endpoints.

    The point of the flag is to make "this run costs nothing" a property
    the code enforces rather than a property the operator remembers. With
    it set, any call that would leave the machine is refused before the
    request is built, so a mis-set ``P2R_LLM_PROVIDER`` cannot quietly
    start a bill.
    """
    return os.environ.get("P2R_LLM_OFFLINE", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def assert_offline_compatible(provider: Provider) -> None:
    """Refuse a remote provider when the offline tripwire is armed."""
    if not offline_only() or provider.is_local:
        return

    from urllib.parse import urlparse

    host = (urlparse(provider.endpoint).hostname or "").lower()

    if host in _LOOPBACK_HOSTS:
        return

    sys.exit(
        f"[prompt2render] P2R_LLM_OFFLINE=1 forbids calling the remote "
        f"provider {provider.name!r} ({provider.endpoint}). Set "
        "P2R_LLM_PROVIDER=local for an on-machine server, or unset "
        "P2R_LLM_OFFLINE to allow network calls."
    )


def _resolved_timeout_seconds() -> float:
    """``P2R_LLM_TIMEOUT_SECONDS`` if set and valid; otherwise the active
    provider's own ``timeout_seconds``."""

    raw = os.environ.get("P2R_LLM_TIMEOUT_SECONDS", "").strip()

    if not raw:
        return active_provider().timeout_seconds

    try:
        return float(raw)
    except ValueError:
        cfg.warn(
            f"invalid P2R_LLM_TIMEOUT_SECONDS={raw!r}; ignoring"
        )
        return active_provider().timeout_seconds


def client(key: str, *, timeout_seconds: float | None = None):
    """Create an OpenAI-compatible client for the active provider.

    max_retries=0 is intentional.

    Retry policy belongs to this module because quota rotation depends on
    knowing exactly which (model, key) pair failed.

    ``timeout_seconds`` overrides ``_resolved_timeout_seconds()`` for this
    client only -- for callers whose result is optional (a safe deterministic
    fallback exists either way), so a single slow/degraded key doesn't block
    for the full 300s default before rotating away.
    """
    try:
        from openai import OpenAI
    except ImportError:
        sys.exit(
            "[prompt2render] openai not installed — "
            "pip install -r requirements.txt"
        )

    provider = active_provider()

    # The offline tripwire bites here, at the last point before a socket
    # would be opened, on every path that can make a request.
    assert_offline_compatible(provider)

    if provider.name == "claude":
        try:
            from .claude_llm import ClaudeClient
        except ImportError:
            sys.exit("[prompt2render] anthropic not installed — pip install -r requirements.txt")
        return ClaudeClient(key, timeout=(
            _resolved_timeout_seconds() if timeout_seconds is None else timeout_seconds))

    return OpenAI(
        api_key=key,
        base_url=provider.endpoint,
        timeout=(
            _resolved_timeout_seconds()
            if timeout_seconds is None
            else timeout_seconds
        ),
        max_retries=0,
    )


def is_not_found(
    error: BaseException,
) -> bool:
    """Recognize model-not-found/permanently-unavailable errors.

    Also covers HTTP 410 Gone, not just 404 -- semantically identical to
    NOT_FOUND for rotation purposes: this model will never work again for
    the rest of this process, so it should be skipped permanently and the
    chain should move on, not hit the hard "genuine request/programming
    error" raise. Also covers billing-gated models (401 with a credits
    message while the key itself is valid): skip the MODEL, never poison
    the key via the auth-failure path.
    """
    if type(error).__name__ == "NotFoundError":
        return True

    status = getattr(
        error,
        "status_code",
        None,
    )

    if status in (404, 410):
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    if getattr(
        response,
        "status_code",
        None,
    ) in (404, 410):
        return True

    text = str(error).lower()

    # Malformed model id (confirmed live 2026-09-24): uppercase in
    # "gemma-4-31B-it" is rejected with 400 INVALID_ARGUMENT
    # "GenerateContentRequest.model: unexpected model name format" -- not a
    # 404. No key will ever satisfy a bad name, so skip the model
    # permanently like any other unsupported model instead of raising once
    # per section for the rest of the run. (Gemini ids are all-lowercase;
    # an uppercase letter in the configured name is the usual culprit.)
    #
    # Interactions-only model (confirmed live 2026-09-25):
    # "antigravity-preview-09-2026" answers chat/completions with 400
    # INVALID_ARGUMENT "This model only supports Interactions API" -- it
    # can never serve this layer's requests, on any key, for the whole
    # process. Same permanent skip rather than a raise per section.
    if (
        "unexpected model name format" in text
        or "invalid model name" in text
        or "only supports interactions api" in text
    ):
        return True

    return any(
        token in text
        for token in (
            "404",
            "410",
            "not found",
            "not_found",
            "is not found",
            "model_not_found",
            "end of life",
            "no longer available",
            "creditserror",
            "credits_error",
            "no payment method",
            "payment method",
        )
    )


def is_auth_failed(
    error: BaseException,
) -> bool:
    """Recognize a dead/invalid API key (401 UNAUTHENTICATED).

    This is a key-level, not model-level, failure: the key itself is bad
    (wrong format, revoked, never a real Gemini key) and will 401 on every
    model, every time. Without this, a 401 fell through to the "genuine
    request/programming error" branch and was raised immediately, so a
    single dead key -- rather than being skipped once -- got retried on
    every subsequent scene's completion call for the rest of the run, each
    one dying on the same key instead of rotating past it.
    """
    if type(error).__name__ == "AuthenticationError":
        return True

    status = getattr(
        error,
        "status_code",
        None,
    )

    if status == 401:
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    if getattr(
        response,
        "status_code",
        None,
    ) == 401:
        return True

    text = str(error).lower()

    return any(
        token in text
        for token in (
            "401",
            "unauthenticated",
            "invalid authentication credentials",
            "access_token_type_unsupported",
        )
    )


def is_permission_denied(
    error: BaseException,
) -> bool:
    """Recognize a project/key-level 403 PERMISSION_DENIED.

    Key-level, not request-level: the key's GCP project is denied access
    (e.g. "Your project has been denied access") and will 403 on every
    model, every time. Without this, a 403 fell through to the "genuine
    request/programming error" branch and was raised immediately, so a
    single denied key aborted the whole run instead of rotating past it
    to the next configured key.
    """
    if type(error).__name__ == "PermissionDeniedError":
        return True

    status = getattr(
        error,
        "status_code",
        None,
    )

    if status == 403:
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    if getattr(
        response,
        "status_code",
        None,
    ) == 403:
        return True

    text = str(error).lower()

    return any(
        token in text
        for token in (
            "403",
            "permission_denied",
            "permissiondenied",
            "denied access",
            "denied_access",
        )
    )


def is_thinking_unsupported(
    error: BaseException,
) -> bool:
    """Recognize 400 "Thinking level is not supported for this model".

    Model-level, not key-level: non-reasoning models on a
    reasoning-capable provider (confirmed live 2026-09-24: Gemma
    `gemma-4-31b-it` over the Gemini OpenAI-compatible endpoint rejects
    the `reasoning_effort` extra_body every other Gemini model accepts)
    will 400 on every key, every time. The caller downgrades this model
    to no-`reasoning_effort` for the rest of the process and retries the
    same request in place, instead of burning every key or raising once
    per section for the rest of the run.
    """
    text = str(error).lower()

    if "thinking" not in text or "not supported" not in text:
        return False

    if type(error).__name__ == "BadRequestError":
        return True

    status = getattr(
        error,
        "status_code",
        None,
    )

    if status == 400:
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    if getattr(
        response,
        "status_code",
        None,
    ) == 400:
        return True

    return any(
        token in text
        for token in (
            "400",
            "invalid_argument",
            "invalid argument",
        )
    )


def is_rate_limited(
    error: BaseException,
) -> bool:
    """Recognize provider quota/rate-limit, out-of-funds, *and*
    transient-unavailable errors.

    All cases are "this key/model can't serve this request right now, but
    another key or model probably can" -- the retry loop treats them
    identically as a last resort (rotate to the next key/model rather than
    raising). Without this, a plain 503 "model is currently experiencing
    high demand, try again later" -- textbook transient, and literally
    telling the caller to retry -- fell through to the "genuine
    request/programming error" branch below and was raised on the very
    first attempt, with none of the other 11 key/model combinations ever
    tried. Upstream that surfaced as e.g. verifier_semantic turning one
    momentary overload into a hard BLOCKING finding that failed the whole
    harness gate.

    402 Payment Required (the gateway answers ``POST .../chat/completions``
    with ``HTTP/1.1 402`` when the workspace has no billing) rotates like
    quota exhaustion
    rather than raising: another configured key may belong to a funded
    account, and the cooldown gives a just-topped-up account time to
    clear. It is deliberately NOT an in-place transient retry (see
    :func:`is_transient_unavailable`): re-hitting the same broke account
    twice more before rotating would only burn time.

    Transient-unavailable errors (503/502/500/504) get a few same-key
    retries first via ``_completion_with_transient_retry`` -- see
    :func:`is_transient_unavailable` -- so a momentary overload no longer
    permanently retires a (model, key) pair on the very first blip; this
    function is the final fallback once those in-place retries are spent
    (or immediately, for a genuine 429).
    """
    if type(error).__name__ == "RateLimitError":
        return True

    # Transport-level failures (no HTTP response at all): the request never
    # reached the model, so another key/model will likely succeed. Rotate
    # rather than aborting the whole run on one blip.
    if type(error).__name__ in (
        "APIConnectionError",
        "ConnectionError",
        "ConnectError",
    ):
        return True

    status = getattr(
        error,
        "status_code",
        None,
    )

    if status in (402, 429, 500, 502, 503, 504):
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    if getattr(
        response,
        "status_code",
        None,
    ) in (402, 429, 500, 502, 503, 504):
        return True

    text = str(error).lower()

    return any(
        token in text
        for token in (
            "402",
            "429",
            "payment required",
            "payment_required",
            "insufficient credits",
            "insufficient funds",
            "out of credit",
            "rate limit",
            "rate-limit",
            "resource_exhausted",
            "quota exceeded",
            "quota_exceeded",
            "too many requests",
            "503",
            "500",
            "502",
            "504",
            "unavailable",
            "high demand",
            "overloaded",
            "server error",
            "try again later",
            "internal error",
            "connection error",
            "connection reset",
            "connection aborted",
            "failed to connect",
            # Wall-clock watchdog timeouts (see _call_with_deadline): a
            # wedged attempt is transient like an overload -- back this
            # pair off briefly and rotate, never abort the run on it.
            "timed out",
            "timeout",
        )
    )


#: Extra wall-clock seconds a single (model, key) attempt may run past its
#: socket timeout before the watchdog abandons it. The socket timeout
#: (provider default, usually 300s) does not always fire -- a half-closed
#: or trickling connection (confirmed live: 30+ min wedged storyboard call
#: on an idle FinWait2 socket, zero CPU, zero progress) wedges the whole
#: pipeline forever since nothing else bounds the call. The watchdog runs
#: the attempt in a daemon thread and raises a transient timeout at
#: timeout + slack, so rotation/retry proceeds. The abandoned thread/socket
#: leaks until process exit -- bounded (one per wedged attempt) and strictly
#: better than a dead run. Tune with ``P2R_LLM_DEADLINE_SLACK``.
_DEFAULT_DEADLINE_SLACK_SECONDS = 60.0


def _deadline_slack_seconds() -> float:
    raw = os.environ.get("P2R_LLM_DEADLINE_SLACK", "").strip()
    if not raw:
        return _DEFAULT_DEADLINE_SLACK_SECONDS
    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_DEADLINE_SLACK_SECONDS


def _call_with_deadline(
    fn,
    deadline_seconds: float,
    *,
    label: str,
    model: str,
) -> Any:
    """Run ``fn()`` with a hard wall-clock deadline.

    Socket timeouts are best-effort (half-closed/trickling connections can
    block past them indefinitely); this is the backstop that guarantees
    forward progress. On expiry raises ``TimeoutError`` whose message the
    existing ``is_transient_unavailable`` classifier already recognizes
    ("timed out"), so the caller retries/rotates instead of wedging.

    Implemented with a raw daemon thread (not a ThreadPoolExecutor: its
    context manager would ``shutdown(wait=True)`` on the hung worker and
    wedge anyway, and its threads are non-daemon). The abandoned thread
    keeps blocking on its dead socket until process exit -- one leaked
    thread per wedged attempt, strictly better than a dead run.
    """
    import threading as _threading

    deadline = max(1.0, float(deadline_seconds))
    outcome: dict[str, Any] = {}

    def _target() -> None:
        try:
            outcome["value"] = fn()
        except BaseException as error:  # noqa: BLE001 -- re-raised below
            outcome["error"] = error

    worker = _threading.Thread(
        target=_target, daemon=True, name=f"p2r-llm-watchdog-{label}")
    worker.start()
    worker.join(timeout=deadline)
    if worker.is_alive():
        raise TimeoutError(
            f"LLM attempt timed out after {deadline:.0f}s hard deadline "
            f"(label={label} model={model}); abandoning this attempt "
            f"and rotating."
        )
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


#: How many times ``_completion_with_transient_retry`` retries the *same*
#: key/model on a transient-overload error before giving up on it.
_TRANSIENT_RETRIES = 2

#: Base backoff between same-key transient retries, in seconds (multiplied
#: by attempt number -- 3s, then 6s).
_TRANSIENT_RETRY_DELAY_SECONDS = 3.0

#: ``finish_reason`` values meaning the provider cut the response off at the
#: token cap. The OpenAI-compatible layer reports ``length``; Gemini's native
#: naming (``MAX_TOKENS``) leaks through on some responses.
_TRUNCATED_FINISH_REASONS = frozenset({"length", "max_tokens"})


class ProviderExhausted(RuntimeError):
    """Every configured model/key combination is spent or unusable.

    A provider outage, not a defect in whatever was being generated. Callers
    that would otherwise record a failed artifact and hand it to the repair
    loop must let this propagate instead: measured across the October
    lessons, ~600 scene generations failed this way, each was routed to a
    "repair" that called the same exhausted provider in 0s, and one lesson
    was rebuilt every ~30 minutes for 25 hours on nothing but these.

    Subclasses RuntimeError and keeps the original messages, so every
    existing ``except RuntimeError`` and string match behaves as before.
    """


class TruncatedCompletion(RuntimeError):
    """The provider stopped at ``max_tokens`` mid-response.

    Distinct from a transport failure so callers can retry with a smaller
    target instead of aborting: rotating models or keys will not help, the
    request simply asked for more output than the budget allows.
    """


def is_provider_outage(error: BaseException) -> bool:
    """Whether *error* means the provider cannot serve anyone right now.

    True for an empty ring ("no usable model/key combination") and for a full
    sweep whose last failure was quota, overload or a rejected key. False for
    a sweep that failed on something the request itself caused (a 400 on
    every model), which belongs to the caller as an ordinary failure.
    """

    if not isinstance(error, ProviderExhausted):
        return False

    if "no usable model/key combination" in str(error):
        return True

    cause = error.__cause__

    if cause is None:
        return False

    return bool(
        is_rate_limited(cause)
        or is_transient_unavailable(cause)
        or is_auth_failed(cause)
        or is_permission_denied(cause)
    )


def is_transient_unavailable(
    error: BaseException,
) -> bool:
    """Recognize a transient provider-overload error (500/502/503/504),
    distinct from a genuine 429 quota/rate-limit exhaustion or a 402
    out-of-funds rejection.

    A 503 "the model is currently overloaded, try again later" means the
    *model* is briefly unavailable, not that this key's quota is spent --
    retrying the same key a few seconds later usually succeeds. A 429
    means the opposite: this key really is out of quota for this model
    right now, so retrying it in place wastes time instead of rotating to
    a key that might actually work. A 402 means the account behind the key
    has no funds: retrying the same broke account in place is equally
    pointless -- rotate (see :func:`is_rate_limited`) and let the cooldown
    cover a just-topped-up account.

    ``is_rate_limited`` deliberately still treats both as "rotate away
    eventually" for the outer model/key loop; this narrower check exists
    only so :func:`_completion_with_transient_retry` can retry a transient
    error in place a couple of times *before* that loop retires the
    (model, key) pair -- previously a single momentary 503 burned through
    the whole key pool exactly as fast as real quota exhaustion.
    """
    status = getattr(
        error,
        "status_code",
        None,
    )

    if status in (402, 429):
        return False

    if status in (500, 502, 503, 504):
        return True

    response = getattr(
        error,
        "response",
        None,
    )

    response_status = getattr(
        response,
        "status_code",
        None,
    )

    if response_status in (402, 429):
        return False

    if response_status in (500, 502, 503, 504):
        return True

    # A client-side timeout (openai.APITimeoutError / the underlying
    # httpx.TimeoutException it wraps) has no status_code at all -- it
    # never reached a server response. A timeout is exactly as
    # ambiguous as a 503 -- could be genuine overload, could just be a
    # slow reasoning pass -- so it gets the same "worth retrying in place
    # a couple of times" treatment. Same for a dropped connection
    # (APIConnectionError): never reached the model, worth one in-place
    # retry before the outer loop rotates to the next key.
    if type(error).__name__ in ("APITimeoutError", "ConnectTimeout", "ReadTimeout",
                                "APIConnectionError", "ConnectionError", "ConnectError"):
        return True

    text = str(error).lower()

    if any(
        token in text
        for token in (
            "402",
            "429",
            "too many requests",
            "resource_exhausted",
            "quota",
            "payment required",
            "insufficient credits",
            "insufficient funds",
            "out of credit",
        )
    ):
        return False

    return any(
        token in text
        for token in (
            "503",
            "500",
            "502",
            "504",
            "unavailable",
            "high demand",
            "overloaded",
            "server error",
            "try again later",
            "internal error",
            "timed out",
            "timeout",
            "connection error",
            "connection reset",
            "connection aborted",
            "failed to connect",
        )
    )


def _resolved_temperature(
    explicit: float | None,
) -> float | None:
    """Explicit argument wins; otherwise ``P2R_LLM_TEMPERATURE``; otherwise
    unset (the provider's own default -- current behavior, unchanged).

    An unmanaged nondeterminism source (F15/docs/ARCHITECTURE_AUDIT.md
    SS13): ``llm.py`` previously exposed no way to control this at all.
    Default stays unset rather than pinning a value -- ordinary generation
    wants the provider's normal creative variation; a fixed value is
    something a reproducibility-focused caller (an ablation run, a golden
    baseline) opts into explicitly, not something imposed on every build.
    """

    if explicit is not None:
        return explicit

    raw = os.environ.get(
        "P2R_LLM_TEMPERATURE",
        "",
    ).strip()

    if not raw:
        return None

    try:
        return float(raw)
    except ValueError:
        cfg.warn(
            f"invalid P2R_LLM_TEMPERATURE={raw!r}; ignoring"
        )
        return None


def _resolved_reasoning_effort(
    explicit: str | None,
) -> str:
    """Explicit argument wins; otherwise ``P2R_REASONING``; otherwise
    ``"low"``.

    Real production bug this fixes: ``.env`` can carry ``P2R_REASONING=``
    (present, blank) -- easy to end up with, since it's how the value looks
    after clearing it in an editor rather than deleting the line.
    ``os.environ.get("P2R_REASONING", "low")`` treats a blank value as
    "configured to blank", not "unconfigured", so the documented "low"
    fallback silently never applies: no ``reasoning_effort`` is sent at
    all, letting the provider fall back to its own (often much larger,
    uncapped) thinking budget. For a JSON-schema critic call with a
    ``max_tokens`` in the hundreds-to-low-thousands (verifier_semantic,
    verifier_layout), hidden reasoning tokens count against that same cap,
    so the visible JSON gets truncated before it is even started -- the
    likely cause of "critic returned malformed output" firing far more
    often than the salvage/retry logic was ever tuned for.
    """

    if explicit is not None and explicit.strip():
        return explicit.strip()

    raw = os.environ.get(
        "P2R_REASONING",
        "",
    ).strip()

    return raw or "low"


def _resolved_seed(
    explicit: int | None,
) -> int | None:
    """Same resolution order as :func:`_resolved_temperature`, for
    ``P2R_LLM_SEED``. The provider's ``seed`` parameter is best-effort
    determinism, not a guarantee -- this only wires the plumbing through;
    it does not itself promise bit-identical completions.
    """

    if explicit is not None:
        return explicit

    raw = os.environ.get(
        "P2R_LLM_SEED",
        "",
    ).strip()

    if not raw:
        return None

    try:
        return int(raw)
    except ValueError:
        cfg.warn(
            f"invalid P2R_LLM_SEED={raw!r}; ignoring"
        )
        return None


def _response_is_empty_truncated(response: Any) -> bool:
    """True when a response has no visible content *and* was cut off at the
    token cap.

    This is the signature of provider-side thinking (or a JSON-mode
    whitespace loop) consuming the entire ``max_tokens`` budget before any
    answer is emitted: the caller sees an empty string with
    ``finish_reason=length``. A response that is empty for any other reason
    -- an explicit stop, a transport quirk -- is not what this detects.
    """

    choices = getattr(
        response,
        "choices",
        None,
    )

    choice = choices[0] if choices else None

    if choice is None:
        return False

    text = getattr(
        getattr(choice, "message", None),
        "content",
        None,
    ) or ""

    if str(text).strip():
        return False

    finish_reason = str(
        getattr(choice, "finish_reason", None) or ""
    ).lower()

    return finish_reason in _TRUNCATED_FINISH_REASONS


def _completion(
    client_obj: Any,
    model: str,
    prompt: str,
    max_tokens: int,
    image_base64: str | None = None,
    json_object: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
    reasoning_effort: str | None = None,
):
    content: str | list[dict[str, Any]] = prompt

    if image_base64:
        content = [
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/png;base64,{image_base64}"
                },
            },
        ]

    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": content,
            }
        ],
        "max_tokens": max_tokens,
    }

    if json_object:
        if getattr(active_provider(), "name", "") == "local":
            # LM Studio accepts only json_schema/text; an open object schema
            # keeps JSON mode on any local OpenAI-compatible server.
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "response", "schema": {"type": "object"}}}
        else:
            kwargs["response_format"] = {"type": "json_object"}

    if temperature is not None:
        kwargs["temperature"] = temperature

    # Gated like reasoning_effort below: DeepSeek documents no `seed`
    # param, and an unrecognized field risks an outright 400.
    if seed is not None and active_provider().supports_seed:
        kwargs["seed"] = seed

    # ``complete()`` already resolves this via ``_resolved_reasoning_effort``
    # before calling down here; re-resolving defensively means a lower-level
    # call site that forgets to pre-resolve still gets the documented "low"
    # default instead of silently sending no reasoning_effort at all.
    #
    # Gated on the active provider (see Provider.supports_reasoning_effort):
    # a reasoning-shaped extra_body field sent to an endpoint that doesn't
    # expect it risks an outright 400 rather than a benign ignore.
    #
    # Also gated per model: a model that already refused thinking once this
    # process (see _NO_THINKING_MODELS -- Gemma over the Gemini endpoint)
    # must not be sent it again on retry, or the retry 400s identically.
    if active_provider().supports_reasoning_effort and model not in _NO_THINKING_MODELS:
        reasoning = _resolved_reasoning_effort(reasoning_effort)

        kwargs["extra_body"] = {
            "reasoning_effort": reasoning
        }

    _throttle_acquire()

    response = client_obj.chat.completions.create(
        **kwargs
    )

    # Providers whose thinking mode is on by default (DeepSeek: thinking
    # enabled, default effort "high") bill hidden reasoning tokens against
    # ``max_tokens``. On a tight budget -- the verifier critics run at
    # 1600-2200 tokens -- the thinking can consume the whole cap and leave
    # the visible completion empty with ``finish_reason=length``. Rotating
    # model/key cannot help; the budget is simply misallocated. Retry the
    # same request once with thinking explicitly disabled (the provider's
    # documented off-switch) so the budget goes to visible output.
    provider = active_provider()

    if (
        provider.no_thinking_effort is not None
        and "extra_body" in kwargs
        and _response_is_empty_truncated(response)
    ):
        cfg.warn(
            f"{model} returned no visible content within {max_tokens} "
            "tokens (reasoning consumed the budget); retrying with "
            "thinking disabled"
        )

        kwargs["extra_body"] = {
            "reasoning_effort": provider.no_thinking_effort
        }

        _throttle_acquire()

        response = client_obj.chat.completions.create(
            **kwargs
        )

    return response


def _completion_with_transient_retry(
    client_obj: Any,
    model: str,
    prompt: str,
    max_tokens: int,
    image_base64: str | None = None,
    json_object: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
    reasoning_effort: str | None = None,
):
    """Call :func:`_completion`, retrying the same key/model in place on a
    transient-overload error (see :func:`is_transient_unavailable`) before
    letting it propagate to :func:`complete`'s rotation loop.

    A genuine 429 -- or a 402 out-of-funds rejection -- is not retried
    here at all -- it propagates immediately so the caller rotates to the
    next key, since this key's quota really is spent (or its account
    really is broke) for this model right now.

    A 400 "Thinking level is not supported for this model" is downgraded
    in place instead: the model joins ``_NO_THINKING_MODELS`` and the same
    request is retried once without ``reasoning_effort`` (see
    :func:`is_thinking_unsupported`). Re-hitting the identical rejected
    payload on every key, or raising once per section for the rest of the
    run, would both be pure waste -- no key can make a non-reasoning model
    accept a thinking budget.
    """
    import time as _time

    attempt = 0

    while True:
        try:
            return _completion(
                client_obj,
                model,
                prompt,
                max_tokens,
                image_base64=image_base64,
                json_object=json_object,
                temperature=temperature,
                seed=seed,
                reasoning_effort=reasoning_effort,
            )
        except Exception as error:
            if is_thinking_unsupported(error) and model not in _NO_THINKING_MODELS:
                _NO_THINKING_MODELS.add(model)
                cfg.warn(
                    f"{model} does not support thinking level; "
                    "retrying without reasoning_effort"
                )
                continue
            if attempt >= _TRANSIENT_RETRIES or not is_transient_unavailable(error):
                raise

            attempt += 1

            _time.sleep(_TRANSIENT_RETRY_DELAY_SECONDS * attempt)


# Process-level state.
#
# These sets deliberately survive across sections during one build so that
# a quota-exhausted key/model pair isn't repeatedly hammered by later scenes.
#
# _EXHAUSTED_QUOTA maps pair -> the time.monotonic() it was marked, not a
# bare set, because it must expire. Real production incident this fixes: a
# multi-hour build (many scenes x many concurrent verifier workers) rate-
# limited its way through every configured model/key combination -- each
# 429 is individually transient (a rolling per-minute/per-day window that
# genuinely recovers), but with no expiry those entries just accumulated
# until the combination space was empty and every call failed immediately
# with "no usable model/key combination remains", turning a temporary quota
# bump into a permanent, build-ending outage that repeated identically on
# every rerun. `P2R_MODEL_COOLDOWN_SECONDS` (already a name in .env.example,
# previously unread by any code) controls the window. `_DEAD_KEYS` and
# `_UNSUPPORTED_MODELS` are deliberately NOT given the same treatment: an
# auth failure (401, wrong/revoked key) and a not-found model (404,
# deprecated/misspelled) do not become valid again by waiting.
_EXHAUSTED_QUOTA: dict[tuple[str, str], float] = {}

#: On-disk companion to ``_EXHAUSTED_QUOTA``: "model|keyhash" -> absolute
#: deadline. Each lesson builds in a fresh process, so without this every
#: lesson re-proves the whole ring is spent -- measured ~100 pairs at ~10s
#: each, about seventeen minutes per lesson, for facts the previous lesson
#: had already established. Loaded once, written best-effort.
_QUOTA_STATE: dict[str, float] = {}
_QUOTA_STATE_LOADED = False
_UNSUPPORTED_MODELS: set[str] = set()


#: Cap for a server-provided retry delay. It is a *cooldown marker* for the
#: (model, key) pair, never a sleep -- nothing in this module sleeps for the
#: hinted duration -- so the cap only decides how often a spent pair is
#: re-tried. Raised from 300s because the hint is sometimes a whole day:
#: free-tier keys answer with "Please retry in 16h22m16s", and clamping that
#: to five minutes meant re-sweeping every key of every model ~200 times
#: before the quota actually returned. Honouring the server's own number is
#: both cheaper and more accurate.
_MAX_SERVER_RETRY_DELAY_SECONDS = 86400.0

#: "Please retry in 14.76s" and "Please retry in 16h22m16.768786086s". The
#: second shape is what a free-tier daily quota returns, and the old
#: seconds-only pattern did not match it at all -- so a 16-hour reset fell
#: through to the short generic cooldown and the exhausted pair was retried
#: almost immediately, for hours.
_RETRY_IN_RE = re.compile(
    r"retry in\s*"
    r"(?:(\d+)\s*h(?:ours?)?\s*)?"
    r"(?:(\d+)\s*m(?:in(?:utes?)?)?\s*)?"
    r"(\d+(?:\.\d+)?)\s*s",
    re.IGNORECASE,
)


def _retry_in_seconds(match: "re.Match[str]") -> float | None:
    """Seconds from a compound ``16h22m16.7s`` match, or None."""

    try:
        hours = float(match.group(1) or 0.0)
        minutes = float(match.group(2) or 0.0)
        seconds = float(match.group(3))
    except (TypeError, ValueError):
        return None

    return hours * 3600.0 + minutes * 60.0 + seconds

_RETRY_DELAY_FIELD_RE = re.compile(
    r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s?"', re.IGNORECASE
)


def _retry_delay_hint_seconds(error: BaseException) -> float | None:
    """Seconds the server asked us to wait, or None.

    Matches ``"Please retry in 14.76s"``, the compound
    ``"Please retry in 16h22m16.768786086s"`` a free-tier daily quota returns,
    and ``"retryDelay": "15s"`` in 429 bodies. Pure -- safe to call on any
    error.
    """
    text = str(error)

    match = _RETRY_IN_RE.search(text)
    if match:
        seconds = _retry_in_seconds(match)
        if seconds is not None:
            return min(
                max(seconds, 0.0), _MAX_SERVER_RETRY_DELAY_SECONDS,
            )

    match = _RETRY_DELAY_FIELD_RE.search(text)
    if match:
        try:
            return min(
                max(float(match.group(1)), 0.0),
                _MAX_SERVER_RETRY_DELAY_SECONDS,
            )
        except ValueError:
            pass

    return None

#: Models that rejected `reasoning_effort` with 400 "Thinking level is not
#: supported for this model" (confirmed live 2026-09-24: Gemma models over
#: the Gemini OpenAI-compatible endpoint). Downgraded to no-`reasoning_effort`
#: for the rest of this process -- like ``_UNSUPPORTED_MODELS``, the
#: limitation is per model and never recovers by waiting or key rotation.
_NO_THINKING_MODELS: set[str] = set()

#: A key that 401s is dead for every model, not just the one it was tried
#: on -- unlike a quota exhaustion, which is per (model, key). Tracked
#: separately from ``_EXHAUSTED_QUOTA`` so one bad key can be skipped across
#: the whole model chain in a single ``continue`` instead of accumulating
#: one _EXHAUSTED_QUOTA entry per model before it's finally avoided.
_DEAD_KEYS: set[str] = set()

#: On-disk companion to ``_DEAD_KEYS``: hashes of keys this machine has
#: already proven dead (401/403). Raw keys are never written -- only their
#: truncated SHA-256, the same rule the quota record follows. Without this,
#: every fresh build re-probes every revoked key in the ring: the measured
#: ``.env`` on this machine has ~18 keys that answer 401, and a build that
#: touches 4 verifiers pays that sweep several times. ``_DEAD_KEY_TTL_DAYS``
#: keeps the record self-healing if a key is reissued on the same value.
_DEAD_KEY_TOKENS: set[str] = set()
_DEAD_KEY_DEADLINES: dict[str, float] = {}

#: Marker that separates dead-key entries from (model, key) quota entries in
#: the shared on-disk state file.
_DEAD_TOKEN_PREFIX = "!dead|"

_DEFAULT_DEAD_KEY_TTL_DAYS = 7.0


def _dead_key_ttl_seconds() -> float:
    raw = os.environ.get("P2R_DEAD_KEY_TTL_DAYS", "").strip()

    if not raw:
        return _DEFAULT_DEAD_KEY_TTL_DAYS * 86400.0

    try:
        return max(0.0, float(raw)) * 86400.0
    except ValueError:
        return _DEFAULT_DEAD_KEY_TTL_DAYS * 86400.0


def _key_token(key: str) -> str:
    """Stable, non-reversible key identifier (never store the raw key)."""

    import hashlib

    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]


def _is_dead_key(key: str) -> bool:
    """Whether ``key`` is known dead in this process or a previous one."""

    if key in _DEAD_KEYS:
        return True

    if not _DEAD_KEY_TOKENS:
        _load_quota_state()

    return _key_token(key) in _DEAD_KEY_TOKENS


def _note_dead_key(key: str) -> None:
    """Remember a 401/403 key for this process and the machine.

    A revoked key does not recover by waiting, so persistence is the whole
    point: the next build must not spend a round trip re-discovering it.
    """

    _DEAD_KEYS.add(key)

    if not _quota_state_enabled():
        return

    try:
        import time as _time

        _load_quota_state()
        token = _key_token(key)

        if token in _DEAD_KEY_TOKENS:
            return

        _DEAD_KEY_TOKENS.add(token)
        _DEAD_KEY_DEADLINES[token] = _time.time() + _dead_key_ttl_seconds()
        _persist_quota_state()
    except Exception:
        pass

#: Model-level quota circuit breaker: model -> mark time, same backdated-
#: expiry semantics as ``_EXHAUSTED_QUOTA``. Tripped when ONE pass just
#: proved a whole key ring rate-limits on this model (every 429 in the
#: sweep answered with "retry in Ns"). Gemini's per-model buckets refill
#: together, so the other keys' 429s are prepaid confirmation the bucket
#: is full -- the next call would only reproduce the sweep. While a model
#: is breakered, passes skip it outright (like ``_UNSUPPORTED_MODELS``,
#: but it recovers) and rotate straight to the cheaper fallback. Without
#: this, every sequential caller re-sweeps all keys on every hot minute
#: (observed live: blender-builder burning 25 keys x 10s per asset
#: through a storm that a 60s model-level skip turns into zero requests
#: and one guaranteed-usable fallback).
_MODEL_QUOTA_BREAKER: dict[str, float] = {}

#: Every model fallback this process performed (Phase 17 telemetry). A
#: fallback is never silent: each NOT_FOUND skip and each rate-limit-driven
#: model switch appends one record here, and the harness's metrics/journal
#: layers read them. Records are small, JSON-native, and append-only.
_FALLBACK_RECORDS: list[dict[str, str]] = []

_DEFAULT_MODEL_COOLDOWN_SECONDS = 60.0


def _quota_cooldown_seconds() -> float:
    raw = os.environ.get("P2R_MODEL_COOLDOWN_SECONDS", "").strip()

    if not raw:
        return _DEFAULT_MODEL_COOLDOWN_SECONDS

    try:
        return max(0.0, float(raw))
    except ValueError:
        return _DEFAULT_MODEL_COOLDOWN_SECONDS


def _pair_token(pair: tuple[str, str]) -> str:
    """A stable, non-reversible token for a (model, key) pair.

    Raw keys are never written to disk; the token is enough to recognise a
    pair this machine has already found exhausted.
    """

    import hashlib

    model, key = pair
    digest = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()[:16]
    return f"{model}|{digest}"


def _quota_state_enabled() -> bool:
    """Whether the cross-process quota record is in use.

    Opt-in, via ``P2R_QUOTA_STATE``. The queue runner sets it so one lesson
    does not repeat the previous lesson's whole key sweep; everything else --
    tests, library use, a one-off CLI run -- keeps the purely in-process
    behaviour it had before. It also has to be opt-in for correctness: the
    record is keyed on wall time while the in-process map uses the monotonic
    clock, so a caller substituting a fake clock needs the two not to mix.
    """

    return bool(os.environ.get("P2R_QUOTA_STATE", "").strip())


def _quota_state_path() -> "Path":
    from pathlib import Path

    return Path(os.environ.get("P2R_QUOTA_STATE", "").strip())


def _load_quota_state() -> None:
    """Read pairs this machine already knows are spent, once per process.

    Each lesson builds in a fresh process, so without this every lesson
    re-discovers the whole ring from scratch: measured on 2026-10-05, ~100
    pairs at ~10s each -- about seventeen minutes per lesson spent proving
    what the previous lesson had already proved. Over the 41 lessons still
    queued that is most of a working day.
    """

    global _QUOTA_STATE_LOADED

    if _QUOTA_STATE_LOADED or not _quota_state_enabled():
        return

    _QUOTA_STATE_LOADED = True

    try:
        import json
        import time as _time

        raw = _quota_state_path().read_text(encoding="utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            return
        now = _time.time()
        stale = False
        for token, until in data.items():
            try:
                deadline = float(until)
            except (TypeError, ValueError):
                stale = True
                continue

            if token.startswith(_DEAD_TOKEN_PREFIX):
                key_token = token[len(_DEAD_TOKEN_PREFIX):]
                if deadline > now:
                    _DEAD_KEY_TOKENS.add(key_token)
                    _DEAD_KEY_DEADLINES[key_token] = deadline
                else:
                    stale = True
                continue

            if deadline > now:
                _QUOTA_STATE[str(token)] = deadline
            else:
                stale = True

        # Expired entries are dropped from the file as well as ignored, so it
        # does not accumulate one line per key per model forever.
        if stale:
            _persist_quota_state()
    except Exception:
        pass


def _persist_quota_state() -> None:
    """Best-effort atomic write; telemetry must never break a build."""

    if not _quota_state_enabled():
        return

    # Never rewrite the file from a partially loaded view: an unrelated
    # quota write must not drop dead-key entries this process has not read.
    _load_quota_state()

    try:
        import json
        import time as _time

        now = _time.time()
        fresh = {
            token: deadline
            for token, deadline in _QUOTA_STATE.items()
            if deadline > now
        }
        # Dead keys are facts about revoked credentials, not quota windows;
        # they carry their own (longer) expiry and must survive a persist
        # triggered by an unrelated quota entry.
        for token, deadline in _DEAD_KEY_DEADLINES.items():
            if deadline > now:
                fresh[_DEAD_TOKEN_PREFIX + token] = deadline
        path = _quota_state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(fresh), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        pass


def _note_pair_cooldown(pair: tuple[str, str], seconds: float) -> None:
    """Record that ``pair`` is spent for ``seconds``, in memory and on disk."""

    import time as _time

    _EXHAUSTED_QUOTA[pair] = (
        _time.monotonic() + seconds - _quota_cooldown_seconds()
    )

    if not _quota_state_enabled():
        return

    _load_quota_state()
    _QUOTA_STATE[_pair_token(pair)] = _time.time() + seconds
    _persist_quota_state()


def _quota_exhausted(pair: tuple[str, str]) -> bool:
    """Whether ``pair`` is still within its rate-limit cooldown window.

    A pair past its cooldown is treated as available again -- the same
    quota window that caused the 429 has almost certainly rolled over by
    then -- and is dropped from the map so it doesn't need re-checking
    (and so the map doesn't grow unbounded across a very long build).

    The window is also consulted from a small on-disk record, because the
    per-process map made every new lesson repeat the whole sweep.
    """

    import time as _time

    marked_at = _EXHAUSTED_QUOTA.get(pair)

    if marked_at is not None:
        if _time.monotonic() - marked_at < _quota_cooldown_seconds():
            return True
        _EXHAUSTED_QUOTA.pop(pair, None)

    _load_quota_state()

    if not _quota_state_enabled():
        return False

    token = _pair_token(pair)
    deadline = _QUOTA_STATE.get(token)

    if deadline is None:
        return False

    if deadline > _time.time():
        return True

    # Expired: drop it so the file does not accumulate stale entries.
    _QUOTA_STATE.pop(token, None)
    _persist_quota_state()

    return False


def _model_breaker_cooling(model: str) -> bool:
    """Whether ``model`` is inside its breaker cooldown (and self-cleans)."""

    marked_at = _MODEL_QUOTA_BREAKER.get(model)

    if marked_at is None:
        return False

    import time as _time

    if _time.monotonic() - marked_at < _quota_cooldown_seconds():
        return True

    _MODEL_QUOTA_BREAKER.pop(model, None)

    return False


#: Bound on how long one complete() call waits, in total, for
#: rate-limited (model, key) pairs to leave their cooldown window before
#: giving up. Without this, a call that 429s its way through every
#: configured combination fails immediately even though each 429 is a
#: rolling per-minute window that genuinely recovers ~60s later --
#: exactly the "all 23 keys rate-limited on the last model" outage.
#: Waiting is strictly better than dying here: the alternative is the
#: user re-running the same command a minute later by hand. Set
#: P2R_QUOTA_WAIT_SECONDS=0 to restore the old fail-fast behavior
#: (useful for tests and for surfacing a truly dead daily quota fast).
_DEFAULT_QUOTA_WAIT_SECONDS = 60.0


def _quota_wait_budget_seconds() -> float:
    raw = os.environ.get("P2R_QUOTA_WAIT_SECONDS", "").strip()

    if not raw:
        return _DEFAULT_QUOTA_WAIT_SECONDS

    try:
        return max(0.0, float(raw))
    except ValueError:
        cfg.warn(
            f"invalid P2R_QUOTA_WAIT_SECONDS={raw!r}; ignoring"
        )
        return _DEFAULT_QUOTA_WAIT_SECONDS


def _earliest_quota_retry_in_seconds() -> float:
    """Seconds until the first exhausted pair -- or breakered model --
    leaves its cooldown window.

    Returns 0.0 when nothing is cooling down (stale map entries whose
    windows already passed -- _quota_exhausted() drops those lazily on
    its next check).
    """
    import time as _time

    now = _time.monotonic()
    cooldown = _quota_cooldown_seconds()
    remaining = [
        (marked_at + cooldown) - now
        for marked_at in _EXHAUSTED_QUOTA.values()
    ]
    remaining += [
        (marked_at + cooldown) - now
        for marked_at in _MODEL_QUOTA_BREAKER.values()
    ]
    remaining = [wait for wait in remaining if wait > 0]

    return min(remaining) if remaining else 0.0


# ------------------------------------------------- adaptive request pacing
#
# Every LLM call in this process -- scene jobs, verifiers, Blender planner,
# all of them -- funnels through ``_completion``. Eight parallel workers
# each discovering the same per-minute bucket independently is what turns
# one hot minute into a self-perpetuating 429 storm: each worker's 1s probe
# re-trips the bucket for everyone else. This process-wide token bucket
# caps the *aggregate* request rate instead, AIMD-style: generous at
# first (a full burst covers test suites and quiet builds without ever
# sleeping), halved on every 429 down to a floor that keeps probing
# recovery without contributing to the storm, and additively restored on
# sustained success. Thread-safe: harness workers share it via a lock.
#
# Escape hatch: P2R_LLM_THROTTLE=0 disables pacing entirely.

_THROTTLE_LOCK = threading.Lock()
_THROTTLE_RATE: float | None = None  # tokens/sec; None until first acquire
_THROTTLE_TOKENS = 0.0
_THROTTLE_UPDATED: float | None = None
_THROTTLE_OK_STREAK = 0

_DEFAULT_THROTTLE_START_RPS = 8.0
_DEFAULT_THROTTLE_MAX_RPS = 16.0
_DEFAULT_THROTTLE_FLOOR_RPS = 0.1
_DEFAULT_THROTTLE_BURST = 32.0
_THROTTLE_RECOVER_EVERY = 25  # consecutive OKs per +1 rps
_THROTTLE_MAX_WAIT_SECONDS = 60.0


def _throttle_enabled() -> bool:
    return (
        os.environ.get("P2R_LLM_THROTTLE", "1").strip().lower()
        not in ("0", "false", "no", "off")
    )


def _throttle_float(name: str, default: float) -> float:
    try:
        return max(
            0.0, float(os.environ.get(name, "").strip() or default)
        )
    except ValueError:
        return default


def _throttle_acquire() -> None:
    """Block until this process may fire one LLM request. Never raises."""
    if not _throttle_enabled():
        return

    global _THROTTLE_RATE, _THROTTLE_TOKENS, _THROTTLE_UPDATED

    import time as _time

    floor = _throttle_float("P2R_LLM_RPS_FLOOR", _DEFAULT_THROTTLE_FLOOR_RPS)
    burst = max(1.0, _throttle_float("P2R_LLM_RPS_BURST",
                                     _DEFAULT_THROTTLE_BURST))

    while True:
        with _THROTTLE_LOCK:
            now = _time.monotonic()
            if _THROTTLE_RATE is None:
                _THROTTLE_RATE = _throttle_float(
                    "P2R_LLM_RPS_START", _DEFAULT_THROTTLE_START_RPS
                )
                _THROTTLE_TOKENS = burst
                _THROTTLE_UPDATED = now
            rate = _THROTTLE_RATE if _THROTTLE_RATE > 0 else floor
            rate = max(rate, floor, 1e-3)
            elapsed = max(0.0, now - (_THROTTLE_UPDATED or now))
            _THROTTLE_TOKENS = min(burst, _THROTTLE_TOKENS + elapsed * rate)
            _THROTTLE_UPDATED = now
            if _THROTTLE_TOKENS >= 1.0:
                _THROTTLE_TOKENS -= 1.0
                return
            wait = min((1.0 - _THROTTLE_TOKENS) / rate,
                       _THROTTLE_MAX_WAIT_SECONDS)
        if wait <= 0:
            continue
        _time.sleep(wait)


def _throttle_on_429() -> None:
    """A 429 just proved the aggregate rate too high: halve it, hard stop."""
    global _THROTTLE_RATE, _THROTTLE_TOKENS, _THROTTLE_OK_STREAK

    if not _throttle_enabled():
        return

    with _THROTTLE_LOCK:
        if _THROTTLE_RATE is None:
            _THROTTLE_RATE = _throttle_float(
                "P2R_LLM_RPS_START", _DEFAULT_THROTTLE_START_RPS
            )
        floor = _throttle_float("P2R_LLM_RPS_FLOOR",
                                _DEFAULT_THROTTLE_FLOOR_RPS)
        _THROTTLE_RATE = max(floor, _THROTTLE_RATE / 2.0)
        _THROTTLE_TOKENS = 0.0
        _THROTTLE_OK_STREAK = 0


def _throttle_on_success() -> None:
    """Sustained success re-opens the tap, additively up to the ceiling."""
    global _THROTTLE_RATE, _THROTTLE_OK_STREAK

    if not _throttle_enabled():
        return

    with _THROTTLE_LOCK:
        if _THROTTLE_RATE is None:
            return
        _THROTTLE_OK_STREAK += 1
        if _THROTTLE_OK_STREAK >= _THROTTLE_RECOVER_EVERY:
            _THROTTLE_OK_STREAK = 0
            ceiling = _throttle_float("P2R_LLM_RPS_MAX",
                                      _DEFAULT_THROTTLE_MAX_RPS)
            _THROTTLE_RATE = min(ceiling, _THROTTLE_RATE + 1.0)


def _throttle_reset() -> None:
    """Restore pacing to first-use state (tests, long-lived processes)."""
    global _THROTTLE_RATE, _THROTTLE_TOKENS, _THROTTLE_UPDATED
    global _THROTTLE_OK_STREAK

    with _THROTTLE_LOCK:
        _THROTTLE_RATE = None
        _THROTTLE_TOKENS = 0.0
        _THROTTLE_UPDATED = None
        _THROTTLE_OK_STREAK = 0


def _quota_failure_is_waitable(error: RuntimeError) -> bool:
    """Whether a single-pass exhaustion is worth waiting out.

    Only true when the failure was quota, not death: a genuine 429 (or
    watchdog timeout, which rotates like one) with the pair still in
    cooldown, or an entry-filtered pass ("no usable combination") while
    some live key is merely cooling down. Dead keys (401/403) and
    NOT_FOUND models never become valid by waiting, so those re-raise
    immediately -- waiting on them would burn the whole budget and fail
    anyway.
    """
    text = str(error)

    if "all configured model/key combinations were exhausted" in text:
        cause = error.__cause__
        return cause is not None and is_rate_limited(cause)

    if "no usable model/key combination" in text:
        if not _EXHAUSTED_QUOTA and not _MODEL_QUOTA_BREAKER:
            return False

        try:
            live = [
                key
                for key in keys()
                if not _is_dead_key(key)
            ]
        except SystemExit:
            return False

        return bool(live)

    return False


def _record_fallback(
    *,
    label: str,
    model: str,
    reason: str,
    next_model: str | None = None,
) -> None:
    import time as _time

    _FALLBACK_RECORDS.append(
        {
            "timestamp": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
            "label": str(label),
            "model": str(model),
            "reason": str(reason),
            "next_model": str(next_model or ""),
        }
    )


def fallback_records() -> list[dict[str, str]]:
    """A copy of every fallback recorded since process start / reset."""

    return list(_FALLBACK_RECORDS)


def clear_fallback_records() -> None:
    _FALLBACK_RECORDS.clear()


def _is_watchdog_timeout(error: BaseException) -> bool:
    """Whether ``error`` is the wall-clock watchdog giving up (not a 429).

    A watchdog timeout means this (model, key) hung past its deadline --
    nothing about quota. It rotates like a rate-limit (back the pair off,
    try elsewhere), but it must be reported honestly and counted: several
    in a row on the SAME model means the model/prompt is the problem, not
    the keys.
    """
    return (
        type(error).__name__ == "TimeoutError"
        and "hard deadline" in str(error)
    )


#: Consecutive watchdog timeouts per model in this process. When it hits
#: ``_timeouts_before_model_switch()``, the model is skipped without
#: burning the remaining keys against the same hung endpoint.
_CONSECUTIVE_TIMEOUTS: dict[str, int] = {}

_DEFAULT_TIMEOUTS_BEFORE_MODEL_SWITCH = 3


def _timeouts_before_model_switch() -> int:
    raw = os.environ.get(
        "P2R_LLM_TIMEOUTS_BEFORE_MODEL_SWITCH", "").strip()
    if not raw:
        return _DEFAULT_TIMEOUTS_BEFORE_MODEL_SWITCH
    try:
        return max(1, int(raw))
    except ValueError:
        return _DEFAULT_TIMEOUTS_BEFORE_MODEL_SWITCH


def reset_rotation_state() -> None:
    """Reset model/key exhaustion.

    Useful for tests, interactive sessions, and long-running processes.

    The on-disk quota record is forgotten too. Without that, a reset is
    undone by the next ``_quota_exhausted`` call re-reading the file, and one
    test's learned pairs leak into the next -- which is exactly how a test
    expecting an "exhausted" error started seeing "no usable model/key
    combination remains" instead.
    """
    global _QUOTA_STATE_LOADED

    _EXHAUSTED_QUOTA.clear()
    _UNSUPPORTED_MODELS.clear()
    _NO_THINKING_MODELS.clear()
    _DEAD_KEYS.clear()
    _DEAD_KEY_TOKENS.clear()
    _DEAD_KEY_DEADLINES.clear()
    _MODEL_QUOTA_BREAKER.clear()
    _FALLBACK_RECORDS.clear()
    _CONSECUTIVE_TIMEOUTS.clear()

    _QUOTA_STATE.clear()
    _QUOTA_STATE_LOADED = False
    if _quota_state_enabled():
        try:
            _quota_state_path().unlink(missing_ok=True)
        except Exception:
            pass

    _throttle_reset()



# --------------------------------------------------------------- accounting --
#
# Token usage was invisible: the logs recorded how many calls each stage made,
# but never what they cost, so "why is this burning tokens" had no answer beyond
# counting lines. Every successful response now appends one JSON line to
# ``<project>/_studio/tokens.jsonl`` (falling back to the cwd), and
# ``tools/token_report.py`` aggregates it per stage and per image-bearing call.
#
# Prompt tokens are the number that matters here: the scene prompt carries the
# whole storyboard and style guide, and the verifiers send preview frames, so a
# call count alone understates the burn by more than an order of magnitude.

def _record_tokens(label: str, response) -> None:
    """Append one usage record. Never raises -- accounting must not break a build."""

    try:
        import json
        import os
        import time
        from pathlib import Path as _Path

        usage = getattr(response, "usage", None)
        if usage is None:
            return

        def _value(name):
            raw = getattr(usage, name, None)
            if raw is None and isinstance(usage, dict):
                raw = usage.get(name)
            try:
                return int(raw)
            except (TypeError, ValueError):
                return 0

        prompt_tokens = _value("prompt_tokens")
        completion_tokens = _value("completion_tokens")

        if not prompt_tokens and not completion_tokens:
            return

        project = os.environ.get("P2R_PROJECT_DIR", "").strip()
        base = _Path(project) if project else _Path.cwd()
        target = base / "_studio" / "tokens.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)

        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "t": round(time.time(), 1),
                "label": label,
                "in": prompt_tokens,
                "out": completion_tokens,
            }) + "\n")
    except Exception:
        return


def _complete_single_pass(
    prompt: str,
    *,
    max_tokens: int,
    model_env: str = "P2R_SCENE_MODEL",
    default_model: str = "gemini-3.7-flash",
    label: str = "request",
    image_base64: str | None = None,
    json_object: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
    reasoning_effort: str | None = None,
    require_complete: bool = False,
    timeout_seconds: float | None = None,
) -> str:
    """One pass over the model/key rotation. Internal: call complete().

    Perform one completion using deterministic model/key rotation.

    ``temperature``/``seed`` resolve through ``P2R_LLM_TEMPERATURE``/
    ``P2R_LLM_SEED`` when not passed explicitly (see
    :func:`_resolved_temperature`/:func:`_resolved_seed`) and stay fixed
    across every model/key rotation attempt within this one call, so a
    retry after a quota/rate-limit switch doesn't silently change the
    request's determinism intent.

    ``require_complete`` rejects a response the provider cut off at
    ``max_tokens`` (``finish_reason == "length"``). Callers that generate
    source code must set it: a half-written module is worse than no
    module, because it can still parse and pass structural validation
    while silently dropping most of the scene. Callers that parse JSON
    have their own salvage paths and leave it off.

    ``timeout_seconds`` overrides the provider default (see
    :func:`client`) for this call only. Pass a short value for a caller
    whose result is optional -- a safe fallback exists regardless of
    outcome -- so a slow/degraded key rotates away quickly instead of
    blocking for the full default (300s, retried in place up to twice per
    key) before the next of possibly many configured keys is even tried.
    """

    configured_keys = keys()

    models = model_chain(
        model_env,
        default_model,
    )

    resolved_temperature = _resolved_temperature(temperature)
    resolved_seed = _resolved_seed(seed)
    resolved_reasoning_effort = _resolved_reasoning_effort(reasoning_effort)

    last_error: BaseException | None = None

    for model_index, model in enumerate(models):

        if model in _UNSUPPORTED_MODELS:
            continue

        # Breakered: this model's whole key ring just 429'd. Skip the
        # sweep entirely until Gemini's bucket refills.
        if _model_breaker_cooling(model):
            continue

        available_keys = [
            key
            for key in configured_keys
            if not _is_dead_key(key)
            and not _quota_exhausted((model, key))
        ]

        if not available_keys:
            continue

        for key_index, key in enumerate(
            configured_keys
        ):
            if _is_dead_key(key):
                continue

            pair = (
                model,
                key,
            )

            if _quota_exhausted(pair):
                continue

            cfg.say(
                f"{label}: trying {model} "
                f"(model {model_index + 1}/"
                f"{len(models)}, "
                f"key {key_index + 1}/"
                f"{len(configured_keys)})"
            )

            try:
                # Wall-clock watchdog OUTSIDE the socket timeout: a wedged
                # connection can block past it forever, so the deadline --
                # socket timeout for this call plus slack -- is what
                # guarantees rotation instead of a dead run.
                attempt_timeout = (
                    timeout_seconds
                    if timeout_seconds is not None
                    else _resolved_timeout_seconds()
                )
                response = _call_with_deadline(
                    lambda: _completion_with_transient_retry(
                        client(key, timeout_seconds=timeout_seconds),
                        model,
                        prompt,
                        max_tokens,
                        image_base64=image_base64,
                        json_object=json_object,
                        temperature=resolved_temperature,
                        seed=resolved_seed,
                        reasoning_effort=resolved_reasoning_effort,
                    ),
                    attempt_timeout + _deadline_slack_seconds(),
                    label=label,
                    model=model,
                )
                _throttle_on_success()

            except Exception as error:
                last_error = error

                # ---------------------------------------------------------
                # Unsupported model
                # ---------------------------------------------------------
                if is_not_found(error):
                    _UNSUPPORTED_MODELS.add(model)

                    _record_fallback(
                        label=label,
                        model=model,
                        reason="not_found",
                        next_model=next(
                            (
                                candidate
                                for candidate in models[model_index + 1:]
                                if candidate not in _UNSUPPORTED_MODELS
                            ),
                            None,
                        ),
                    )

                    cfg.warn(
                        f"{label}: model {model} is "
                        "NOT_FOUND or unsupported; "
                        "skipping permanently"
                    )

                    break

                # ---------------------------------------------------------
                # Dead/invalid key (401) / denied project (403) -- bad for
                # every model, not just this one, so skip it everywhere for
                # the rest of this process rather than re-raising and
                # re-hitting it on the very next call.
                # ---------------------------------------------------------
                if is_auth_failed(error) or is_permission_denied(error):
                    _note_dead_key(key)

                    remaining = sum(
                        1
                        for candidate in configured_keys
                        if not _is_dead_key(candidate)
                    )

                    _record_fallback(
                        label=label,
                        model=model,
                        reason="auth_failed",
                        next_model=model if remaining else None,
                    )

                    if remaining:
                        cfg.warn(
                            f"{label}: key "
                            f"{key_index + 1}/"
                            f"{len(configured_keys)} "
                            "rejected (auth/permission denied); skipping "
                            "it for the rest of this run"
                        )
                    else:
                        cfg.warn(
                            f"{label}: all "
                            f"{len(configured_keys)} "
                            "configured key(s) are dead "
                            "(auth failed)"
                        )

                    continue

                # ---------------------------------------------------------
                # Quota/rate limit (or watchdog timeout: hung, not spent)
                # ---------------------------------------------------------
                if is_rate_limited(error):
                    import time as _time

                    # The server often tells us exactly how long its
                    # bucket needs ("Please retry in 14.76s", or a whole
                    # "16h22m16s" for a spent free-tier day): encode that
                    # as the mark time so the standard window math expires
                    # exactly when the server says -- sooner than the blind
                    # default when the bucket recovers fast, later when it
                    # asks us to back off. Recorded on disk as well, so the
                    # next lesson's fresh process does not re-prove it.
                    hint = _retry_delay_hint_seconds(error)
                    if hint is not None:
                        _note_pair_cooldown(pair, hint)
                    else:
                        _note_pair_cooldown(
                            pair, _quota_cooldown_seconds()
                        )
                    _throttle_on_429()

                    watchdog = _is_watchdog_timeout(error)
                    if watchdog:
                        consecutive = (
                            _CONSECUTIVE_TIMEOUTS.get(model, 0) + 1
                        )
                        _CONSECUTIVE_TIMEOUTS[model] = consecutive
                    else:
                        # The endpoint answered (even with 429): the
                        # connection works, so a timeout streak ends here.
                        _CONSECUTIVE_TIMEOUTS[model] = 0
                        consecutive = 0

                    # Repeated watchdog timeouts on the SAME model indict
                    # the model/prompt, not the keys -- skip the rest of
                    # this model's keys instead of burning ~6 min each.
                    jump_model = (
                        watchdog
                        and consecutive >= _timeouts_before_model_switch()
                    )

                    remaining = sum(
                        1
                        for candidate in configured_keys
                        if not _is_dead_key(candidate)
                        and not _quota_exhausted((model, candidate))
                    )

                    if remaining and not jump_model:
                        if watchdog:
                            cfg.warn(
                                f"{label}: key "
                                f"{key_index + 1}/"
                                f"{len(configured_keys)} "
                                f"timed out on {model} "
                                f"({consecutive}x); "
                                "trying next key"
                            )
                        else:
                            cfg.warn(
                                f"{label}: key "
                                f"{key_index + 1}/"
                                f"{len(configured_keys)} "
                                f"rate-limited on {model}; "
                                "trying next key"
                            )
                    else:
                        # Whole key ring exhausted on this model. If the
                        # sweep was genuine rate limits (not hung
                        # sockets), open the model-level breaker: every
                        # key just confirmed the same per-model bucket is
                        # full, so no later call re-sweeps it until the
                        # window (or the server's own hint) recovers.
                        if not watchdog:
                            import time as _time

                            if hint is not None:
                                _MODEL_QUOTA_BREAKER[model] = (
                                    _time.monotonic()
                                    + hint
                                    - _quota_cooldown_seconds()
                                )
                            else:
                                _MODEL_QUOTA_BREAKER[model] = (
                                    _time.monotonic()
                                )

                        next_model = next(
                            (
                                candidate
                                for candidate in models[
                                    model_index + 1:
                                ]
                                if candidate
                                not in _UNSUPPORTED_MODELS
                            ),
                            None,
                        )

                        if next_model:
                            _record_fallback(
                                label=label,
                                model=model,
                                reason=("watchdog_timeout"
                                        if watchdog
                                        else "rate_limited"),
                                next_model=next_model,
                            )

                            if watchdog:
                                cfg.warn(
                                    f"{label}: {model} timed out "
                                    f"{consecutive}x in a row; switching "
                                    f"to {next_model} without burning the "
                                    f"remaining keys"
                                )
                            else:
                                cfg.warn(
                                    f"{label}: all "
                                    f"{len(configured_keys)} "
                                    f"key(s) rate-limited "
                                    f"on {model}; cooling "
                                    f"the model itself and "
                                    f"switching "
                                    f"to {next_model}"
                                )

                        # A model jump must break the inner key loop so
                        # the outer loop actually advances: `continue`
                        # would stay on this model and burn every
                        # remaining key first.
                        if jump_model and next_model:
                            break

                    continue

                # ---------------------------------------------------------
                # Everything else is a genuine request/programming error.
                # Do not burn backup quota trying to recover it.
                # ---------------------------------------------------------
                raise

            # -------------------------------------------------------------
            # Successful response
            # -------------------------------------------------------------
            choice = (
                response.choices[0]
                if response.choices
                else None
            )

            text = (
                choice.message.content
                if choice
                else ""
            ) or ""

            _record_tokens(label, response)

            finish_reason = str(
                (
                    choice.finish_reason
                    if choice
                    else "?"
                )
                or "?"
            )

            if not text.strip():
                if finish_reason.lower() in _TRUNCATED_FINISH_REASONS:
                    # Empty *and* cut off at the cap: the budget went to
                    # provider-side thinking (or a JSON-mode whitespace
                    # loop) and no answer was ever emitted. Classify it as
                    # truncation -- not a fatal programming error -- so
                    # require_complete callers retry with a smaller target
                    # instead of aborting the build.
                    raise TruncatedCompletion(
                        "[prompt2render] empty completion — the model hit "
                        f"the {max_tokens}-token cap with no visible output "
                        f"(model={model}, finish_reason={finish_reason})"
                    )

                raise RuntimeError(
                    "[prompt2render] empty completion "
                    f"(model={model}, "
                    f"finish_reason={finish_reason})"
                )

            if (
                require_complete
                and finish_reason.lower() in _TRUNCATED_FINISH_REASONS
            ):
                raise TruncatedCompletion(
                    "[prompt2render] truncated completion — the model hit "
                    f"the {max_tokens}-token cap and returned "
                    f"{len(text)} chars of unfinished output "
                    f"(model={model}, finish_reason={finish_reason})"
                )

            _CONSECUTIVE_TIMEOUTS.pop(model, None)
            return text

    if last_error is not None:
        raise ProviderExhausted(
            f"{label}: all configured model/key "
            "combinations were exhausted"
        ) from last_error

    raise ProviderExhausted(
        f"{label}: no usable model/key combination "
        "remains"
    )


def complete(
    prompt: str,
    *,
    max_tokens: int,
    model_env: str = "P2R_SCENE_MODEL",
    default_model: str = "gemini-3.7-flash",
    label: str = "request",
    image_base64: str | None = None,
    json_object: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
    reasoning_effort: str | None = None,
    require_complete: bool = False,
    timeout_seconds: float | None = None,
) -> str:
    """Perform one completion, waiting out transient quota exhaustion.

    This is the entry point every caller uses. It runs
    :func:`_complete_single_pass` and, when a whole pass hits nothing
    but rate limits, sleeps until the earliest cooldown window recovers
    and retries -- bounded, in total, by ``P2R_QUOTA_WAIT_SECONDS``
    (default 60s; 0 restores fail-fast). Dead keys and unsupported
    models are never waited on: those re-raise immediately.

    All other semantics (temperature/seed resolution, ``require_complete``,
    per-call timeout) are unchanged -- they are resolved once per pass
    inside the single-pass call, exactly as before.
    """
    import time as _time

    # ----------------------------------------------------------------
    # Content-addressed cache (prompt2render.llm_cache).
    #
    # Repeated requests are free. The key covers the provider, the
    # *resolved* model chain, and every parameter that can change the
    # answer (token cap, JSON mode, temperature, seed, reasoning effort,
    # attached image), so a hit can only ever be an answer this exact
    # request already produced. Failure to build a key, read, or write is
    # a miss -- caching must never be able to fail a build.
    # ----------------------------------------------------------------
    cache_key: str | None = None

    if llm_cache.enabled():
        try:
            cache_key = llm_cache.make_key(
                provider=active_provider().name,
                model_chain=model_chain(model_env, default_model),
                model_env=model_env,
                prompt=prompt,
                max_tokens=max_tokens,
                json_object=json_object,
                temperature=temperature,
                seed=seed,
                reasoning_effort=reasoning_effort,
                image_base64=image_base64,
            )
        except (Exception, SystemExit):
            cache_key = None

        if cache_key:
            cached = llm_cache.get(cache_key)

            if cached is not None:
                cfg.say(f"{label}: cache hit -- no model call")
                return cached

    wait_budget = _quota_wait_budget_seconds()
    waited = 0.0
    wait_rounds = 0

    while True:
        try:
            text = _complete_single_pass(
                prompt,
                max_tokens=max_tokens,
                model_env=model_env,
                default_model=default_model,
                label=label,
                image_base64=image_base64,
                json_object=json_object,
                temperature=temperature,
                seed=seed,
                reasoning_effort=reasoning_effort,
                require_complete=require_complete,
                timeout_seconds=timeout_seconds,
            )

            if cache_key and isinstance(text, str) and text:
                # A cache write is an optimisation on the delivery path:
                # if it fails for any reason at all, the answer still
                # stands. Never let it turn a successful call into a
                # failed build.
                try:
                    llm_cache.put(
                        cache_key,
                        text,
                        label=label,
                        model_env=model_env,
                    )
                except (Exception, SystemExit):
                    pass

            return text
        except RuntimeError as error:
            remaining = wait_budget - waited

            if remaining <= 0 or not _quota_failure_is_waitable(error):
                raise

            # First wait is exact (the earliest real cooldown): probes and
            # tests pin it. Repeat waits back off exponentially with jitter
            # so parallel workers desynchronize instead of re-tripping the
            # same bucket in lockstep every second -- the 1s-spin that kept
            # a hot minute hot indefinitely.
            delay = _earliest_quota_retry_in_seconds()
            if wait_rounds == 0:
                sleep_for = min(max(delay, 1.0), remaining)
            else:
                extra = min(2.0 ** min(wait_rounds, 5), 30.0)
                jitter = random.uniform(0.0, min(extra, 5.0))
                sleep_for = min(max(delay, 1.0) + extra + jitter, remaining)

            cfg.say(
                f"{label}: all model/key combinations are rate-limited; "
                f"waiting {sleep_for:.0f}s for the quota window to recover "
                f"instead of failing"
            )
            _time.sleep(sleep_for)
            waited += sleep_for
            wait_rounds += 1
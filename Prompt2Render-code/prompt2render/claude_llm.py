"""Claude provider for prompt2render.llm (``P2R_LLM_PROVIDER=claude``).

The rest of the pipeline speaks the OpenAI ChatCompletions shape
(``client.chat.completions.create(...)`` -> ``choices[0].message.content``).
This adapter keeps that surface but calls Claude through the official
``anthropic`` SDK (Messages API) and translates the result back, so every
stage, verifier and repair loop works unchanged.

Translation:
  messages      text + ``image_url`` data URLs -> text + base64 image blocks;
                ``system`` role -> top-level ``system``
  max_tokens    raised to at least P2R_CLAUDE_MIN_TOKENS (16000): thinking is
                always on for current models and shares the budget, so a
                300-token cap would come back empty. Only used tokens bill.
  response_format json_* -> an instruction to answer with one JSON object
                (code fences are stripped from the reply)
  temperature / seed / extra_body -> dropped (current models reject sampling
                params); depth is ``output_config.effort`` = P2R_CLAUDE_EFFORT
Env: ANTHROPIC_API_KEY, P2R_CLAUDE_MODEL (default claude-opus-5-5),
     P2R_CLAUDE_EFFORT (default medium), P2R_CLAUDE_MIN_TOKENS.
"""
from __future__ import annotations

import os
import re
from types import SimpleNamespace

DEFAULT_MODEL = "claude-opus-5-5"
_JSON_NOTE = ("\n\nRespond with exactly one JSON object and nothing else "
              "(no prose, no code fences).")
_DATA_URL = re.compile(r"^data:(image/[\w.+-]+);base64,(.*)$", re.S)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n\s*```\s*$", re.S)


def _blocks(content) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    out = []
    for part in content or []:
        kind = part.get("type")
        if kind == "text":
            out.append({"type": "text", "text": part.get("text", "")})
        elif kind == "image_url":
            url = (part.get("image_url") or {}).get("url", "")
            m = _DATA_URL.match(url)
            if m:
                out.append({"type": "image", "source": {
                    "type": "base64", "media_type": m.group(1), "data": m.group(2)}})
            else:
                out.append({"type": "image", "source": {"type": "url", "url": url}})
    return out


def _translate(messages: list[dict], want_json: bool) -> tuple[str, list[dict]]:
    system, msgs = [], []
    for m in messages:
        role = m.get("role")
        if role in ("system", "developer"):
            c = m.get("content")
            system.append(c if isinstance(c, str) else " ".join(
                b.get("text", "") for b in _blocks(c) if b["type"] == "text"))
            continue
        msgs.append({"role": "assistant" if role == "assistant" else "user",
                     "content": _blocks(m.get("content"))})
    if want_json and msgs:
        msgs[-1]["content"].append({"type": "text", "text": _JSON_NOTE})
    return "\n\n".join(s for s in system if s), msgs


class _Completions:
    def __init__(self, sdk):
        self._sdk = sdk

    def create(self, *, model=None, messages, max_tokens=4096, response_format=None, **_ignored):
        want_json = bool(response_format) and str(
            (response_format or {}).get("type", "")).startswith("json")
        system, msgs = _translate(messages, want_json)
        floor = int(os.environ.get("P2R_CLAUDE_MIN_TOKENS", "16000") or 16000)
        kwargs = {
            "model": model or os.environ.get("P2R_CLAUDE_MODEL", "").strip() or DEFAULT_MODEL,
            "max_tokens": max(int(max_tokens or 0), floor),
            "messages": msgs,
            "output_config": {"effort": os.environ.get("P2R_CLAUDE_EFFORT", "medium").strip() or "medium"},
        }
        if system:
            kwargs["system"] = system
        # Streaming avoids HTTP timeouts on long generations (Manim scenes).
        with self._sdk.messages.stream(**kwargs) as stream:
            msg = stream.get_final_message()
        text = "".join(b.text for b in msg.content if b.type == "text")
        if want_json:
            m = _FENCE.match(text)
            if m:
                text = m.group(1)
        finish = {"end_turn": "stop", "stop_sequence": "stop", "max_tokens": "length",
                  "refusal": "content_filter"}.get(msg.stop_reason or "", "stop")
        usage = SimpleNamespace(prompt_tokens=msg.usage.input_tokens,
                                completion_tokens=msg.usage.output_tokens,
                                total_tokens=msg.usage.input_tokens + msg.usage.output_tokens)
        choice = SimpleNamespace(index=0, finish_reason=finish,
                                 message=SimpleNamespace(role="assistant", content=text))
        return SimpleNamespace(id=msg.id, model=msg.model, choices=[choice], usage=usage)


class ClaudeClient:
    """OpenAI-shaped facade: ``.chat.completions.create(...)``."""

    def __init__(self, api_key: str, timeout: float | None = None):
        import anthropic
        self._sdk = anthropic.Anthropic(api_key=api_key or None, max_retries=0,
                                        **({"timeout": timeout} if timeout else {}))
        self.chat = SimpleNamespace(completions=_Completions(self._sdk))

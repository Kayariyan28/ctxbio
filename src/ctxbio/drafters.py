"""Model backends that draft claims. Every draft is verified in code afterwards.

A drafter turns one abstract into ``DraftComparison`` objects. Which model drafts
does not change what happens next: ``ctxbio.extract.verify`` checks every quote
and number against the abstract, and verified drafts are stored as unreviewed.

- ``OllamaDrafter`` (default): a local open-weights model served by Ollama.
  The abstract never leaves the machine. No extra dependencies.
- ``OpenAICompatibleDrafter``: any server that speaks the OpenAI chat completions
  API with JSON-schema output, either local (llama.cpp ``llama-server``,
  LM Studio, vLLM) or hosted. No extra dependencies.
- ``ClaudeDrafter``: Anthropic's Claude through the official SDK. Needs
  ``pip install "ctxbio[claude]"`` and Anthropic credentials.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Literal, Protocol

from pydantic import ValidationError

from .extract import SYSTEM, DraftComparison, DraftSet, ExtractionRefused

DEFAULT_LOCAL_MODEL = "qwen3:4b"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"


class DraftError(RuntimeError):
    """The backend answered, but not with drafts that match the schema."""


class Drafter(Protocol):
    """Anything that drafts comparisons from an abstract."""

    name: str

    def draft(self, abstract: str, focus: dict[str, str] | None = None) -> list[DraftComparison]:
        """Return drafted comparisons. Raise DraftError or ExtractionRefused on failure."""
        ...


def task(abstract: str, focus: dict[str, str] | None) -> str:
    """The user message every backend sends."""
    text = "Abstract:\n<abstract>\n" + abstract + "\n</abstract>"
    if focus:
        text += "\nFocus on this comparison only:\n" + "\n".join(
            f"{k}: {v}" for k, v in focus.items() if v
        )
    return text + "\nReply with JSON that matches the schema."


def schema() -> dict[str, Any]:
    """DraftSet's JSON schema with references inlined and no extra keys allowed.

    Local grammar engines and strict OpenAI-style modes both accept this form.
    """
    raw = DraftSet.model_json_schema()
    defs = raw.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].rsplit("/", 1)[-1]])
            out = {k: walk(v) for k, v in node.items() if k != "title"}
            if out.get("type") == "object":
                out["additionalProperties"] = False
                out["required"] = list(out.get("properties", {}))
            return out
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(raw)  # type: ignore[no-any-return]


def parse(content: str) -> list[DraftComparison]:
    """Validate a backend's JSON text. Tolerates a fenced block or thinking tags around it."""
    text = re.sub(r"<think>.*?</think>", "", content or "", flags=re.S).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise DraftError("the backend returned no JSON object")
    try:
        return list(DraftSet.model_validate_json(text[start : end + 1]).comparisons)
    except ValidationError as exc:
        raise DraftError(
            f"the backend's JSON does not match the schema: {exc.error_count()} errors"
        ) from None


def _post(url: str, body: dict[str, Any], headers: dict[str, str], timeout: float) -> Any:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise DraftError(f"HTTP {exc.code} from {url}: {detail}") from None


class OllamaDrafter:
    """A local open-weights model served by Ollama (https://ollama.com).

    Uses Ollama's schema-constrained output and temperature 0. Start Ollama and
    pull a model first, for example ``ollama pull qwen3:4b``. Reasoning models
    run with thinking off by default (about 10 s per abstract on qwen3:4b instead
    of minutes). Pass ``think=True`` to enable it, or ``None`` for the model's default.
    """

    def __init__(
        self,
        model: str = DEFAULT_LOCAL_MODEL,
        *,
        base_url: str = "http://localhost:11434",
        think: bool | None = False,
        timeout: float = 600.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.think = think
        self.timeout = timeout
        self.name = f"ollama:{model}"

    def draft(self, abstract: str, focus: dict[str, str] | None = None) -> list[DraftComparison]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": task(abstract, focus)},
            ],
            "format": schema(),
            "stream": False,
            "options": {"temperature": 0},
        }
        if self.think is not None:
            body["think"] = self.think
        try:
            data = _post(self.base_url + "/api/chat", body, {}, self.timeout)
        except urllib.error.URLError:
            raise DraftError(
                f"cannot reach Ollama at {self.base_url}. Start it and run: ollama pull {self.model}"
            ) from None
        return parse(str((data.get("message") or {}).get("content", "")))


class OpenAICompatibleDrafter:
    """Any OpenAI-style chat completions server with JSON-schema output.

    Local examples: llama.cpp ``llama-server`` (http://localhost:8080/v1),
    LM Studio (http://localhost:1234/v1), vLLM (http://localhost:8000/v1).
    For a hosted service, pass ``api_key_env``, the name of the environment
    variable holding its key. The key is read at call time and never stored.
    """

    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        api_key_env: str | None = None,
        timeout: float = 600.0,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.name = f"openai-compatible:{model}"

    def draft(self, abstract: str, focus: dict[str, str] | None = None) -> list[DraftComparison]:
        headers = {}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise DraftError(f"environment variable {self.api_key_env} is not set")
            headers["Authorization"] = "Bearer " + key
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": task(abstract, focus)},
            ],
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "draft_set", "schema": schema(), "strict": True},
            },
        }
        try:
            data = _post(self.base_url + "/chat/completions", body, headers, self.timeout)
        except urllib.error.URLError:
            raise DraftError(f"cannot reach {self.base_url}") from None
        choice = (data.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "content_filter":
            raise ExtractionRefused("content_filter")
        return parse(str((choice.get("message") or {}).get("content", "")))


class ClaudeDrafter:
    """Anthropic's Claude through the official SDK. Optional: ``ctxbio[claude]``.

    Uses structured output and server-side refusal fallbacks, because biomedical
    text can trigger a model's safety screening.
    """

    def __init__(
        self,
        model: str = DEFAULT_CLAUDE_MODEL,
        *,
        effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium",
        client: Any = None,
    ) -> None:
        self.model = model
        self.effort = effort
        self.client = client
        self.name = f"claude:{model}"

    def draft(self, abstract: str, focus: dict[str, str] | None = None) -> list[DraftComparison]:
        client = self.client
        if client is None:
            import anthropic

            client = self.client = anthropic.Anthropic()
        response = client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": task(abstract, focus)}],
            output_format=DraftSet,
            output_config={"effort": self.effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise ExtractionRefused(
                str(getattr(response, "stop_details", None) or response.stop_reason)
            )
        return list(response.parsed_output.comparisons)


def make_drafter(
    backend: Literal["ollama", "openai", "claude"] = "ollama",
    *,
    model: str | None = None,
    base_url: str | None = None,
    api_key_env: str | None = None,
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium",
) -> Drafter:
    """Build a drafter from command-line style options."""
    if backend == "ollama":
        return OllamaDrafter(
            model or DEFAULT_LOCAL_MODEL, base_url=base_url or "http://localhost:11434"
        )
    if backend == "openai":
        if not model or not base_url:
            raise ValueError("the openai backend needs --model and --base-url")
        return OpenAICompatibleDrafter(model, base_url=base_url, api_key_env=api_key_env)
    if backend == "claude":
        return ClaudeDrafter(model or DEFAULT_CLAUDE_MODEL, effort=effort)
    raise ValueError(f"unknown backend {backend}")

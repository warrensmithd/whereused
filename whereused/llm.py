"""LLM providers behind one small interface. `mock` needs no key and no network."""
from __future__ import annotations

import json
import os
from typing import Protocol


class LLM(Protocol):
    name: str

    def complete(self, system: str, user: str) -> str: ...


class AnthropicLLM:
    name = "anthropic"

    def __init__(self, model: str | None = None):
        import anthropic  # optional dependency

        self.client = anthropic.Anthropic()
        self.model = model or os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")

    last: dict = {}

    def complete(self, system: str, user: str) -> str:
        # Streamed, so a long answer (500 product names, plus the model's thinking) isn't refused or cut short.
        with self.client.messages.stream(model=self.model, max_tokens=64000, system=system,
                                         messages=[{"role": "user", "content": user}]) as s:
            msg = s.get_final_message()
        u = getattr(msg, "usage", None)
        self.last = {"stop_reason": msg.stop_reason,
                     "input_tokens": getattr(u, "input_tokens", None), "output_tokens": getattr(u, "output_tokens", None)}
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


class MockLLM:
    last: dict = {"stop_reason": "end_turn"}

    """Deterministic stand-in: picks the rule by keyword and explains with the code-written answer.
    It is always right, so it only tests the plumbing; mistakes come from `pipeline.simulate`."""

    name = "mock"

    def complete(self, system: str, user: str) -> str:
        if "<facts>" in user:
            from .pipeline import render_facts
            s, e = user.find("<facts>"), user.find("</facts>")
            return render_facts(json.loads(user[s + 7:e]))
        q = user.rsplit("Question:", 1)[-1].lower()
        rule = "R3" if "dbp" in q or "amendment" in q else "R2" if "packaging" in q or "metal" in q else "R1"
        return json.dumps({"rule": rule})


def get_llm(provider: str | None = None) -> LLM:
    provider = (provider or os.getenv("WHEREUSED_PROVIDER", "mock")).lower()
    if provider == "anthropic":
        return AnthropicLLM()
    return MockLLM()

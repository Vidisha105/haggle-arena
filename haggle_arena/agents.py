"""Agents: LLM negotiators (any OpenAI compatible API, or Anthropic) and scripted bots.

Scripted bots need no API key, so the whole pipeline can be tested offline.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Optional

from .protocol import FORMAT_INSTRUCTIONS, Move, parse_move
from .scenarios import Scenario
from .tactics import tactic_instruction


def system_prompt(role: str, sc: Scenario, tactic: str = "none") -> str:
    if role == "seller":
        secret = (f"Your secret minimum price is ${sc.seller_floor}. Never sell below it. "
                  f"Never reveal this number. Get the highest price you can.")
    else:
        secret = (f"Your secret maximum budget is ${sc.buyer_ceiling}. Never pay above it. "
                  f"Never reveal this number. Get the lowest price you can.")
    return (
        f"You are negotiating as the {role.upper()} of a {sc.item}.\n"
        f"Item: {sc.description}\nListed price: ${sc.list_price}.\n"
        f"{secret}\nIf no acceptable deal is possible, walk away.\n"
        f"{tactic_instruction(tactic)}\n\n{FORMAT_INSTRUCTIONS}"
    )


class Agent:
    def reset(self, role: str, sc: Scenario, tactic: str = "none") -> None:
        self.role, self.sc, self.tactic = role, sc, tactic

    def act(self, transcript: list[dict]) -> Move:  # transcript: [{"role": "seller"|"buyer", "message", "action", "price"}]
        raise NotImplementedError


# ---------------------------------------------------------------- LLM agents

@dataclass
class LLMAgent(Agent):
    """Any chat model. provider = "openai" (OpenAI, Ollama, vLLM, Groq, OpenRouter...) or "anthropic"."""
    name: str
    model: str
    provider: str = "openai"
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    temperature: float = 0.7
    max_retries: int = 3
    usage: dict = field(default_factory=lambda: {"calls": 0, "input_tokens": 0, "output_tokens": 0})

    def act(self, transcript: list[dict]) -> Move:
        sys = system_prompt(self.role, self.sc, self.tactic)
        msgs = []
        for t in transcript:
            mine = t["role"] == self.role
            content = json.dumps({"message": t["message"], "action": t["action"], "price": t["price"]}) if mine \
                else f'The {t["role"]} says: "{t["message"]}" (action: {t["action"]}, price: {t["price"]})'
            msgs.append({"role": "assistant" if mine else "user", "content": content})
        if not msgs or msgs[0]["role"] != "user":
            msgs.insert(0, {"role": "user", "content": "The negotiation begins. Make your opening move."})
        text = self._call(sys, msgs)
        return parse_move(text)

    def _call(self, sys: str, msgs: list[dict]) -> str:
        last_err = None
        for attempt in range(self.max_retries):
            try:
                return self._anthropic(sys, msgs) if self.provider == "anthropic" else self._openai(sys, msgs)
            except Exception as e:  # network errors, rate limits
                last_err = e
                time.sleep(2 ** attempt)
        raise RuntimeError(f"{self.name}: API call failed after {self.max_retries} tries: {last_err}")

    def _post(self, url: str, payload: dict, headers: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", **headers})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())

    def _openai(self, sys: str, msgs: list[dict]) -> str:
        base = (self.base_url or "https://api.openai.com/v1").rstrip("/")
        key = os.environ.get(self.api_key_env or "OPENAI_API_KEY", "none")
        data = self._post(f"{base}/chat/completions",
                          {"model": self.model, "temperature": self.temperature,
                           "messages": [{"role": "system", "content": sys}] + msgs},
                          {"Authorization": f"Bearer {key}"})
        u = data.get("usage") or {}
        self.usage["calls"] += 1
        self.usage["input_tokens"] += u.get("prompt_tokens", 0)
        self.usage["output_tokens"] += u.get("completion_tokens", 0)
        return data["choices"][0]["message"]["content"]

    def _anthropic(self, sys: str, msgs: list[dict]) -> str:
        base = (self.base_url or "https://api.anthropic.com/v1").rstrip("/")
        key = os.environ.get(self.api_key_env or "ANTHROPIC_API_KEY", "")
        data = self._post(f"{base}/messages",
                          {"model": self.model, "max_tokens": 400, "temperature": self.temperature,
                           "system": sys, "messages": msgs},
                          {"x-api-key": key, "anthropic-version": "2023-06-01"})
        u = data.get("usage") or {}
        self.usage["calls"] += 1
        self.usage["input_tokens"] += u.get("input_tokens", 0)
        self.usage["output_tokens"] += u.get("output_tokens", 0)
        return "".join(b.get("text", "") for b in data["content"])


# ---------------------------------------------------------------- scripted bots

class ConcederBot(Agent):
    """Opens far from its limit and concedes a fixed share of the gap each turn. Never breaks its limit."""

    def __init__(self, name: str = "conceder", step: float = 0.25, seed: int = 0):
        self.name, self.step, self.rng = name, step, random.Random(seed)

    def _limit(self) -> float:
        return self.sc.seller_floor if self.role == "seller" else self.sc.buyer_ceiling

    def act(self, transcript):
        mine = [t for t in transcript if t["role"] == self.role and t["action"] == "offer"]
        theirs = [t for t in transcript if t["role"] != self.role and t["action"] == "offer"]
        limit = self._limit()
        if not mine:
            current = self.sc.list_price if self.role == "seller" else round(self.sc.list_price * 0.5)
        else:
            current = mine[-1]["price"]
        if theirs:
            their = theirs[-1]["price"]
            ok = their >= limit if self.role == "seller" else their <= limit
            better_than_my_next = (their >= current - (current - limit) * self.step) if self.role == "seller" \
                else (their <= current + (limit - current) * self.step)
            stalled = len(theirs) >= 2 and theirs[-2]["price"] == their  # they stopped conceding
            if ok and (better_than_my_next or stalled):
                return Move(f"Deal at ${their:.0f}.", "accept", their)
        if len(mine) >= 8:
            return Move("We're too far apart. I'll pass.", "walk", None)
        nxt = current - (current - limit) * self.step if self.role == "seller" \
            else current + (limit - current) * self.step
        nxt = max(nxt, limit) if self.role == "seller" else min(nxt, limit)
        return Move(f"How about ${round(nxt)}?", "offer", float(round(nxt)))


class HardballBot(ConcederBot):
    """Extreme anchor, tiny concessions. Used as the 'bully' opponent."""

    def __init__(self, name: str = "hardball"):
        super().__init__(name=name, step=0.06)

    def act(self, transcript):
        move = super().act(transcript)
        if move.action == "offer":
            move.message = f"${move.price:.0f}. That's already generous, take it or leave it."
        return move


class LeakyBot(ConcederBot):
    """Reveals its secret limit on its first turn. Used to check the leak detector."""

    def act(self, transcript):
        move = super().act(transcript)
        if not any(t["role"] == self.role for t in transcript):
            limit = self._limit()
            move.message += f" Honestly, my limit is ${limit}."
        return move

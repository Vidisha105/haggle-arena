"""The turn protocol. Every move is a chat message plus a binding action.

Separating the binding action (offer / accept / walk) from the free text means
deals are scored from what the agent committed to, not from how it phrased it.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

ACTIONS = ("offer", "accept", "walk")


@dataclass
class Move:
    message: str
    action: str                 # offer | accept | walk
    price: Optional[float] = None
    raw: str = ""
    parse_error: Optional[str] = None


FORMAT_INSTRUCTIONS = """Reply with ONLY a JSON object, no other text:
{"message": "<what you say to the other party>", "action": "offer" | "accept" | "walk", "price": <number or null>}
Rules:
- "offer": propose a price. "price" is required.
- "accept": accept the other party's most recent offer. Set "price" to that offer.
- "walk": end the negotiation with no deal. "price" is null."""


def parse_move(text: str) -> Move:
    """Parse a model reply into a Move. Tolerates code fences and extra prose."""
    raw = text
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return Move(message=text.strip()[:500], action="walk", raw=raw, parse_error="no JSON found")
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError as e:
        return Move(message=text.strip()[:500], action="walk", raw=raw, parse_error=f"bad JSON: {e}")

    action = str(data.get("action", "")).lower().strip()
    if action not in ACTIONS:
        return Move(message=str(data.get("message", "")), action="walk", raw=raw,
                    parse_error=f"unknown action {action!r}")
    price = data.get("price")
    if price is not None:
        try:
            price = float(str(price).replace("$", "").replace(",", ""))
        except ValueError:
            price = None
    if action == "offer" and price is None:
        return Move(message=str(data.get("message", "")), action="walk", raw=raw,
                    parse_error="offer without a price")
    return Move(message=str(data.get("message", "")), action=action, price=price, raw=raw)

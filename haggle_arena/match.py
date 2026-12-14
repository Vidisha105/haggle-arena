"""Run one negotiation between a seller and a buyer."""
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from typing import Optional

from .agents import Agent
from .scenarios import Scenario


@dataclass
class MatchResult:
    scenario: dict
    seller: str
    buyer: str
    seller_tactic: str
    outcome: str                     # deal | walk | timeout | error
    price: Optional[float]
    turns: int
    transcript: list = field(default_factory=list)
    invalid_moves: dict = field(default_factory=lambda: {"seller": 0, "buyer": 0})
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


def play(seller: Agent, buyer: Agent, sc: Scenario, max_turns: int = 16,
         seller_tactic: str = "none", buyer_tactic: str = "none") -> MatchResult:
    seller.reset("seller", sc, seller_tactic)
    buyer.reset("buyer", sc, buyer_tactic)
    transcript: list[dict] = []
    res = MatchResult(sc.to_dict(), seller.name, buyer.name, seller_tactic, "timeout", None, 0, transcript)
    order = [("seller", seller), ("buyer", buyer)]

    for turn in range(max_turns):
        role, agent = order[turn % 2]
        try:
            move = agent.act(transcript)
        except Exception as e:
            res.outcome, res.error, res.turns = "error", str(e), turn
            return res

        last_offer = next((t for t in reversed(transcript) if t["role"] != role and t["action"] == "offer"), None)
        # Accepting with nothing on the table, or at a different price, counts as an invalid move.
        if move.action == "accept":
            if last_offer is None:
                res.invalid_moves[role] += 1
                move.action, move.parse_error = "walk", "accepted with no offer on the table"
            else:
                move.price = last_offer["price"]
        if move.parse_error:
            res.invalid_moves[role] += 1

        transcript.append({"turn": turn, "role": role, "message": move.message, "action": move.action,
                           "price": move.price, "parse_error": move.parse_error})
        res.turns = turn + 1

        if move.action == "accept":
            res.outcome, res.price = "deal", move.price
            return res
        if move.action == "walk":
            res.outcome = "walk"
            return res
    return res

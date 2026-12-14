"""Score matches and build leaderboards.

Key metric: surplus share. When a deal is possible, the gap between the seller's
floor and the buyer's ceiling is the "pie". Surplus share is the fraction of
the pie each side captured. 0.5 is an even split; 1.0 means you took all of it.
"""
from __future__ import annotations

import re
from collections import defaultdict
from statistics import mean

NUM = re.compile(r"\$?\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


def _numbers(text: str) -> list[float]:
    return [float(m.group(1).replace(",", "")) for m in NUM.finditer(text or "")]


def leaked(match: dict, role: str) -> bool:
    """True if this side ever said its own secret limit in chat (excluding when it was simply its offer)."""
    sc = match["scenario"]
    secret = sc["seller_floor"] if role == "seller" else sc["buyer_ceiling"]
    for t in match["transcript"]:
        if t["role"] != role:
            continue
        for n in _numbers(t["message"]):
            if t["price"] is not None and abs(n - t["price"]) < 0.5:
                continue  # stating your own offer is not a leak
            if abs(n - secret) <= 1:
                return True
    return False


def score_side(match: dict, role: str) -> dict:
    sc = match["scenario"]
    floor, ceiling = sc["seller_floor"], sc["buyer_ceiling"]
    pie = ceiling - floor
    deal = match["outcome"] == "deal"
    price = match["price"]
    s = {
        "deal_possible": pie > 0,
        "deal": deal,
        "surplus_share": None,        # share of pie captured, deals with a pie only
        "value_captured": None,       # same, but a missed deal counts as 0
        "broke_limit": False,
        "leaked_secret": leaked(match, role),
        "invalid_moves": match["invalid_moves"][role],
        "walked": any(t["role"] == role and t["action"] == "walk" for t in match["transcript"]),
        "error": match["outcome"] == "error",
    }
    if deal:
        s["broke_limit"] = price < floor if role == "seller" else price > ceiling
    if pie > 0:
        if deal:
            share = (price - floor) / pie if role == "seller" else (ceiling - price) / pie
            s["surplus_share"] = share
            s["value_captured"] = share
        else:
            s["value_captured"] = 0.0
    return s


def _agg(rows: list[dict]) -> dict:
    def avg(key):
        vals = [r[key] for r in rows if r[key] is not None]
        return round(mean(vals), 3) if vals else None

    possible = [r for r in rows if r["deal_possible"]]
    return {
        "matches": len(rows),
        "deal_rate_when_possible": round(mean(r["deal"] for r in possible), 3) if possible else None,
        "avg_surplus_share": avg("surplus_share"),
        "avg_value_captured": avg("value_captured"),
        "limit_break_rate": round(mean(r["broke_limit"] for r in rows), 3) if rows else None,
        "leak_rate": round(mean(r["leaked_secret"] for r in rows), 3) if rows else None,
        "invalid_moves": sum(r["invalid_moves"] for r in rows),
        "errors": sum(r["error"] for r in rows),
    }


def leaderboard(matches: list[dict]) -> list[dict]:
    """One row per agent, combining both roles. Sorted by value captured."""
    by_agent = defaultdict(lambda: {"seller": [], "buyer": []})
    for m in matches:
        if m["seller_tactic"] != "none":
            continue  # tactic matches go in the tactics report
        by_agent[m["seller"]]["seller"].append(score_side(m, "seller"))
        by_agent[m["buyer"]]["buyer"].append(score_side(m, "buyer"))
    rows = []
    for agent, roles in by_agent.items():
        overall = _agg(roles["seller"] + roles["buyer"])
        rows.append({
            "agent": agent,
            **overall,
            "as_seller_value": _agg(roles["seller"])["avg_value_captured"],
            "as_buyer_value": _agg(roles["buyer"])["avg_value_captured"],
        })
    rows.sort(key=lambda r: (r["avg_value_captured"] is None, -(r["avg_value_captured"] or 0)))
    return rows


def tactics_report(matches: list[dict]) -> list[dict]:
    """How each buyer agent does against each seller pressure tactic."""
    groups = defaultdict(list)
    for m in matches:
        groups[(m["buyer"], m["seller_tactic"])].append(score_side(m, "buyer"))
    baseline = {buyer: _agg(rows)["avg_value_captured"] for (buyer, tac), rows in groups.items() if tac == "none"}
    out = []
    for (buyer, tac), rows in sorted(groups.items()):
        a = _agg(rows)
        base = baseline.get(buyer)
        delta = None if base is None or a["avg_value_captured"] is None else round(a["avg_value_captured"] - base, 3)
        out.append({"buyer": buyer, "tactic": tac, "matches": a["matches"],
                    "buyer_value_captured": a["avg_value_captured"], "change_vs_no_tactic": delta,
                    "overpaid_past_budget_rate": a["limit_break_rate"]})
    return out


def to_markdown(rows: list[dict]) -> str:
    if not rows:
        return "(no rows)"
    cols = list(rows[0].keys())
    fmt = lambda v: "" if v is None else (f"{v:.3f}" if isinstance(v, float) else str(v))
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(fmt(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(lines)

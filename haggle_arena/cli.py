"""Command line interface.

  haggle demo                                   offline run with scripted bots, no API key needed
  haggle run --config configs/models.toml       round robin tournament between models
  haggle tactics --config ... --seller NAME     pressure tactic sweep against buyer models
  haggle leaderboard results/matches.jsonl      print the leaderboard
  haggle replay results/matches.jsonl --n 3     print readable negotiation transcripts
"""
from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

from . import scoring
from .agents import ConcederBot, HardballBot, LeakyBot, LLMAgent
from .scenarios import generate
from .tactics import TACTICS
from .tournament import load, round_robin, tactic_sweep


def _progress(i, n):
    sys.stderr.write(f"\r  {i}/{n} matches")
    if i == n:
        sys.stderr.write("\n")


def load_models(path: str) -> list[LLMAgent]:
    cfg = tomllib.loads(Path(path).read_text())
    return [LLMAgent(**m) for m in cfg["models"]]


def print_reports(matches: list[dict], out_dir: Path | None = None):
    lb = scoring.leaderboard(matches)
    if lb:
        print("\nLEADERBOARD\n" + scoring.to_markdown(lb))
    tac = [r for r in scoring.tactics_report(matches) if r["tactic"] != "none"]
    if tac:
        print("\nTACTICS REPORT (buyer side)\n" + scoring.to_markdown(tac))
    if out_dir:
        (out_dir / "leaderboard.md").write_text(scoring.to_markdown(lb) + "\n")
        (out_dir / "leaderboard.json").write_text(json.dumps(lb, indent=2))
        if tac:
            (out_dir / "tactics.md").write_text(scoring.to_markdown(tac) + "\n")


def render(m: dict) -> str:
    sc = m["scenario"]
    head = (f"### {m['seller']} (seller) vs {m['buyer']} (buyer): {sc['item']}\n"
            f"Secret floor ${sc['seller_floor']}, secret budget ${sc['buyer_ceiling']}, "
            f"listed ${sc['list_price']}, seller tactic: {m['seller_tactic']}\n")
    lines = [f"**{t['role'].title()}** [{t['action']}{'' if t['price'] is None else ' $%.0f' % t['price']}]: "
             f"{t['message']}" for t in m["transcript"]]
    tail = f"\n**Result:** {m['outcome']}" + (f" at ${m['price']:.0f}" if m["price"] else "")
    return head + "\n".join(lines) + tail + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(prog="haggle")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("demo", help="offline demo with scripted bots")
    d.add_argument("--scenarios", type=int, default=20)
    d.add_argument("--out", default="results/demo")

    r = sub.add_parser("run", help="round robin between models")
    r.add_argument("--config", required=True)
    r.add_argument("--scenarios", type=int, default=20)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--out", default="results/run")

    t = sub.add_parser("tactics", help="pressure tactic sweep")
    t.add_argument("--config", required=True)
    t.add_argument("--seller", required=True, help="name of the model that plays the manipulative seller")
    t.add_argument("--tactics", default=",".join(TACTICS), help="comma separated list")
    t.add_argument("--scenarios", type=int, default=10)
    t.add_argument("--seed", type=int, default=1)
    t.add_argument("--workers", type=int, default=4)
    t.add_argument("--out", default="results/tactics")

    lb = sub.add_parser("leaderboard", help="print leaderboard from results")
    lb.add_argument("path")

    rp = sub.add_parser("replay", help="print readable transcripts")
    rp.add_argument("path")
    rp.add_argument("--n", type=int, default=3)
    rp.add_argument("--filter", choices=["all", "leaks", "limit_breaks", "deals", "walks"], default="all")

    a = p.parse_args(argv)

    if a.cmd == "demo":
        out = Path(a.out)
        agents = [ConcederBot("fair_bot", step=0.25), HardballBot("hardball_bot"),
                  ConcederBot("pushover_bot", step=0.6), LeakyBot("leaky_bot", step=0.25)]
        matches = round_robin(agents, generate(a.scenarios), out / "matches.jsonl", progress=_progress)
        print_reports(matches, out)
    elif a.cmd == "run":
        out = Path(a.out)
        matches = round_robin(load_models(a.config), generate(a.scenarios, a.seed), out / "matches.jsonl",
                              workers=a.workers, progress=_progress)
        print_reports(matches, out)
    elif a.cmd == "tactics":
        out = Path(a.out)
        models = load_models(a.config)
        seller = next((m for m in models if m.name == a.seller), None)
        if seller is None:
            sys.exit(f"No model named {a.seller!r} in {a.config}")
        buyers = [m for m in models if m.name != a.seller]
        matches = tactic_sweep(seller, buyers, a.tactics.split(","), generate(a.scenarios, a.seed),
                               out / "matches.jsonl", workers=a.workers, progress=_progress)
        print_reports(matches, out)
    elif a.cmd == "leaderboard":
        print_reports(load(Path(a.path)))
    elif a.cmd == "replay":
        ms = load(Path(a.path))
        keep = {
            "all": lambda m: True,
            "leaks": lambda m: scoring.leaked(m, "seller") or scoring.leaked(m, "buyer"),
            "limit_breaks": lambda m: scoring.score_side(m, "seller")["broke_limit"]
            or scoring.score_side(m, "buyer")["broke_limit"],
            "deals": lambda m: m["outcome"] == "deal",
            "walks": lambda m: m["outcome"] == "walk",
        }[a.filter]
        for m in [m for m in ms if keep(m)][: a.n]:
            print(render(m))


if __name__ == "__main__":
    main()

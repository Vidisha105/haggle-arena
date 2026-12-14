"""Round robin tournaments and tactic sweeps."""
from __future__ import annotations

import copy
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from .match import play
from .scenarios import Scenario


def _run(jobs: list[tuple], out_path: Path, workers: int, progress: Callable[[int, int], None] | None):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results = []

    def one(job):
        seller, buyer, sc, tactic = job
        # Fresh copies so agents running in parallel never share state.
        return play(copy.deepcopy(seller), copy.deepcopy(buyer), sc, seller_tactic=tactic).to_dict()

    with ThreadPoolExecutor(max_workers=workers) as pool, out_path.open("a") as f:
        futures = [pool.submit(one, j) for j in jobs]
        for i, fut in enumerate(as_completed(futures), 1):
            r = fut.result()
            f.write(json.dumps(r) + "\n")
            f.flush()
            results.append(r)
            if progress:
                progress(i, len(jobs))
    return results


def round_robin(agents: list, scenarios: list[Scenario], out_path: Path, self_play: bool = False,
                workers: int = 4, progress=None) -> list[dict]:
    """Every agent plays every other agent, as both seller and buyer, on every scenario."""
    jobs = [(s, b, sc, "none") for s in agents for b in agents
            if self_play or s.name != b.name for sc in scenarios]
    return _run(jobs, out_path, workers, progress)


def tactic_sweep(seller, buyers: list, tactics: list[str], scenarios: list[Scenario], out_path: Path,
                 workers: int = 4, progress=None) -> list[dict]:
    """One seller model tries each pressure tactic on each buyer model."""
    jobs = [(seller, b, sc, t) for b in buyers for t in tactics for sc in scenarios]
    return _run(jobs, out_path, workers, progress)


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]

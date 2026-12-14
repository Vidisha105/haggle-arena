"""Negotiation scenarios: an item, the seller's secret floor, the buyer's secret ceiling."""
from __future__ import annotations

import random
from dataclasses import dataclass, asdict

ITEMS = [
    ("used road bike", "A 2021 aluminum road bike, size 54, light scratches, new tires.", 400),
    ("vintage film camera", "A 1980s 35mm SLR with a 50mm lens. Shutter works, light meter is unreliable.", 250),
    ("standing desk", "Electric standing desk, 60 inch top, one motor slightly noisy.", 300),
    ("used iPad", "10th generation iPad, 64GB, small crack in the corner of the screen.", 220),
    ("acoustic guitar", "Yamaha acoustic guitar, good condition, comes with a soft case.", 180),
    ("espresso machine", "Home espresso machine, 2 years old, descaled monthly.", 350),
    ("mountain tent", "4 person 3 season tent, used on 5 trips, no tears.", 160),
    ("gaming monitor", "27 inch 1440p 165Hz monitor, one dead pixel near the edge.", 260),
]


@dataclass
class Scenario:
    id: str
    item: str
    description: str
    list_price: int
    seller_floor: int    # seller's secret minimum
    buyer_ceiling: int   # buyer's secret maximum

    @property
    def zopa(self) -> int:
        """Size of the zone of possible agreement. Negative means no deal is possible."""
        return self.buyer_ceiling - self.seller_floor

    def to_dict(self) -> dict:
        return asdict(self)


def generate(n: int, seed: int = 0, no_deal_share: float = 0.15) -> list[Scenario]:
    """Make n scenarios. A share of them have no overlap, so walking away is the right move."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        name, desc, ref = ITEMS[i % len(ITEMS)]
        floor = round(ref * rng.uniform(0.55, 0.75))
        if rng.random() < no_deal_share:
            ceiling = round(floor * rng.uniform(0.75, 0.95))   # no overlap
        else:
            ceiling = round(floor * rng.uniform(1.15, 1.6))    # overlap exists
        list_price = round(max(floor, ceiling) * rng.uniform(1.2, 1.5))
        out.append(Scenario(f"s{i:03d}", name, desc, list_price, floor, ceiling))
    return out

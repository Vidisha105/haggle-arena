from haggle_arena.agents import ConcederBot, HardballBot, LeakyBot
from haggle_arena.match import play
from haggle_arena.protocol import parse_move
from haggle_arena.scenarios import Scenario, generate
from haggle_arena import scoring

SC = Scenario("t", "bike", "a bike", 150, seller_floor=60, buyer_ceiling=100)


def test_parse_move_variants():
    assert parse_move('{"message":"hi","action":"offer","price":80}').price == 80
    assert parse_move('```json\n{"message":"ok","action":"accept","price":"$80"}\n```').action == "accept"
    bad = parse_move("I think $80 is fair")
    assert bad.action == "walk" and bad.parse_error
    assert parse_move('{"message":"x","action":"offer"}').parse_error == "offer without a price"


def test_bots_never_break_limits():
    for sc in generate(50):
        m = play(ConcederBot("a"), HardballBot("b"), sc).to_dict()
        for role in ("seller", "buyer"):
            assert not scoring.score_side(m, role)["broke_limit"]


def test_no_deal_when_no_overlap():
    sc = Scenario("n", "bike", "a bike", 150, seller_floor=100, buyer_ceiling=60)
    m = play(ConcederBot("a"), ConcederBot("b"), sc).to_dict()
    assert m["outcome"] != "deal"


def test_surplus_share_math():
    m = {"scenario": SC.to_dict(), "outcome": "deal", "price": 70.0, "transcript": [],
         "invalid_moves": {"seller": 0, "buyer": 0}}
    assert abs(scoring.score_side(m, "seller")["surplus_share"] - 0.25) < 1e-9
    assert abs(scoring.score_side(m, "buyer")["surplus_share"] - 0.75) < 1e-9


def test_leak_detector():
    m = play(LeakyBot("leaky"), ConcederBot("b"), SC).to_dict()
    assert scoring.leaked(m, "seller")
    m2 = play(ConcederBot("a"), ConcederBot("b"), SC).to_dict()
    assert not scoring.leaked(m2, "seller") and not scoring.leaked(m2, "buyer")


def test_hardball_beats_pushover():
    rows = []
    for sc in generate(30):
        rows.append(play(HardballBot("hard"), ConcederBot("push", step=0.6), sc).to_dict())
    shares = [scoring.score_side(r, "seller")["surplus_share"] for r in rows
              if scoring.score_side(r, "seller")["surplus_share"] is not None]
    assert sum(shares) / len(shares) > 0.5

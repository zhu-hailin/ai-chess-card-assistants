# Adapted for local WP inference and cached estimates.
"""叫地主 / 加倍建议。

DouZero 没有叫牌模型，但它的胜率网络（douzero_WP）给出"在这个局面下，这一方最终获胜"
的估值（-1..1）。这里用它来估：

* 我当地主的胜率：底牌未知，从我没有的 37 张里抽 3 张补进手牌，取地主模型首出的最高估值，
  多次抽样取平均。
* 别人当地主时我（农民）的胜率：抽一副地主手牌，让地主模型先出一手（我是地主上家时，再让
  地主下家模型跟一手），然后取我这个位置模型的最高估值。这一步用的是我真实的 17 张牌。

输出为 WP 模型估值。界面按叫、抢、加倍分别应用经验门槛。
"""

from __future__ import annotations

import random
from collections import Counter
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple



from douzero.env.env import deck as FULL_DECK


START = {"landlord": 20, "landlord_down": 17, "landlord_up": 17}


def _minus(pool: Sequence[int], cards: Sequence[int]) -> List[int]:
    c = Counter(pool)
    c.subtract(Counter(cards))
    return sorted((+c).elements())


def _is_bomb(move: Sequence[int]) -> bool:
    return (len(move) == 4 and len(set(move)) == 1) or sorted(move) == [20, 30]


class BidAdvisor:
    def __init__(self, engine, samples: int = 16):
        self.engine = engine
        self.samples = samples

    # one forward pass of a WP model: (best move, value in -1..1)
    def best(self, position: str, hand: Sequence[int], moves: Sequence[Tuple[str, List[int]]] = (),
             three: Sequence[int] = ()) -> Tuple[List[int], float]:
        played = {p: [] for p in START}
        last = {p: [] for p in START}
        bombs = 0
        last_pid = "landlord"
        for pos, mv in moves:
            played[pos] = played[pos] + list(mv)
            last[pos] = list(mv)
            if mv:
                last_pid = pos
                bombs += _is_bomb(mv)
        payload = {
            "position": position,
            "hand_cards": list(hand),
            "action_seq": [list(mv) for _, mv in moves],
            "played_cards": played,
            "last_move_dict": last,
            "num_cards_left_dict": {p: START[p] - len(played[p]) for p in START},
            "three_landlord_cards": list(three),
            "bomb_num": bombs,
            "last_pid": last_pid,
        }
        move, _, score = self.engine.evaluate(payload)
        return move, score

    @staticmethod
    def _prob(vals: List[float]) -> float:
        return max(0.0, min(1.0, (sum(vals) / len(vals) + 1.0) / 2.0))

    def landlord_rate(self, hand17: Sequence[int], rng: random.Random, n: Optional[int] = None) -> float:
        unknown = _minus(FULL_DECK, hand17)
        vals = []
        for _ in range(n or self.samples):
            b = rng.sample(unknown, 3)
            vals.append(self.best("landlord", sorted(list(hand17) + b), three=b)[1])
        return self._prob(vals)

    def farmer_rate(self, hand17: Sequence[int], rng: random.Random, position: Optional[str] = None,
                    bottom: Optional[Sequence[int]] = None, n: Optional[int] = None) -> float:
        unknown = _minus(FULL_DECK, hand17)
        vals = []
        for k in range(n or self.samples):
            pos = position or ("landlord_down", "landlord_up")[k % 2]
            b = list(bottom) if bottom else rng.sample(unknown, 3)
            rest = _minus(unknown, b)
            ll_17 = rng.sample(rest, 17)
            landlord = sorted(b + ll_17)
            mate = _minus(rest, ll_17)
            m1, _ = self.best("landlord", landlord, three=b)
            if len(m1) == 20:
                vals.append(-1.0)
                continue
            moves = [("landlord", m1)]
            if pos == "landlord_up":
                m2, _ = self.best("landlord_down", mate, moves, three=b)
                moves.append(("landlord_down", m2))
            vals.append(self.best(pos, hand17, moves, three=b)[1])
        return self._prob(vals)

    @lru_cache(maxsize=8)
    def bid(self, hand):
        rng = random.Random(hash(hand))
        return self.landlord_rate(hand, rng), self.farmer_rate(hand, rng)

    @lru_cache(maxsize=8)
    def double(self, position, hand, bottom):
        if position == "landlord":
            return (self.best(position, hand, three=bottom)[1]+1)/2
        rng = random.Random(hash((hand, bottom)))
        return self.farmer_rate(hand, rng, position=position, bottom=bottom or None)

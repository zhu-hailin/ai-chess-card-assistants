"""One-frame reader for Tencent Happy DouDiZhu (腾讯欢乐斗地主, 1920x1080-class windows).

read(frame) -> Snapshot with everything visible on the table:
  my hand, the cards each seat has on the table, who shows "不出", whose turn it is (clock),
  the opponents' cards-left badges, the 记牌器 counter and the three bottom cards.
Seats are relative to me: "me" (bottom), "left", "right". Play order is me -> right -> left.
"""
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from hlddz_digits import DigitDB, read_badge, read_counter
from hlddz_glyphs import Card, GlyphClassifier, assemble_cards, extract_blobs, small_joker_columns
from hlddz_sprites import SpriteDetector

SEATS = ("me", "right", "left")

# reference geometry at 1920x1080: x1, y1, x2, y2, glyph height, dark ratio
ZONES = {
    "hand": (12, 580, 1910, 1000, 66, 0.62),    # include cards lifted by 提示
    "table": (235, 250, 1690, 680, 55, 0.62),
    "bottom": (965, 18, 1110, 115, 40, 0.70),
}
TABLE_SPLIT_Y = 455     # glyphs above this belong to an opponent, below to me
TABLE_SPLIT_X = 960     # opponents: left of this is the left seat
PROC_SCALE_MAX_H = 810   # zones are processed at most at this height (speed)


def hand_row_ok(cards: List[Card], width: int) -> bool:
    """Check physical order, deck limits and spacing in 1920-wide coordinates."""
    if not cards:
        return True
    ranks = [c.env for c in cards]
    if len(ranks) > 20 or ranks != sorted(ranks, reverse=True):
        return False
    if any(ranks.count(r) > (1 if r >= 20 else 4) for r in set(ranks)):
        return False
    xs = [c.x1 * 1920 / width for c in cards]
    steps = [b - a for a, b in zip(xs, xs[1:])]
    if steps:
        median = sorted(steps)[len(steps) // 2]
        if min(steps) < 60 or max(steps) > min(128, median * 1.35):
            return False
    # The left clamp remains in effect after going from 17 to 16 cards.
    # The last rank moves one pitch left, while the first hardly moves.
    return abs((xs[0] + xs[-1]) / 2 - 868) <= 15 or (xs[0] <= 210 and xs[-1] >= 1580)


def hand_overhang(frame, cards):
    """Check if white card stock continues beyond the apparent last card."""
    if len(cards) != 16:
        return False
    h,w = frame.shape[:2]
    sx,sy = w/1920, h/1080
    last = cards[-1]
    if cards[0].x1 > 210*sx or last.x1 >= 1640*sx:
        return False
    # The exposed end card extends ~205 reference pixels beyond its rank.
    # A covered 17th rank leaves white stock nearly 300 pixels to the right.
    patch = frame[last.y1+round(85*sy):last.y1+round(140*sy),
                  last.x1+round(232*sx):last.x1+round(268*sx)]
    return bool(((np.ptp(patch,axis=2)<40) & (patch.min(axis=2)>145)).mean() > .6)


def _neutralize(roi, floor):
    """Reduce coloured fringes on card faces while retaining red ink and blue felt."""
    b, g, r = cv2.split(roi)
    neutral = (g > floor) & (cv2.subtract(r, g) < 80) & (cv2.subtract(b, g) < 55)
    b[neutral] = g[neutral]
    r[neutral] = g[neutral]
    return cv2.merge((b, g, r))


@dataclass
class Snapshot:
    ts: float
    size: Tuple[int, int]
    hand: List[int] = field(default_factory=list)          # env ints, sorted
    hand_cards: List[Card] = field(default_factory=list)
    plays: Dict[str, List[int]] = field(default_factory=dict)  # seat -> env ints on the table
    play_cards: Dict[str, List[Card]] = field(default_factory=dict)
    passes: Dict[str, bool] = field(default_factory=dict)   # seat -> shows "不出"
    clock: Optional[str] = None                            # seat whose turn it is
    counts: Dict[str, Optional[int]] = field(default_factory=dict)  # left/right badges
    counter: Optional[Dict[int, int]] = None               # 记牌器 rank -> remaining outside my hand
    bottom: List[int] = field(default_factory=list)
    bottom_cards: List[Card] = field(default_factory=list)
    timings: Dict[str, float] = field(default_factory=dict)
    hand_overhang: bool = False

    @property
    def table_visible(self) -> bool:
        # Lobby artwork contains real rank glyphs. Require independent table UI.
        both = all(self.counts.get(side) is not None for side in ("left", "right"))
        return both or (bool(self.hand) and (self.clock is not None or self.counter is not None))


class TableReader:
    def __init__(self):
        self.glyphs = GlyphClassifier()
        self.digits = DigitDB()
        self.sprites = SpriteDetector()
        self._zone_cache: Dict[str, Tuple[np.ndarray, List[Card]]] = {}

    @property
    def ready(self) -> bool:
        return self.glyphs.ok and bool(self.digits.sets) and bool(self.sprites.tpl)

    # ------------------------------------------------------------------ cards
    def _recognize(self, roi, glyph_h, ratio):
        blobs = extract_blobs(roi, glyph_h, ratio)
        self.glyphs.classify(blobs)
        return assemble_cards(blobs, glyph_h)

    def _recover_hand(self, frame, cards):
        # Only revisit the hand strip, never rescale the entire table. Keep
        # original coordinates for ranks already read, including lifted cards.
        h, w = frame.shape[:2]
        top, end = round(580*h/1080), round(1000*h/1080)
        roi = cv2.resize(frame[top:end], (960, 210), interpolation=cv2.INTER_AREA)
        roi = _neutralize(roi, 110)
        for ratio in (.62, .76):
            for c in self._recognize(roi, 33, ratio):
                if not 5 <= c.y1 <= 87:
                    continue
                c.x1, c.x2 = round(c.x1*w/960), round(c.x2*w/960)
                c.y1, c.y2 = top+round(c.y1*(end-top)/210), top+round(c.y2*(end-top)/210)
                if all(abs(c.x1 - other.x1) > 55*w/1920 for other in cards):
                    cards.append(c)
            cards.sort(key=lambda c: c.x1)
            if cards and hand_row_ok(cards, w) and not hand_overhang(frame,cards):
                break
        return cards

    def _recover_table(self, roi, cards, glyph_h):
        # Restrict the more permissive pass to white rectangles the size of
        # played cards. This excludes button text and graphics on the felt.
        white = cv2.inRange(roi, (190, 190, 190), (255, 255, 255))
        contours, _ = cv2.findContours(white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if h < 2*glyph_h or w < glyph_h or cv2.contourArea(contour) < .55*w*h:
                continue
            if any(x <= c.x1 < x+w and y <= c.y1 < y+h for c in cards):
                continue
            patch = _neutralize(roi[y:y+h, x:x+w], 100)
            for c in self._recognize(patch, glyph_h, .79):
                if c.y1 > glyph_h * .55:
                    continue
                c.x1, c.x2 = x+c.x1, x+c.x2
                c.y1, c.y2 = y+c.y1, y+c.y2
                cards.append(c)
        return sorted(cards, key=lambda c: c.x1)

    def _zone_cards(self, frame: np.ndarray, zone: str, use_cache: bool = True) -> Tuple[List[Card], Tuple[int, int, float]]:
        H, W = frame.shape[:2]
        x1, y1, x2, y2, gh, dr = ZONES[zone]
        sx, sy = W / 1920.0, H / 1080.0
        X1, Y1, X2, Y2 = int(x1 * sx), int(y1 * sy), int(x2 * sx), int(y2 * sy)
        roi = frame[Y1:Y2, X1:X2]
        # A 96px thumbnail can hide a single changing rank or joker colour.
        thumb = roi if zone == "hand" else cv2.cvtColor(
            cv2.resize(roi, (96, 32), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        if use_cache and zone in self._zone_cache:
            prev_thumb, prev_cards = self._zone_cache[zone]
            if zone == "hand":
                unchanged = cv2.norm(prev_thumb, thumb, cv2.NORM_INF) == 0
            else:
                delta = cv2.absdiff(prev_thumb, thumb)
                unchanged = delta.mean() < 1.2 and delta.max() < 32
            if unchanged:
                return prev_cards, (X1, Y1, 1.0)
        scale = 1.0
        if H > PROC_SCALE_MAX_H and zone == "hand":   # table / bottom glyphs are small: keep full size
            scale = PROC_SCALE_MAX_H / float(H)
            roi = cv2.resize(roi, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        glyph_h = gh * sy * scale
        # Local adaptation: reduce chroma bleed around small glyphs.
        if zone == "bottom" or H <= 600:
            roi = _neutralize(roi, 100 if zone == "bottom" else 150)
        cards = self._recognize(roi, glyph_h, dr)
        if zone == "table":
            cards = self._recover_table(roi, cards, glyph_h)
        if zone == "bottom":
            # The multiplier label overlaps the suits, below the rank row.
            cards = [c for c in cards if c.y1 < glyph_h * .85]
        if zone == "bottom" and len(cards) < 3:
            # Separate touching digits and black ranks touching the suit below.
            sharp = extract_blobs(roi, glyph_h, 0.50)
            self.glyphs.classify(sharp)
            for card in assemble_cards(sharp, glyph_h):
                if card.y1 < glyph_h * .85 and all(abs(card.x1 - c.x1) > glyph_h * .7 for c in cards):
                    cards.append(card)
        # A played bottom card fades to light grey. Fill only an empty slot.
        if zone == "bottom" and len(cards) < 3:
            faded = extract_blobs(roi, glyph_h, 0.93)
            self.glyphs.classify(faded)
            for card in assemble_cards(faded, glyph_h):
                if card.y1 < glyph_h * .85 and len(cards) < 3 and all(abs(card.x1 - other.x1) > glyph_h * .7 for other in cards):
                    cards.append(card)
        if zone == "bottom" and len(cards) < 3:
            # a joker among the bottom cards is a column of small JOKER letters
            jokers = [j for j in small_joker_columns(roi, glyph_h, dr)
                      if j.y1 < glyph_h * .85 and not any(j.x1 < c.x2 and c.x1 < j.x2 for c in cards)]
            cards = sorted(cards + jokers[:3 - len(cards)], key=lambda c: c.x1)
        if scale != 1.0:
            inv = 1.0 / scale
            for c in cards:
                c.x1, c.y1, c.x2, c.y2 = int(c.x1 * inv), int(c.y1 * inv), int(c.x2 * inv), int(c.y2 * inv)
        # to frame coordinates
        for c in cards:
            c.x1 += X1
            c.x2 += X1
            c.y1 += Y1
            c.y2 += Y1
        if zone == "hand":
            cards = [c for c in cards if 590 <= c.y1 / sy <= 755]
            if not cards or not hand_row_ok(cards, W) or hand_overhang(frame,cards):
                cards = self._recover_hand(frame, cards)
        self._zone_cache[zone] = (thumb.copy(), cards)
        return cards, (X1, Y1, scale)

    def read(self, frame: np.ndarray, use_cache: bool = True) -> Snapshot:
        H, W = frame.shape[:2]
        if getattr(self, '_frame_size', None) != (W, H):
            self._zone_cache.clear()
            self._frame_size = W, H
        sx, sy = W / 1920.0, H / 1080.0
        snap = Snapshot(ts=time.time(), size=(W, H))
        t0 = time.perf_counter()

        hand_cards, _ = self._zone_cards(frame, "hand", use_cache)
        snap.hand_cards = hand_cards
        snap.hand_overhang = hand_overhang(frame,hand_cards)
        snap.hand = sorted(c.env for c in hand_cards)
        t1 = time.perf_counter()

        table_cards, _ = self._zone_cards(frame, "table", use_cache)
        per_seat: Dict[str, List[Card]] = {s: [] for s in SEATS}
        for c in table_cards:
            if c.y1 >= 590 * sy:
                continue
            if c.y1 < TABLE_SPLIT_Y * sy:
                seat = "left" if (c.x1 + c.x2) / 2 < TABLE_SPLIT_X * sx else "right"
            else:
                seat = "me"
            per_seat[seat].append(c)
        snap.play_cards = per_seat
        snap.plays = {s: sorted(c.env for c in cs) for s, cs in per_seat.items()}
        t2 = time.perf_counter()

        bottom_cards, _ = self._zone_cards(frame, "bottom", use_cache)
        snap.bottom_cards = bottom_cards
        snap.bottom = sorted(c.env for c in bottom_cards)
        t3 = time.perf_counter()

        snap.counter = read_counter(frame, self.digits)
        snap.counts = {"left": read_badge(frame, "left", self.digits), "right": read_badge(frame, "right", self.digits)}
        t4 = time.perf_counter()

        snap.clock, _ = self.sprites.find_clock(frame)
        snap.passes = self.sprites.passes(frame)
        t5 = time.perf_counter()
        snap.timings = {
            "hand": (t1 - t0) * 1000, "table": (t2 - t1) * 1000, "bottom": (t3 - t2) * 1000,
            "digits": (t4 - t3) * 1000, "sprites": (t5 - t4) * 1000, "total": (t5 - t0) * 1000,
        }
        return snap


ENV_TO_STR = {3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "10", 11: "J", 12: "Q", 13: "K",
              14: "A", 17: "2", 20: "小王", 30: "大王"}


def fmt(cards: List[int]) -> str:
    return " ".join(ENV_TO_STR.get(c, str(c)) for c in sorted(cards)) if cards else "-"


def describe(snap: Snapshot) -> str:
    cnt = "".join(str(snap.counter[r]) for r in (30, 20, 17, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3)) if snap.counter else "none"
    return (f"hand[{len(snap.hand)}]={fmt(snap.hand)} | L={fmt(snap.plays.get('left', []))}"
            f"{' 不出' if snap.passes.get('left') else ''} R={fmt(snap.plays.get('right', []))}"
            f"{' 不出' if snap.passes.get('right') else ''} M={fmt(snap.plays.get('me', []))}"
            f"{' 不出' if snap.passes.get('me') else ''} | clock={snap.clock} counts={snap.counts.get('left')}/"
            f"{snap.counts.get('right')} counter={cnt} bottom={fmt(snap.bottom)}")

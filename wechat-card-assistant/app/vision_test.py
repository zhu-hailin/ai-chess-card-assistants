"""Offline vision regression. No live windows, input events or stored screenshots."""
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from hlddz_tracker import hand_well_formed
from hlddz_glyphs import Card
from hlddz_vision import TableReader, hand_row_ok, hand_overhang


WIDTHS = (720, 832, 960, 1024, 1080, 1152, 1280, 1376, 1400, 1522, 1523,
          1615, 1746, 1749, 1920, 2560)
HAND = [4, 5, 6, 6, 7, 8, 8, 8, 9, 9, 11, 12, 13, 13, 13, 14, 30]


def variants(frame):
    yield "normal", frame
    yield "dim", cv2.convertScaleAbs(frame, alpha=.84)
    lifted = frame.copy()
    for x1, x2 in [(368, 415), (509, 650)]:
        lifted[314:464, x1:x2] = frame[344:494, x1:x2]
        lifted[464:494, x1:x2] = frame[310, x1:x2]
    yield "lifted", lifted
    pale = frame.copy()
    roi = pale[350:393, 420:453]
    roi[:] = cv2.addWeighted(roi, .34, np.full_like(roi, 235), .66, 0)
    yield "pale", pale


def benchmark(reader, sample):
    failures = {"table": [], "bottom": []}
    for name, frame in variants(sample):
        failures[name] = []
        for w in WIDTHS:
            s = reader.read(cv2.resize(frame, (w, round(w * 9 / 16))), False)
            if name == "normal":
                if s.plays != {"left": [7], "right": [], "me": []}:
                    failures.setdefault("table", []).append(w)
                if s.bottom != [3, 11, 17]:
                    failures.setdefault("bottom", []).append(w)
            lifted = [c.env for c in s.hand_cards if c.y1 < s.size[1] * 683 / 1080]
            if (s.hand != HAND or not hand_well_formed(s) or s.plays["me"]
                    or lifted != ([11, 8, 8, 8] if name == "lifted" else [])):
                failures[name].append(w)
    for name, widths in failures.items():
        print(name, len(WIDTHS) - len(widths), "/", len(WIDTHS), "misses", widths)
    return failures


def check_occlusion(reader, sample):
    intact = reader.read(sample)
    for x1, x2, missing in [(90, 126, 30), (420, 453, 9), (519, 550, 8), (844, 878, 4)]:
        frame = sample.copy()
        frame[350:395, x1:x2] = 228
        covered = reader.read(frame)
        expected = HAND.copy()
        expected.remove(missing)
        assert covered.hand == expected and not hand_well_formed(covered)
        assert reader.read(sample).hand == HAND
    bad = intact.hand_cards.copy()
    bad[7] = replace(bad[7], rank="2")
    assert not hand_row_ok(bad, 960)
    bad = intact.hand_cards.copy()
    bad[1] = replace(bad[1], rank="大王")
    assert not hand_row_ok(bad, 960)
    assert not hand_row_ok([bad[2], bad[-1]], 960)


def check_sixteen(reader, sample):
    # 1750x984 game after playing the 8, left edge clamped by the avatar.
    ranks = '小王 2 A Q Q J 10 10 9 9 6 4 4 4 4 3'.split()
    xs = [170,261,341,430,516,605,684,771,869,955,1036,1120,1206,1293,1380,1468]
    cards = [Card(rank,x,652,x+37,720,1) for rank,x in zip(ranks,xs)]
    frame = np.full((984,1750,3), (178,116,88), np.uint8)
    frame[636:910,155:1654] = 225
    assert hand_row_ok(cards,1750) and not hand_overhang(frame,cards)
    frame[636:910,1654:1740] = 225
    assert hand_overhang(frame,cards)
    # Slide the card end left one pitch to turn the fixture into a real 16.
    short = sample.copy()
    short[344:494,836:913] = sample[344:494,883:]
    short[344:494,913:] = (175,110,90)
    for width in (960, 1522, 1750):
        snap = reader.read(cv2.resize(short,(width,round(width*9/16))))
        assert snap.hand == HAND[1:] and hand_well_formed(snap), (width,snap.hand)


def check_tens(reader):
    # Build isolated rank masks from the bundled font. Emulate the 1 and 0
    # touching after downscaling, including two consecutive tens.
    def glyph(label):
        i = reader.glyphs.labels.index(label)
        v = reader.glyphs.vecs[i].reshape(32, 32)
        mask = (v > .5 * v.max()).astype(np.uint8)
        x, y, w, h = cv2.boundingRect(mask)
        return mask[y:y+h, x:x+w]

    one, zero = glyph("one"), glyph("zero")
    for colour in [(25, 20, 20), (30, 45, 185)]:
        strip = np.full((60, 260, 3), 235, np.uint8)
        for i, label in enumerate(("10", "10", "8", "9", "Q", "6")):
            if label == "10":
                mask = np.column_stack((one, zero))
                mask[-3:-1, one.shape[1]-3:one.shape[1]+7] = 1
                assert cv2.connectedComponents(mask)[0] == 2
            else:
                mask = glyph(label)
            x = 8 + i * 42
            strip[12:12+len(mask), x:x+mask.shape[1]][mask > 0] = colour
        result = [c.env for c in reader._recognize(strip, 32, .62)]
        assert result == [10, 10, 8, 9, 12, 6], result


if __name__ == "__main__":
    reader = TableReader()
    sample = cv2.imread(str(Path(__file__).with_name("recognition.jpg")))
    check_occlusion(reader, sample)
    check_sixteen(reader, sample)
    check_tens(reader)
    failures = benchmark(reader, sample)
    assert not any(failures.values())

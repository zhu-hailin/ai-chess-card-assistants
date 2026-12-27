# Adapted for the local assistant: action labels only.
"""Action buttons of the play area: 叫地主 / 不叫 / 抢地主 / 不抢 / 加倍 / 超级加倍 / 不加倍 /
出牌 / 不出 / 提示 / 要不起 / 开始游戏 / 明牌.

Each label is white text on an orange or blue button, drawn at a fixed size. A binary mask of
the white ink is matched against templates cut from recorded frames
(_dev/make_buttons.py -> hlddz_assets/buttons.npz). The "不出" / "不叫" speech sprites that
appear after somebody passes are italic and outlined, and sit on the bare table; the
background check below keeps them from being taken for buttons.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np

ASSET = Path(__file__).resolve().parent / "hlddz_assets" / "buttons.npz"
BAND = (300, 470, 1700, 665)      # 1920x1080 reference: where the buttons appear
SCALE = 0.5                       # matching resolution
THRESH = 0.72


def white_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    return (((hsv[..., 1] < 60) & (hsv[..., 2] > 215)) * 255).astype(np.uint8)


@dataclass
class Button:
    label: str
    x: int          # centre, frame pixels
    y: int
    score: float
    box: tuple      # x1, y1, x2, y2


class ButtonReader:
    def __init__(self, path: Path = ASSET):
        self.templates: List[tuple] = []
        if not path.exists():
            return
        data = np.load(path)
        for i, label in enumerate(data["labels"]):
            m = data[f"m{i}"]
            small = cv2.resize(m, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA).astype(np.float32)
            self.templates.append((str(label), small, m.shape[1], m.shape[0]))

    @property
    def ready(self) -> bool:
        return bool(self.templates)

    def read(self, frame: np.ndarray) -> Dict[str, Button]:
        """label -> button (the best match of each label above the threshold)."""
        if not self.templates:
            return {}
        H, W = frame.shape[:2]
        sx, sy = W / 1920.0, H / 1080.0
        x1, y1, x2, y2 = int(BAND[0] * sx), int(BAND[1] * sy), int(BAND[2] * sx), int(BAND[3] * sy)
        band = frame[y1:y2, x1:x2]
        if sx != 1.0 or sy != 1.0:
            band = cv2.resize(band, (BAND[2] - BAND[0], BAND[3] - BAND[1]), interpolation=cv2.INTER_AREA)
        ink = white_mask(band)
        if int(ink.sum()) < 255 * 200:          # no text at all
            return {}
        hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
        small = cv2.resize(ink, None, fx=SCALE, fy=SCALE, interpolation=cv2.INTER_AREA).astype(np.float32)

        found: List[Button] = []
        for label, tpl, tw, th in self.templates:
            if small.shape[0] < tpl.shape[0] or small.shape[1] < tpl.shape[1]:
                continue
            res = cv2.matchTemplate(small, tpl, cv2.TM_CCOEFF_NORMED)
            ys, xs = np.where(res >= THRESH)
            for yy, xx in zip(ys, xs):
                bx1, by1 = int(xx / SCALE), int(yy / SCALE)
                box = (bx1, by1, bx1 + tw, by1 + th)
                found.append(Button(label, 0, 0, float(res[yy, xx]), box))
        # strongest first, drop anything overlapping a stronger match
        found.sort(key=lambda b: -b.score)
        keep: List[Button] = []
        for b in found:
            if any(_overlap(b.box, k.box) > 0.3 for k in keep):
                continue
            if not _on_button(hsv, ink, b.box):
                continue
            keep.append(b)
        out: Dict[str, Button] = {}
        for b in keep:
            if b.label in out:
                continue
            bx1, by1, bx2, by2 = b.box
            cx = (bx1 + bx2) / 2.0 + BAND[0]
            cy = (by1 + by2) / 2.0 + BAND[1]
            out[b.label] = Button(b.label, int(round(cx * sx)), int(round(cy * sy)), round(b.score, 3),
                                  (int((bx1 + BAND[0]) * sx), int((by1 + BAND[1]) * sy),
                                   int((bx2 + BAND[0]) * sx), int((by2 + BAND[1]) * sy)))
        return out


def _overlap(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if not inter:
        return 0.0
    return inter / float(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def _on_button(hsv: np.ndarray, ink: np.ndarray, box) -> bool:
    """The label must sit on a saturated orange or blue button face, not on the table."""
    x1, y1, x2, y2 = box
    reg = hsv[y1:y2, x1:x2]
    bg = ink[y1:y2, x1:x2] == 0
    if reg.size == 0 or bg.sum() < 50:
        return False
    s = reg[..., 1][bg].astype(np.float32)
    h = reg[..., 0][bg].astype(np.float32)
    blue = float(np.mean((h > 95) & (h < 130) & (s > 90)))
    orange = float(np.mean((h > 5) & (h < 30) & (s > 150)))
    return max(blue, orange) > 0.45

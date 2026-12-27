from pathlib import Path
import numpy as np
import cv2

START='rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR'
ASSET=Path(__file__).with_name('features.npz')
def expand(fen):
    return ''.join('.'*int(ch) if ch.isdigit() else ch for ch in fen.split()[0].replace('/',''))

def compress(board):
    import re
    return '/'.join(re.sub(r'\.+',lambda m:str(len(m[0])),board[i:i+9]) for i in range(0,90,9))

def line_shift(channel, origin, pitch, count):
    # 只用内侧棋盘线估计整体偏移，避开双线边框。
    radius = max(2, round(pitch * .16))
    smooth = cv2.blur(channel, (2 * max(2, round(pitch * .09)) + 1, 1))
    contrast = cv2.subtract(smooth, channel).clip(0, 35).mean(axis=0)
    offsets = []
    for i in range(1, count - 1):
        center = origin + pitch * i
        start = round(center) - radius
        local = contrast[start:start + radius * 2 + 1]
        if local.max() > np.median(local) + 5:
            offsets.append(start + int(local.argmax()) - center)
    if len(offsets) < 4:
        return 0
    shift = float(np.median(offsets))
    agree = sum(abs(x - shift) < max(1.5, pitch * .04) for x in offsets)
    return shift if agree >= 4 and abs(shift) > 1.2 else 0


def locate(a):
    hsv = cv2.cvtColor(a, cv2.COLOR_BGR2HSV)
    for floor in (149, 110, 85):
        mask = cv2.inRange(hsv, (6, 22, floor), (38, 215, 255))
        boards = []
        for x, y, w, h, n in cv2.connectedComponentsWithStats(mask)[2][1:]:
            if w > 240 and .86 < w/h < .96 and n > w*h*.48:
                boards.append((n, x, y, w, h))
        if boards:
            return tuple(map(int, max(boards)[1:]))
    raise ValueError('等待完整的木纹棋盘')


def grid(board, x, y):
    h, w = board.shape[:2]
    dx, dy = w * .1085, h * .0983
    green = board[:, :, 1]
    x += w * .066 + line_shift(green, w * .066, dx, 9)
    # 字心略高于横线，按字心取样。
    y += h * .048 + line_shift(green.T, h * .057, dy, 10)
    return [(x + i % 9 * dx, y + i // 9 * dy, dx) for i in range(90)]


def balance(board):
    # 用棋盘亮木纹作参考，分通道校正亮度与色偏。
    ref = np.percentile(board[::5, ::5], 75, axis=(0, 1))
    gain = np.clip([145, 197, 235] / np.maximum(ref, 1), .76, 1.75)
    lut = np.clip(np.arange(256)[:, None] * gain, 0, 255).astype(np.uint8)
    return cv2.LUT(board, lut.reshape(256, 1, 3))


_Y, _X = np.mgrid[-18:18, -18:18].astype(np.float32)
_DISC = _X**2 + _Y**2 <= 18**2


def sample_map(points, zoom=1, dy=0):
    # 一次采样所有交点。每格上下各留两行空白，隔开 5×5 高斯滤波。
    x, y, d = np.asarray(points, np.float32).T[:, :, None, None]
    scale = d * (zoom / 60)
    mx = x + _X * scale
    my = y + _Y * scale + dy * d
    return cv2.convertMaps(mx.reshape(-1, 36), my.reshape(-1, 36), cv2.CV_16SC2)


def features(frame, maps):
    patches = cv2.remap(frame, *maps, cv2.INTER_LINEAR).reshape(-1, 36, 36, 3)
    green = patches[..., 1].astype(np.float32)
    ink = np.clip((149 - green) / 70, 0, 1) * _DISC
    mass = ink.sum(axis=(1, 2))
    red = ((patches[..., 2] - green) * ink).sum(axis=(1, 2)) / (mass + 1e-6)
    padded = np.zeros((len(ink), 40, 36), np.float32)
    padded[:, 2:-2] = ink
    blurred = cv2.GaussianBlur(padded.reshape(-1, 36), (5, 5), 1.15)
    vectors = blurred.reshape(-1, 40, 36)[:, 2:-2].reshape(len(ink), -1)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-6
    return vectors, mass / 1296, red


class Reader:
    def __init__(self):
        with np.load(ASSET, allow_pickle=False) as data:
            self.labels = data['labels']
            self.vectors = data['vectors'].astype(np.float32)
        self.red_labels = np.char.isupper(self.labels)
        self.points = None
        self.local_points = None
        self.rect = None
        self.last_crop = None

    def scores(self, vectors, red):
        scores = cv2.gemm(vectors, self.vectors, 1, None, 0, flags=cv2.GEMM_2_T)
        scores[red[:, None] != self.red_labels] = 0
        return scores

    def read(self, a):
        rect = locate(a)
        x, y, w, h = rect
        crop = a[y:y+h, x:x+w]
        if (rect == self.rect and self.last_crop is not None
                and cv2.norm(crop, self.last_crop, cv2.NORM_INF) == 0):
            return self.last_result

        a = balance(crop)
        points = grid(a, 0, 0)
        if points != self.local_points:
            self.maps = sample_map(points)
        self.local_points = points
        self.points = [(u+x, v+y, d) for u, v, d in points]
        self.last_crop = None
        self.rect = rect
        vectors, density, color = features(a, self.maps)
        # 大片深色遮挡可能与高笔画密度的字形误匹配。
        if np.any(density > .50):
            raise ValueError('棋子有遮挡，等待画面稳定')
        occupied = np.flatnonzero(density >= .112)
        if len(occupied) < 2:
            raise ValueError('等待双方将帅完整显示')
        red = color[occupied] > 32
        scores = self.scores(vectors[occupied], red)
        weak = np.flatnonzero(scores.max(axis=1) < .86)
        if len(weak):
            uncertain = [points[occupied[i]] for i in weak]
            for zoom, dy in [(1, -.03), (1, .03), (1.2, -.10), (1.2, -.14), (1.2, -.06)]:
                alt, _, _ = features(a, sample_map(uncertain, zoom, dy))
                scores[weak] = np.maximum(scores[weak], self.scores(alt, red[weak]))
        if np.any(scores.max(axis=1) < .70):
            raise ValueError('棋子有遮挡，等待画面稳定')

        board = ['.'] * 90
        for i, label in zip(occupied, self.labels[scores.argmax(axis=1)]):
            board[i] = str(label)
        if board.count('k') != 1 or board.count('K') != 1:
            raise ValueError('等待双方将帅完整显示')
        flip = board.index('K') < board.index('k')
        self.last_result = ''.join(board[::-1] if flip else board), flip
        self.last_crop = crop.copy()
        return self.last_result

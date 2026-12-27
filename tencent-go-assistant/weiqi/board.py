"""Read Tencent Go's landscape 9/13/19-line AI table. Coordinates run from top left."""
from dataclasses import dataclass
from math import isqrt
from functools import lru_cache
import cv2
import numpy as np

FILES = 'ABCDEFGHJKLMNOPQRST'
EMPTY = '.' * 361
TITLES = {'腾讯围棋'}


def coord(p, n=19):
    return 'pass' if p is None else FILES[p % n] + str(n-p//n)


def point(move, n=19):
    if move.lower() == 'pass':
        return None
    p = FILES[:n].index(move[0]) + (n-int(move[1:]))*n
    if not 0 <= p < n*n:
        raise ValueError('引擎返回了棋盘外的落点')
    return p


def other(color):
    return 'W' if color == 'B' else 'B'


def neighbors(p, n):
    if p % n: yield p-1
    if p % n < n-1: yield p+1
    if p >= n: yield p-n
    if p < n*(n-1): yield p+n


def dead(board, start):
    group, todo = {start}, [start]
    while todo:
        for p in neighbors(todo.pop(), isqrt(len(board))):
            if board[p] == '.':
                return set()
            if board[p] == board[start] and p not in group:
                group.add(p)
                todo.append(p)
    return group


def play(board, color, p):
    if p is None:
        return board
    if board[p] != '.':
        raise ValueError('落点已有棋子')
    b = list(board)
    b[p] = color
    for q in neighbors(p, isqrt(len(board))):
        if b[q] == other(color):
            for captured in dead(b, q):
                b[captured] = '.'
    if dead(b, p):
        raise ValueError('禁入点')
    return ''.join(b)


@dataclass(frozen=True)
class Position:
    board: str
    turn: str
    mine: str

    @property
    def n(self):
        return isqrt(len(self.board))


@dataclass(frozen=True)
class Grid:
    x: float
    y: float
    dx: float
    dy: float
    n: int = 19

    def at(self, p):
        return (round(self.x+self.dx*(p%self.n)), round(self.y+self.dy*(p//self.n)),
                round(min(self.dx, self.dy)))


def axis(profile, center, n):
    # Fit the full span and centre together; smaller boards have wider margins.
    spans = np.arange(590, 761, 2)[:, None, None]
    centers = center + np.arange(-7, 8)[:, None]
    expected = np.rint(centers + spans*np.linspace(-.5,.5,n)).astype(int)
    smooth = cv2.GaussianBlur(profile[None,:],(7,1),1.3)[0]
    scores = np.minimum(smooth[expected], 38).mean(axis=2)
    target = expected[np.unravel_index(scores.argmax(),scores.shape)]
    nearby = target[:,None] + np.arange(-5,6)
    peaks = target + profile[nearby].argmax(axis=1)-5
    ok = profile[peaks] > 7
    if ok.sum() < .58*n:
        return None
    idx = np.arange(n)
    step, start = np.polyfit(idx[ok],peaks[ok],1)
    ok &= np.abs(start+idx*step-peaks) < 2.4
    if ok.sum() < .58*n:
        return None
    step, start = np.polyfit(idx[ok],peaks[ok],1)
    return float(start),float(step),float(scores.max()*ok.mean())


def detect_grid(gray):
    vertical = cv2.morphologyEx(gray[75:803],cv2.MORPH_BLACKHAT,np.ones((1,11),np.uint8))
    horizontal = cv2.morphologyEx(gray[:,125:852],cv2.MORPH_BLACKHAT,np.ones((11,1),np.uint8))
    px,py = vertical.mean(axis=0),horizontal.mean(axis=1)
    matches = []
    for n in (9,13,19):
        x,y = axis(px,488,n),axis(py,439,n)
        if x and y and abs(x[1]-y[1])<1.2:
            matches.append((min(x[2],y[2]),n,x,y))
    if not matches:
        raise ValueError('等待完整的 9、13 或 19 路棋盘')
    _,n,x,y = max(matches)
    return Grid(x[0],y[0],x[1],y[1],n)


# Sample away from the grid's central cross, star dots and last-move marks.
dy, dx = np.mgrid[-10:11, -10:11]
ring = (dx**2+dy**2 >= 5**2) & (dx**2+dy**2 <= 10**2) & (abs(dx)>1) & (abs(dy)>1)
@lru_cache(maxsize=3)
def samples(n):
    rows, cols = np.indices((n,n))
    return ((cols.reshape(-1,1)+dx[ring]/28).astype(np.float32),
            (rows.reshape(-1,1)+dy[ring]/28).astype(np.float32))


def preview(frame, grid, p):
    # A mouse preview is a solid half-spacing square. A real stone covers
    # the outer samples too, even when a last-move triangle obscures its centre.
    x,y,d = grid.at(p)
    pad = round(.15*d)
    core = frame[y-pad:y+pad+1, x-pad:x+pad+1]
    if not ((core.max(axis=2)<75).mean()>.95 or (core.min(axis=2)>195).mean()>.95):
        return False
    offsets = np.array([-.19,-.13,.13,.19])*d
    near = np.rint(offsets).astype(int)
    far = round(.395*d)
    edges = np.stack([frame[y+near,x-far],frame[y+near,x+far],
                      frame[y-far,x+near],frame[y+far,x+near]]).astype(np.int16)
    b,g,r = cv2.split(edges)
    wood = (r-b>42) & (g-b>22) & (r>170)
    return bool(np.all(wood.sum(axis=1)>=3))


def stones(frame, grid):
    xs,ys = samples(grid.n)
    pixels = cv2.remap(frame, grid.x+grid.dx*xs, grid.y+grid.dy*ys,
                       cv2.INTER_LINEAR).astype(np.int16)
    b,g,r = cv2.split(pixels)
    black = (np.maximum.reduce((b,g,r)) < 124).mean(axis=1)
    white = ((np.minimum.reduce((b,g,r)) > 141) &
             (np.ptp(pixels, axis=2) < 44)).mean(axis=1)
    wood = ((r-b > 42) & (g-b > 22) & (r > 170)).mean(axis=1)
    result = np.full(grid.n**2, '?')
    result[wood > .71] = '.'
    result[black > .70] = 'B'
    result[white > .70] = 'W'
    # Check even apparent stones: at some scales the square fills >70% of
    # the inner ring. Never restore a hidden point from a previous frame.
    for p in np.flatnonzero((wood > .06) & (wood <= .71)):
        if preview(frame, grid, int(p)):
            result[p] = '.'
    if np.any(result == '?'):
        raise ValueError('等待遮挡或落子动画结束')
    return ''.join(result)


def players(f):
    # Ranked games put the colour tokens and clocks further right and lower
    # than AI games. Require both tokens and the active clock in one layout.
    seen = False
    for y, badges, top, timers in ((111,(1062,1340),194,(990,1326)),
                                  (101,(1041,1317),184,(970,1305))):
        values = [np.median(f[y-4:y+5,x-4:x+5],axis=(0,1)) for x in badges]
        if any(np.ptp(v)>32 for v in values):
            continue
        left,right = (v.mean() for v in values)
        if min(left,right)>100 or max(left,right)<165:
            continue
        seen = True
        mine = 'B' if left < right else 'W'
        clocks = []
        for x in timers:
            b,g,r = cv2.split(f[top:top+41,x:x+85].astype(np.int16))
            clocks.append(np.count_nonzero((r-b>70) & (g-b>36)))
        if max(clocks)>=310 and abs(clocks[0]-clocks[1])>=175:
            return mine, mine if clocks[0]>clocks[1] else other(mine)
    raise ValueError('等待行棋指示' if seen else '等待双方棋色标记')


def read(frame):
    h,w = frame.shape[:2]
    height = round(w*9/16)
    offset = h-height
    if w < 700 or not -1 <= offset <= 130:
        raise ValueError('请展开横屏围棋对局')
    offset = max(0, offset)
    f = cv2.resize(frame[offset:], (1492,839), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    g = detect_grid(gray)
    grid = Grid(g.x*w/1492, offset+g.y*(h-offset)/839, g.dx*w/1492, g.dy*(h-offset)/839, g.n)
    mine, turn = players(f)
    board = stones(frame, grid)
    return Position(board, turn, mine), grid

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


def axis(profile, center, n, extent=780):
    # Fit the full span and centre together; smaller boards have wider margins.
    spans = np.arange(round(.73*extent), round(.99*extent)+1, 2)[:, None, None]
    centers = center + np.arange(-24, 25)[:, None]
    expected = np.rint(centers + spans*np.linspace(-.5,.5,n)).astype(int)
    smooth = cv2.GaussianBlur(profile[None,:],(7,1),1.3)[0]
    scores = np.minimum(smooth[expected.clip(0,len(profile)-1)], 38).mean(axis=2)
    target = expected[np.unravel_index(scores.argmax(),scores.shape)]
    nearby = target[:,None] + np.arange(-5,6)
    peaks = target + profile[nearby.clip(0,len(profile)-1)].argmax(axis=1)-5
    if peaks.min()<0 or peaks.max()>=len(profile): return None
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


def board_bounds(f):
    # Estimate the wooden square separately from the player panel.
    b,g,r = cv2.split(f[:,:960:2].astype(np.int16))
    wood = (r-b>42) & (g-b>22) & (r>170)
    xs = np.flatnonzero(wood.mean(axis=0)>.32)*2
    ys = np.flatnonzero(wood.mean(axis=1)>.27)
    if xs.size and ys.size:
        w,h = int(np.ptp(xs))+2,int(np.ptp(ys))+1
        if 600 <= min(w,h) and abs(w-h)<32:
            return (int(xs[0])+w//2,int(ys[0])+h//2,(w+h)//2)
    return 488,439,780


def grid_candidates(gray, bounds=(488,439,780)):
    cx,cy,size = bounds
    half = round(.47*size)
    vertical = cv2.morphologyEx(gray[max(0,cy-half):cy+half],cv2.MORPH_BLACKHAT,np.ones((1,11),np.uint8))
    horizontal = cv2.morphologyEx(gray[:,max(0,cx-half):cx+half],cv2.MORPH_BLACKHAT,np.ones((11,1),np.uint8))
    px,py = vertical.mean(axis=0),horizontal.mean(axis=1)
    matches = []
    for n in (9,13,19):
        x,y = axis(px,cx,n,size),axis(py,cy,n,size)
        if not x or not y or abs(x[1]-y[1])*(n-1)>9:
            continue
        grid = Grid(x[0],y[0],x[1],y[1],n)
        # Allow uneven margins, but keep both outer lines inside the wood.
        def valid(a,center,length):
            end = a[0]+(n-1)*a[1]
            return (a[0]>=0 and end<length and
                    abs((a[0]+end)/2-center)<=26 and
                    max(center-a[0],end-center)<=size/2+2)
        if not valid(x,cx,len(px)) or not valid(y,cy,len(py)):
            continue
        # A false 9-line fit on a 19-line board skips eight full lines
        # on each axis. Never retry it when a stone on the real grid is hidden.
        def extra_lines(profile,a):
            mid = np.rint(a[0]+(np.arange(n-1)+.5)*a[1]).astype(int)
            peaks = profile[mid[:,None]+np.arange(-2,3)].max(axis=1)
            return np.mean(peaks>7) >= .75
        if n==9 and extra_lines(px,x) and extra_lines(py,y):
            continue
        matches.append((min(x[2],y[2]),n,grid))
    if not matches:
        raise ValueError('等待完整的 9、13 或 19 路棋盘')
    return [grid for _,_,grid in sorted(matches,reverse=True)]


def detect_grid(gray):
    return grid_candidates(gray)[0]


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


def read(frame, preferred=None):
    h,w = frame.shape[:2]
    height = round(w*9/16)
    offset = h-height
    if w < 700 or not -1 <= offset <= 130:
        raise ValueError('请展开横屏围棋对局')
    offset = max(0, offset)
    f = cv2.resize(frame[offset:], (1492,839), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    candidates = grid_candidates(gray,board_bounds(f))
    mine, turn = players(f)
    candidates.sort(key=lambda g:g.n!=preferred)
    for g in candidates:
        grid = Grid(g.x*w/1492, offset+g.y*(h-offset)/839, g.dx*w/1492, g.dy*(h-offset)/839, g.n)
        try:
            board = stones(frame, grid)
        except ValueError:
            continue
        return Position(board, turn, mine), grid
    raise ValueError('等待遮挡或落子动画结束')


class BoardReader:
    """Keep the size across resizes, but refit coordinates every frame."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.locked = self.pending = None
        self.count = 0

    def read(self, key, frame):
        if key != self.key:
            self.reset()
            self.key = key
        try:
            pos,grid = read(frame,self.locked)
        except ValueError:
            self.count = 0
            raise
        self.count = self.count+1 if self.pending==pos.n else 1
        self.pending = pos.n
        if self.locked is None and self.count>=2:
            self.locked = pos.n
        if self.locked is not None and pos.n!=self.locked:
            if self.count<4:
                raise ValueError('正在确认棋盘路数…')
            self.locked = pos.n
        return pos,grid

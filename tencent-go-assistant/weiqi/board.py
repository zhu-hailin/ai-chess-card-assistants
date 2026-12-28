"""Read Tencent Go's landscape 9/13/19-line AI table. Coordinates run from top left."""
from dataclasses import dataclass
from math import isqrt
from functools import lru_cache
import logging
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


def preview(frame, grid, p, hovered=False):
    """Confirm an axis-aligned cursor square, including off-centre previews."""
    x,y,d = grid.at(p)
    radius = round(.55*d)
    left,top = max(0,x-radius),max(0,y-radius)
    patch = frame[top:y+radius+1,left:x+radius+1].astype(np.int16)
    cx,cy = x-left,y-top
    b,g,r = cv2.split(patch)
    wood = (r-b>42) & (g-b>22) & (r>170)
    # A translucent white/black overlay reduces the wood's colour contrast
    # even where a grid line crosses it. Estimate the wood locally.
    if wood.sum()<.12*patch.shape[0]*patch.shape[1]:
        return False
    contrast = r-b
    reference = np.percentile(contrast[wood],80)
    limit = .73 if hovered else .64
    ink = ((contrast < reference*limit) & (contrast >= -14)
           & (g>=b-15) & (r>=g-15))
    # Remove grid-line spurs without rounding the four corners of a square.
    side = max(3,round(.15*d)|1)
    mask = cv2.morphologyEx(ink.astype(np.uint8),cv2.MORPH_OPEN,
                            np.ones((side,side),np.uint8))
    shapes,_ = cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    for shape in shapes:
        if cv2.pointPolygonTest(shape,(int(cx),int(cy)),False)<0:
            continue
        l,t,w,h = cv2.boundingRect(shape)
        right,bot = l+w,t+h
        if not (.37*d<=min(w,h)<=max(w,h)<=.74*d and abs(w-h)<=max(2,.08*d)):
            continue
        if min(l,t,len(mask[0])-right,len(mask)-bot)<1:
            continue
        # Round stones and marked stones do not fill the bounding corners.
        fill = cv2.contourArea(shape)/((w-1)*(h-1))
        # Rounded antialiased corners can produce two vertices per corner.
        tolerance = max(1.25,.06*min(w,h)) if hovered else .045*min(w,h)
        polygon = cv2.approxPolyDP(shape,tolerance,True)
        if fill<(.85 if hovered else .91) or len(polygon)!=4 or not cv2.isContourConvex(polygon):
            continue
        if ink[t:bot,l:right].mean()<(.89 if hovered else .93):
            continue
        borders = (wood[t:bot,l-1],wood[t:bot,right],wood[t-1,l:right],wood[bot,l:right])
        if sum(side.mean()>.5 for side in borders)<3:
            continue
        # A colour-tinted obstruction must not be mistaken for a preview.
        # Estimate the neutral overlay colour away from grid lines.
        inner = patch[t:bot,l:right]
        src = np.median(patch[wood],axis=0)
        dest = np.median(inner,axis=(0,1))
        opacity = 1-(dest[2]-dest[0])/max(1,src[2]-src[0])
        if opacity<(.26 if hovered else .35):
            continue
        tint = (dest-(1-opacity)*src)/opacity
        if np.ptp(tint)<52 and (tint.mean()<90 or tint.mean()>170):
            return True
    return False


class UnclearPoints(ValueError):
    def __init__(self,grid,indices):
        self.points = tuple(coord(int(i),grid.n) for i in indices)
        super().__init__('等待遮挡或落子动画结束')


def changed_points(frame,previous,grid):
    # Integral image of exact pixel differences, including the preview edges.
    diff = cv2.absdiff(frame,previous)
    mask = cv2.bitwise_not(cv2.inRange(diff,(0,0,0),(0,0,0)))
    sums = cv2.integral(mask//255)
    i = np.arange(grid.n**2)
    x = np.rint(grid.x+grid.dx*(i%grid.n)).astype(int)
    y = np.rint(grid.y+grid.dy*(i//grid.n)).astype(int)
    r = round(.47*min(grid.dx,grid.dy))+1
    l,t = np.maximum(x-r,0),np.maximum(y-r,0)
    right,bot = np.minimum(x+r+1,frame.shape[1]),np.minimum(y+r+1,frame.shape[0])
    return np.flatnonzero(sums[bot,right]-sums[bot,l]-sums[t,right]+sums[t,l])


def hover_points(grid, cursors):
    # Positions immediately before and after capture, in client coordinates.
    points = set()
    for x,y in cursors:
        col,row = round((x-grid.x)/grid.dx),round((y-grid.y)/grid.dy)
        if 0<=col<grid.n and 0<=row<grid.n:
            points.add(row*grid.n+col)
    return points


def stones(frame, grid, previous=None, indices=None, cursors=()):
    xs,ys = samples(grid.n)
    if indices is None:
        indices = np.arange(grid.n**2)
    else:
        if not len(indices):
            return previous
        xs,ys = xs[indices],ys[indices]
    pixels = cv2.remap(frame, grid.x+grid.dx*xs, grid.y+grid.dy*ys,
                       cv2.INTER_LINEAR).astype(np.int16)
    b,g,r = cv2.split(pixels)
    black = (np.maximum.reduce((b,g,r)) < 124).mean(axis=1)
    white = ((np.minimum.reduce((b,g,r)) > 141) &
             (np.ptp(pixels, axis=2) < 44)).mean(axis=1)
    wood = ((r-b > 42) & (g-b > 22) & (r > 170)).mean(axis=1)
    result = np.full(len(indices), '?')
    result[wood > .71] = '.'
    result[black > .70] = 'B'
    result[white > .70] = 'W'
    # A large square can cover the whole inner ring. Probe beyond it on
    # four sides, but inside a normal round stone. Only inspect candidates.
    occupied = np.flatnonzero((result=='B') | (result=='W'))
    inspect = (wood > .06) & (wood <= .71)
    if len(occupied):
        cells = indices[occupied]
        x = np.rint(grid.x+grid.dx*(cells%grid.n)).astype(int)
        y = np.rint(grid.y+grid.dy*(cells//grid.n)).astype(int)
        d = min(grid.dx,grid.dy)
        far,near = round(.405*d),round(.115*d)
        edge = frame[(y[:,None]+np.array([near,-near,far,-far])).clip(0,frame.shape[0]-1),
                     (x[:,None]+np.array([far,-far,near,-near])).clip(0,frame.shape[1]-1)].astype(np.int16)
        b,g,r = cv2.split(edge)
        inspect[occupied] |= ((r-b>42)&(g-b>22)&(r>170)).sum(axis=1)>=2
    hovered = hover_points(grid,cursors)
    if hovered:
        inspect |= np.isin(indices,list(hovered))
    for i in np.flatnonzero(inspect):
        p = int(indices[i])
        if preview(frame, grid, p, p in hovered):
            result[i] = '.'
    if np.any(result == '?'):
        raise UnclearPoints(grid,indices[result=='?'])
    if previous is not None:
        merged = np.array(list(previous))
        merged[indices] = result
        return ''.join(merged)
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


def read(frame, preferred=None, anchor=None, full=False, cursors=()):
    h,w = frame.shape[:2]
    height = round(w*9/16)
    offset = h-height
    if w < 700 or not -1 <= offset <= 130:
        raise ValueError('请展开横屏围棋对局')
    offset = max(0, offset)
    f = cv2.resize(frame[offset:], (1492,839), interpolation=cv2.INTER_LINEAR)
    mine, turn = players(f)
    # Skip fitting only for a small change on the last confirmed geometry.
    # A new position is checked independently on the following frame.
    if anchor:
        old_frame,old,grid = anchor
        changed = changed_points(frame,old_frame,grid)
        if not full and len(changed)<=max(6,grid.n**2//8):
            try:
                board = stones(frame,grid,old.board,changed,cursors)
                return Position(board,turn,mine),grid
            except UnclearPoints:
                pass
    gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
    try:
        candidates = grid_candidates(gray,board_bounds(f))
    except ValueError:
        # A dense endgame can hide the lines. Require most pixels around
        # previous stones to be unchanged and reclassify every point.
        if not anchor or len(changed)>grid.n**2//8:
            raise
        occupied = {i for i,c in enumerate(old.board) if c!='.'}
        if len(occupied.difference(changed)) < grid.n**2//2:
            raise
        return Position(stones(frame,grid,cursors=cursors),turn,mine),grid
    candidates.sort(key=lambda g:g.n!=preferred)
    unclear = None
    for g in candidates:
        grid = Grid(g.x*w/1492, offset+g.y*(h-offset)/839, g.dx*w/1492, g.dy*(h-offset)/839, g.n)
        try:
            board = stones(frame, grid, cursors=cursors)
        except UnclearPoints as exc:
            if unclear is None:
                unclear = exc
            if grid.n==preferred:
                break
            continue
        except ValueError:
            continue
        return Position(board, turn, mine), grid
    if unclear:
        raise unclear
    raise ValueError('等待遮挡或落子动画结束')


class BoardReader:
    """Lock confirmed geometry, periodically verify it and refit after errors."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.key = self.locked = self.pending = None
        self.count = self.failures = self.tick = 0
        self.anchor = self.last = self.shape = None

    def read(self, key, frame, cursors=()):
        if key != self.key:
            self.reset()
            self.key = key
        if self.shape != frame.shape:
            self.anchor = self.last = None
            self.shape = frame.shape
        self.tick += 1
        # Independently check new positions on their second frame.
        full = self.tick%8==0 or self.failures>0 or self.last is None or self.anchor is None or self.last!=self.anchor[1]
        try:
            pos,grid = read(frame,self.locked,self.anchor,full,cursors)
        except ValueError as exc:
            self.count = 0
            self.failures += 1
            self.last = None
            if self.failures==3:
                self.anchor = None
            if self.failures in (1,3,8) or self.failures%30==0:
                pts = getattr(exc,'points',())
                logging.info('识别等待 %d 帧 %s 窗口 %dx%d 交点 %d %s',
                             self.failures,exc,frame.shape[1],frame.shape[0],len(pts),
                             ' '.join(pts[:16]))
            raise
        if self.failures:
            logging.info('重新定位成功 %d路 此前失败 %d 帧',pos.n,self.failures)
            self.failures = 0
        self.count = self.count+1 if self.pending==pos.n else 1
        self.pending = pos.n
        if self.locked is None and self.count>=2:
            self.locked = pos.n
        if self.locked is not None and pos.n!=self.locked:
            if self.count<4:
                self.anchor = self.last = None
                raise ValueError('正在确认棋盘路数…')
            self.locked = pos.n
        if pos==self.last and (full or self.anchor is None or grid!=self.anchor[2]):
            self.anchor = (frame.copy(),pos,grid)
        self.last = pos
        return pos,grid

"""15x15 wood board in the portrait WeChat mini program."""
from dataclasses import dataclass
import cv2
import numpy as np

TITLES = {'欢乐五子棋'}
EMPTY = '.' * 225
FILES = 'ABCDEFGHIJKLMNO'


def coord(p):
    return FILES[p % 15] + str(15 - p // 15)


@dataclass(frozen=True)
class Grid:
    x: float
    y: float
    dx: float
    dy: float

    def at(self, p):
        return (round(self.x + p%15*self.dx), round(self.y + p//15*self.dy),
                round(min(self.dx, self.dy)))


@dataclass(frozen=True)
class Position:
    board: str
    mine: str
    last: int | None

    @property
    def turn(self):
        return 'B' if self.board.count('B') == self.board.count('W') else 'W'


def fit(profile, origin):
    # Work on a normalized 520px-wide surface. Fit actual grid lines, not
    # just the board edges, since the title bar changes with Windows DPI.
    indices, peaks = [], []
    for i in range(15):
        x = round(origin + i*34.1)
        area = profile[x-7:x+8]
        if len(area)!=15:
            continue
        k = int(area.argmax())
        if area[k] > 8 and area[k] - np.median(area) > 5:
            indices.append(i)
            peaks.append(x-7+k)
    if len(indices)<9:
        raise ValueError('等待完整的 15 路棋盘')
    step,start = np.polyfit(indices, peaks, 1)
    if abs(step-34.1)>.65 or np.median(np.abs(np.array(indices)*step+start-peaks))>1.25:
        raise ValueError('正在校准棋盘')
    return float(start), float(step)


def locate(frame):
    h,w = frame.shape[:2]
    if not 1.48 < h/w < 2.4:
        raise ValueError('请打开竖屏对局')
    scale = w/520
    f = cv2.resize(frame, (520,round(h/scale)), interpolation=cv2.INTER_LINEAR)
    b,g,r = cv2.split(f.astype(np.int16))
    wood = (r-b>31) & (g-b>10) & (r>145)
    # Estimate the longest wood-coloured band, bridging rows full of stones.
    signal = (wood.mean(axis=1)>.32).astype(np.uint8)
    band = cv2.morphologyEx(signal[:,None],cv2.MORPH_CLOSE,np.ones((31,1),np.uint8))
    bounds = np.flatnonzero(np.diff(np.r_[0,band[:,0],0])).reshape(-1,2)
    if not len(bounds):
        raise ValueError('等待微信「欢乐五子棋」对局')
    top,bottom = max(bounds,key=lambda pair: pair[1]-pair[0])
    if not 482 <= bottom-top <= 528:
        raise ValueError('请保持木纹棋盘完整可见')
    gray = cv2.cvtColor(f,cv2.COLOR_BGR2GRAY)
    # A directional black hat removes texture and broad dark stone interiors.
    vert = cv2.morphologyEx(gray[top:bottom],cv2.MORPH_BLACKHAT,np.ones((1,9),np.uint8))
    horiz = cv2.morphologyEx(gray[:,15:504],cv2.MORPH_BLACKHAT,np.ones((9,1),np.uint8))
    x,dx = fit(vert.mean(axis=0),21)
    y,dy = fit(horiz.mean(axis=1),top+16)
    return Grid(x*scale,y*scale,dx*scale,dy*scale)


def seat(frame, grid):
    # Identify only the two small colour tokens, not profile images or names.
    cx,cy,_ = grid.at(112)
    d = grid.dx
    def token(rx,ry):
        x,y = round(cx+rx*d),round(cy+ry*d)
        pad = max(2,round(.14*d))
        if not (pad <= x < frame.shape[1]-pad and pad <= y < frame.shape[0]-pad):
            return None
        color=np.median(frame[y-pad:y+pad+1,x-pad:x+pad+1],axis=(0,1))
        if np.ptp(color)<25:
            if max(color)<98:
                return 'B'
            if min(color)>175:
                return 'W'
        return None
    # Timed matches show our colour above the avatar, AI games below the
    # board next to the name. Check the matching pair rather than the avatar.
    for lower,upper in [((5.64,8.34),(-6.75,-9.28)), ((5.55,10.12),(-6.79,-9.42))]:
        mine,opponent = token(*lower), token(*upper)
        if mine and opponent and mine!=opponent:
            return mine
    raise ValueError('等待双方执色标记')


iy,ix = np.indices((15,15))
y,x = np.mgrid[-12:13,-12:13]
# Avoid last-move cross, star dots, grid lines, and small square previews.
ring = (x*x+y*y>=8**2) & (x*x+y*y<=12**2) & (abs(x)>2) & (abs(y)>2)
SX = (ix.reshape(-1,1)+x[ring]/34).astype(np.float32)
SY = (iy.reshape(-1,1)+y[ring]/34).astype(np.float32)
inside = (x*x+y*y<9**2)
MX = (ix.reshape(-1,1)+x[inside]/34).astype(np.float32)
MY = (iy.reshape(-1,1)+y[inside]/34).astype(np.float32)


def square_preview(frame, grid, p):
    x,y,d = grid.at(p)
    k = round(.15*d)
    core = frame[y-k:y+k+1,x-k:x+k+1]
    if not ((core.max(axis=2)<80).mean()>.92 or (core.min(axis=2)>195).mean()>.92):
        return False
    offsets=np.rint(np.array([-.18,-.12,.12,.18])*d).astype(int)
    edge=round(.38*d)
    b,g,r=cv2.split(np.stack([frame[y+offsets,x-edge],frame[y+offsets,x+edge],
                             frame[y-edge,x+offsets],frame[y+edge,x+offsets]]).astype(np.int16))
    wood=(r-b>35)&(g-b>13)&(r>135)
    return bool(np.all(wood.sum(axis=1)>=3))


def stones(frame, grid):
    def sample(xs,ys):
        return cv2.remap(frame,grid.x+xs*grid.dx,grid.y+ys*grid.dy,
                         cv2.INTER_LINEAR).astype(np.int16)
    pixels = sample(SX,SY)
    b,g,r = cv2.split(pixels)
    dark = (pixels.max(axis=2)<120).mean(axis=1)
    light = ((pixels.min(axis=2)>144)&(np.ptp(pixels,axis=2)<34)).mean(axis=1)
    wood = ((r-b>35)&(g-b>13)&(r>135)).mean(axis=1)
    result = np.full(225,'?')
    result[wood>.76] = '.'
    result[dark>.77] = 'B'
    result[light>.77] = 'W'
    for p in np.flatnonzero((wood>.04)&(wood<=.76)):
        if square_preview(frame,grid,int(p)):
            result[p]='.'
    if np.any(result=='?'):
        raise ValueError('等待落子或遮挡结束')
    b,g,r = cv2.split(sample(MX,MY))
    marks = np.flatnonzero(((r-g>58)&(r-b>58)&(abs(g-b)<28)&(r>155)).mean(axis=1)>.05)
    if len(marks)>1:
        raise ValueError('等待棋局稳定')
    last = int(marks[0]) if len(marks) and result[marks[0]]!='.' else None
    return ''.join(result),last


def read(frame):
    grid = locate(frame)
    mine = seat(frame,grid)
    board,last = stones(frame,grid)
    pos = Position(board,mine,last)
    if board.count('B')-board.count('W') not in (0,1) or (last is not None and board[last]==pos.turn):
        raise ValueError('正在核对落子顺序')
    return pos,grid

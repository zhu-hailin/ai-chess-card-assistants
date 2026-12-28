"""Offline checks and optional in-memory tests on a visible empty Tencent AI board."""
import sys
from pathlib import Path
import cv2
import numpy as np
from board import EMPTY, FILES, TITLES, Position, Grid, coord, point, play, read, stones
from kata import Record


def rules():
    assert all(point(coord(p))==p for p in range(361))
    assert coord(60)=='D16' and coord(72)=='Q16' and coord(300)=='Q4'
    record = Record(Position(EMPTY,'B','W'))
    assert record.query(1)['moves']==[]
    b = play(EMPTY,'B',0)
    record.advance(Position(b,'W','W'))
    assert record.query(2)['moves']==[('B','A19')]
    b = play(b,'W',1)
    record.advance(Position(b,'B','W'))
    assert record.query(3)['moves']==record.moves
    b = play(b,'B',72)
    captured = play(b,'W',19)
    assert captured[0]=='.'
    half = list(captured)
    half[0]='B'
    try:
        record.advance(Position(''.join(half),'B','W'))
    except ValueError:
        assert len(record.moves)==2
    else:
        raise AssertionError('accepted an incomplete capture')
    record.advance(Position(captured,'B','W'))
    assert len(record.moves)==4 and record.query(4)['moves']==record.moves
    record.advance(Position(captured,'W','W'))
    assert record.query(5)['moves'][-1]==('B','pass')
    try:
        play(captured,'B',0)
    except ValueError:
        pass
    else:
        raise AssertionError('suicide')
    record.advance(Position(EMPTY,'B','W'))
    assert record.moves==[]
    print('PASS coordinates, capture, missed frame, pass, both turns, reset')


def check_preview():
    for d in (20,26,35,40,52,70):
        grid = Grid(d,d,d,d)
        board = np.full((20*d,20*d,3),(145,202,232),np.uint8)
        for i in range(d,20*d,d):
            cv2.line(board,(i,d),(i,19*d),(50,69,87),max(1,d//22))
            cv2.line(board,(d,i),(19*d,i),(50,69,87),max(1,d//22))
        for p in (point('T3'),point('D16'),point('A1'),point('T19'),point('K10')):
            x,y,_ = grid.at(p)
            for color in (0,255):
                frame = board.copy()
                pad = round(.25*d)
                shift = round(.05*d)
                frame[y-pad:y+pad+1,x-pad+shift:x+pad+1+shift] = color
                assert stones(frame,grid)==EMPTY, (d,coord(p),color)
                cv2.circle(frame,(x,y),round(.47*d),(color,)*3,-1)
                expected = 'W' if color else 'B'
                assert stones(frame,grid)[p]==expected
        frame = board.copy()
        frame[y-d//3:y+d//3,x-d//3:x+d//3] = (93,38,180)
        try:
            stones(frame,grid)
        except ValueError:
            continue
        raise AssertionError('real obstruction accepted')
    print('PASS black/white previews, real stones and obstruction')


def test_frame(frame):
    pos, grid = read(frame)
    print('Live:',pos.mine,pos.turn,pos.board.count('B'),pos.board.count('W'))
    if pos.board != EMPTY:
        raise ValueError('此测试需要空盘')
    for width in (960, 1280, 1492, 1920):
        f = cv2.resize(frame,(width,round(width*frame.shape[0]/frame.shape[1])))
        start, g = read(f)
        assert start==pos
        expected = list(EMPTY)
        for p in range(361):
            if (p%19+3*(p//19))%5 not in (0,1):
                continue
            x,y,d = g.at(p)
            v = 28 if p%2==0 else 235
            expected[p] = 'B' if v==28 else 'W'
            cv2.circle(f,(x,y),round(.47*d),(v,v,v),-1,cv2.LINE_AA)
            cv2.circle(f,(x,y),round(.12*d),(23,30,215),-1)
        current,g2 = read(f)
        assert current.board==''.join(expected) and current.turn==pos.turn
        assert max(abs(g.at(p)[i]-g2.at(p)[i]) for p in range(361) for i in (0,1))<=2
        x,y,d = g.at(180)
        f[y-d:y+d,x-d:x+d]=(100,50,170)
        try:
            read(f)
        except ValueError:
            pass
        else:
            raise AssertionError('covered board accepted')
        print('PASS',width,'stones',361-expected.count('.'),'and occlusion')


def verify_overlay():
    from unittest.mock import patch
    from assistant_go import Ring, tk, capture, ct, wt
    root = tk.Tk()
    root.geometry('80x80+10+10')
    root.attributes('-topmost',True)
    game = tk.Toplevel(root)
    game.overrideredirect(True)
    game.attributes('-topmost',True)
    game.geometry('530x325+630+210')
    root.update()
    u = capture.u
    key = (u.GetParent(game.winfo_id()),1)
    mark = Ring(root,TITLES)
    try:
        with patch('marks.capture.target',return_value=key), patch.object(u,'GetForegroundWindow',return_value=key[0]):
            for x,y in [(630,210),(405,345)]:
                game.geometry(f'530x325+{x}+{y}')
                root.update()
                state = (key,530,325,0,(253,129,32))
                for _ in range(3):
                    mark.update(state)
                    root.update()
                pt = wt.POINT()
                assert u.ClientToScreen(mark.canvas.winfo_id(),ct.byref(pt))
                box = mark.canvas.coords(mark.canvas.find_all()[0])
                assert abs(pt.x+(box[0]+box[2])/2-x-253)<1
                assert abs(pt.y+(box[1]+box[3])/2-y-129)<1
                for dx in (0,14):
                    hit = u.WindowFromPoint(wt.POINT(x+253+dx,y+129))
                    assert u.GetAncestor(hit,2)==key[0]
                mark.hide()
                root.update()
                assert not mark.win.winfo_ismapped()
    finally:
        root.destroy()
    print('PASS ring, relocation, hit test, hide')


if __name__=='__main__':
    rules()
    check_preview()
    if '--empty-window' in sys.argv:
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
        import capture
        key = capture.find(TITLES)
        assert key
        test_frame(capture.capture(key,TITLES))
    if '--overlay' in sys.argv:
        verify_overlay()

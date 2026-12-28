"""Offline checks and optional in-memory tests on a visible empty Tencent AI board."""
import sys
from pathlib import Path
import cv2
import numpy as np
from board import other, EMPTY, FILES, TITLES, Position, Grid, coord, point, play, read, stones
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
    record.advance(Position(captured,'W','W'),confirmed_pass=True)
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


def judgment():
    import json
    import queue
    from kata import Engine
    from unittest import TestCase
    check = TestCase()
    board = list(EMPTY)
    for k in ('A18','B19','C18'):
        board[point(k)]='B'
    for k in ('A17','C17','B16','B18'):
        board[point(k)]='W'
    before = Position(''.join(board),'B','B')
    after = Position(play(before.board,'B',point('B17')),'W','B')
    record = Record(before)
    record.advance(after)
    with check.assertRaises(ValueError):
        record.advance(before)
    with check.assertRaises(ValueError):
        record.validate_move(point('B18'))
    with check.assertRaises(ValueError):
        Record(after).validate_move(point('B18'))
    assert record.current==after and record.moves==[('B','B17')]
    record.validate_move(point('Q16'))
    for c,p in [('W','Q16'),('B','Q15'),('W','B18')]:
        record.advance(Position(play(record.current.board,c,point(p)),other(c),'B'))
    assert record.moves[-1]==('W','B18')
    e=Engine.__new__(Engine)
    e.lines=queue.Queue()
    e.active=record.query(2)
    e.lines.put(json.dumps({'id':'1','error':'old query'}))
    with check.assertLogs(level='WARNING'):
        assert e.poll() is None and e.active['id']=='2'
    e.lines.put(json.dumps({'id':'2','rootInfo':{'currentPlayer':'W'}}))
    with check.assertRaisesRegex(ValueError,'行棋方'):
        e.poll()
    print('PASS ko, legal delayed recapture, stale errors and wrong engine turn')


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
                if d==26:
                    frame = board.copy()
                    frame[y-8:y+9,x-8:x+9] = color
                    assert stones(frame,grid)==EMPTY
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


def check_contours():
    # Large displaced previews, near edges as well as the centre.
    for d in (19,22,27,35,40,52):
        grid = Grid(d,d,d,d)
        base = np.full((20*d,20*d,3),(145,202,232),np.uint8)
        for i in range(1,20):
            cv2.line(base,(i*d,d),(i*d,19*d),(55,76,96),1)
            cv2.line(base,(d,i*d),(19*d,i*d),(55,76,96),1)
        for p in (0,8,18,39,60,121,170,289,342,360):
            x,y,_=grid.at(p)
            for color in (25,235):
                for rate in (.48,.56,.63):
                    for offset in (0,.08,.12):
                        r,off=round(rate*d/2),round(offset*d)
                        patch=base[y-r+off:y+r+off+1,x-r+off:x+r+off+1]
                        saved=patch.copy()
                        patch[:]=color
                        assert stones(base,grid,EMPTY,np.array([p]))==EMPTY,(d,p,color,rate,offset)
                        patch[:]=saved
                f=base.copy()
                cv2.circle(f,(x,y),round(.47*d),(color,)*3,-1,cv2.LINE_AA)
                assert stones(f,grid,EMPTY,np.array([p]))[p]==('B' if color==25 else 'W')
    print('PASS 1080 cursor squares and 120 round stones')


def late_game():
    from board import BoardReader, UnclearPoints, changed_points
    from unittest.mock import patch
    import random
    import logging
    from unittest import TestCase

    a = np.full((839,1492,3),128,np.uint8)
    a[48:830,98:879]=(145,202,232)
    a[94:110,1033:1050]=25
    a[94:110,1309:1325]=225
    a[190:215,980:1045]=(50,200,230)
    g = Grid(128,79,40,40)
    for i in range(19):
        cv2.line(a,(128+40*i,79),(128+40*i,799),(55,76,96),1)
        cv2.line(a,(128,79+40*i),(848,79+40*i),(55,76,96),1)
    def render(board):
        f = a.copy()
        for i,c in enumerate(board):
            if c!='.':
                x,y,_=g.at(i)
                cv2.circle(f,(x,y),19,(30,)*3 if c=='B' else (230,)*3,-1)
        return f
    def confirmed(reader,f,expected):
        for _ in range(2):
            pos,grid=reader.read(1,f)
            assert pos.board==expected
        return grid

    reader = BoardReader()
    # Two stones taken at once along the upper edge.
    before = list(EMPTY)
    for p in (0,1): before[p]='W'
    for p in (2,19): before[p]='B'
    before = ''.join(before)
    after = play(before,'B',20)
    grid = confirmed(reader,render(before),before)
    assert set(changed_points(render(after),render(before),grid))=={0,1,20}
    confirmed(reader,render(after),after)
    # Dense synthetic occupancy tests the reader independently of game rules.
    board = list(EMPTY)
    for j,p in enumerate(random.Random(7).sample(range(361),291)):
        board[p]='B' if j<144 else 'W'
    board = ''.join(board)
    dense = render(board)
    grid = confirmed(reader,dense,board)
    with patch('board.grid_candidates',side_effect=ValueError('lines hidden')):
        for _ in range(10):
            assert reader.read(1,dense)[0].board==board
    empty = board.index('.')
    x,y,d=grid.at(empty)
    f=dense.copy()
    f[y-5:y+14,x-5:x+14]=25
    assert reader.read(1,f)[0].board==board
    x,y,d=grid.at(180)
    f=dense.copy()
    f[y-16:y+16,x-16:x+16]=(100,50,170)
    with TestCase().assertLogs(level=logging.INFO) as logs:
        for _ in range(9):
            try:
                reader.read(1,f)
            except UnclearPoints as e:
                assert 'K10' in e.points
            else:
                raise AssertionError('hidden intersection accepted')
        assert reader.anchor is None
        confirmed(reader,dense,board)
        assert reader.anchor and reader.failures==0
    assert 'K10' in str(logs.output) and len(logs.output)==4
    confirmed(reader,cv2.resize(dense,(983,553)),board)
    print('PASS captures, 291 stones, hidden lines, shifted preview, diagnostics, recovery and resize')


def long_game():
    from board import BoardReader, other
    import random
    rng = random.Random(2026)
    base = np.full((839,1492,3),128,np.uint8)
    base[48:830,98:879]=(145,202,232)
    base[94:110,1033:1050]=25
    base[94:110,1309:1325]=225
    grid=Grid(128,79,40,40)
    for i in range(19):
        cv2.line(base,(128+40*i,79),(128+40*i,799),(55,76,96),1)
        cv2.line(base,(128,79+40*i),(848,79+40*i),(55,76,96),1)
    reader=BoardReader()
    board,turn=EMPTY,'B'
    record=Record(Position(board,turn,'B'))
    seen={board}
    high=0
    for step in range(361):
        f=base.copy()
        x=980 if turn=='B' else 1315
        f[190:215,x:x+65]=(50,200,230)
        for i,c in enumerate(board):
            if c!='.':
                x,y,_=grid.at(i)
                cv2.circle(f,(x,y),19,(30,)*3 if c=='B' else (230,)*3,-1)
        w=983 if step<250 else 1280
        f=cv2.resize(f,(w,round(w*9/16)))
        for _ in range(2):
            pos,_=reader.read(1,f)
            assert pos==Position(board,turn,'B'),step
        record.advance(pos)
        assert len(record.moves)==step
        high=max(high,361-board.count('.'))
        empties=[p for p,c in enumerate(board) if c=='.']
        rng.shuffle(empties)
        for p in empties:
            try:
                nxt=play(board,turn,p)
            except ValueError:
                continue
            if nxt not in seen:
                seen.add(nxt)
                board,turn=nxt,other(turn)
                break
        else:
            break
    assert step>=300
    print('PASS long game',step,'moves, max stones',high)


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
    judgment()
    check_preview()
    check_contours()
    late_game()
    if '--long' in sys.argv:
        long_game()
    if '--empty-window' in sys.argv:
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
        import capture
        key = capture.find(TITLES)
        assert key
        test_frame(capture.capture(key,TITLES))
    if '--overlay' in sys.argv:
        verify_overlay()

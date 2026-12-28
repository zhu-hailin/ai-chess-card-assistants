"""Offline multi-size Go checks, including actual local KataGo analysis."""
import os
import time
import cv2
import numpy as np
from assistant_go import board_image
from board import BoardReader, Position, coord, point, read, play
from kata import Record, Engine


def fixture(n, span):
    a = np.full((839,1492,3),128,np.uint8)
    a[48:830,98:879]=(145,202,232)
    a[94:110,1033:1050]=25
    a[94:110,1309:1325]=225
    a[190:215,980:1045]=(50,200,230)
    left,top=488-span//2,439-span//2
    def xy(p):
        return (left+round(p%n*span/(n-1)),top+round(p//n*span/(n-1)))
    for i in range(n):
        cv2.line(a,xy(i),xy(n*(n-1)+i),(55,76,96),2)
        cv2.line(a,xy(i*n),xy(i*n+n-1),(55,76,96),2)
    b=list('.'*n**2)
    for p in range(0,n*n,3):
        b[p]='B' if p%2 else 'W'
        val=33 if p%2 else 220
        cv2.circle(a,xy(p),round(.47*span/(n-1)),(val,)*3,-1)
    for w in (960,1492,1920):
        frame=cv2.resize(a,(w,round(w*9/16)))
        pos,grid=read(frame)
        assert pos.board==''.join(b) and pos.n==grid.n==n
        assert max(abs(grid.at(p)[j]-xy(p)[j]*w/1492) for p in range(n*n) for j in (0,1))<3
    assert board_image(''.join(b),460).size==(460,460)


def ranked():
    # Reproduce the 1620px client, 55px title bar and three played stones.
    a=np.full((966,1620,3),(224,234,224),np.uint8)
    a[108:956,104:952]=(145,202,232)
    for i in range(19):
        k=round(i*788/18)
        cv2.line(a,(134+k,138),(134+k,926),(50,69,87),2)
        cv2.line(a,(134,138+k),(922,138+k),(50,69,87),2)
    for x,val in ((528,30),(572,226),(792,30)):
        cv2.circle(a,(x,532),21,(val,)*3,-1)
    cv2.fillConvexPoly(a,np.array([[792,532],[811,532],[792,551]]),(245,)*3)
    for mine in 'WB':
        for x,c in ((1153,mine),(1455,'B' if mine=='W' else 'W')):
            cv2.circle(a,(x,178),8,(223,)*3 if c=='W' else (26,)*3,-1)
        for turn in 'WB':
            f=a.copy()
            x=1121 if turn==mine else 1487
            cv2.rectangle(f,(x-39,275),(x+39,306),(65,221,254),3)
            for w in (960,1620,1920):
                pos,grid=read(cv2.resize(f,(w,round(w*966/1620))))
                assert (pos.n,pos.mine,pos.turn)==(19,mine,turn)
                assert [(coord(i),v) for i,v in enumerate(pos.board) if v!='.']==[('K10','B'),('L10','W'),('Q10','B')]
        try:
            read(a)
        except ValueError as e:
            assert '行棋指示' in str(e)
        else:
            raise AssertionError('accepted missing clock')
    print('PASS ranked badges, three stones, both turns and missing clock')


def recognition():
    from unittest.mock import patch
    # Sparse 19-line openings used to look like empty 9-line boards.
    def opening(n,shift=0):
        a = np.full((839,1492,3),128,np.uint8)
        a[48:830,98+shift:879+shift]=(145,202,232)
        a[94:110,1033:1050]=25
        a[94:110,1309:1325]=225
        a[190:215,980:1045]=(50,200,230)
        span = {9:648,13:712,19:728}[n]
        def xy(i,j):
            return (488+shift+round(span*(i/(n-1)-.5)),439+round(span*(j/(n-1)-.5)))
        for i in range(n):
            cv2.line(a,xy(i,0),xy(i,n-1),(55,76,96),1)
            cv2.line(a,xy(0,i),xy(n-1,i),(55,76,96),1)
        radius = round(.47*span/(n-1))
        cv2.circle(a,xy(n//2,n//2),radius,(33,)*3,-1)
        cv2.circle(a,xy(3,n-4),radius,(225,)*3,-1)
        return a

    for n in (9,13,19):
        for shift in (-32,0,40):
            f = opening(n,shift)
            for w in (800,960,1152,1492,1920):
                pos,g = read(cv2.resize(f,(w,round(w*9/16))))
                assert pos.n==n and pos.board[n*n//2]=='B' and pos.board[(n-4)*n+3]=='W', (n,shift,w)
                assert pos.board.count('.')==n*n-2
    big,small = opening(19),opening(9)
    reader = BoardReader()
    for _ in range(2):
        reader.read(1,big)
    assert reader.locked==19
    for _ in range(3):
        try:
            reader.read(1,small)
        except ValueError as exc:
            assert '路数' in str(exc)
        else:
            raise AssertionError('unstable size accepted')
    assert reader.read(1,small)[0].n==reader.locked==9
    assert reader.read(2,big)[0].n==19 and reader.locked is None
    reader.read(2,big)
    reader.reset()
    assert reader.locked is None
    pos,g = read(big)
    _,other = read(small)
    with patch('board.grid_candidates',return_value=[other,g]), patch(
            'board.stones',side_effect=[ValueError('blocked'),pos.board]) as sample:
        assert read(big)==(pos,g) and sample.call_count==2
    big[413:465,462:514]=(100,50,170)
    try:
        read(big,preferred=9)
    except ValueError as exc:
        assert '遮挡' in str(exc)
    else:
        raise AssertionError('occlusion accepted as another board')
    print('PASS sparse openings, resizing, relocation, size lock, fallback and occlusion')


def verify():
    recognition()
    ranked()
    record=Record(Position('.'*361,'B','W'))
    for n in (9,13,19):
        assert all(point(coord(i,n),n)==i for i in range(n*n))
        for span in (648,712,728):
            fixture(n,span)
        b=play('.'*n**2,'B',0)
        b=play(b,'W',1)
        assert play(b,'W',n)[0]=='.'
        record.advance(Position('.'*n**2,'B','W'))
        assert record.query(1)['boardXSize']==n and not record.moves
        record.advance(Position(play('.'*n**2,'B',0),'W','W'))
        assert record.query(2)['moves']==[('B','A'+str(n))]
    print('PASS 27 boards, coordinates, rendering, captures and switch')
    engine=Engine(os.devnull)
    try:
        for n in (9,13,19):
            pos=Position(play('.'*n**2,'B',2*n+n-3),'W','W')
            query=Record(pos).query(n)
            assert query['boardXSize']==query['boardYSize']==n
            engine.replace(query)
            deadline=time.monotonic()+60
            prev=0
            while time.monotonic()<deadline:
                result=engine.poll()
                if result is None:
                    continue
                assert result.searching and len(result.ownership)==n*n
                play(pos.board,pos.turn,result.move)
                if prev and result.visits>max(prev,160):
                    break
                prev=result.visits
            else:
                raise AssertionError('missing streaming reports')
            print(n,coord(result.move,n),result.visits)
        engine.replace(None)
        assert engine.active is None
    finally:
        engine.close()


if __name__=='__main__':
    verify()

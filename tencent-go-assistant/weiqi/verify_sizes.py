"""Offline multi-size Go checks, including actual local KataGo analysis."""
import cv2
import numpy as np
from assistant_go import board_image
from board import Position, coord, point, read, play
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


def verify():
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
        assert record.query(1) is None and not record.moves
        record.advance(Position(play('.'*n**2,'B',0),'W','W'))
        assert record.query(2)['moves']==[('B','A'+str(n))]
    print('PASS 27 boards, coordinates, rendering, captures and switch')
    engine=Engine()
    try:
        for n in (9,13,19):
            pos=Position(play('.'*n**2,'B',2*n+n-3),'W','W')
            query=Record(pos).query(n)
            assert query['boardXSize']==query['boardYSize']==n
            result=engine.analyze(query)
            play(pos.board,pos.turn,result[0])
            print(n,coord(result[0],n),result[3])
    finally:
        engine.close()


if __name__=='__main__':
    verify()

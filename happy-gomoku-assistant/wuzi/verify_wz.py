"""Local regression checks. Does not send input to WeChat."""
from dataclasses import replace
import cv2
import numpy as np
from vision import Position, EMPTY, read, coord
from rapfi import finished, best


def make(black,white,side):
    b=list(EMPTY)
    for p in black: b[p]='B'
    for p in white: b[p]='W'
    return Position(''.join(b),side,None)


def tactics():
    assert best(Position(EMPTY,'B',None))==112
    assert best(Position(EMPTY,'W',None)) is None
    for offset,step in [(0,1),(0,15),(0,16),(14,14)]:
        four=[offset+i*step for i in range(4)]
        fillers=[19,41,115,183]
        attack=make(four,fillers,'B')
        defend=make(four,fillers[:-1],'W')
        expected=offset+4*step
        assert best(attack)==expected,coord(expected)
        assert best(defend)==expected,coord(expected)
        assert finished(make(four+[expected],fillers,'B').board)=='B'
    assert not finished(make([12,13,14,15,16],[],'B').board)
    print('PASS opening, turn guard, four directions attack/defence and end')


def frame_for(pos,timed=False):
    a=np.full((976,520,3),(132,151,139),np.uint8)
    a[266:774,6:514]=(140,185,217)
    for i in range(15):
        z=22+i*34
        cv2.line(a,(z,282),(z,758),(60,90,116),2)
        cv2.line(a,(22,z+260),(498,z+260),(60,90,116),2)
    colors={'B':(38,38,38),'W':(228,228,228)}
    if timed:
        cv2.rectangle(a,(439,825),(504,889),(71,235,72),5)
    cv2.circle(a,(452,804) if timed else (449,864),9,colors[pos.mine],-1)
    cv2.circle(a,(30,204) if timed else (29,199),9,colors['W' if pos.mine=='B' else 'B'],-1)
    for p,c in enumerate(pos.board):
        if c=='.':
            continue
        x,y=22+p%15*34,282+p//15*34
        cv2.circle(a,(x,y),15,colors[c],-1,cv2.LINE_AA)
        if p==pos.last:
            cv2.drawMarker(a,(x,y),(52,52,242),cv2.MARKER_CROSS,15,2)
    return a


def timed_seats():
    for side in 'BW':
        pos=replace(make([112],[127],side),last=127)
        for width in (380,519,640,780,960):
            a=cv2.resize(frame_for(pos,True),(width,round(976*width/520)))
            assert read(a)[0]==pos
        frame=frame_for(pos,True)
        frame[790:818,436:470]=(132,151,139)
        try:
            read(frame)
        except ValueError:
            continue
        raise AssertionError('missing badge accepted')
    print('PASS timed matches, black/white and missing badge')


def visual():
    for pos in [Position(EMPTY,'B',None),replace(make([112],[126],'B'),last=126),
                replace(make([0,224,112],[14,210],'W'),last=0),
                make(list(range(1,200,4)),list(range(2,201,4)),'B')]:
        frame=frame_for(pos)
        for w in (380,450,519,640,780,960):
            version=cv2.resize(frame,(w,round(w*976/520)))
            actual,grid=read(version)
            assert actual==pos,(actual,pos)
            for i in (0,14,112,210,224):
                x,y,d=grid.at(i)
                assert abs(x-(22+i%15*34)*w/520)<=2
                assert abs(y-(282+i//15*34)*w/520)<=2
    frame=frame_for(Position(EMPTY,'B',None))
    for c in (0,255):
        frame[512:529,252:269]=c
        assert read(frame)[0].board==EMPTY
    frame[500:540,240:280]=(145,48,180)
    try:
        read(frame)
    except ValueError:
        pass
    else:
        raise AssertionError('obstruction accepted')
    print('PASS 24 board variations, marker, corner, preview and occlusion')


if __name__=='__main__':
    visual()
    timed_seats()
    tactics()

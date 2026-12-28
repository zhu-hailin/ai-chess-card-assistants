"""Exercise the analysis panel offline, without capturing the desktop or showing a window."""
import time
from unittest.mock import patch
import tkinter as tk
from assistant_go import App, watch
from board import EMPTY, Grid, Position, play
from kata import Analysis


def hover_sequence(app):
    import cv2
    import numpy as np
    from unittest.mock import Mock
    import queue
    import threading

    a = np.full((839,1492,3),128,np.uint8)
    a[48:830,98:879]=(145,202,232)
    a[94:110,1033:1050]=25
    a[94:110,1309:1325]=225
    a[190:215,980:1045]=(50,200,230)
    for i in range(19):
        cv2.line(a,(128+40*i,79),(128+40*i,799),(55,76,96),1)
        cv2.line(a,(128,79+40*i),(848,79+40*i),(55,76,96),1)
    from board import read
    base = cv2.resize(a,(983,553))
    _,g = read(base)
    frames = [base,base]
    cursors = [None]*4
    for p in [0,8,18,39,60,121,170,289,342,360]+[60]*10:
        x,y,d = g.at(p)
        mask = np.zeros((31,31),np.uint8)
        mask[8:23,8:23] = 255
        alpha = cv2.GaussianBlur(mask,(3,3),.75)[:,:,None]*(.5/255)
        f=base.copy()
        z=f[y-15:y+16,x-15:x+16]
        z[:]=z*(1-alpha)+25*alpha
        frames.append(f)
        cursors.extend([(x,y),(x+2,y+2)])
    last_hover=len(frames)-1
    blocked=base.copy()
    blocked[y-11:y+12,x-11:x+12]=(130,20,180)
    played=base.copy()
    cv2.circle(played,(x,y),round(.47*d),(25,)*3,-1)
    played[125:146,640:690]=128
    played[125:146,864:912]=(50,200,230)
    frames.extend([blocked,base,base,played,played])
    cursors.extend([(x,y)]*10)
    events=queue.Queue()
    stop=Mock()
    stop.is_set.side_effect=[False]*len(frames)+[True]
    with patch('assistant_go.capture.find',return_value=(1,1)), \
         patch('assistant_go.capture.capture',side_effect=frames), \
         patch('assistant_go.cursor_in_client',side_effect=cursors):
        watch(events,stop,threading.Event())
    for i in range(len(frames)):
        _,(_,value,repeats,error)=events.get_nowait()
        app.frame(time.monotonic(),value,repeats,error)
        if i==1:
            version=str(app.version)
            app.accept(version,Analysis(60,.6,1.5,320,(),True),'')
            app.ring.reset_mock()
        app.poll()
        if 1<=i<=last_hover:
            assert app.grid and app.canvas.find_withtag('marker'),(i,error)
            assert not app.ring.hide.called and str(app.version)==version
            assert app.ring.update.call_count==i and not app.record.moves
        if i==last_hover+1 or i>=len(frames)-2:
            assert not app.canvas.find_withtag('marker') and app.ring.hide.called
    assert app.record.moves==[('B','D16')] and app.record.current.turn=='W'
    print('PASS moving pointer, sustained hover, real obstruction, move and turn change')


def verify():
    root = tk.Tk()
    root.withdraw()
    with patch('assistant_go.watch'), patch('assistant_go.analyze'), patch('assistant_go.Ring'):
        app = App(root)
        def frame(board,turn,repeats=3):
            pos = Position(board,turn,'B')
            app.frame(time.monotonic(),(1,983,596,pos,Grid(83,93,26.6,26.6,pos.n)),repeats,'')
        def send(version,p,black):
            app.accept(version, Analysis(p,black,1.5,320,(.8,)*361,True),'')
        def labels():
            return [app.canvas.itemcget(k,'text') for k in app.canvas.find_all()
                    if app.canvas.type(k)=='text']
        try:
            frame(EMPTY,'B')
            frame(EMPTY,'W',6)
            app.poll()
            assert app.pass_offer and app.canvas.find_withtag('confirm_pass')
            frame(EMPTY,'B',6)
            assert not app.record.moves and not app.pass_offer
            first = str(app.version)
            with patch('assistant_go.logging.warning') as warning:
                app.monitor.report -= 31
                app.poll()
                assert '首个结果' in app.alert and not app.answer
                app.poll()
                assert warning.call_count==1
            send(first,180,.6)
            app.poll()
            assert '黑  60.0%' in labels() and '白  40.0%' in labels()
            assert app.canvas.find_withtag('marker')
            assert app.ring.update.called
            assert not app.alert
            with patch('assistant_go.logging.warning'):
                app.monitor.report -= 6
                app.poll()
                assert '未响应' in app.alert and not app.answer
                assert not app.canvas.find_withtag('marker')
                app.monitor.progress -= 7
                send(first,180,.6)
                app.poll()
                assert '停止增长' in app.alert and not app.answer
                app.accept(first, Analysis(180,.6,1.5,325,(),True),'')
                app.poll()
                assert not app.alert and app.canvas.find_withtag('marker')
            app.toggle_heat()
            send(first,60,.7)
            app.poll()
            assert app.history=={0:.7} and len(app.cached_board[1])==361
            assert any('D16' in x for x in labels())
            frame(play(EMPTY,'B',60),'W')
            send(first,60,.2)
            assert app.answer is None
            send(str(app.version),180,.42)
            app.poll()
            assert app.history=={0:.7,1:.42}
            assert not app.canvas.find_withtag('marker') and '对方思考中' in labels()
            assert '黑  42.0%' in labels()
            app.frame(time.monotonic(),None,0,'等待棋盘')
            app.last_valid -= 2
            app.poll()
            assert not app.running and not app.answer
            frame(play(EMPTY,'B',60),'W')
            assert app.running and len(app.history)==2
            prior = app.record.current.board
            new = prior
            for c,i in [('W',310),('B',310-19),('W',180)]:
                new = play(new,c,i)
            app.last_valid -= 4
            pos = Position(new,'B','B')
            frame(EMPTY,'B',2)
            assert app.record.current.board==prior and not app.grid
            frame(new,'W',9)
            assert app.record.current.board==prior and not app.grid
            value = (1,983,596,pos,Grid(83,93,26.6,26.6))
            app.frame(time.monotonic(),value,7,'')
            assert not app.grid and app.record.current.board==prior
            app.frame(time.monotonic(),value,8,'')
            assert app.grid and app.record.initial==pos and app.rebased
            assert not app.record.moves and not app.history
            send(str(app.version),30,.5)
            with patch('assistant_go.logging.warning'):
                send(str(app.version),60,.5)
            assert app.answer is None and app.error
            frame(new,'W',6)
            app.confirm_pass()
            frame(new,'W',7)
            assert app.record.moves==[('B','pass')]
            app.reset()
            frame(new,'W')
            assert app.record.moves==[('B','pass')]
            frame('.'*81,'B')
            assert not app.history
            with patch('assistant_go.logging.warning'):
                app.accept(str(app.version),Analysis(10,.7,1.1,400,(),False),'')
                app.poll()
                assert '搜索已停止' in app.alert and not app.answer
                app.accept(str(app.version),None,'引擎已退出，请重新同步')
                app.poll()
                assert '引擎已退出' in app.alert and not app.answer
            app.reset()
            assert not app.alert
            assert not app.running and not app.record
            hover_sequence(app)
            print('PASS live panel, heat, history, both turns, stale response, pause/resume and reset')
        finally:
            app.close()


if __name__=='__main__':
    verify()

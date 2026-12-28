"""Exercise the analysis panel offline, without capturing the desktop or showing a window."""
import time
from unittest.mock import patch
import tkinter as tk
from assistant_go import App
from board import EMPTY, Grid, Position, play
from kata import Analysis


def verify():
    root = tk.Tk()
    root.withdraw()
    with patch('assistant_go.watch'), patch('assistant_go.analyze'), patch('assistant_go.Ring'):
        app = App(root)
        def frame(board,turn):
            pos = Position(board,turn,'B')
            app.frame(time.monotonic(),(1,983,596,pos,Grid(83,93,26.6,26.6,pos.n)),3,'')
        def send(version,p,black):
            app.accept(version, Analysis(p,black,1.5,320,(.8,)*361,True),'')
        def labels():
            return [app.canvas.itemcget(k,'text') for k in app.canvas.find_all()
                    if app.canvas.type(k)=='text']
        try:
            frame(EMPTY,'B')
            first = str(app.version)
            send(first,180,.6)
            app.poll()
            assert '黑  60.0%' in labels() and '白  40.0%' in labels()
            assert app.canvas.find_withtag('marker')
            assert app.ring.update.called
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
            frame('.'*81,'B')
            assert not app.history
            app.reset()
            assert not app.running and not app.record
            print('PASS live panel, heat, history, both turns, stale response, pause/resume and reset')
        finally:
            app.close()


if __name__=='__main__':
    verify()

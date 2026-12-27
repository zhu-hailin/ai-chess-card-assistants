"""真实引擎和隐藏窗口，验证持续提示及停止、切换、过期结果处理。"""
import time
from types import SimpleNamespace
from unittest.mock import patch,Mock
from assistant_xq import App, tk, initial, apply, index, endpoints


def wait_until(pred, seconds=6):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        root.update()
        if pred():
            return
        time.sleep(.01)
    raise AssertionError((app.status,app.stats,app.thinking))


root=tk.Tk()
root.withdraw()
with patch('assistant_xq.watch',return_value=None):
    app=App(root)
    try:
        start=time.monotonic()
        app.toggle()
        wait_until(lambda:app.move and app.wdl and app.variation)
        first=app.stats
        print('first',round(time.monotonic()-start,3),app.move,first,app.score,app.wdl)
        assert app.move in app.moves and app.thinking and app.record.moves==()
        wait_until(lambda:app.stats!=first and app.thinking)
        print('updated',app.move,app.stats)
        wait_until(lambda:time.monotonic()-start>9,11)
        assert app.thinking and app.stats!=first and not app.finish.is_set()
        print('still running',app.move,app.stats)
        app.multi_button.invoke()
        wait_until(lambda:len(app.candidates)==3 and app.thinking)
        app.choose(1)
        pinned=app.move
        assert not app.finish.is_set()
        app.progress((app.version,app.record,app.moves,tuple(reversed(app.candidates))))
        assert app.move==pinned and app.thinking
        app.buttons[4].invoke()
        wait_until(lambda:not app.thinking)
        assert app.move in app.moves and app.wdl and not app.retry
        stopped=app.move,app.score,app.stats
        resumed_at=time.monotonic()+.25
        wait_until(lambda:time.monotonic()>resumed_at)
        assert stopped==(app.move,app.score,app.stats)
        print('stopped',stopped)
        app.buttons[4].invoke()
        wait_until(lambda:app.thinking and len(app.candidates)==3)
        old=(app.version,app.record,app.moves,app.candidates)
        m=app.move
        for square in (m,m[2:]):
            x,y=app.xy(index(square))
            app.click(SimpleNamespace(x=app.d(x),y=app.d(y)))
        assert app.b==apply(initial,m) and not app.move and app.thinking
        app.progress(old)
        assert not app.move and not app.candidates
        wait_until(lambda:app.move and app.thinking and len(app.candidates)==3)
        assert app.move in app.moves and app.b[index(app.move)].islower()
        print('new board',app.move,app.stats)
        app.overlay=Mock()
        app.live=True
        app.latest=(initial,False,'')
        app.sync()
        wait_until(lambda:app.thinking and app.move)
        points=[(i%9*45,i//9*45,45) for i in range(90)]
        app.grid=(time.monotonic(),(123,1),800,600,points)
        app.poll()
        assert app.overlay.update.call_args.args[0][-1]==endpoints(points,app.move,False)
        app.latest=(apply(initial,app.move),False,'')
        app.sync()
        wait_until(lambda:app.score and app.thinking)
        assert not app.move and app.overlay.update.call_args.args[0]==()
        print('PASS live arrows and opponent evaluation')
    finally:
        app.close()
    assert not app.worker.is_alive()

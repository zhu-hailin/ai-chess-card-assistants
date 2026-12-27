from types import SimpleNamespace
from unittest.mock import Mock, patch
import time
from assistant_xq import App, tk, initial, threading, endpoints, notation, apply
from fish import Engine, Record, Candidate, index

root=tk.Tk()
root.withdraw()
worker=Engine()
try:
    with patch.object(threading.Thread,'start'):
        app=App(root)
    app.overlay=Mock()
    app.latest=(initial,False,'')
    app.sync()
    assert not app.multi and not app.tasks.queue[-1][-1]
    app.multi_button.invoke()
    assert app.multi and app.tasks.queue[-1][-1]
    record=app.record
    moves,best,score=worker.search(initial,True,record=record,multi=True)
    assert len(set(x.move for x in worker.candidates))==3
    assert best==worker.candidates[0].move and score==worker.candidates[0].score
    app.events.put(('stats',(app.version,worker.record,worker.depth,worker.elapsed,worker.cp,worker.pv,worker.candidates)))
    app.events.put(('result',(app.version,moves,best,score,'')))
    app.poll()
    points=[(i%9*45,i//9*45,45) for i in range(90)]
    for i in (1,2,0):
        item=worker.candidates[i]
        app.click(SimpleNamespace(x=app.d(560),y=app.d(100+i*103)))
        app.grid=(time.monotonic(),(123,1),800,600,points)
        app.poll()
        assert app.move==item.move and app.score==item.score and app.record==record
        assert notation(initial,item.move) in app.variation
        assert app.overlay.update.call_args.args[0][-1]==endpoints(points,item.move,False)
        arrow=next(n for n in app.c.find_all() if app.c.type(n)=='line' and app.c.itemcget(n,'arrow')=='last')
        expected=(*app.xy(index(item.move)),*app.xy(index(item.move[2:])))
        assert app.c.coords(arrow)==list(map(app.d,expected))
        print('PASS',i+1,app.status,item.score,app.variation)
    app.multi_button.invoke()
    assert not app.multi and not app.candidates and not app.tasks.queue[-1][-1]
    worker.search(initial,True)
    assert len(worker.candidates)==1
    app.latest=(apply(initial,'a0b1'),False,'')
    app.sync()
    assert app.record.origin=='走法不连续' and not app.record.moves
    app.latest=(None,False,'等待微信')
    app.sync()
    app.latest=(initial,False,'')
    app.sync()
    assert app.record.origin=='断线重记'
    r=Record.start(initial,True)
    for move in ('b0c2','b9c7','c2b0'):
        r=r.advance(move)
    app.multi=True
    app.record=r
    app.b,app.red=r.current
    app.candidates=(Candidate(('c7b9',),'均势',0,14,100),)
    app.draw()
    assert '落子后同局面第 2 次' in [app.c.itemcget(n,'text') for n in app.c.find_all() if app.c.type(n)=='text']
    print('PASS default, close, discontinuity, reconnect, repetition')
finally:
    worker.close()
    root.destroy()

# 停止搜索时最终走法可能只有分数界限，不能借用上一条主线的分数。
from io import StringIO
from fish import compress
probe=Engine()
probe.record=Record.start(initial,True)
probe.lines=1
probe.proc=SimpleNamespace(stdin=StringIO(),stdout=StringIO(
    f'Fen: {compress(initial)} w - - 0 1\nCheckers: \nh2e2: 1\nb2e2: 1\nNodes searched: 2\n'
    'info depth 15 multipv 1 score cp 63 time 140 pv h2e2\n'
    'info depth 16 multipv 1 score cp 70 lowerbound time 150 pv b2e2\n'
    'bestmove b2e2\n'))
_,best,score=probe._search(initial,True,lambda:False)
assert best=='b2e2' and score=='评分待定' and probe.cp is None
print('PASS interrupted principal variation')

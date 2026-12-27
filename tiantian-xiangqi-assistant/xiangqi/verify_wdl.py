"""原生 WDL、行棋方转换、比例条与候选切换。"""
from unittest.mock import patch, Mock
from assistant_xq import App, tk, threading, initial, wdl_labels, WDL_COLORS
from fish import Candidate, Record, Engine, native_wdl, parse_candidate, apply

raw = 'info depth 18 multipv 1 score cp 84 wdl 621 307 72 time 900 pv h7e7'
assert parse_candidate(raw, False, ['h7e7'])[1].wdl == (72,307,621)
assert parse_candidate(raw, True, ['h7e7'])[1].wdl == (621,307,72)
for bad in ('', 'wdl 1 2 3', 'wdl 2', 'wdl -1 1001 0', 'wdl 0 x 3'):
    assert native_wdl(bad.split(), False) is None

root = tk.Tk()
root.withdraw()
worker = Engine()
try:
    with patch.object(threading.Thread,'start'):
        app = App(root)
    app.overlay = Mock()
    def labels():
        return tuple(app.c.itemcget(n,'text') for n in app.c.find_withtag('wdl_labels'))
    assert labels() == ('红胜 --','和棋 --','黑胜 --')
    board = apply(initial,'h2e2')
    for flip in (False,True):
        app.latest=(board,flip,'')
        app.live_record=Record.start(initial,True).advance('h2e2')
        app.sync()
        moves,best,score=worker.search(board,False,record=app.record,multi=flip)
        lines=worker.candidates
        assert len(lines)==(3 if flip else 1)
        assert all(item.wdl and sum(item.wdl)==1000 for item in lines)
        app.multi=flip
        app.events.put(('stats',(app.version,app.record,worker.depth,worker.elapsed,worker.cp,worker.pv,lines)))
        app.events.put(('result',(app.version,moves,best,score,'')))
        app.poll()
        assert labels()==wdl_labels(lines[0].wdl)
        print('PASS black to move, flip',flip,labels())
        if flip:
            for i,line in enumerate(lines):
                app.choose(i)
                assert labels()==wdl_labels(line.wdl)
                assert app.move==line.move
    for values in ((621,307,72),(0,1000,0),(1000,0,0),(0,0,1000)):
        app.wdl=values
        app.draw()
        parts=app.c.find_withtag('wdl_bar')
        assert [app.c.itemcget(n,'fill') for n in parts]==[c for c,v in zip(WDL_COLORS,values) if v]
        assert sum(app.c.coords(n)[2]-app.c.coords(n)[0] for n in parts)==app.d(422)-app.d(16)
    app.change(board,False)
    assert labels()==wdl_labels(None) and not app.c.find_withtag('wdl_bar')
    app.show_stats((app.version-1,app.record,20,12,1,(),lines))
    assert app.wdl is None
    print('PASS selection, zero/outcome extremes, clear and stale data')
finally:
    root.destroy()
    worker.close()

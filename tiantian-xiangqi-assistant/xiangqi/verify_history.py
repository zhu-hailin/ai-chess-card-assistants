"""棋谱、持续分析、恢复及手动推演回归测试。"""
from unittest.mock import patch
from types import SimpleNamespace
from assistant_xq import App, initial, tk, threading
from fish import Engine, Record, apply, index

record = Record.start(initial, True)
loop = ['b0c2','b9c7','c2b0','c7b9'] * 2
for n, move in enumerate(loop, 1):
    after = apply(record.current[0], move)
    record = record.observe(after, False)
    assert record.moves == tuple(loop[:n])
    assert record.command().endswith(' moves '+' '.join(loop[:n]))
    assert record.observe(after, True) is record
assert record.repeats == 3
assert record.observe(initial, True).repeats == 3
capture = record.advance('h2h9')
assert capture.observe(initial, False) == record
assert record.observe(apply(apply(initial, 'h2e2'), 'h7e7'), False).moves == ()
worker = Engine()
original = worker._search
attempts = []
def interrupt(*args):
    attempts.append((worker.proc.pid, worker.record.command()))
    if len(attempts)==1:
        worker.proc.kill()
        worker.proc.wait()
    return original(*args)
try:
    with patch.object(worker, '_search', side_effect=interrupt), patch('fish.logging.warning'):
        moves,best,score=worker.search(*record.current,record=record)
    assert len(attempts)==2 and attempts[0][0]!=attempts[1][0]
    assert attempts[0][1]==attempts[1][1]==record.command()
    assert worker.record==record and worker.depth and worker.elapsed and worker.pv
    assert best in moves and score
    print('PASS real recovery, depth',worker.depth,'elapsed',worker.elapsed,'ms',score,best)
    with patch.object(worker, '_attempt', side_effect=RuntimeError('timeout')) as fail, patch('fish.logging.warning'):
        try:
            worker.search(*record.current,record=record)
        except RuntimeError as error:
            assert '重试' in str(error) and fail.call_count==2
        else:
            raise AssertionError('unbounded retry')
finally:
    worker.close()

root=tk.Tk()
root.withdraw()
try:
    with patch.object(threading.Thread,'start'):
        app=App(root)
        app.latest=(initial,False,'')
        app.sync()
        app.latest=(apply(initial,'h2e2'),False,'')
        app.sync()
        live=app.live_record
        assert live.moves==('h2e2',)
        app.toggle()
        app.moves=['h7e7']
        for point in ['h7','e7']:
            x,y=app.xy(index(point))
            app.click(SimpleNamespace(x=app.d(x), y=app.d(y)))
        assert app.record.moves==('h2e2','h7e7') and app.live_record==live
        app.undo()
        assert app.record==live
        app.latest=(apply(live.current[0],'b9c7'),True,'')
        app.track()
        assert app.record==live
        app.toggle()
        assert app.record.moves==('h2e2','b9c7') and app.flip
        assert app.tasks.queue[-1][2] is app.finish
        app.events.put(('result',(app.version,[],None,'','分析中断，点重试')))
        app.poll()
        assert app.buttons[0].cget('text')=='重试'
        app.replay()
        assert app.tasks.queue[-1][1]==app.record
        app.show_stats((app.version,app.record,20,1560,135,['b0c2']))
        app.draw()
        assert '20' in app.stats and '1.56' in app.stats
        print('PASS live tracking, local branch, undo, analysis, retry and display')
finally:
    root.destroy()

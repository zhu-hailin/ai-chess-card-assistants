from assistant_xq import initial,expand,validate,next_red,analyse,apply,notation,START,compress
assert expand(START)==initial
assert notation(initial,'h2e2')=='炮二平五'
b=apply(initial,'h2e2')
assert not next_red(initial,b,False)
assert expand(compress(b))==b
moves,m=analyse(b,False)
assert m in moves and next_red(b,apply(b,m),True)
print(m,notation(b,m))
for fen in ('9/9/9/9/9/9/9/9/9/9','4k4/9/9/9/9/9/9/9/9/4K4'):
    try:
        validate(expand(fen))
    except ValueError:
        continue
    raise AssertionError(fen)
print('PASS')
from assistant_xq import App,watch,queue
from unittest.mock import Mock,patch
# Red cannon takes black knight at h9, then black rook recaptures.
capture1=apply(initial,'h2h9')
capture2=apply(capture1,'i9h9')
gap=initial[:70]+'.'+initial[71:]
frames=[initial,initial,gap,gap,None,None,capture1,capture1,capture2,capture2]
events=queue.Queue()
stop=Mock()
stop.is_set.side_effect=lambda:not frames
def read(a):
    pos=frames.pop(0)
    if not pos:
        raise ValueError('动画遮挡')
    return pos,False
with patch('assistant_xq.capture.find',return_value=(1,2)),patch('assistant_xq.capture.capture',return_value=Mock(shape=(900,1600))),patch('assistant_xq.Reader.points',[],create=True),patch('assistant_xq.Reader.read',side_effect=read):
    watch(events,stop)
a=App.__new__(App)
a.tasks=queue.Queue()
a.live=a.live_red=True
a.flip=False
a.previous=a.anim=None
a.draw=Mock()
a.overlay=Mock()
a.version=0
states=[]
while not events.empty():
    kind,data=events.get()
    if kind=='grid':
        continue
    a.latest=data
    a.sync()
    states.append((a.b,a.status,a.tasks.qsize()))
assert states==[(initial,'正在分析…',1),(initial,'同步中…',1),(capture1,'等待对方走棋',2),(capture1,'同步中…',2),(capture2,'正在分析…',3)],states
a.latest=(initial,True,'')
a.sync()
assert a.status=='等待对方走棋' and a.tasks.qsize()==4
a.latest=(capture1,True,'')
a.sync()
assert a.status=='正在分析…' and a.tasks.qsize()==5
print('PASS capture, occlusion, red and black turns')

from fish import Engine, evaluation
assert evaluation('cp', -175, False) == '红方占优  +1.75'
assert evaluation('cp', 75, False) == '黑方略优  -0.75'
assert evaluation('mate', -3, True) == '黑方有杀棋'
a.history=[]
a.root=Mock()
a.grid=None
a.events=queue.Queue()
a.live_red=False
a.previous=capture2
a.flip=False
a.score='旧评分'
a.events.put(('frame',(None,False,'等待微信「天天象棋」')))
a.events.put(('frame',(capture2,False,'')))
a.events.put(('result',(a.version,[],None,'旧结果','')))
a.poll()
assert a.red and not a.score and a.status=='正在分析…'
a.side()
a.events.put(('result',(a.version,['a0a1'],'a0a1','均势','')))
a.poll()
assert a.score=='均势' and not a.move and a.status=='等待对方走棋'
a.latest=(expand('2b1kab2/4a4/2c3n2/2r1P1p1p/p4n3/6P1P/P1P6/2N1C4/4A4/2B1KABR1'),False,'')
a.sync()
assert a.red and not a.score
worker=Engine()
try:
    moves,best,score=worker.search(a.b,True)
    proc=worker.proc
    assert best in moves and score
    replies,reply,other=worker.search(apply(a.b,best),False)
    assert proc is worker.proc and reply in replies and other
    proc.kill()
    proc.wait()
    moves,best,score=worker.search(initial,True)
    assert worker.proc is not proc and score and best in moves
finally:
    worker.close()
print('PASS reconnect, level change, stale results, score, engine reuse and restart')

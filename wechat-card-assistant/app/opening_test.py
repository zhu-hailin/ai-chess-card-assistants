"""Offline opening advice, lobby guard and selection tests. No real input."""
from unittest.mock import patch
from dataclasses import replace
from types import SimpleNamespace
from assistant import opening_view,mark_opening
from overlay import View
from marks import pass_box
from auto_play import AutoPlay,click_game
from engine import Advisor
from hlddz_bid import BidAdvisor
from hlddz_buttons import ButtonReader,ASSET
from hlddz_vision import Snapshot,TableReader
import cv2,numpy as np

lobby=Snapshot(0,(1400,788),hand=[11],plays={'right':[12],'me':[6,6,12]},
               counts={'left':None,'right':None})
assert not lobby.table_visible
assert replace(lobby,clock='me',counts={'left':1,'right':3}).table_visible
model=BidAdvisor(Advisor())
strong=[4,4,7,8,8,8,10,10,10,12,12,13,13,13,17,20,30]
t=SimpleNamespace(phase='bidding',hand=strong,records=[])
assert opening_view(model,t,set(),{}) is None
assert not opening_view(model,t,{'加倍'},{}).decision
mid=SimpleNamespace(bid=lambda hand:(.79,.81))
assert opening_view(mid,t,{'叫地主'},{}).decision=='叫地主'
assert opening_view(mid,t,{'抢地主'},{}).decision=='不抢'
recent=SimpleNamespace(phase='bidding',hand=[3,3,4,4,4,4,5,5,7,11,11,11,11,13,17,17,17],records=[])
assert opening_view(model,recent,{'叫地主'},{}).decision=='不叫'
for label in ('叫地主','抢地主'):
    assert opening_view(model,t,{label},{}).decision==label
t.hand=[3,3,4,4,5,6,7,8,9,10,11,12,13,14,14,17,20]
assert opening_view(model,t,{'不抢'},{}).decision=='不抢'
t.phase='playing'
t.my_pos='landlord'
t.init_three=[]
assert not opening_view(model,t,{'加倍'},{}).decision
t.init_three=[8,14,17]
for value,expected in ((.84,'不加倍'),(.90,'加倍')):
    stub=SimpleNamespace(double=lambda *args:value)
    assert opening_view(stub,t,{'加倍'},{}).decision==expected
t.hand=sorted(strong+t.init_three)
assert opening_view(model,t,{'加倍'},{}).decision=='加倍'
assert opening_view(model,t,{'出牌'}, {}) is None
for pos in ('landlord_down','landlord_up'):
    t.my_pos=pos
    t.hand=strong
    t.init_three=[3,4,5]
    assert opening_view(model,t,{'不加倍'},{}).decision in ('加倍','不加倍')
t.records=[{}]
assert opening_view(model,t,{'加倍'}, {}) is None

reader=ButtonReader()
with np.load(ASSET) as data:
    for i,label in enumerate(data['labels'][:9]):
        frame=np.zeros((1080,1920,3),np.uint8)
        mask=data[f'm{i}']
        frame[500:650,700:1000]=(35,151,253)
        frame[530:530+mask.shape[0],760:760+mask.shape[1]][mask>0]=255
        for size in ((1920,1080),(1275,717),(1400,788)):
            found=reader.read(cv2.resize(frame,size))
            assert label in found,(size,label,found)
            if label in ('叫地主','不叫','抢地主','不抢','加倍','不加倍'):
                view=View('开局',decision=label)
                marked=mark_opening(view,found,(11,22),size,size[1]+55)
                assert marked.marks[:4]==((11,22),size[0],size[1]+55,55)
                x,y,r,b=marked.marks[-1][0]
                l,t,h,k=found[label].box
                assert x<l<h<r and y<t<k<b
                assert not mark_opening(view,{'超级加倍':found[label]},(11,22),size,size[1]).marks
                assert not mark_opening(View('正在核对底牌'),found,(11,22),size,size[1]).marks
            if label in ('不出','要不起'):
                x,y,r,b=pass_box(size,found)[0]
                l,t,h,k=found[label].box
                assert x<l<h<r and y<t<k<b
            else:
                assert not pass_box(size,found)
sample=cv2.imread('recognition.jpg')
s=TableReader().read(sample)
buttons=reader.read(sample)
assert pass_box(s.size,buttons)==((269,260,381,312),)
assert not pass_box(s.size,{'提示':buttons['提示'],'出牌':buttons['出牌']})
key=(1234,9999)
with patch('auto_play.click_game') as send:
    bot=AutoPlay(object())
    for _ in range(3):
        bot.step(key,(960,595),lobby,buttons,[11],0)
        bot.step(key,(960,595),replace(s,clock='left'),buttons,[11],0)
        bot.step(key,(960,595),s,dict(buttons,加倍=True),[11],0)
    send.assert_not_called()
    for _ in range(4):bot.step(key,(960,595),s,buttons,[11],0)
    assert send.call_count==1
    raised=replace(s,hand_cards=[replace(c,y1=c.y1-32) if c.rank=='J' else c for c in s.hand_cards])
    for _ in range(5):bot.step(key,(960,595),raised,buttons,[11],0)
    assert send.call_count==2
    assert send.call_args.args[-2:]==(buttons['出牌'].x,buttons['出牌'].y+55)
    for _ in range(4):bot.step(key,(960,595),s,buttons,[],3)
    assert send.call_count==3 and send.call_args.args[-2:]==(buttons['不出'].x,buttons['不出'].y+55)
    bot.step(key,(960,595),raised,buttons,[7],6)
    assert not bot.active and send.call_count==3
with patch('auto_play.u.GetClientRect',return_value=False),patch('auto_play.u.PostMessageW') as post:
    try:click_game(key,(960,595),10,10)
    except RuntimeError:pass
    else:raise AssertionError('invalid target')
    post.assert_not_called()
print('PASS')

# 1749x984: left 17 was unreadable throughout two consecutive openings.
from hlddz_tracker import GameTracker,FULL_DECK
from collections import Counter
def settle(tracker,snapshot,labels=()):
    for _ in range(5):
        frame=replace(snapshot,counts=snapshot.counts.copy())
        tracker.recover_badge(frame,set(labels))
        tracker.update(frame)
    return frame
h1=[3,3,3,4,4,9,9,12,13,14,14,14,17,17,17,20,30]
bid=Snapshot(0,(1749,984),hand=h1,counts={'left':None,'right':17},clock='me')
t=GameTracker()
settle(t,bid)
assert t.phase=='idle'
settle(t,bid,['叫地主','不叫'])
assert t.phase=='bidding'
print(opening_view(model,t,{'叫地主','不叫'},{}))
h2=[3,3,3,4,4,4,4,5,5,5,11,11,12,13,13,14,14]
before=replace(bid,hand=h2,counts={'left':None,'right':20},bottom=[5,13,13],counter=dict(FULL_DECK-Counter(h2)))
after=replace(before,counts={'left':15,'right':18},plays={'right':[10,10],'left':[17,17]},
              counter=dict(FULL_DECK-Counter(h2+[10,10,17,17])))
for recover in (False,True):
    t=GameTracker()
    if not recover:
        settle(t,before)
        assert t.my_pos=='landlord_up'
        settle(t,replace(before,clock='left',counts={'left':None,'right':18},plays={'right':[10,10]},
                         counter=dict(FULL_DECK-Counter(h2+[10,10]))))
    settle(t,after)
    assert t.my_pos=='landlord_up' and t.next_actor=='me' and not t.pending,t.logs
    assert t.payload()['action_seq']==[[10,10],[17,17]],t.payload()
    print(model.engine.recommend(t.payload(),'ResNet'))
t=GameTracker()
settle(t,replace(after,counter=before.counter))
assert t.phase=='idle'
print('PASS missing badge')

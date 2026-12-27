"""Regression for partial selections and the rocket animation, without live input."""
from dataclasses import replace
from unittest.mock import patch
from types import SimpleNamespace
from auto_play import AutoPlay
from hlddz_tracker import GameTracker
from hlddz_vision import Snapshot
from hlddz_glyphs import Card, RANK_TO_ENV

names={v:k for k,v in RANK_TO_ENV.items()}
first=[3,3,4,4,5,5,6,6]
ten=[5,10,11,12,13,13,13,13,14,17]
hand=sorted(first+ten+[20,30])
base=Snapshot(0,(1400,788),hand=hand,counts={'left':17,'right':17},clock='me')
buttons={'出牌':SimpleNamespace(x=810,y=380)}
with patch('auto_play.click_game') as send:
    for lifted in (638,672,680):
        bot=AutoPlay(object())
        send.reset_mock()
        cards=[Card(names[v],25+i*63,514,50+i*63,560,1) for i,v in enumerate(reversed(hand))]
        snap=replace(base,hand_cards=cards)
        for n in range(9):
            visible=buttons if n in (0,8) else {}
            for _ in range(2):bot.step((1,2),(1400,843),snap,visible,first,0)
            assert send.call_count==n+1,(n,send.call_count)
            x,y=send.call_args.args[-2:]
            if n<8:
                picked=next(c for c in cards if c.x1<=x<=c.x2)
                assert picked.y1==514 and picked.env==first[7-n]
                picked.y1=round(lifted*788/1080)
            else:
                assert (x,y)==(810,435)
        bot.step((1,2),(1400,843),snap,buttons,first,0)
        assert send.call_count==9

def start():
    t=GameTracker()
    for _ in range(4):t.update(base)
    t._append('me',8,first)
    t._append('right',0,None)
    t._append('left',8,[6,6,7,7,8,8,9,9])
    return t
after=replace(base,hand=ten,counts={'left':9,'right':17},passes={'left':True,'right':True})
for missed_clock in (False, True):
    t=start()
    t.update(replace(after,clock=None,passes={},plays={'me':[20]}))
    t.update(replace(after,hand=[5,11,12,13,13,13,13],clock=None,passes={},plays={'me':[20,30]}))
    if not missed_clock:
        for seat in ('right','right','right','left','left'):
            t.update(replace(after,clock=seat,passes={},plays={'me':[30] if seat=='right' else [20]}))
    for _ in range(9):t.update(after)
    assert t.next_actor=='me' and t.hand==ten
    assert t.payload()['action_seq'][-3:]==[[20,30],[],[]]
    assert t.payload()['bomb_num']==1
    assert not t.tip_obscured
t=start()
for _ in range(5):t.update(replace(after,passes={}))
assert t.tip_obscured and t.hand==ten+[20,30]
print('PASS')
from marks import rectangles
assert len(rectangles(snap,first))==8 and not rectangles(snap,[3]*3)
h=[6,6,7,7,8,11,11,11,12,12,12,12,14,14,14,17,20]
t=GameTracker()
opening=replace(base,hand=h,counts={'left':17,'right':20},clock='right')
for _ in range(4): t.update(opening)
for who,play in [('right',[8,8]),('left',[13,13]),('me',[]),('right',[17,17]),('left',[5]*4)]:
    t._append(who,len(play),play or None)
bomb=replace(opening,counts={'left':11,'right':16},plays={'left':[5]*4,'right':[17,17]},clock=None)
for frame in [bomb]*4+[replace(bomb,passes={'me':True})]*4+[replace(bomb,clock='me')]*6:
    t.update(frame)
assert t.next_actor=='me' and t.payload()['action_seq'][-1]==[5]*4,t.payload()
print('bomb replay passed')
# Left passed after right bombed, with no empty frame between left cards and pass.
t=GameTracker()
for _ in range(4): t.update(opening)
t._append('right',4,[13]*4)
new=replace(opening,clock='me',plays={'right':[13]*4},passes={'left':True},counts={'left':17,'right':16})
t.update(replace(new,counts={'left':16,'right':16}))
assert t.next_actor=='left'
t.update(new)
assert t.next_actor=='me' and t.payload()['action_seq']==[[13]*4,[]]
print('PASS fast pass')

# Right's pair and badge settle before the player's hand row and QQ.
from assistant import turn_conflict
from hlddz_tracker import FULL_DECK
from collections import Counter
cards=[5]*4+[7]*3+[8]*4+[12]*3+[13]*2+[17]*2+[20,30]
deal=replace(base,hand=cards,bottom=[5,5,20],counter=dict(FULL_DECK-Counter(cards)))
remaining=cards.copy()
remaining.remove(12)
remaining.remove(12)
reply=replace(deal,hand=remaining,clock='left',counts={'left':17,'right':15},
              plays={'me':[12,12],'right':[17,17]},counter=dict(FULL_DECK-Counter(cards+[17,17])))
follow=replace(reply,clock='me',plays={'right':[17,17]},passes={'left':True})
for lag in ('hand','zone','vanished'):
    t=GameTracker()
    for _ in range(5):t.update(deal)
    assert turn_conflict(deal,t,{'不出','提示','出牌'})
    assert not turn_conflict(deal,t,{'出牌'})
    t.update(replace(reply,hand=cards if lag=='hand' else remaining,plays=follow.plays))
    for _ in range(4):t.update(reply if lag!='vanished' else follow)
    for _ in range(6):t.update(follow)
    assert t.next_actor=='me' and t.payload()['action_seq']==[[12,12],[17,17],[]],t.records
    assert not turn_conflict(follow,t,{'不出'})
    assert turn_conflict(replace(follow,plays={'right':[17]}),t,{'不出'})
    assert turn_conflict(replace(follow,counts={'left':16,'right':15}),t,{'不出'})
print('PASS QQ before 22')
from engine import Advisor
assert Advisor().recommend(t.payload(),'ResNet')[:2]==([],[17,17])


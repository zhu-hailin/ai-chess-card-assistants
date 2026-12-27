"""Offline checks for opening triples, simultaneous skips and grouped selection."""
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from auto_play import AutoPlay
from hlddz_glyphs import Card, RANK_TO_ENV
from hlddz_tracker import GameTracker,FULL_DECK,SEAT_NEXT
from hlddz_vision import Snapshot

def settle(t,s,n=5):
    for _ in range(n):
        t.update(s)

hand=[3,3,4,4,5,6,7,8,9,10,11,12,13,14,14,17,20]
triple=[5,5,5]
base=Snapshot(0,(1749,984),hand=hand,counts={'left':17,'right':17})
def triple_case(seat,counter):
    t=GameTracker()
    settle(t,base)
    start=replace(base,clock=seat,hand=sorted(hand+triple) if seat=='me' else hand,
                  counts={p:20 if p==seat else 17 for p in ('left','right')})
    settle(t,start)
    deal=t.deal
    play=replace(base,clock=SEAT_NEXT[seat],plays={seat:triple},
                 counter=dict(FULL_DECK-Counter(hand+triple)) if counter else None)
    settle(t,play)
    return t,deal,play

def grouped(extra=False):
    target=[7,8,12,12,12,13,13,13]
    ranks={v:k for k,v in RANK_TO_ENV.items()}
    cards=[Card(ranks[c],100+i*60,640,135+i*60,680,1) for i,c in enumerate(reversed(target+[17,17,20,30]))]
    s=replace(base,clock='me',hand=sorted(c.env for c in cards),hand_cards=cards)
    bot=AutoPlay(object())
    with patch('auto_play.click_game') as click:
        def step():
            for _ in range(2):
                bot.step((11,22),s.size,s,{'出牌':SimpleNamespace(x=999,y=430)},target,0)
        for j in (4,5,6):
            step()
            cards[j].y1=611
        for j in (7,8,9):
            cards[j].y1=611
        if extra:
            cards[3].y1=611  # a 2 is not part of our target
            bot.at-=2
            step()
            assert not bot.active and click.call_count==3
            return
        for i in (10,11):
            step()
            assert click.call_args.args[-2]==(cards[i].x1+cards[i].x2)//2
            cards[i].y1=611
        step()
        step()
        assert click.call_count==6 and click.call_args.args[-2:]==(999,430)
        assert bot.submitted_for(bot.deal,0)==tuple(target)
        assert bot.submitted_for(bot.deal,1) is None
        assert bot.submitted_for(object(),0) is None
        bot.sent-=3
        assert bot.submitted_for(bot.deal,0) is None
        step()
        assert not bot.active and click.call_count==6

def cases():
    for seat in ('left','right','me'):
        for counter in (True,False):
            t,d,p=triple_case(seat,counter)
            assert t.phase=='playing' and t.landlord_seat==seat and t.deal is d
            assert t.payload()['action_seq']==[triple]
            if counter and seat!='me':
                late=GameTracker()
                settle(late,p)
                assert late.landlord_seat==seat and late.payload()['action_seq']==[triple]
                unknown=GameTracker()
                settle(unknown,replace(p,plays={}))
                assert unknown.phase=='idle'
            # A genuinely new deal must reset the old one.
            settle(t,replace(base,hand=sorted(hand[1:]+[30])))
            assert t.phase=='bidding' and t.deal is not d
    grouped()
    grouped(True)

    # A missed play and two new pass labels. Do not infer a second round
    # from the same pass labels if a hint later hides another pair.
    t=GameTracker()
    start=replace(base,clock='me',hand=sorted(hand+triple),
                  counter=dict(FULL_DECK-Counter(hand+triple)))
    settle(t,start)
    returned=replace(start,hand=hand,passes={'left':True,'right':True})
    settle(t,returned)
    assert t.payload()['action_seq']==[triple,[],[]]
    settle(t,replace(returned,hand=hand[2:]))
    assert t.tip_obscured and t.hand==hand
    second=replace(returned,hand=hand[2:])
    for submitted in ((),(4,4)):
        for _ in range(4):
            t.update(second,submitted=submitted)
        assert t.tip_obscured and t.hand==hand
    for _ in range(3):
        t.update(second,submitted=(3,3))
    settle(t,second)
    assert t.payload()['action_seq']==[triple,[],[],[3,3],[],[]] and t.hand==hand[2:]
    # Rapid right pass followed by a higher triple on the left.
    t=GameTracker()
    settle(t,start)
    reply=[7]*3
    skip=replace(start,hand=hand,counts={'left':14,'right':17},passes={'right':True},
                 plays={'left':reply},counter=dict(FULL_DECK-Counter(hand+triple+reply)))
    settle(t,skip)
    assert t.payload()['action_seq']==[triple,[],reply]
    assert t.next_actor=='me'
    assert t.history_error() is None
    for lead,response in (([14],[13]),([6,6,7,7,8,8,9,9],[5])):
        t=GameTracker()
        settle(t,start)
        t._append('me',len(lead),lead)
        t._append('right',0,None)
        t._append('left',len(response),None)
        assert t.history_error() is None
        t._apply_cards(t.records[-1],response)
        assert '无法压过' in t.history_error()
    t=GameTracker()
    settle(t,start)
    t._append('right',2,[17,17])
    assert '座次' in t.history_error()
    print('PASS opening triples, grouped selection, turn recovery and stale passes')

if __name__=='__main__':
    cases()

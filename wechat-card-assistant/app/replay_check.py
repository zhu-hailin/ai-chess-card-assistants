"""Reconstruct tracked turns from local log entries, without opening a game."""
from collections import Counter
from hlddz_tracker import GameTracker, POSITIONS,FULL_DECK
from hlddz_vision import Snapshot
import ast
from pathlib import Path

def replay(p,n,skip,simulate_submit=False):
    seq=p['action_seq']
    pos=p['position']
    me=POSITIONS.index(pos)
    hand=sorted(p['hand_cards']+p['played_cards'][pos])
    counts={'right':17,'left':17}
    seats=['me','right','left']
    for i in range(3):
        if i!=me: counts[seats[i-me]]=20 if i==0 else 17
    if len(hand)!=(17 if me else 20):return 'not full'
    t=GameTracker()
    pool=FULL_DECK-Counter(hand)
    passed={}
    plays={}
    submitted=None
    for idx in range(len(seq)+1):
        actor=seats[idx%3-me]
        plays[actor]=[]
        passed[actor]=False
        snap=Snapshot(0,(1749,984),hand=hand.copy(),counts=counts.copy(),clock=actor,
                      plays=plays.copy(),passes=passed.copy(),counter=dict(pool))
        if idx%skip==0 or idx==len(seq):
            for _ in range(n):
                t.update(snap,submitted=submitted if len(t.records)==idx-3 else None)
            submitted=None
        if idx==len(seq):
            if (t.phase!='playing' or t.next_actor!='me' or t.pending or t.history_error()
                    or t.tip_obscured or t.payload()['action_seq']!=seq):
                return (t.phase,t.next_actor,t.pending,seq,[(r['seat'],r['cards']) for r in t.records])
            return 'OK'
        move=seq[idx]
        if actor=='me':
            if simulate_submit and idx%skip==0:
                submitted=tuple(sorted(move))
            for c in move:hand.remove(c)
        else:
            counts[actor]-=len(move)
            pool.subtract(move)
        plays[actor]=move
        passed[actor]=not move

def run():
    from engine import get_legal_actions
    games={}
    excluded=Counter()
    for text in Path(__file__).with_name('logs').joinpath('助手.log').read_text(encoding='utf8').splitlines():
        if ' 输入=' not in text:continue
        p=ast.literal_eval(text.split(' 输入=')[1])
        seq=p['action_seq']
        if (len(seq)%3!=POSITIONS.index(p['position']) or
                any(sorted(sum(seq[i::3],[]))!=sorted(p['played_cards'][pos]) for i,pos in enumerate(POSITIONS))):
            excluded['座次与出牌序列不符']+=1
            continue
        for i,move in enumerate(seq):
            rival=next((a for a in reversed(seq[max(0,i-2):i]) if a),[])
            if (not move and not rival) or (move and sorted(move) not in get_legal_actions(move,rival)):
                excluded['牌型或跟牌不合法']+=1
                break
        else:
            games[text[:23]]=p
    print('有效记录',len(games),'排除',dict(excluded))
    for skip,auto in ((1,False),(2,False),(3,False),(3,True)):
        stats=Counter()
        for k,p in games.items():
            result=replay(p,5,skip,auto)
            if not isinstance(result,str):
                if stats['failed']<3: print('未完整还原',k)
                result='failed'
            stats[result]+=1
        print('每',skip,'手取样，模拟提交' if auto else '手取样，手动',dict(stats))
if __name__=='__main__':run()

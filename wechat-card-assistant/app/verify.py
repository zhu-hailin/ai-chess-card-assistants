from unittest.mock import patch
import capture,cv2
from hlddz_vision import TableReader,describe,Snapshot
from hlddz_tracker import GameTracker,hand_well_formed
from engine import Advisor,POSITIONS
assert capture.allowed(capture.ROOT/'WeChatAppEx.exe','腾讯欢乐斗地主')
assert not capture.allowed(capture.ROOT/'WeChatAppEx.exe','微信')
assert not capture.allowed('D:/QQLive/WeChatAppEx.exe','腾讯欢乐斗地主')
with patch.object(capture,'target',return_value=None),patch.object(capture.u,'PrintWindow') as pw:
    assert capture.capture((123,456)) is None
    pw.assert_not_called()
r=TableReader()
s=r.read(cv2.imread('recognition.jpg'))
print(describe(s),hand_well_formed(s))
assert s.bottom==[3,11,17] and s.hand==[4,5,6,6,7,8,8,8,9,9,11,12,13,13,13,14,30] and s.plays['left']==[7] and s.clock=='me' and s.passes['right']
t=GameTracker()
t.set_my_pos('landlord_down')
for i in range(5):t.update(s)
print(t.my_pos,t.next_actor,t.pending)
assert t.next_actor=='me'
model=Advisor()
move,rival=model.best(t.payload())
print(move,rival)
assert rival==[7] and (not move or move[0]>7)
for p in POSITIONS:
    assert model.best(dict(position=p,hand_cards=[3,4,5,6,7]))[0]==[3,4,5,6,7]
    assert model.best(dict(position=p,hand_cards=[3,4],action_seq=[[20,30]]))[0]==[]
for side in ('me','left','right'):
    t=GameTracker()
    snap=Snapshot(0,(1280,720),hand=s.hand,counts={'left':17,'right':17})
    for i in range(4):t.update(snap)
    assert t.phase=='bidding'
    if side=='me':snap.hand=sorted(s.hand+[3,3,3])
    else:snap.counts[side]=20
    for i in range(4):t.update(snap)
    assert t.next_actor==side and t.phase=='playing'
    if side=='me':
        from dataclasses import replace
        partial=replace(snap,hand=s.hand,clock='me')
        for _ in range(5):t.update(partial)
        assert t.tip_obscured and t.phase=='playing' and not t.records
        t.update(snap)
        assert not t.tip_obscured and t.hand==snap.hand
        hidden=replace(snap,clock='me',counts={'left':None,'right':17})
        fresh=GameTracker()
        for _ in range(4):fresh.update(hidden)
        assert fresh.my_pos=='landlord' and fresh.next_actor=='me'
        hint=replace(snap,clock='me',plays={'me':[3]})
        for _ in range(6):t.update(hint)
        assert not t.records
    print(side,t.my_pos)
from hlddz_glyphs import Blob, assemble_cards
import numpy as np
column=[Blob(0,y,16,y+16,np.ones((16,16),np.uint8),1,0,label=label,dist=.1)
        for y,label in zip((0,19,38,56,74),('one','joker_O','K','other','joker_R'))]
assert [c.env for c in assemble_cards(column,36)]==[30]
assert not assemble_cards(column[:2],36)
t=GameTracker()
t.set_my_pos('landlord_up')
before=Snapshot(0,(1275,717),hand=[7,7,14,14,14,14],counts={'left':17,'right':15},clock='right')
for _ in range(4):t.update(before)
after=replace(before,counts={'left':17,'right':14},clock='me',plays={'right':[30]},passes={'left':True})
for _ in range(8):t.update(after)
assert t.next_actor=='me' and not t.pending
assert model.best(t.payload())==([14]*4,[30])
print('PASS')


for p in POSITIONS:
    for mode in ('ADP','WP','ResNet'):
        assert model.best(dict(position=p,hand_cards=[3,4],action_seq=[[20,30]]),mode)[0]==[]
        print(p,mode,model.best(dict(position=p,hand_cards=s.hand),mode)[0])
from marks import rectangles
sample=cv2.imread('recognition.jpg')
for w in [1280,960]:
    frame=cv2.resize(sample,(w,w*9//16))
    snap=r.read(frame)
    assert snap.hand==s.hand,(w,snap.hand)
    boxes=rectangles(snap,[11])
    assert len(boxes)==1 and abs(boxes[0][0]/w-.39)<.02,boxes
print('model and resize OK')
# Reproduce the four sixes with four cards left in the opposing hand.
seq=[[5,5,5,8],[3]*4,[],[],[11],[12],[17],[30],[],[7]*4,[],[13]*4,[],[],[5,8,8,8],[14,14,14,20],[],[6]*4]
end=dict(position='landlord',hand_cards=[9]*4+[10,10,17],action_seq=seq,
         played_cards={p:sum(seq[i::3],[]) for i,p in enumerate(POSITIONS)},
         last_move_dict=dict(zip(POSITIONS,seq[-3:])),num_cards_left_dict=dict(zip(POSITIONS,[7,11,4])),
         last_pid='landlord_up',bomb_num=4)
assert model.best(end,'ResNet')[0]==[]
assert model.reviewed_best(end,'ResNet')==([9]*4,[6]*4,True)
for role,left in [('landlord',5),('landlord_down',4)]:
    case=dict(end,position=role,num_cards_left_dict=dict(end['num_cards_left_dict'],landlord_up=left))
    with patch.object(model,'best',return_value=([],[6]*4)) as lookup:
        assert model.reviewed_best(case,'ResNet')==([],[6]*4,False)
        assert lookup.call_count==1
with patch.object(model,'best',side_effect=[([],[6]*4),([9]*4,[6]*4),([],[6]*4)]):
    assert model.reviewed_best(end,'ResNet')==([],[6]*4,False)
print('PASS endgame')

from engine import finish_plan,get_legal_actions
# Recorded endgames and a possible counter-bomb.
rocket=dict(position='landlord',hand_cards=[17,17,20,30],action_seq=[[4]*4,[]],
            last_pid='landlord_down',played_cards={'landlord':[6,6,11,11,14,14,14,14,7,8,12,12,12,13,13,13],
            'landlord_down':[4]*4},num_cards_left_dict=dict(zip(POSITIONS,[4,13,17])))
for mode in ('WP','ADP','ResNet'):
    assert model.recommend(rocket,mode)==([20,30],[4]*4,'再出 2 2')
    direct=dict(position='landlord_down',hand_cards=[3,14,14,14,14,30],last_pid='landlord_down')
    assert model.recommend(direct,mode)==(direct['hand_cards'],[],'一手走完')
info=model.build_infoset(rocket)
info.last_pid='landlord_up'
info.player_position='landlord_down'
info.num_cards_left_dict=dict(zip(POSITIONS,[13,4,17]))
assert not finish_plan(info,[])
info=model.build_infoset(end)
assert not finish_plan(info,[])  # The unseen four 4s can beat a single 2.
info.player_hand_cards=[3,14,14,14,14]
info.legal_actions=get_legal_actions(info.player_hand_cards,[4]*4)
info.other_hand_cards=[3,3,5,7,8,8,9,9,10,11,12,13,13,17,20]
assert finish_plan(info,[])==[[14]*4,[3]]
info.other_hand_cards[-2]=30
assert not finish_plan(info,[])
info.player_hand_cards=[3,14,14,14,14,30]
info.legal_actions=get_legal_actions(info.player_hand_cards,[4]*4)
info.other_hand_cards[-2]=17
assert finish_plan(info,[])==[[14]*4,[30],[3]]
print('PASS finish plans')

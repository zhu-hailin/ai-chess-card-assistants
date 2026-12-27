"""Opt-in, single-deal card selection. No desktop input or bidding actions."""
import ctypes as c
import logging
import time
from collections import Counter
from ctypes import wintypes as w
import capture

log=logging.getLogger('douzero.assistant')
u=capture.u
u.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]

def click_game(key, size, x, y):
    hwnd=key[0]
    rect=w.RECT()
    if (not u.GetClientRect(hwnd,c.byref(rect)) or (rect.right,rect.bottom)!=size
            or not (0<x<rect.right and 0<y<rect.bottom) or capture.target(hwnd)!=key):
        raise RuntimeError('游戏窗口已改变')
    pos=(int(y)<<16)|int(x)
    if not u.PostMessageW(hwnd,0x200,0,pos) or not u.PostMessageW(hwnd,0x201,1,pos):
        raise RuntimeError('窗口未接收点击')
    time.sleep(.04)
    if not u.PostMessageW(hwnd,0x202,0,pos):
        raise RuntimeError('窗口未接收松开操作')

class AutoPlay:
    def __init__(self,deal):
        self.deal=deal
        self.active=True
        self.reason=''
        self.last_frame=None
        self.expected=None
        self.sent=None
        self.submitted=None
        self.at=0
        self.turn=None

    def stop(self,reason):
        if self.active:
            self.active=False
            self.reason=reason
            log.info('自动出牌关闭 %s',reason)

    def submitted_for(self,deal,turn):
        if (self.active and self.deal is deal and self.turn==turn
                and self.sent is not None and time.monotonic()-self.sent<=2):
            return self.submitted
        return None

    def step(self,key,frame_size,s,buttons,move,turn):
        if not self.active:
            return
        if self.turn!=turn:
            self.turn=turn
            self.expected=self.sent=self.submitted=self.last_frame=None
        if not s.table_visible or s.clock!='me' or not s.hand or set(buttons)&{'加倍','超级加倍','不加倍','叫地主','不叫','抢地主','不抢','开始游戏'}:
            self.last_frame=None
            return
        name='出牌' if move else ('不出' if '不出' in buttons else '要不起')
        now=time.monotonic()
        if self.sent is not None:
            if now-self.sent>2:
                self.stop('未确认出牌，请手动操作')
            return
        cards=sorted(s.hand_cards,key=lambda card:card.x1)
        if [c.env for c in cards]!=sorted(s.hand,reverse=True) or Counter(move)-Counter(s.hand):
            self.last_frame=None
            return
        height=s.size[1]
        # WeChat's rank tops are around 704 at rest and 672 when lifted.
        heights=[card.y1*1080/height for card in cards]
        if any(683<y<693 or y>740 for y in heights):
            if self.expected and now-self.at>1.3:
                log.warning('抬牌位置不明确 高度=%s',list(map(round,heights)))
                self.stop('选牌未确认，请手动操作')
            self.last_frame=None
            return
        raised=tuple(i for i,y in enumerate(heights) if y<=683)
        selected=Counter(cards[i].env for i in raised)
        target=Counter(move)
        if self.expected is not None:
            # WeChat may lift the rest of an airplane together with the third
            # matching card. Keep the shortcut only if every raised card belongs.
            if not self.expected<=selected<=target:
                if now-self.at>1.3:
                    log.warning('抬牌未确认 预期=%s 实际=%s 高度=%s',dict(self.expected),dict(selected),list(map(round,heights)))
                    self.stop('选牌未确认，请手动操作')
                return
            log.info('已确认选牌 %s/%s 高度=%s',len(raised),len(move),list(map(round,heights)))
            self.expected=None
        if selected-target:
            self.stop('选牌与建议不符，请手动操作')
            return
        # An unfinished pair or straight can grey out 出牌. Its live button is
        # required for submission, not to select the rest of a confirmed hand.
        btn=buttons.get(name)
        if btn is None and (selected==target or not raised):
            if selected==target and raised and self.at and now-self.at>1.5:
                self.stop('出牌按钮未确认，请手动操作')
            self.last_frame=None
            return
        signature=(tuple(s.hand),tuple(move),raised,frame_size,name,
                   (btn.x,btn.y) if selected==target else None)
        if signature!=self.last_frame:
            self.last_frame=signature
            return
        offset=frame_size[1]-height
        if selected==target:
            x,y=btn.x,btn.y
            action=name
        else:
            index=next(i for i,card in enumerate(cards) if i not in raised and selected[card.env]<target[card.env])
            card=cards[index]
            x,y=(card.x1+card.x2)//2,card.y1+round(height*.09)
            self.expected=selected+Counter([card.env])
            self.at=now
            action='选牌 '+card.rank
        if not self.active:
            return
        click_game(key,frame_size,x,y+offset)
        if selected==target:
            self.sent=time.monotonic()
            self.submitted=tuple(sorted(move))
        log.info('自动操作 %s 已选=%s 目标=%s 按钮=%s',action,dict(selected),move,sorted(buttons))

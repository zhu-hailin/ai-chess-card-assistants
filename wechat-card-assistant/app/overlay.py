"""Local overlay artwork. Coordinates are in logical pixels at 96 DPI."""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from collections import Counter

from PIL import Image, ImageDraw, ImageFont

BG='#101823'
MINT='#62edc6'
MUTED='#a2b4c8'
WHITE='#f3f7fd'
W,H=364,254
S=3

@dataclass(frozen=True)
class View:
    title: str
    detail: str=''
    hand: tuple=()
    role: str=''
    counts: tuple=()
    move: tuple | None=None
    kind: str=''
    online: bool=False
    error: bool=False
    decision: str=''
    deal: object=None
    marks: tuple=()

@lru_cache(maxsize=80)
def font(size,face):
    path=Path(os.environ['WINDIR'])/'Fonts'/face
    return ImageFont.truetype(str(path),round(size*S))

def rect(coords):
    return tuple(round(n*S) for n in coords)

def text(draw,x,y,value,size,color=WHITE,face='msyh.ttc',align='center',limit=330):
    f=font(size,face)
    while f.getlength(value)>limit*S and size>11:
        size-=1
        f=font(size,face)
    if f.getlength(value)>limit*S:
        value=value[:int(len(value)*limit*S/f.getlength(value))-2]+'…'
    l,t,r,b=draw.textbbox((0,0),value,font=f)
    offset={'left':l,'center':(l+r)/2,'right':r}[align]
    draw.text((round(x*S-offset),round(y*S-(b+t)/2)),value,font=f,fill=color)

@lru_cache(maxsize=2)
def background(active):
    im=Image.new('RGB',(W*S,H*S),BG)
    d=ImageDraw.Draw(im)
    upper,lower=((23,63,68),(22,41,53)) if active else ((32,49,70),(24,37,54))
    for y in range(140*S):
        color=tuple(round(a+(b-a)*y/(140*S)) for a,b in zip(upper,lower))
        d.line((14*S,46*S+y,350*S,46*S+y),fill=color)
    d.rounded_rectangle(rect((6,38,358,194)),radius=22*S,outline=BG,width=8*S)
    d.rounded_rectangle(rect((14,46,350,186)),radius=14*S,outline='#2a5258' if active else '#2b4057',width=S)
    text(d,24,23,'♠',23,MINT,'seguisym.ttf')
    text(d,42,23,'DouZero',17,WHITE,'segoeuib.ttf','left')
    return im

def fan(im):
    for angle,x,y,color in [(24,163,88,'#38758a'),(-24,201,88,'#338879'),(0,182,83,MINT)]:
        card=Image.new('RGBA',(34*S,44*S))
        d=ImageDraw.Draw(card)
        d.rounded_rectangle(rect((1,1,33,43)),radius=5*S,fill=color,outline='#182b3d',width=S)
        if angle==0:
            text(d,17,22,'♠',23,'#133538','seguisym.ttf')
        card=card.rotate(angle,Image.Resampling.BICUBIC,expand=True)
        im.paste(card,(x*S-card.width//2,y*S-card.height//2),card)

def play_cards(d,move):
    gap=4 if len(move)<9 else 2
    width=min(45,(312+gap)/len(move)-gap)
    start=(W-(width+gap)*len(move)+gap)/2
    for i,rank in enumerate(move):
        x=start+i*(width+gap)
        joker=rank in ('大王','小王')
        color='#c24439' if rank=='大王' else '#122633'
        d.rounded_rectangle(rect((x,86,x+width,149)),radius=round(min(6,width/4)*S),fill='#8eaabd')
        d.rounded_rectangle(rect((x,85,x+width,147)),radius=round(min(6,width/4)*S),fill='#fffaf0' if joker else '#f6fbfc')
        if joker:
            for j,ch in enumerate(rank):
                text(d,x+width/2,105+22*j,ch,min(18,width*.87),color,'msyhbd.ttc')
        else:
            text(d,x+width/2,115,rank,min(32,width*(.76 if rank=='10' else 1.1)),color,'segoeuib.ttf',limit=width-1)

def render(v,scale):
    im=background(v.move is not None or bool(v.decision)).copy()
    d=ImageDraw.Draw(im)
    status=v.role or ('已连接' if v.online else '等待连接')
    if v.error: status='已暂停'
    if v.title.startswith('正在加载'): status='启动中'
    dot='#ff997d' if v.error else MINT if v.online else '#f5c275'
    d.ellipse(rect((339,19,347,27)),fill=dot)
    text(d,330,23,status,12,WHITE,align='right')
    if v.decision:
        text(d,182,72,v.title,14,MINT,'msyhbd.ttc')
        text(d,182,114,v.decision,33,WHITE,'msyhbd.ttc')
        text(d,182,163,v.detail,13,'#c4dadf',limit=310)
    elif v.move is not None:
        if v.move:
            text(d,182,66,'建议出牌   ·   '+v.kind,14,MINT,'msyhbd.ttc')
            play_cards(d,v.move)
        else:
            text(d,182,74,'建议',14,MINT)
            text(d,182,114,'不出',34,WHITE,'msyhbd.ttc')
        text(d,182,166,v.detail,13,'#c4dadf',limit=310)
    else:
        fan(im)
        text(d,182,131,v.title,20,'#ffba9f' if v.error else WHITE,'msyhbd.ttc')
        text(d,182,161,v.detail,13,MUTED,limit=306)
    text(d,17,206,'我的手牌'+(f'   {len(v.hand)} 张' if v.hand else ''),12,MUTED,align='left')
    if v.counts:
        left,right=v.counts
        text(d,347,206,f'左家 {left}    右家 {right}',12,MUTED,align='right')
    if v.hand:
        highlighted=Counter(v.move or ())
        gap=2
        widths=[1.28 if rank=='10' else 1 for rank in v.hand]
        unit=min(26,(334-gap*(len(v.hand)-1))/sum(widths))
        x=15
        for rank,factor in zip(v.hand,widths):
            width=unit*factor
            chosen=highlighted[rank]>0
            if chosen: highlighted[rank]-=1
            d.rounded_rectangle(rect((x,220,x+width,251)),radius=4*S,fill=MINT if chosen else '#253547')
            joker=rank in ('大王','小王')
            if joker:
                for j,ch in enumerate(rank):
                    text(d,x+width/2,229+13*j,ch,11,'#0d2927' if chosen else '#ffb191','msyhbd.ttc')
            else:
                text(d,x+width/2,235,rank,min(16,unit*(.86 if rank=='10' else 1.1)),
                     '#0d2927' if chosen else WHITE,'seguisb.ttf')
            x+=width+gap
    else:
        text(d,17,235,'等待发牌' if not v.error else '暂无手牌',14,'#71869c',align='left')
    return im.resize((round(W*scale),round(H*scale)),Image.Resampling.LANCZOS)

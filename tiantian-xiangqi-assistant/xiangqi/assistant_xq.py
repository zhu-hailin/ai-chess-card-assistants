from pathlib import Path
import sys, threading, queue, logging
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import capture
from marks import Marks
import time
import tkinter as tk
from vision import Reader
from fish import *


TITLES={'天天象棋'}
BG='#10212b'
FG='#f1f6f8'
MINT='#75efd1'
GOLD='#e6bb7a'
RED='#b03323'
BLACK='#21272a'
INK='#79522c'
ARROW='#007c70'
HEIGHT=714
BOARD_Y=172
WDL_COLORS=('#e36b5b','#b6c1c7','#303e4b')


def wdl_labels(wdl):
    labels=('红胜','和棋','黑胜')
    if wdl is None:
        return tuple(label+' --' for label in labels)
    return tuple(f'{label} {value/10:.1f}%' for label,value in zip(labels,wdl))
initial=expand(START)

class BoardMarks(Marks):
    def paint(self,width,offset,points):
        (x,y,d),(u,v,_)=points
        line=max(4,round(d*.065))
        ink='#102539'
        for cx,cy,color in ((x,y,'#00ffae'),(u,v,'#ffce32')):
            r=d*.455
            for stroke,size in ((ink,line+4),(color,line)):
                self.canvas.create_rectangle(cx-r,cy-r,cx+r,cy+r,outline=stroke,width=size)
        # Leave both characters legible, including adjacent moves.
        margin=min(.33,d*.37/max(abs(u-x),abs(v-y)))
        dx,dy=(u-x)*margin,(v-y)*margin
        for color,size,pad in ((ink,line+4,3),('#00ffae',line,0)):
            self.canvas.create_line(x+dx,y+dy,u-dx,v-dy,fill=color,width=size,
                arrow='last',arrowshape=(line*2+pad,line*2.6+pad,line*1.35+pad))

def endpoints(points,move,flip):
    return tuple(points[89-i if flip else i] for i in (index(move),index(move[2:])))

def watch(events,stop):
    reader=Reader()
    last=None
    sent=None
    stable=None
    window=None
    obscured=0
    while not stop.is_set():
        key=a=None
        try:
            key=capture.find(TITLES)
            if window != key:
                if window is not None:
                    events.put(('frame',(None,False,'等待微信「天天象棋」')))
                window=key
                stable=last=sent=None
                obscured=0
            a=capture.capture(key,TITLES) if key else None
            if a is None:
                raise ValueError('等待微信「天天象棋」')
            b,flip=reader.read(a)
            validate(b)
            if stable and sum(x!=y for x,y in zip(stable,b))==1:
                raise ValueError('等待走子完成')
            value=(b,flip,'')
        except (ValueError,RuntimeError) as e:
            value=(None,False,str(e))
        except Exception:
            logging.exception('读取棋盘')
            value=(None,False,'读取异常，请查看日志')
        if key and a is not None and not value[0] and stable:
            obscured+=1
            if obscured<=8:
                value=(None,False,'同步中…')
            else:
                value=(None,False,'请检查棋盘遮挡')
        else:
            obscured=0
        if value[0] and value!=last and stable and sent and sent[0]:
            sent=(None,False,'同步中…')
            events.put(('frame',sent))
        if (value==last or value[2]=='同步中…') and value!=sent:
            if value[0] or not key:
                stable=value[0]
            events.put(('frame',value))
            sent=value
        last=value
        if value[0] and value==sent:
            events.put(('grid',(time.monotonic(),key,a.shape[1],a.shape[0],reader.points)))
        else:
            events.put(('grid',None))
        stop.wait(.25 if key else .8)

def engine(tasks,events):
    worker=Engine()
    try:
        while True:
            task=tasks.get()
            while task is not None and not tasks.empty():
                task=tasks.get()
            if task is None:
                return
            version,record,finish,multi=task
            def progress(snapshot,legal,lines):
                events.put(('progress',(version,snapshot,legal,lines)))
            b,red=record.current
            try:
                moves,m,score=worker.search(b,red,lambda: not tasks.empty(),
                    record=record,finish=finish,multi=multi,on_update=progress)
                events.put(('stats',(version,worker.record,worker.depth,worker.elapsed,worker.cp,worker.pv,worker.candidates)))
                events.put(('result',(version,moves,m,score,'')))
            except Exception as e:
                logging.exception('分析失败')
                events.put(('result',(version,[],None,'',str(e)[:24])))
    finally:
        worker.close()

def next_red(old,b,flip):
    if b==initial:
        return True
    if old:
        diff=[i for i in range(90) if old[i]!=b[i]]
        if len(diff)==2:
            for a,z in (diff,diff[::-1]):
                if b[a]=='.' and old[a]==b[z]:
                    return old[a].islower()
    return not flip

class App:
    multi=False
    candidates=()
    choice=0
    pinned=None
    base_eval=None
    disconnected=False
    verified=None
    live_record=None
    record=None
    thinking=False
    finish=None
    retry=False
    stats=''
    variation=''
    last_eval=None
    def __init__(self,root):
        self.root=root
        self.scale=min(root.winfo_fpixels('1i')/96,(root.winfo_screenheight()-105)/HEIGHT)
        d=self.d
        root.title('天天象棋助手  ·  皮卡鱼')
        root.geometry(f'{d(438)}x{d(HEIGHT)}+22+45')
        root.attributes('-topmost',True)
        root.resizable(False,False)
        root.configure(bg=BG)
        self.c=tk.Canvas(root,bg=BG,highlightthickness=0)
        self.c.pack(fill='both',expand=True)
        self.c.bind('<Button-1>',self.click)
        self.live=True
        self.flip=False
        self.red=True
        self.b=self.previous=self.move=self.selected=None
        self.score=""
        self.wdl=None
        self.live_red=True
        self.latest=(None,False,'正在连接微信')
        self.moves=[]
        self.history=[]
        self.version=0
        self.anim=None
        self.status='正在连接微信'
        self.events=queue.Queue()
        self.overlay=BoardMarks(root,TITLES)
        self.grid=None
        self.tasks=queue.Queue()
        self.stop=threading.Event()
        self.buttons=[]
        for i,(label,cmd) in enumerate([('重播',self.replay),('红方走',self.side),('推演',self.toggle),('悔棋',self.undo),('停止分析',self.toggle_analysis)]):
            button=tk.Button(root,text=label,command=cmd,bg=MINT if not i else '#243d49',fg=BG if not i else FG,
                 activebackground='#499485',activeforeground=FG,bd=0,relief='flat',cursor='hand2',font=('Microsoft YaHei UI',-d(14),'bold'))
            button.place(x=d(15+82*i),y=d(661),width=d(78),height=d(37))
            self.buttons.append(button)
        self.multi_button=tk.Button(root,text='前三候选',command=self.toggle_candidates,
            bg='#243d49',fg=FG,activebackground=MINT,activeforeground=BG,relief='flat',
            bd=0,cursor='hand2',font=('Microsoft YaHei UI',-d(13),'bold'))
        self.multi_button.place(x=d(342),y=d(10),width=d(81),height=d(29))
        self.draw()
        threading.Thread(target=watch,args=(self.events,self.stop),daemon=True).start()
        self.worker=threading.Thread(target=engine,args=(self.tasks,self.events),daemon=True)
        self.worker.start()
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.poll()

    def close(self):
        if self.finish:
            self.finish.set()
        self.stop.set()
        self.tasks.put(None)
        self.worker.join(timeout=1.5)
        self.root.destroy()

    def d(self,x):
        return round(x*self.scale)

    def xy(self,i):
        if self.flip:
            i=89-i
        return (35+i%9*46,BOARD_Y+i//9*46)

    def text(self,x,y,s,size,color,anchor='center',family='Microsoft YaHei UI',tag='base'):
        self.c.create_text(self.d(x),self.d(y),text=s,font=(family,-self.d(size),'bold'),fill=color,anchor=anchor,tags=tag)

    def line(self,*points,**kw):
        self.c.create_line(*map(self.d,points),fill=INK,**kw)

    def circle(self,x,y,r,color,edge,width=1,tag='base'):
        self.c.create_oval(*map(self.d,[x-r,y-r,x+r,y+r]),fill=color,outline=edge,width=self.d(width),tags=tag)

    def piece(self,i,tag='base'):
        x,y=self.xy(i)
        p=self.b[i]
        color=RED if p.isupper() else BLACK
        self.circle(x,y+2,20,'#86532d','#86532d',tag=tag)
        self.circle(x,y,20,'#ffe2ab','#764621',tag=tag)
        self.circle(x,y,17,'#ffe6b4',color,tag=tag)
        self.text(x,y,PIECES[p],25,color,'center','楷体',tag)

    def draw_wdl(self):
        for (x,anchor),label in zip(((16,'w'),(219,'center'),(422,'e')),wdl_labels(self.wdl)):
            self.text(x,110,label,13,FG,anchor,tag='wdl_labels')
        d=self.d
        left,right=d(16),d(422)
        self.c.create_rectangle(left-1,d(125)-1,right+1,d(133)+1,
                                fill='#233a45',outline='#627780',width=1)
        if self.wdl is None:
            return
        total=0
        start=left
        for value,color in zip(self.wdl,WDL_COLORS):
            total+=value
            end=left+round((right-left)*total/1000)
            if end>start:
                self.c.create_rectangle(start,d(125),end,d(133),fill=color,outline='',tags='wdl_bar')
            start=end

    def draw(self,moving=False):
        c=self.c
        c.delete('all')
        self.draw_wdl()
        self.text(16,25,'天天象棋',19,FG,'w')
        mode='微信同步  ·  皮卡鱼' if self.live else '本地推演  ·  皮卡鱼'
        origin=self.record.origin if self.record else ''
        self.text(326,25,mode.split('  ')[0]+(' · '+origin if origin else ' · 皮卡鱼'),12,GOLD if origin else MINT,'e')
        if self.multi:
            self.draw_candidates()
        self.text(16,56,self.status,23 if self.move else 14,MINT if self.move else FG,'w')
        if self.variation:
            self.text(16,83,self.variation,12,FG,'w')
        if self.b and self.record:
            total=len(self.record.moves)
            info=f'已记 {total//2} 回合'+(' + 1 手' if total%2 else '')
            count=self.record.repeats
            if count>1:
                info+=f'   同局面第 {count} 次'
            self.text(15,623,info,12,GOLD if count>1 else FG,'w')
            self.text(423,623,self.stats,12,MINT,'e')
        if self.b:
            if self.score:
                self.text(421,80,self.score,14,MINT,'e')
            self.text(421,54,('红方' if self.red else '黑方')+'行棋',15,GOLD,'e')
        self.buttons[0].config(text='重试' if self.retry else '重播',state='normal' if self.move or self.retry else 'disabled')
        enabled=self.b and (not self.live or self.latest[0])
        stopping=self.thinking and self.finish.is_set()
        self.buttons[4].config(text='停止分析' if self.thinking else '继续分析',
            state='normal' if enabled and not stopping else 'disabled')
        if enabled:
            phase='正在停止…' if stopping else '持续分析中' if self.thinking else '分析中断' if self.retry else '分析已停止'
            self.text(219,645,phase,13,MINT if self.thinking else GOLD)
        self.buttons[1].config(text='换黑走' if self.red else '换红走',state='normal' if self.b and (not self.live or self.latest[0]) else 'disabled')
        self.buttons[2].config(text='推演' if self.live else '同步')
        self.buttons[3].config(state='normal' if self.history and not self.live else 'disabled')
        c.create_rectangle(*map(self.d,[12,BOARD_Y-27,426,BOARD_Y+441]),fill=GOLD,outline='#f6d399',width=2)
        for i in range(10):
            self.line(35,BOARD_Y+46*i,403,BOARD_Y+46*i)
        for i in range(9):
            x=35+i*46
            self.line(x,BOARD_Y,x,BOARD_Y+184)
            self.line(x,BOARD_Y+230,x,BOARD_Y+414)
            if i in (0,8):
                self.line(x,BOARD_Y+184,x,BOARD_Y+230)
        for y in (BOARD_Y,BOARD_Y+322):
            self.line(173,y,265,y+92)
            self.line(265,y,173,y+92)
        for x,s in [(124,'楚  河'),(314,'汉  界')]:
            self.text(x,BOARD_Y+207,s,25,INK,'center','楷体')
        for i in [19,25,64,70,*range(27,36,2),*range(54,63,2)]:
            x,y=self.xy(i)
            for h in (-1,1):
                for v in (-1,1):
                    if 35<x+10*h<403:
                        self.line(x+10*h,y+4*v,x+4*h,y+4*v,x+4*h,y+10*v)
        if not self.b:
            return
        a=index(self.move) if self.move else None
        for i,p in enumerate(self.b):
            if p!='.' and i!=a:
                self.piece(i)
        if self.move:
            z=index(self.move[2:])
            x,y=self.xy(a)
            X,Y=self.xy(z)
            self.circle(X,Y,21,'',ARROW,3)
            c.create_line(*map(self.d,[x,y,X,Y]),fill=ARROW,width=self.d(5),arrow='last',arrowshape=tuple(map(self.d,[13,16,7])))
            self.piece(a,'moving')
        if self.selected is not None:
            self.circle(*self.xy(self.selected),21,'','#0071be',3)
            for m in self.moves:
                if index(m)==self.selected:
                    self.circle(*self.xy(index(m[2:])),6,'#1973a2','white')

    def cancel(self):
        if self.anim:
            self.root.after_cancel(self.anim)
            self.anim=None

    def toggle_analysis(self):
        if self.thinking:
            self.cancel()
            self.finish.set()
            self.draw()
        elif self.b and (not self.live or self.latest[0]):
            self.change(self.b,self.red)

    def replay(self):
        if self.retry:
            return self.change(self.b,self.red)
        if not self.move:
            return
        self.cancel()
        self.selected=None
        self.draw()
        x,y=self.xy(index(self.move))
        u,v=self.xy(index(self.move[2:]))
        def end_replay():
            self.anim=None
            self.draw()
        def tick(n=1):
            f=lambda k:(k/36)**2*(3-2*k/36)
            def delta(dist):
                return self.d(dist*f(n))-self.d(dist*f(n-1))
            self.c.move('moving',delta(u-x),delta(v-y))
            self.anim=self.root.after(20,tick,n+1) if n<36 else self.root.after(500,end_replay)
        self.anim=self.root.after(220,tick)

    def change(self,b,red,reason=''):
        self.cancel()
        self.overlay.hide()
        if self.finish:
            self.finish.set()
        self.thinking=False
        self.version+=1
        self.b,self.red=b,red
        self.candidates=()
        self.choice=0
        self.pinned=None
        self.stats=self.variation=''
        self.retry=False
        self.score=""
        self.wdl=None
        self.move=self.selected=None
        self.moves=[]
        waiting=self.live and red==self.flip
        self.status=reason or ('等待对方走棋' if waiting else '正在分析…')
        if b and not reason:
            if not self.record or self.record.current!=(b,red):
                self.record=Record.start(b,red)
            if not self.record.moves:
                self.last_eval=None
            if self.last_eval and self.last_eval[0].positions==self.record.positions[:-1]:
                self.base_eval=self.last_eval[1]
            elif not self.last_eval or self.last_eval[0]!=self.record:
                self.base_eval=None
            self.thinking=True
            self.finish=threading.Event()
            self.tasks.put((self.version,self.record,self.finish,self.multi and not waiting))
        self.draw()

    def track(self):
        b,flip,error=self.latest
        if b:
            if self.live_record is None:
                side=next_red(None,b,flip)
                self.live_record=Record.start(b,side,'断线重记' if self.disconnected else '')
                self.disconnected=False
            else:
                old=self.live_record
                self.live_record=old.observe(b,flip)
                # 上个局面的合法着由引擎给出，可在重放前发现识别跳变。
                if (self.verified and self.verified[0]==old.current
                        and len(self.live_record.moves)==len(old.moves)+1
                        and self.live_record.moves[-1] not in self.verified[1]):
                    self.live_record=Record.start(b,next_red(None,b,flip),'走法不连续')
                if old!=self.live_record and len(self.live_record.moves)<=1 and self.live_record.origin:
                    logging.info('棋谱记录 %s 之前 %d 手',self.live_record.origin,len(old.moves))
            self.previous,self.live_red=self.live_record.current
        elif error!='同步中…':
            if self.live_record:
                self.disconnected=True
            self.verified=None
            self.live_record=self.previous=None
            self.live_red=True

    def sync(self):
        self.track()
        b,flip,error=self.latest
        self.record=self.live_record
        if not b:
            held=self.previous if error=='同步中…' else None
            return self.change(held,self.live_red,error)
        self.flip=flip
        self.change(b,self.live_red)

    def show_stats(self,data):
        version,record,depth,elapsed,cp,pv,*extra=data
        if version!=self.version:
            return
        self.record=record
        lines=extra[0] if extra else ()
        self.wdl=lines[0].wdl if lines else None
        if self.multi and (not self.live or self.red!=self.flip):
            self.candidates=lines
        if self.live:
            self.live_record=record
        self.stats=f'深度 {depth}   {elapsed/1000:.2f} 秒' if depth else ''
        if cp is not None:
            if self.base_eval is not None:
                delta=cp-self.base_eval
                self.stats+=f'   Δ {delta/100:+.2f}'
            self.last_eval=(record,cp)
        self.primary_stats=self.stats
        self.set_line(pv)

    def set_line(self,pv):
        self.variation=''
        if pv and (not self.live or self.red!=self.flip):
            board=self.b
            line=[]
            for move in pv:
                if not re.fullmatch('[a-i][0-9][a-i][0-9]',move) or board[index(move)]=='.':
                    break
                line.append(notation(board,move))
                board=apply(board,move)
            self.variation='预计  '+'  '.join(line) if line else ''

    def toggle_candidates(self):
        self.multi=not self.multi
        width=self.d(714 if self.multi else 438)
        self.root.geometry(f'{width}x{self.d(HEIGHT)}')
        if self.multi and self.root.winfo_x()+width>self.root.winfo_screenwidth():
            left=max(0,self.root.winfo_screenwidth()-width-16)
            self.root.geometry(f'+{left}+{max(0,self.root.winfo_y())}')
        self.multi_button.config(text='收起候选' if self.multi else '前三候选',
            fg=BG if self.multi else FG,bg=MINT if self.multi else '#243d49')
        if self.b and (not self.live or self.latest[0]):
            self.change(self.b,self.red)
        else:
            self.draw()

    def draw_candidates(self):
        def box(x,y,r,b,color):
            self.c.create_rectangle(*map(self.d,(x,y,r,b)),fill=color,outline='')
        box(438,0,714,HEIGHT,'#152d38')
        self.text(455,27,'候选走法',18,FG,'w')
        self.text(697,27,'红方视角',12,GOLD,'e')
        if not self.candidates:
            msg='等待棋盘' if not self.b else self.status
            self.text(576,111,msg,13,FG)
        for i,item in enumerate(self.candidates):
            y=57+103*i
            selected=self.choice==i
            box(451,y,701,y+93,'#24514f' if selected else '#203d49')
            if selected:
                box(451,y,455,y+93,MINT)
            self.text(465,y+23,f'{i+1}  '+notation(self.b,item.move),16,MINT if selected else FG,'w')
            self.text(690,y+23,item.score,12,FG,'e')
            times=self.record.advance(item.move).repeats
            label=f'落子后同局面第 {times} 次' if times>1 else '落子后未见重复'
            for (x,anchor),part in zip(((465,'w'),(578,'center'),(690,'e')),wdl_labels(item.wdl)):
                self.text(x,y+48,part,11,FG,anchor)
            self.text(465,y+73,label,12,GOLD if times>1 else '#b3c9d0','w')
            self.text(690,y+73,'已选中' if selected else f'深度 {item.depth}',12,MINT if selected else FG,'e')
        self.text(455,395,'棋谱连续性',16,FG,'w')
        if not self.record:
            self.text(455,426,'已中断' if self.disconnected else '等待接入',13,GOLD,'w')
        if self.record:
            origin=self.record.origin or '从开局记录'
            self.text(455,426,origin+' · 已记 '+str(len(self.record.moves))+' 手',13,GOLD if self.record.origin else MINT,'w')
            self.text(455,453,f'当前局面第 {self.record.repeats} 次出现',13,FG,'w')
            for i in range(min(4,len(self.record.moves))):
                k=len(self.record.moves)-1-i
                board,red=self.record.positions[k]
                self.text(455,483+i*22,f'{k+1}   '+('红  ' if red else '黑  ')+notation(board,self.record.moves[k]),13,FG,'w')
        self.text(455,596,'重复仅统计已记录的局面。',12,'#b3c9d0','w')
        self.text(455,616,'选择只切换提示，不会落子。',12,'#b3c9d0','w')

    def choose(self,i):
        self.pinned=self.candidates[i].move if i else None
        self.cancel()
        self.select_line(i)
        self.draw()

    def select_line(self,i):
        item=self.candidates[i]
        self.choice=i
        self.move=item.move
        self.status=notation(self.b,self.move)
        self.score=item.score
        self.wdl=item.wdl
        self.stats=self.primary_stats if i==0 else f'候选 {i+1}   深度 {item.depth}'
        self.set_line(item.pv)

    def progress(self,data):
        version,record,moves,lines=data
        if version!=self.version or not self.thinking or not lines:
            return
        top=lines[0]
        self.show_stats((version,record,top.depth,max(x.elapsed for x in lines),top.cp,top.pv,lines))
        self.score=top.score
        if self.live:
            self.verified=((self.b,self.red),frozenset(moves))
        if not self.live or self.red!=self.flip:
            self.moves=moves
            if self.candidates:
                self.follow_candidate()
            else:
                self.move=top.move
                self.status=notation(self.b,self.move)
        if self.anim is None:
            self.draw()

    def follow_candidate(self):
        i=next((i for i,c in enumerate(self.candidates) if c.move==self.pinned),None)
        if i is None:
            self.pinned=None
        self.select_line(i or 0)

    def poll(self):
        pending=None
        while not self.events.empty():
            kind,data=self.events.get()
            if kind=='grid':
                self.grid=data
            elif kind=='frame':
                self.latest=data
                if self.live:
                    self.sync()
                else:
                    self.track()
            elif kind=='progress':
                # 浅层搜索经常在一帧内返回多次，只绘制这帧最新的完整结果。
                if data[0]==self.version:
                    pending=data
            elif kind=='stats':
                self.show_stats(data)
            else:
                version,moves,m,score,error=data
                if version!=self.version:
                    continue
                pending=None
                self.thinking=False
                self.retry=bool(error)
                if error:
                    self.wdl=None
                    self.candidates=()
                    self.stats=self.variation=''
                self.score=score
                if self.live and moves:
                    self.verified=((self.b,self.red),frozenset(moves))
                if self.live and self.red==self.flip:
                    self.status=error or ('等待对方走棋' if m else '无合法走法')
                    self.draw()
                    continue
                self.moves,self.move=moves,m
                self.status=notation(self.b,m) if m else error or '无合法走法'
                logging.info('%s %s %s %s','同步' if self.live else '推演','红' if self.red else '黑',self.status,m)
                if m and self.candidates:
                    self.follow_candidate()
                self.cancel()
                self.draw()
        if pending is not None:
            self.progress(pending)
        marks=()
        if self.live and self.move and self.grid and self.red!=self.flip and self.b==self.latest[0]:
            stamp,key,width,height,points=self.grid
            if time.monotonic()-stamp<.85:
                marks=(key,width,height,0,endpoints(points,self.move,self.flip))
        self.overlay.update(marks)
        self.root.after(60,self.poll)

    def side(self):
        if self.live and not self.latest[0]:
            return
        self.history.clear()
        self.verified=None
        self.record=Record.start(self.b,not self.red,'手动换方')
        if self.live:
            self.live_record=self.record
            self.live_red=not self.red
        self.change(self.b,not self.red)

    def toggle(self):
        self.history.clear()
        self.last_eval=None
        self.live=not self.live
        if self.live:
            self.sync()
        else:
            self.change(self.b or initial,self.red if self.b else True)

    def click(self,e):
        if self.multi and self.d(451)<=e.x<=self.d(701):
            for i in range(len(self.candidates)):
                if self.d(57+103*i)<=e.y<=self.d(150+103*i):
                    self.choose(i)
                    break
            return
        if self.live or not self.moves:
            return
        x,y=round((e.x/self.scale-35)/46),round((e.y/self.scale-BOARD_Y)/46)
        if not (0<=x<=8 and 0<=y<=9):
            return
        i=y*9+x
        if self.flip:
            i=89-i
        for m in self.moves:
            if index(m)==self.selected and index(m[2:])==i:
                self.history.append(self.record)
                self.record=self.record.advance(m)
                return self.change(apply(self.b,m),not self.red)
        self.cancel()
        self.selected=i if any(index(m)==i for m in self.moves) else None
        self.draw()

    def undo(self):
        self.record=self.history.pop()
        self.change(*self.record.current)

if __name__=='__main__':
    logging.basicConfig(filename=HERE/'运行.log',encoding='utf8',level=logging.INFO,format='%(asctime)s %(message)s')
    root=tk.Tk()
    root.report_callback_exception=lambda *args:logging.error('界面异常',exc_info=args)
    App(root)
    root.mainloop()

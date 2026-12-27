from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import capture
from marks import Marks
import ctypes as ct
from ctypes import wintypes as wt
import logging
from logging.handlers import RotatingFileHandler
import os
import queue
import threading
import time
import tkinter as tk
from PIL import Image, ImageDraw, ImageFont, ImageTk
from vision import EMPTY, FILES, TITLES, coord, read
from rapfi import HERE, best, finished, line

TITLE = '欢乐五子棋助手  ·  Rapfi'
BG, FG, MINT, DIM = '#11232b','#fffaf2','#72f0c8','#abc4cd'
NAMES = {'B':'黑','W':'白'}


class Ring(Marks):
    def paint(self,width,offset,boxes):
        x,y,d = boxes
        r = .42*d
        for ink,stroke in (('#062d33',max(6,d//9+4)),('#28ffc1',max(3,d//9))):
            self.canvas.create_oval(x-r,y-r,x+r,y+r,outline=ink,width=stroke)
        self.canvas.create_oval(x-3,y-3,x+3,y+3,outline='#062d33',fill='#28ffc1')


def watch(events,stop):
    last = None
    while not stop.is_set():
        key = None
        try:
            key = capture.find(TITLES)
            a = capture.capture(key,TITLES) if key else None
            if a is None:
                raise ValueError('等待微信「欢乐五子棋」')
            pos,grid = read(a)
            h,w = a.shape[:2]
            signature = (key,w,h,pos.board,pos.mine)
            valid = signature==last
            last = signature
            value = ((key,w,h,pos),grid) if valid else (None,'正在同步棋局…')
        except (ValueError,RuntimeError) as e:
            last = None
            value = (None,str(e))
        except Exception:
            logging.exception('读取棋盘')
            last = None
            value = (None,'识别异常，请查看日志')
        events.put(('frame',(time.monotonic(),*value)))
        stop.wait(.17 if key else .65)


def engine(tasks,events,stop):
    while not stop.is_set():
        task = tasks.get()
        while not tasks.empty():
            task = tasks.get()
        if not task:
            continue
        v,pos = task
        try:
            begin = time.monotonic()
            p = best(pos)
            events.put(('answer',(v,p,round((time.monotonic()-begin)*1000))))
        except Exception:
            logging.exception('Rapfi 分析失败')
            events.put(('answer',(v,None,0)))


def render(board,last,size):
    im = Image.new('RGB',(1280,1280))
    pen = ImageDraw.Draw(im)
    ink = '#775030'
    for y in range(1280):
        k=round(18*y/1280)
        pen.line((0,y,1279,y),fill=(248-k,213-k,160-k))
    font = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',34)
    for i in range(15):
        a = 80+i*80
        for segment in ((a,80,a,1200),(80,a,1200,a)):
            pen.line(segment,fill=ink,width=5 if i in (0,14) else 3)
        for b in (35,1245):
            pen.text((a,b),FILES[i],font=font,anchor='mm',fill=ink)
            pen.text((b,a),str(15-i),font=font,anchor='mm',fill=ink)
    for p in (48,56,112,168,176):
        x,y=80+(p%15)*80,80+(p//15)*80
        pen.ellipse((x-10,y-10,x+10,y+10),fill='#57331b')
    for p,color in enumerate(board):
        if color=='.':
            continue
        x,y=80+(p%15)*80,80+(p//15)*80
        pen.ellipse((x-34,y-31,x+39,y+40),fill='#a97443')
        pen.ellipse((x-37,y-37,x+37,y+37),fill='#131e26' if color=='B' else '#fffcf6',
                    outline='#09141a' if color=='B' else '#c4b8a3',width=3)
        pen.arc((x-30,y-30,x+30,y+30),196,294,fill='#52636b' if color=='B' else '#ffffff',width=5)
        if p==last:
            for segment in ((x-17,y,x+17,y),(x,y-17,x,y+17)):
                pen.line(segment,fill='#f15743',width=7)
    return im.resize((size,size),Image.Resampling.LANCZOS)


class App:
    def __init__(self,root):
        self.root=root
        root.title(TITLE)
        root.iconbitmap(str(HERE/'wuzi.ico'))
        root.configure(bg=BG)
        root.resizable(False,False)
        root.attributes('-topmost',True)
        self.scale=min(root.winfo_fpixels('1i')/96,(root.winfo_screenheight()-112)/548)
        d=self.d
        right=root.winfo_screenwidth()-d(398)
        x,y=right,38
        try:
            key=capture.find(TITLES)
        except RuntimeError:
            key=None
        rect=wt.RECT()
        if key and capture.u.GetWindowRect(key[0],ct.byref(rect)):
            x=rect.right+12 if rect.right+12<=right else max(0,rect.left-d(396))
            y=min(max(0,rect.top),root.winfo_screenheight()-d(548)-95)
        root.geometry(f'{d(384)}x{d(548)}+{x}+{y}')
        self.c=tk.Canvas(root,bg=BG,highlightthickness=0)
        self.c.pack(fill='both',expand=True)
        self.mark=Ring(root,TITLES)
        self.mark.win.title('欢乐五子棋落点')
        self.v=0
        self.pos=self.key=self.grid=self.move=self.anim=self.drawn=self.cached=None
        self.stamp=0
        self.status='连接微信中…'
        self.note=''
        self.show=True
        self.events,self.tasks=queue.Queue(),queue.Queue()
        self.stop=threading.Event()
        self.buttons=[]
        for i,(title,fn) in enumerate([('隐藏落点',self.toggle),('重新同步',self.reset),
                                       ('日志',lambda:os.startfile(HERE/'运行.log'))]):
            button=tk.Button(root,text=title,command=fn,relief='flat',bd=0,cursor='hand2',
                             bg=MINT if not i else '#263f4a',fg=BG if not i else FG,
                             font=('Microsoft YaHei UI',-d(14),'bold'),activebackground=MINT)
            button.place(x=d(16+121*i),y=d(494),width=d(111),height=d(38))
            self.buttons.append(button)
        self.worker=threading.Thread(target=engine,args=(self.tasks,self.events,self.stop),daemon=True)
        self.worker.start()
        threading.Thread(target=watch,args=(self.events,self.stop),daemon=True).start()
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.poll()

    def d(self,n):
        return round(n*self.scale)

    def toggle(self):
        self.show=not self.show
        self.buttons[0].configure(text='隐藏落点' if self.show else '显示落点')
        self.mark.hide()

    def reset(self):
        self.v+=1
        self.pos=self.move=self.grid=None
        self.tasks.put(None)
        self.mark.hide()
        self.status='正在同步棋局…'

    def close(self):
        self.stop.set()
        self.tasks.put(None)
        self.root.destroy()
        self.worker.join(7)

    def frame(self,stamp,signature,value):
        self.stamp=stamp
        if not signature:
            self.grid=None
            self.status=value
            return
        key,w,h,pos=signature
        self.grid=(key,w,h,value)
        self.status=''
        if (self.key==key and self.pos and self.pos.board==pos.board and self.pos.mine==pos.mine):
            return
        self.v+=1
        self.key,self.pos,self.move=key,pos,None
        end=finished(pos.board)
        logging.info('黑%d 白%d 我执%s 回合%s 末手%s',pos.board.count('B'),pos.board.count('W'),
                     NAMES[pos.mine], '结束' if end else NAMES[pos.turn]+'走',
                     coord(pos.last) if pos.last is not None else '-')
        if end:
            self.note='和棋' if end=='=' else NAMES[end]+'方已连五'
        elif pos.turn!=pos.mine:
            self.note='等待对方落子'
        else:
            self.note='Rapfi 正在分析…'
            self.tasks.put((self.v,pos))
            return
        self.tasks.put(None)

    def answer(self,version,p,elapsed):
        if version!=self.v:
            return
        if p is None:
            self.note='分析失败，请重新同步'
            return
        self.move=p
        opponent='W' if self.pos.mine=='B' else 'B'
        if line(self.pos.board,p,self.pos.mine):
            self.note='这手可连五'
        elif line(self.pos.board,p,opponent):
            self.note='封住对方连五'
        else:
            self.note=f'从左数第 {p%15+1} 列，从上数第 {p//15+1} 行'
        logging.info('推荐 %s 耗时 %d ms',coord(p),elapsed)

    def poll(self):
        while not self.events.empty():
            event,data=self.events.get()
            if event=='frame':
                self.frame(*data)
            else:
                self.answer(*data)
        if self.grid and time.monotonic()-self.stamp>.8:
            self.grid,self.status=None,'等待画面刷新'
        p=self.move if self.grid else None
        if self.show and p is not None:
            key,w,h,grid=self.grid
            self.mark.update((key,w,h,0,grid.at(p)))
        else:
            self.mark.hide()
        state=self.v,self.status,self.note,p
        if state!=self.drawn:
            self.draw(p)
            self.drawn=state
        self.root.after(55,self.poll)

    def draw(self,p):
        c,d=self.c,self.d
        if self.anim:
            self.root.after_cancel(self.anim)
            self.anim=None
        c.delete('all')
        def text(x,y,string,size,color=FG,bold=False,right=False):
            c.create_text(d(x),d(y),text=string,fill=color,anchor='e' if right else 'w',
                          font=('Microsoft YaHei UI',-d(size),'bold' if bold else 'normal'))
        for i in range(5):
            x,y=20+i*7,33-i*4
            c.create_oval(d(x-4),d(y-4),d(x+4),d(y+4),outline=BG,fill=MINT)
        text(60,25,'Rapfi',21,FG,True)
        board=self.pos.board if self.pos else EMPTY
        last=self.pos.last if self.pos else None
        top=f'我执{NAMES[self.pos.mine]}   ·   已下 {225-board.count(".")} 手' if self.grid else '欢乐五子棋'
        text(368,26,top,14,MINT,True,True)
        if self.cached!=(board,last):
            self.image=ImageTk.PhotoImage(render(board,last,d(352)))
            self.cached=board,last
        c.create_image(d(16),d(52),anchor='nw',image=self.image)
        if p is not None:
            text(17,431,'建议落子   '+coord(p),21,MINT,True)
            text(367,432,'上手  '+coord(last) if last is not None else '开局',13,DIM,False,True)
            text(17,466,self.note,14,FG)
            self.pulse(p,0)
        else:
            text(17,432,self.status or self.note,18,MINT,True)
            text(17,465,'15 路自由规则    ·    五子或以上连线获胜',13,DIM)

    def pulse(self,p,n):
        c,d=self.c,self.d
        c.delete('pulse')
        x,y=16+22*(1+p%15),52+22*(1+p//15)
        r=9+(12-n%12)*.72 if n<36 else 9
        for color,stroke in (('#0b3436',6),('#2fffc9',3)):
            c.create_oval(d(x-r),d(y-r),d(x+r),d(y+r),outline=color,width=d(stroke),tags='pulse')
        c.create_oval(d(x-3),d(y-3),d(x+3),d(y+3),fill='#07584d',outline='',tags='pulse')
        self.anim=self.root.after(45,self.pulse,p,n+1) if n<36 else None


if __name__=='__main__':
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=wt.HANDLE
    lock=kernel.CreateMutexW(None,False,'Local\\HappyGomoku.Rapfi')
    if lock and ct.get_last_error()==183:
        hwnd=capture.u.FindWindowW(None,TITLE)
        if hwnd:
            capture.u.ShowWindow(hwnd,9)
            capture.u.SetForegroundWindow(hwnd)
        sys.exit(0)
    logging.basicConfig(handlers=[RotatingFileHandler(HERE/'运行.log',maxBytes=1000000,backupCount=2,
                        encoding='utf8')],level=logging.INFO,format='%(asctime)s %(message)s')
    root=tk.Tk()
    root.report_callback_exception=lambda *args:logging.error('界面异常',exc_info=args)
    App(root)
    root.mainloop()

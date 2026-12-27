from math import isqrt
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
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
from board import EMPTY, FILES, TITLES, coord, play, read
from kata import HERE, Engine, Record

BG = '#102327'
FG = '#f2faf7'
MINT = '#70eac4'
MUTED = '#aac5c5'
NAMES = {'B':'黑', 'W':'白'}


class Ring(Marks):
    def paint(self, width, offset, boxes):
        x,y,d = boxes
        r = d*.45
        for color, stroke in (('#0b2838', max(6,d//9+4)), ('#14ffb1',max(3,d//9))):
            self.canvas.create_oval(x-r,y-r,x+r,y+r,outline=color,width=stroke)
        self.canvas.create_oval(x-4,y-4,x+4,y+4,fill='#14ffb1',outline='#0b2838',width=2)


def watch(events, stop):
    last = None
    repeats = 0
    while not stop.is_set():
        key = None
        try:
            key = capture.find(TITLES)
            frame = capture.capture(key,TITLES) if key else None
            if frame is None:
                raise ValueError('等待微信「腾讯围棋」')
            pos, grid = read(frame)
            h,w = frame.shape[:2]
            value = (key, w, h, pos, grid)
            # Moving the cursor can nudge the fitted grid by a fraction of
            # a pixel. Keep the newest coordinates without resetting the turn.
            repeats = repeats+1 if value[:4] == last else 1
            last = value[:4]
            events.put(('frame',(time.monotonic(),value,repeats,'')))
        except (RuntimeError,ValueError) as exc:
            last = None
            events.put(('frame',(time.monotonic(),None,0,str(exc))))
        except Exception:
            logging.exception('识别失败')
            last = None
            events.put(('frame',(time.monotonic(),None,0,'识别异常，请查看日志')))
        stop.wait(.21 if key else .65)


def analyze(tasks, events, stop):
    engine = None
    try:
        while not stop.is_set():
            task = tasks.get()
            while not tasks.empty():
                task = tasks.get()
            if task is None or stop.is_set():
                return
            if not task:
                continue
            try:
                if engine is None:
                    engine = Engine()
                result = engine.analyze(task)
                events.put(('answer',(task['id'],result,'')))
            except Exception:
                logging.exception('分析失败')
                if engine:
                    engine.close()
                    engine = None
                events.put(('answer',(task['id'],None,'分析失败，请重新同步')))
    finally:
        if engine:
            engine.close()


def board_image(board, size):
    # Render at double resolution so grid labels and small stones stay readable.
    n = isqrt(len(board))
    side = (n+1)*70
    im = Image.new('RGB',(side,side),'#eec58d')
    pen = ImageDraw.Draw(im)
    for i in range(side):
        k = int(9*(i/side)**2)
        pen.line((0,i,1400,i),fill=(241-k,202-k,145-k))
    font = ImageFont.truetype('C:/Windows/Fonts/segoeuib.ttf',31)
    ink = '#624529'
    for i in range(n):
        a = 70+i*70
        for line in [(a,70,a,side-70),(70,a,side-70,a)]:
            pen.line(line,fill=ink,width=5 if i in (0,n-1) else 3)
        pen.text((a,30),FILES[i],font=font,fill=ink,anchor='mm')
        pen.text((29,a),str(n-i),font=font,fill=ink,anchor='mm')
        pen.text((a,side-35),FILES[i],font=font,fill=ink,anchor='mm')
        pen.text((side-34,a),str(n-i),font=font,fill=ink,anchor='mm')
    star = 210 if n==9 else 280
    for x in (star,side//2,side-star):
        for y in (star,side//2,side-star):
            if n!=19 and (x==side//2)!=(y==side//2):
                continue
            pen.ellipse((x-9,y-9,x+9,y+9),fill='#482e17')
    for i,c in enumerate(board):
        if c == '.':
            continue
        x,y = 70+i%n*70,70+i//n*70
        pen.ellipse((x-31,y-28,x+35,y+37),fill='#ad7a46')
        pen.ellipse((x-33,y-33,x+33,y+33),fill='#141b21' if c=='B' else '#f9faf8',
                    outline='#131a1c' if c=='B' else '#c8c5b9',width=3)
        pen.arc((x-27,y-27,x+27,y+27),200,285,fill='#526268' if c=='B' else 'white',width=4)
    return im.resize((size,size),Image.Resampling.LANCZOS)


class App:
    def __init__(self, root):
        self.root = root
        root.title('腾讯围棋助手  ·  KataGo')
        root.iconbitmap(str(HERE/'go.ico'))
        self.scale = min(root.winfo_fpixels('1i')/96, (root.winfo_screenheight()-118)/592)
        d = self.d
        root.configure(bg=BG)
        root.geometry(f'{d(400)}x{d(592)}+{max(0,root.winfo_screenwidth()-d(415))}+48')
        root.resizable(False,False)
        root.attributes('-topmost',True)
        self.canvas = tk.Canvas(root,highlightthickness=0,bg=BG)
        self.canvas.pack(fill='both',expand=True)
        self.ring = Ring(root,TITLES)
        self.ring.win.title('腾讯围棋落点')
        self.events, self.tasks = queue.Queue(),queue.Queue()
        self.stop = threading.Event()
        self.version = 0
        self.record = self.key = self.grid = self.answer = self.last_draw = None
        self.cached_board = None
        self.status, self.error = '连接微信中…',''
        self.overlay = True
        self.stamp = 0
        self.anim = None
        self.buttons = []
        for i,(label,action) in enumerate([('隐藏落点',self.toggle),('重新同步',self.reset),
                                           ('查看日志',lambda:os.startfile(HERE/'运行.log'))]):
            b = tk.Button(root,text=label,command=action,bd=0,relief='flat',cursor='hand2',
                          font=('Microsoft YaHei UI',-d(13),'bold'),bg=MINT if not i else '#233d42',
                          fg=BG if not i else FG,activebackground='#58d9b4',activeforeground=BG)
            b.place(x=d(16+i*125),y=d(539),width=d(118),height=d(37))
            self.buttons.append(b)
        self.worker = threading.Thread(target=analyze,args=(self.tasks,self.events,self.stop),daemon=True)
        self.worker.start()
        threading.Thread(target=watch,args=(self.events,self.stop),daemon=True).start()
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.poll()

    def d(self,n):
        return round(self.scale*n)

    def close(self):
        self.stop.set()
        self.tasks.put(None)
        self.ring.hide()
        self.root.destroy()
        self.worker.join(6)

    def toggle(self):
        self.overlay = not self.overlay
        self.buttons[0].configure(text='隐藏落点' if self.overlay else '显示落点')
        self.ring.hide()

    def reset(self):
        self.version += 1
        self.tasks.put({})
        self.record = self.answer = self.grid = None
        self.ring.hide()
        self.status,self.error = '重新同步中…',''

    def frame(self, stamp, value, repeats, error):
        self.stamp = stamp
        self.grid = None
        if not value or repeats < 2:
            self.status = error or '同步棋局中…'
            return
        key,w,h,pos,grid = value
        changed = not self.record or key != self.key or pos != self.record.current
        if changed:
            try:
                if not self.record or key != self.key:
                    self.record = Record(pos)
                else:
                    if self.record.current.board == pos.board and repeats < 5:
                        self.status = '核对行棋方…'
                        return
                    self.record.advance(pos)
            except ValueError as e:
                self.status = str(e)
                return
            self.key = key
            self.version += 1
            self.answer,self.error = None,''
            self.tasks.put(self.record.query(self.version) or {})
            logging.info('棋局 %d路 黑%d 白%d 我执%s 轮到%s',pos.n,pos.board.count('B'),pos.board.count('W'),
                         NAMES[pos.mine],NAMES[pos.turn])
        self.grid = (key,w,h,grid)
        self.status = ''

    def accept(self, version, answer, error):
        if str(self.version)!=version or not self.record:
            return
        if answer:
            pos = self.record.current
            try:
                play(pos.board,pos.turn,answer[0])
            except ValueError:
                logging.exception('建议与棋盘不符')
                self.error = '请重新同步棋局'
                return
            logging.info('建议 %s 搜索 %d 次',coord(answer[0],pos.n),answer[3])
        self.answer,self.error = answer,error

    def poll(self):
        while not self.events.empty():
            event,data = self.events.get()
            if event=='frame':
                self.frame(*data)
            else:
                self.accept(*data)
        if self.grid and time.monotonic()-self.stamp > .85:
            self.grid,self.status = None,'正在同步棋局…'
        suggestion = self.answer if self.grid else None
        if self.overlay and suggestion and suggestion[0] is not None:
            key,w,h,grid = self.grid
            self.ring.update((key,w,h,0,grid.at(suggestion[0])))
        else:
            self.ring.hide()
        state = (self.version,self.status,self.error,suggestion)
        if state != self.last_draw:
            self.draw(suggestion)
            self.last_draw = state
        self.root.after(65,self.poll)

    def draw(self, suggestion):
        d,c = self.d,self.canvas
        if self.anim:
            self.root.after_cancel(self.anim)
            self.anim = None
        c.delete('all')
        pos = self.record.current if self.record else None
        board = pos.board if pos else EMPTY
        def text(x,y,label,size=14,fill=FG,right=False,bold=False):
            c.create_text(d(x),d(y),text=label,fill=fill,anchor='e' if right else 'w',
                          font=('Microsoft YaHei UI',-d(size),'bold' if bold else 'normal'))
        for x,y,col in [(26,23,'#060c11'),(36,30,'#f6efe0')]:
            c.create_oval(d(x-9),d(y-9),d(x+9),d(y+9),fill=col,outline='#698489')
        text(56,26,'KataGo',20,bold=True)
        text(384,26,('我执'+NAMES[pos.mine]+'   ·   '+NAMES[pos.turn]+'方行棋') if pos and self.grid else '腾讯围棋',14,MINT,True,True)
        if board != self.cached_board:
            self.img = ImageTk.PhotoImage(board_image(board,d(368)))
            self.cached_board = board
        c.create_image(d(16),d(52),image=self.img,anchor='nw')
        if suggestion:
            p,win,lead,visits = suggestion
            if pos.mine=='W':
                win,lead = 1-win,-lead
            text(17,454,'建议停一手' if p is None else '建议落子   '+coord(p,pos.n),23,MINT,bold=True)
            text(383,454,f'胜率  {win:.1%}',16,FG,True,True)
            text(17,483,f'预计{"领先" if lead>=0 else "落后"} {abs(lead):.1f} 目',14,MUTED)
            text(383,483,f'搜索 {visits} 次',13,MUTED,True)
            if p is not None:
                self.pulse(p,0)
        else:
            title = self.status or self.error or ('等待对方落子' if pos.turn!=pos.mine else '正在分析…')
            text(17,461,title,17,MINT,bold=True)
        text(17,512,(f'{pos.n} 路' if pos else '自动识别路数')+'    ·    中国规则    ·    贴 7.5 目',12,MUTED)
        text(383,512,f'黑 {board.count("B")}    白 {board.count("W")}' if pos else '',12,MUTED,True)

    def pulse(self,p,step):
        d,c = self.d,self.canvas
        c.delete('marker')
        n = self.record.current.n
        pitch = 368/(n+1)
        x,y = 16+pitch*(1+p%n), 52+pitch*(1+p//n)
        r = 8 + (12-step%12)*.65 if step<36 else 8
        for color,width in (('#0a2d32',6),('#15ffc1',3)):
            c.create_oval(d(x-r),d(y-r),d(x+r),d(y+r),outline=color,width=d(width),tags='marker')
        c.create_oval(d(x-3),d(y-3),d(x+3),d(y+3),fill='#075447',outline='',tags='marker')
        self.anim = self.root.after(45,self.pulse,p,step+1) if step<36 else None


if __name__=='__main__':
    kernel = ct.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype = wt.HANDLE
    lock = kernel.CreateMutexW(None,False,'Local\\TencentGoHelper.KataGo')
    if lock and ct.get_last_error()==183:
        hwnd = capture.u.FindWindowW(None,'腾讯围棋助手  ·  KataGo')
        if hwnd:
            capture.u.ShowWindow(hwnd,9)
            capture.u.SetForegroundWindow(hwnd)
        sys.exit(0)
    logging.basicConfig(handlers=[RotatingFileHandler(HERE/'运行.log',maxBytes=1000000,
                        backupCount=2,encoding='utf8')],level=logging.INFO,format='%(asctime)s %(message)s')
    root = tk.Tk()
    root.report_callback_exception=lambda *args: logging.error('界面异常',exc_info=args)
    App(root)
    root.mainloop()

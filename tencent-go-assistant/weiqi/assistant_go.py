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
from board import EMPTY, FILES, TITLES, coord, BoardReader
from kata import HERE, Engine, EngineExited, Record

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


def cursor_in_client(key):
    if not key or capture.u.GetForegroundWindow()!=key[0]:
        return None
    pt = wt.POINT()
    if capture.u.GetCursorPos(ct.byref(pt)) and capture.u.ScreenToClient(key[0],ct.byref(pt)):
        return pt.x,pt.y
    return None


def watch(events, stop, resync):
    reader = BoardReader()
    last = None
    repeats = 0
    while not stop.is_set():
        key = None
        try:
            key = capture.find(TITLES)
            before = cursor_in_client(key)
            frame = capture.capture(key,TITLES) if key else None
            after = cursor_in_client(key)
            if frame is None:
                reader.reset()
                raise ValueError('等待微信「腾讯围棋」')
            if resync.is_set():
                resync.clear()
                reader.reset()
                last = None
            cursors = tuple(pt for pt in (before,after) if pt is not None)
            pos, grid = reader.read(key,frame,cursors)
            h,w = frame.shape[:2]
            value = (key, w, h, pos, grid)
            # Coordinate refinements do not change the position.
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


class SearchMonitor:
    """UI-side watchdog. A blocked engine thread cannot silence this timer."""
    FIRST_REPORT = 30.0
    STALL = 5.0

    def __init__(self):
        self.start()

    def start(self):
        self.progress = self.report = time.monotonic()
        self.visits = None
        self.fault = ''

    def update(self,answer,error):
        now = time.monotonic()
        if error:
            self.fault = error
            return
        self.report = now
        if not answer.searching:
            self.fault = '搜索已停止，请重新同步'
            return
        if self.visits is None or answer.visits>self.visits:
            self.progress = now
            self.visits = answer.visits
            self.fault = ''

    def check(self):
        if self.fault:
            return self.fault
        now = time.monotonic()
        if self.visits is None:
            return '等待首个结果超时，请检查引擎日志' if now-self.report>=self.FIRST_REPORT else ''
        if now-self.report>=self.STALL:
            return '引擎未响应，等待恢复'
        if now-self.progress>=self.STALL:
            return '搜索次数停止增长，等待恢复'
        return ''


def analyze(tasks, events, stop):
    engine = task = None
    try:
        while not stop.is_set():
            try:
                try:
                    new = tasks.get(timeout=0 if task else .2)
                    while not tasks.empty():
                        new = tasks.get_nowait()
                except queue.Empty:
                    if not task:
                        continue
                else:
                    if new is None or stop.is_set():
                        return
                    task = new
                    if task and engine is None:
                        engine = Engine()
                    if engine:
                        engine.replace(task or None)
                    if not task:
                        continue
                result = engine.poll()
                if result:
                    events.put(('answer',(task['id'],result,'')))
                    if not result.searching:
                        task = None
            except Exception as exc:
                logging.exception('分析失败')
                if task:
                    exited = (isinstance(exc,(EngineExited,BrokenPipeError)) or
                              (engine is not None and engine.proc.poll() is not None))
                    reason = '引擎已退出' if exited else '分析失败'
                    events.put(('answer',(task['id'],None,reason+'，请重新同步')))
                task = None
                if engine:
                    engine.close()
                    engine = None
    finally:
        if engine:
            engine.close()


def board_image(board, size, ownership=()):
    # Render at double resolution so grid labels and small stones stay readable.
    n = isqrt(len(board))
    side = (n+1)*70
    im = Image.new('RGB',(side,side),'#eec58d')
    pen = ImageDraw.Draw(im)
    for i in range(side):
        k = int(9*(i/side)**2)
        pen.line((0,i,1400,i),fill=(241-k,202-k,145-k))
    if ownership:
        # Positive ownership means black. Leave unsettled areas wood-coloured.
        tint = ImageDraw.Draw(im,'RGBA')
        for i,v in enumerate(ownership):
            x,y = 70+i%n*70,70+i//n*70
            col = (10,24,35) if v>0 else (255,255,255)
            tint.rectangle((x-35,y-35,x+34,y+34),fill=(*col,round(195*min(1,abs(v)))))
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
        self.scale = min(root.winfo_fpixels('1i')/96, (root.winfo_screenheight()-118)/744)
        d = self.d
        root.configure(bg=BG)
        root.geometry(f'{d(400)}x{d(744)}+{max(0,root.winfo_screenwidth()-d(415))}+48')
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
        self.heat = False
        self.history = {}
        self.running = False
        self.last_valid = 0
        self.monitor = SearchMonitor()
        self.alert = ''
        self.rebased = False
        self.pass_offer = self.pass_choice = self.saved = None
        self.status, self.error = '连接微信中…',''
        self.overlay = True
        self.stamp = 0
        self.last_marker = None
        self.buttons = []
        for i,(label,action) in enumerate([('隐藏落点',self.toggle),('开启地盘',self.toggle_heat),
                                           ('重新同步',self.reset),
                                           ('查看日志',lambda:os.startfile(HERE/'运行.log'))]):
            b = tk.Button(root,text=label,command=action,bd=0,relief='flat',cursor='hand2',
                          font=('Microsoft YaHei UI',-d(13),'bold'),bg=MINT if not i else '#233d42',
                          fg=BG if not i else FG,activebackground='#58d9b4',activeforeground=BG)
            b.place(x=d(16+i*94),y=d(692),width=d(86),height=d(37))
            self.buttons.append(b)
        self.worker = threading.Thread(target=analyze,args=(self.tasks,self.events,self.stop),daemon=True)
        self.worker.start()
        self.resync = threading.Event()
        threading.Thread(target=watch,args=(self.events,self.stop,self.resync),daemon=True).start()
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

    def toggle_heat(self):
        self.heat = not self.heat
        self.buttons[1].configure(text='关闭地盘' if self.heat else '开启地盘')

    def pause(self):
        self.running = False
        self.alert = ''
        self.version += 1
        self.tasks.put({})
        self.answer = None

    def confirm_pass(self,event=None):
        if self.pass_offer and time.monotonic()-self.stamp<.85:
            self.pass_choice = self.pass_offer

    def reset(self):
        if self.record:
            self.saved = self.record
        self.pass_offer = self.pass_choice = None
        self.resync.set()
        self.pause()
        self.history.clear()
        self.rebased = False
        self.record = self.answer = self.grid = None
        self.ring.hide()
        self.status,self.error = '重新同步中…',''

    def frame(self, stamp, value, repeats, error):
        self.stamp = stamp
        self.grid = None
        self.pass_offer = None
        if not value or repeats < 2:
            self.pass_choice = None
            self.status = error or '同步棋局中…'
            return
        key,w,h,pos,grid = value
        choice = self.pass_choice
        self.pass_choice = None
        changed = not self.record or key != self.key or pos != self.record.current
        if changed:
            rebased = False
            try:
                if not self.record or key != self.key:
                    previous = self.record or self.saved
                    if previous and previous.current==pos:
                        self.record = previous
                    else:
                        self.record = Record(pos)
                    self.saved = None
                else:
                    old = self.record.current
                    if old.board!=pos.board and not pos.board.strip('.') and repeats<8:
                        self.status = '确认是否开始新对局…'
                        return
                    if old.board==pos.board and old.mine==pos.mine and old.turn!=pos.turn:
                        if repeats<5:
                            self.status = '核对行棋方…'
                            return
                        if choice!=(key,old,pos):
                            self.pass_offer = (key,old,pos)
                            self.status = '盘面未变，行棋方已切换'
                            return
                        self.record.advance(pos,confirmed_pass=True)
                    else:
                        try:
                            self.record.advance(pos)
                        except ValueError:
                            if (repeats<8 or stamp-self.last_valid<2
                                    or not self.record.can_rejoin(pos)):
                                raise
                            self.record = Record(pos)
                            rebased = True
                            logging.info('连续 %d 帧确认新局面，漏手后重新接入，未补写棋谱',repeats)
            except ValueError as e:
                if repeats in (2,5,8) or repeats%30==0:
                    before = self.record.current.board if self.record else ''
                    diff = [coord(i,pos.n) for i,(a,b) in enumerate(zip(before,pos.board)) if a!=b]
                    logging.info('棋谱校验等待 %d 帧 %s 变化 %d %s',repeats,e,len(diff),' '.join(diff[:16]))
                self.status = str(e)
                return
            self.key = key
            if not self.record.moves:
                self.rebased = rebased
                self.history.clear()
        if changed or not self.running:
            self.running = True
            self.version += 1
            self.answer,self.error = None,''
            self.monitor.start()
            self.alert = ''
            self.tasks.put(self.record.query(self.version))
            logging.info('棋局 %d路 黑%d 白%d 我执%s 轮到%s',pos.n,pos.board.count('B'),pos.board.count('W'),
                         NAMES[pos.mine],NAMES[pos.turn])
        self.last_valid = stamp
        self.grid = (key,w,h,grid)
        self.status = ''

    def accept(self, version, answer, error):
        if str(self.version)!=version or not self.record:
            return
        self.monitor.update(answer,error)
        if answer:
            pos = self.record.current
            try:
                self.record.validate_move(answer.move)
            except ValueError as exc:
                if self.error!=str(exc):
                    logging.warning('隐藏无效建议 %s %s',coord(answer.move,pos.n),exc)
                self.answer = None
                self.ring.hide()
                self.error = str(exc)
                return
            if not self.answer or self.answer.move!=answer.move:
                logging.info('候选 %s 搜索 %d 次',coord(answer.move,pos.n),answer.visits)
            self.history[len(self.record.moves)] = answer.black
        self.answer,self.error = answer,error

    def poll(self):
        while not self.events.empty():
            event,data = self.events.get()
            if event=='frame':
                self.frame(*data)
            else:
                self.accept(*data)
        if (self.grid or self.pass_offer) and time.monotonic()-self.stamp > .85:
            self.pass_offer = self.pass_choice = None
            self.grid,self.status = None,'正在同步棋局…'
        if self.running and not self.grid and time.monotonic()-self.last_valid>1.5:
            self.pause()
        if self.running:
            fault = self.monitor.check()
            if fault!=self.alert:
                if fault:
                    logging.warning('分析监控 请求 %s 搜索次数 %s %s',self.version,self.monitor.visits,fault)
                else:
                    logging.info('搜索恢复 请求 %s 搜索次数 %s',self.version,self.monitor.visits)
                self.alert = fault
            if fault:
                self.answer = None
        suggestion = self.answer if self.grid else None
        if (self.overlay and suggestion and suggestion.move is not None and
                self.record.current.turn==self.record.current.mine):
            key,w,h,grid = self.grid
            self.ring.update((key,w,h,0,grid.at(suggestion.move)))
        else:
            self.ring.hide()
        state = (self.version,self.status,self.error,self.alert,suggestion,self.heat,bool(self.grid),self.pass_offer)
        if state != self.last_draw:
            self.draw(suggestion)
            self.last_draw = state
        self.root.after(65,self.poll)

    def draw(self, suggestion):
        d,c = self.d,self.canvas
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
        ownership = suggestion.ownership if self.heat and suggestion else ()
        if (board,ownership) != self.cached_board:
            self.img = ImageTk.PhotoImage(board_image(board,d(368),ownership))
            self.cached_board = (board,ownership)
        c.create_image(d(16),d(52),image=self.img,anchor='nw')
        marker = None
        if suggestion:
            p,win,lead = suggestion.move,suggestion.black,suggestion.lead
            mine = pos.mine==pos.turn
            title = ('建议停一手' if p is None else '建议落子   '+coord(p,pos.n)) if mine else '对方思考中'
            text(16,445,title,20,MINT,bold=True)
            state = '分析中' if suggestion.searching else '已完成'
            text(384,445,f'{state}  ·  {suggestion.visits:,} 次',13,MUTED,True)
            text(16,479,f'黑  {win:.1%}',16,bold=True)
            text(384,479,f'白  {1-win:.1%}',16,right=True,bold=True)
            label = ('黑' if lead>0 else '白')+f'领先 {abs(lead):.1f} 目' if abs(lead)>=.05 else '均势'
            c.create_text(d(200),d(479),text=label,fill=MUTED,font=('Microsoft YaHei UI',-d(13)))
            c.create_rectangle(d(16),d(495),d(384),d(508),fill='#f1f4ee',outline='')
            c.create_rectangle(d(16),d(495),d(16+368*win),d(508),fill='#03090e',outline='')
            c.create_rectangle(d(16),d(495),d(384),d(508),outline='#63838a')
            c.create_line(d(200),d(493),d(200),d(510),fill=MINT,width=2)
            if mine and p is not None:
                marker = (self.version,p)
        else:
            text(16,448,self.status or self.alert or self.error or '正在分析…',17,MINT,bold=True)
            if self.pass_offer:
                side = NAMES[self.pass_offer[1].turn]
                c.create_rectangle(d(16),d(469),d(218),d(502),fill=MINT,outline='',tags='confirm_pass')
                c.create_text(d(117),d(485),text=f'确认{side}方停一手',fill=BG,
                              font=('Microsoft YaHei UI',-d(14),'bold'),tags='confirm_pass')
                c.tag_bind('confirm_pass','<Button-1>',self.confirm_pass)
            else:
                text(16,484,'查看日志可检查异常详情' if self.alert else '等待当前局面的胜率与目差',13,MUTED)
        if marker != self.last_marker:
            self.last_marker = marker
            self.marker_start = time.monotonic()
        if marker:
            self.paint_marker(marker[1])
        text(16,535,'胜率走势',14,bold=True)
        text(108,535,'━ 黑方',12,MINT)
        text(167,535,'━ 白方',12)
        if self.history:
            prefix = '重连后' if self.rebased else '已跟踪'
            text(384,535,f'{prefix} {len(self.record.moves)} 手',12,MUTED,True)
        self.trend()
        text(16,666,(f'{pos.n} 路' if pos else '自动识别路数')+'   ·   中国规则   ·   贴 7.5 目',12,MUTED)
        detail = '深色偏黑  浅色偏白' if ownership else (f'黑 {board.count("B")}    白 {board.count("W")}' if pos else '')
        text(384,666,detail,12,MUTED,True)

    def trend(self):
        c,d = self.canvas,self.d
        c.create_rectangle(d(16),d(554),d(384),d(645),fill='#0a1c21',outline='')
        for y,label in [(563,'100%'),(600,'50%'),(637,'0%')]:
            c.create_text(d(53),d(y),anchor='e',text=label,fill=MUTED,font=('Segoe UI',-d(10)))
            c.create_line(d(61),d(y),d(376),d(y),fill='#365257',dash=(3,4))
        if not self.history:
            return
        end = max(10,max(self.history))
        for black,color in [(False,FG),(True,MINT)]:
            prev = None
            for turn,win in self.history.items():
                x,y = d(61+315*turn/end),d(637-74*(win if black else 1-win))
                if prev:
                    c.create_line(*prev,x,y,fill=color,width=d(2))
                prev = x,y
            c.create_oval(x-d(3),y-d(3),x+d(3),y+d(3),fill=color,outline='')

    def paint_marker(self,p):
        d,c = self.d,self.canvas
        c.delete('marker')
        n = self.record.current.n
        pitch = 368/(n+1)
        x,y = 16+pitch*(1+p%n), 52+pitch*(1+p//n)
        r = 8 + max(0,1-(time.monotonic()-self.marker_start)/.7)*5
        for color,width in (('#0a2d32',6),('#15ffc1',3)):
            c.create_oval(d(x-r),d(y-r),d(x+r),d(y+r),outline=color,width=d(width),tags='marker')
        c.create_oval(d(x-3),d(y-3),d(x+3),d(y+3),fill='#075447',outline='',tags='marker')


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

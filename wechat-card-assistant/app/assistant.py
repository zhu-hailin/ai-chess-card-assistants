import capture
from auto_play import AutoPlay
from marks import Marks, rectangles, pass_box, button_box
from dataclasses import replace
import ctypes
from PIL import ImageTk
from overlay import View, render, BG, W, H
import time, threading, queue
import logging, os
from logging.handlers import RotatingFileHandler
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
from collections import Counter

roles={'自动识别':None,'我是地主':'landlord','左家是地主':'landlord_down','右家是地主':'landlord_up'}
messages=queue.SimpleQueue()
commands=queue.SimpleQueue()
strategies=queue.SimpleQueue()
setting=Path(__file__).with_name('strategy.txt')
modes={'ResNet':'DouZero ResNet','ADP':'得分优先 · ADP','WP':'胜率优先 · WP'}
default_mode=setting.read_text().strip() if setting.exists() else 'ADP'
if default_mode not in modes:
    default_mode='ADP' 
auto=AutoPlay(None)
auto.active=False
log=logging.getLogger('douzero.assistant')
log_path=Path(__file__).resolve().parent/'logs'/'助手.log'

class LocalLog(RotatingFileHandler):
    failure=None

    def handleError(self, record):
        import sys
        self.failure=str(sys.exc_info()[1])

def visible_play(s,seat):
    if s.passes.get(seat):
        return '过'
    from hlddz_vision import fmt
    return fmt(s.plays[seat]) if s.plays.get(seat) else '-'

def start_log():
    log_path.parent.mkdir(exist_ok=True)
    handler=LocalLog(log_path,maxBytes=2*1024*1024,backupCount=3,encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    log.info('===== 助手启动  PID=%s =====',os.getpid())
    return handler

def opening_view(advisor,tracker,labels,info):
    hand=tuple(sorted(tracker.hand))
    if labels & {'加倍','不加倍','超级加倍'}:
        if tracker.records:
            return None
        if tracker.phase!='playing' or len(tracker.init_three)!=3:
            return View('正在核对底牌','确认身份和三张底牌后评估加倍',**info)
        score=advisor.double(tracker.my_pos,hand,tuple(tracker.init_three))
        return View('加倍建议',f'当前评分 {score*100:.1f}   ·   加倍需 90 分',
                    decision='加倍' if score>=.90 else '不加倍',**info)
    if tracker.phase=='bidding' and len(hand)==17:
        rob=bool({'抢地主','不抢'} & labels)
        call=bool({'叫地主','不叫'} & labels)
        if rob==call:
            return None
        p,q=advisor.bid(hand)
        # Require a stronger hand to contest an existing bid.
        take=p>=.90 or ((p>=.82 and p+.02>=q) if rob else (p>=.75 and p+.05>=q))
        yes,no=('抢地主','不抢') if rob else ('叫地主','不叫')
        return View('抢地主建议' if rob else '叫牌建议',
                    f'模型评分   地主 {p*100:.1f}   ·   农民 {q*100:.1f}',
                    decision=yes if take else no,**info)
    return None

def mark_opening(view,buttons,key,size,frame_height):
    # Only highlight the exact recommended label, never substitute 超级加倍.
    boxes=button_box(size,buttons.get(view.decision))
    if not boxes:
        return view
    return replace(view,marks=(key,size[0],frame_height,frame_height-size[1],boxes))

def turn_conflict(s,tracker,labels):
    if s.clock!='me':
        return False
    if any(s.counts.get(p) not in (None,tracker._current_counts()[p]) for p in ('left','right')):
        return True
    expected=next((r['cards'] for r in reversed(tracker.records[-2:]) if r['k']),[])
    visible=s.plays.get('left') or s.plays.get('right')
    if visible and sorted(visible)!=expected:
        return True
    if not expected and labels & {'不出','要不起'}:
        return True
    return False

def run():
    try:
        from hlddz_vision import TableReader
        from hlddz_buttons import ButtonReader
        from hlddz_bid import BidAdvisor
        from hlddz_tracker import GameTracker, hand_well_formed, POS_LABEL, FULL_DECK
        from engine import Advisor, format_cards_text as fmt, MOVE_TYPE_NAMES, md, ENV_TO_STR
        reader=TableReader()
        buttons=ButtonReader()
        if not reader.ready or not buttons.ready:
            raise ValueError('识牌模板缺失')
        model=Advisor()
        advisor=BidAdvisor(model)
        log.info('识牌模板和 DouZero 模型加载完成，已加载 ResNet、ADP、WP，当前模型=%s',default_mode)
    except Exception as e:
        log.exception('启动失败')
        messages.put(View('启动失败',str(e),error=True))
        return
    strategy=default_mode
    current=None
    t=GameTracker()
    choice=None
    last=None
    previous=None
    last_opening=None
    missing_since=None
    reported=0
    while True:
        try:
            while not strategies.empty():
                strategy=strategies.get()
                last=None
            while not commands.empty():
                choice=commands.get()
                log.info('重置牌局  身份=%s',POS_LABEL.get(choice,'自动识别'))
                current=None
            key=capture.find()
            if not key:
                auto.stop('游戏窗口已断开')
                if previous!='offline':
                    log.info('等待微信游戏窗口')
                    previous='offline'
                messages.put(View('等待游戏窗口','请在电脑微信打开腾讯欢乐斗地主'))
                time.sleep(.8)
                continue
            if current!=key:
                current=key
                log.info('连接微信游戏窗口  PID=%s',key[1])
                t=GameTracker(log_cb=log.info)
                t.set_my_pos(choice)
                last=None
            frame=capture.capture(key)
            if frame is None:
                auto.stop('游戏画面不可用')
                if previous!='blank':
                    log.warning('游戏窗口无有效画面')
                    previous='blank'
                messages.put(View('等待画面刷新','请将游戏切到前台'))
                time.sleep(.45)
                continue
            table=capture.table(frame)
            s=reader.read(table,use_cache=not auto.active)
            detected=None
            if None in s.counts.values():
                if len(s.hand)==17 and not s.counter:
                    detected=buttons.read(table)
                t.recover_badge(s,set(detected or ()))
            if not s.table_visible:
                auto.last_frame=None
                if missing_since is None:
                    missing_since=time.monotonic()
                    log.info('未检测到牌桌，暂停识别和操作')
                if time.monotonic()-missing_since>.8 and t.phase!='idle':
                    auto.stop('离开牌桌')
                    t=GameTracker(log_cb=log.info)
                    last=last_opening=None
                if t.phase=='over':
                    won=(t.winner=='landlord')==(t.my_pos=='landlord')
                    messages.put(View('本局获胜' if won else '本局结束','等待下一局发牌',online=True))
                else:
                    messages.put(View('等待发牌','进入经典三人模式后自动识牌',online=True))
                time.sleep(.2)
                continue
            missing_since=None
            t.update(s,submitted=auto.submitted_for(t.deal,len(t.records)))
            if auto.active and (auto.deal is not t.deal or t.phase not in ('bidding','playing')):
                auto.stop('本局结束或已切换')
            state=(s.size,s.hand,s.bottom,s.counts,s.plays,s.passes,s.clock,s.counter,
                   t.phase,t.my_pos,t.next_actor,t.pending,t.tip_obscured,t.version)
            now=time.monotonic()
            if state!=previous or (t.pending and now-reported>=10):
                log.info('识牌 %sx%s 手牌=%s 底牌=%s 左=%s(%s) 右=%s(%s) 我出=%s 倒计时=%s 记牌器=%s | 阶段=%s 身份=%s 轮到=%s 待核对=%s 遮挡=%s',
                         *s.size,fmt(s.hand) if s.hand else '-',fmt(s.bottom) if s.bottom else '-',
                         visible_play(s,'left'),s.counts.get('left'),visible_play(s,'right'),s.counts.get('right'),
                         visible_play(s,'me'),s.clock,s.counter,
                         t.phase,t.my_pos,t.next_actor,t.pending,t.tip_obscured)
                previous,reported=state,now
            shown=s.hand
            role=POS_LABEL.get(t.my_pos,'')
            counts=tuple(s.counts.get(side) for side in ('left','right'))
            info=dict(hand=tuple(ENV_TO_STR[c] for c in reversed(shown)), role=role,
                      counts=counts if None not in counts else (),online=True,
                      deal=t.deal if t.phase in ('bidding','playing') else None)
            opening=None
            if (t.phase in ('bidding','playing') and not t.records and s.hand==t.hand
                    and hand_well_formed(s) and not Counter(s.hand)-FULL_DECK):
                if detected is None:
                    detected=buttons.read(table)
                labels=set(detected)
                opening=opening_view(advisor,t,labels,info)
                if opening and opening!=last_opening:
                    log.info('%s=%s %s 按钮=%s',opening.title,opening.decision or '等待',opening.detail,sorted(labels))
            last_opening=opening
            if (t.phase=='playing' and t.next_actor=='me' and s.clock=='me'
                    and not t.pending and not t._can_pass() and detected is None):
                detected=buttons.read(table)
            if t.phase=='over':
                won=(t.winner=='landlord')==(t.my_pos=='landlord')
                out=View('本局获胜' if won else '本局结束','等待下一局发牌',online=True)
            elif opening:
                out=mark_opening(opening,detected,key,s.size,frame.shape[0])
            elif t.phase=='bidding':
                out=View('等待确定地主','叫地主结束后自动判断身份',**info)
            elif t.phase=='idle':
                out=View('正在识别牌局','中途加入可在下方选择地主位置',**info)
            elif not s.hand or not hand_well_formed(s) or s.hand!=sorted(t.hand) or Counter(s.hand)-FULL_DECK:
                out=View('正在核对手牌','请保持手牌完整可见',**info)
            elif t.pending:
                out=View('正在核对出牌','等待牌面稳定',**info)
            elif issue:=t.history_error():
                t.warn_once(('history',issue),'出牌记录异常 '+issue)
                auto.stop('出牌记录异常，请手动操作')
                out=View('出牌记录异常','请在左下角重新选择地主位置',error=True,**dict(info,deal=None))
            elif t.next_actor!='me' or s.clock in ('left','right'):
                seat=s.clock if s.clock in ('left','right') else t.next_actor
                name={'left':'左家','right':'右家'}.get(seat,'对方')
                out=View('等待'+name+'出牌','轮到你时自动显示建议',**info)
            elif turn_conflict(s,t,set(detected or ())):
                t.warn_once(('conflict',len(t.records)),'桌面与跟牌记录冲突，暂停建议和点击')
                out=View('正在核对跟牌','桌面与出牌记录不一致，暂停操作',**info)
            else:
                payload=t.payload()
                if payload!=last:
                    started=time.monotonic()
                    move,rival,note=model.recommend(payload,strategy)
                    if note:
                        log.info('残局复核 %s 建议=%s',note,fmt(move))
                    log.info('建议=%s 跟牌=%s 耗时=%.1fms 模型=%s 输入=%s',fmt(move),fmt(rival) if rival else '自由出牌',
                             (time.monotonic()-started)*1000,strategy,payload)
                    last=payload
                kind=MOVE_TYPE_NAMES[md.get_move_type(move)['type']] if move else '过牌'
                line='跟牌 '+fmt(rival) if rival else '自由出牌'
                if note:
                    line+='  ·  '+note
                confirmed=(s.clock=='me' and not t.tip_obscured and
                           all(s.counts.get(side)==t._current_counts()[side] for side in ('left','right')))
                boxes=rectangles(s,move) if move and confirmed else ()
                if confirmed and not move and rival:
                    if detected is None:
                        detected=buttons.read(table)
                    boxes=pass_box(s.size,detected)
                marks=(key,frame.shape[1],frame.shape[0],frame.shape[0]-table.shape[0],boxes) if boxes else ()
                out=View('建议出牌',line,marks=marks,move=tuple(ENV_TO_STR[c] for c in reversed(sorted(move))),kind=kind,**info)
                player=auto
                if player.active and player.deal is t.deal and confirmed and s.hand==t.hand:
                    if detected is None:
                        detected=buttons.read(table)
                    player.step(key,(frame.shape[1],frame.shape[0]),s,detected,move,len(t.records))
                else:
                    player.last_frame=None
            if out.move is None or t.tip_obscured:
                auto.last_frame=None
            messages.put(out)
            time.sleep(.08 if auto.active and out.move is not None else .16)
        except Exception as e:
            auto.stop('识别异常，请手动操作')
            error=(type(e),str(e))
            if previous!=error or time.monotonic()-reported>=10:
                log.exception('识别暂停')
                previous,reported=error,time.monotonic()
            messages.put(View('识别暂停',str(e)[:100],error=True))
            time.sleep(1)

def main():
    root=tk.Tk()
    root.title('DouZero  ·  微信出牌助手')
    try:
        handler=start_log()
    except OSError as e:
        handler=None
        messagebox.showwarning('日志不可用',str(e),parent=root)
    root.attributes('-topmost',True)
    def ui_error(kind,error,tb):
        log.error('界面异常',exc_info=(kind,error,tb))
        messagebox.showerror('界面异常',str(error),parent=root)
    root.report_callback_exception=ui_error
    root.configure(bg=BG)
    root.resizable(False,False)
    root.update_idletasks()
    hwnd=ctypes.windll.user32.GetParent(root.winfo_id())
    dark=ctypes.c_int(1)
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),4)
    scale=root.winfo_fpixels('1i')/96
    def px(n):
        return round(n*scale)
    root.geometry(f'{px(W)}x{px(H+57)}+24+70')
    icon=ImageTk.PhotoImage(render(View(''),1).crop((8,7,40,39)))
    root.iconphoto(True,icon)
    panel=tk.Label(root,bg=BG,bd=0,padx=0,pady=0)
    panel.pack()
    def show(view):
        if getattr(panel,'view',None)==view:
            return
        panel.image=ImageTk.PhotoImage(render(view,scale))
        panel.config(image=panel.image)
        panel.view=view
    show(View('正在加载 DouZero','准备识牌模板和出牌模型'))
    bar=tk.Frame(root,bg=BG)
    bar.place(x=px(15),y=px(H+10),width=px(W-30),height=px(34))
    def button(label,action,x,width):
        btn=tk.Button(bar,text=label,command=action,relief='flat',bd=0,
                      font=('Microsoft YaHei UI',-px(13)),cursor='hand2',
                      bg='#233246',fg='#deebf7',activebackground='#375066',
                      activeforeground='white',highlightthickness=0)
        btn.place(x=px(x),y=0,width=px(width),height=px(34))
        btn.bind('<Enter>',lambda _:btn.config(bg='#30445b'))
        btn.bind('<Leave>',lambda _:btn.config(bg='#233246'))
        return btn
    menu=tk.Menu(root,tearoff=False,font=('Microsoft YaHei UI',10))
    def choose(name):
        auto.stop('身份已重置')
        select.config(text=name+'   ▾')
        commands.put(roles[name])
    for name in roles:
        menu.add_command(label=name,command=lambda n=name:choose(n))
    def popup():
        menu.tk_popup(select.winfo_rootx(),select.winfo_rooty()+select.winfo_height())
    select=button('自动识别   ▾',popup,0,104)
    def reset():
        choose('自动识别')
    button('重置',reset,282,52)
    def open_log():
        try:
            import subprocess
            subprocess.Popen(['notepad.exe',str(log_path)])
        except OSError as e:
            messagebox.showerror('无法打开日志',str(e),parent=root)
    log_button=button('日志',open_log,224,52)
    def toggle():
        global auto
        if auto.active:
            auto.stop('手动关闭')
        elif panel.view.deal is not None:
            auto=AutoPlay(panel.view.deal)
            log.info('本局自动出牌开启')
        sync_toggle()
    toggle_btn=button('本局自动出牌',toggle,110,108)
    def sync_toggle():
        enabled=auto.active
        color='#14705f' if enabled else '#233246'
        failed=auto.deal is panel.view.deal and auto.reason.endswith('请手动操作')
        toggle_btn.config(text='停止自动出牌' if enabled else '已停 · 手动出牌' if failed else '本局自动出牌',
                          state='normal' if enabled or panel.view.deal is not None else 'disabled',
                          disabledforeground='#8393a6',bg=color)
    toggle_btn.bind('<Leave>',lambda _:sync_toggle())
    sync_toggle()
    if handler is None:
        log_button.config(text='无日志',state='disabled')
    marks=Marks(root)
    mode_menu=tk.Menu(root,tearoff=False)
    def set_mode(mode):
        auto.stop('切换模型')
        setting.write_text(mode,encoding='ascii')
        strategies.put(mode)
        mode_btn.config(text=mode+' ▾')
        marks.hide()
        log.info('对战模型=%s',mode)
    for key,label in modes.items():
        mode_menu.add_command(label=label,command=lambda k=key:set_mode(k))
    mode_btn=tk.Button(root,text=default_mode+' ▾',bg='#233246',fg='#62edc6',bd=0,relief='flat',
                       cursor='hand2',font=('Segoe UI',-px(12),'bold'),activebackground='#30445b',activeforeground='white',
                       command=lambda:mode_menu.tk_popup(mode_btn.winfo_rootx(),mode_btn.winfo_rooty()+mode_btn.winfo_height()))
    mode_btn.place(x=px(124),y=px(10),width=px(82),height=px(26))
    fresh=0
    def refresh():
        nonlocal fresh
        if handler and handler.failure:
            log_button.config(text='失败')
        latest=None
        while not messages.empty():
            latest=messages.get()
        if latest:
            fresh=time.monotonic()
            show(latest)
            sync_toggle()
        marks.update(panel.view.marks if time.monotonic()-fresh<.65 else ())
        root.after(75,refresh)
    def close():
        auto.stop('退出助手')
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    threading.Thread(target=run,daemon=True).start()
    refresh()
    root.mainloop()
    log.info('助手退出')
    if handler:
        log.removeHandler(handler)
        handler.close()

if __name__=='__main__':
    main()

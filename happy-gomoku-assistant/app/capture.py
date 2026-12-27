import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import os
import psutil
import numpy as np

u,g=c.windll.user32,c.windll.gdi32
u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
u.SetThreadDpiAwarenessContext(c.c_void_p(-4))
ROOT=Path(os.environ["APPDATA"])/"Tencent/xwechat/xplugin/Plugins/RadiumWMPF"
TITLES={"欢乐斗地主","腾讯欢乐斗地主","欢乐斗地主 - 微信小游戏","腾讯欢乐斗地主 - 微信小游戏","欢乐斗地主 - 微信小程序","腾讯欢乐斗地主 - 微信小程序"}
for fn in (g.CreateCompatibleDC,g.CreateDIBSection,g.SelectObject):
    fn.restype=w.HANDLE

def allowed(path,title,titles=TITLES):
    p=Path(path)
    return title.strip() in titles and p.name.lower()=="wechatappex.exe" and ROOT in p.parents and ".." not in p.parts

def target(hwnd, titles=TITLES):
    if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
        return
    title=c.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd,title,256)
    if title.value.strip() not in titles:
        return
    pid=w.DWORD()
    u.GetWindowThreadProcessId(hwnd,c.byref(pid))
    try:
        if allowed(psutil.Process(pid.value).exe(),title.value,titles):
            return hwnd,pid.value
    except psutil.Error:
        return

def find(titles=TITLES):
    u.SetThreadDpiAwarenessContext(c.c_void_p(-4))
    found=[]
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd,_):
        key=target(hwnd,titles)
        if key:
            found.append(key)
        return True
    u.EnumWindows(visit,0)
    if len(found)>1:
        raise RuntimeError("请只保留一个目标游戏窗口")
    return found[0] if found else None

def capture(key,titles=TITLES):
    hwnd=key[0]
    if not hwnd or target(hwnd,titles)!=key:
        return
    rect=w.RECT()
    if not u.GetClientRect(hwnd,c.byref(rect)):
        return
    width,height=rect.right,rect.bottom
    if width<320 or height<360 or width*height>20000000:
        raise RuntimeError("请放大游戏窗口")
    dc=w.HDC(g.CreateCompatibleDC(None))
    if not dc:
        raise RuntimeError("无法创建窗口绘图设备")
    bmp=old=None
    try:
        header=(c.c_int32*10)(40,width,-height,32<<16|1)
        bits=c.c_void_p()
        bmp=w.HANDLE(g.CreateDIBSection(dc,c.byref(header),0,c.byref(bits),None,0))
        if not bmp:
            raise RuntimeError("窗口图像初始化失败")
        old=w.HANDLE(g.SelectObject(dc,bmp))
        if not old or target(hwnd,titles)!=key or not u.PrintWindow(hwnd,dc,3):
            return
        g.GdiFlush()
        if target(hwnd,titles)!=key:
            return
        buf=(c.c_ubyte*(width*height*4)).from_address(bits.value)
        frame=np.ctypeslib.as_array(buf).reshape(height,width,4)[:,:,:3]
        if frame[::12,::12].std()>3:
            return frame.copy()
    finally:
        if old:
            g.SelectObject(dc,old)
        if bmp:
            g.DeleteObject(bmp)
        g.DeleteDC(dc)


def table(frame):
    # Windowed WeChat adds a light or dark title bar above the 16:9 surface.
    height,width=frame.shape[:2]
    extra=height-round(width*9/16)
    if 15<=extra<=110:
        return frame[extra:]
    return frame


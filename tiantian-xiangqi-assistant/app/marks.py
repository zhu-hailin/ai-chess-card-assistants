"""Transparent, non-activating outline window for the verified game client."""
import ctypes as c
from ctypes import wintypes as w
from collections import Counter
import tkinter as tk
import capture

def button_box(size,button):
    if not button:
        return ()
    # Templates cover the lettering only. Include the rounded button around it.
    dx,dy=round(112*size[0]/1920),round(52*size[1]/1080)
    return ((button.x-dx,button.y-dy,button.x+dx,button.y+dy),)

def pass_box(size,buttons):
    return button_box(size,buttons.get('不出') or buttons.get('要不起'))

def rectangles(s,move):
    need=Counter(move)
    result=[]
    scale=s.size[1]/1080
    for card in sorted(s.hand_cards,key=lambda p:(p.y1>683*scale,p.x1)):
        if need[card.env]<=0:
            continue
        need[card.env]-=1
        pad=round(10*scale)
        result.append((card.x1-pad,card.y1-pad,card.x2+pad,card.y1+round((241 if card.env>=20 else 146)*scale)))
    return tuple(result) if not +need else ()

class Marks:
    def __init__(self,root,titles=capture.TITLES):
        self.titles=titles
        self.win=tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes('-transparentcolor','#010203','-topmost',True)
        self.canvas=tk.Canvas(self.win,bg='#010203',highlightthickness=0,bd=0)
        self.canvas.pack(fill='both',expand=True)
        self.win.update_idletasks()
        u=capture.u
        self.panel=u.GetParent(root.winfo_id())
        self.hwnd=u.GetParent(self.win.winfo_id())
        u.SetWindowLongW(self.hwnd,-20,u.GetWindowLongW(self.hwnd,-20)|0x80000|0x20|0x08000000|0x80)
        self.last=None

    def hide(self):
        if self.last:
            self.win.withdraw()
            self.last=None

    def update(self,marks):
        if not marks:
            return self.hide()
        key,width,height,offset,boxes=marks
        hwnd=key[0]
        u=capture.u
        rect=w.RECT()
        pt=w.POINT()
        if (u.GetForegroundWindow()!=hwnd or capture.target(hwnd,self.titles)!=key or not u.GetClientRect(hwnd,c.byref(rect))
                or (width,height)!=(rect.right,rect.bottom) or not u.ClientToScreen(hwnd,c.byref(pt))):
            return self.hide()
        def aligned():
            actual=w.POINT()
            return (u.ClientToScreen(self.canvas.winfo_id(),c.byref(actual))
                    and (actual.x,actual.y)==(pt.x,pt.y)
                    and (self.canvas.winfo_width(),self.canvas.winfo_height())==(width,height))
        if self.last==(marks,pt.x,pt.y) and aligned():
            return
        self.canvas.delete('all')
        # Tk reapplies its own geometry after deiconify, even after SetWindowPos.
        self.win.geometry(f'{width}x{height}+{pt.x}+{pt.y}')
        if not self.win.winfo_ismapped():
            self.win.deiconify()
        self.win.update_idletasks()
        after=self.panel if u.IsWindowVisible(self.panel) else -1
        u.SetWindowPos(self.hwnd,after,pt.x,pt.y,width,height,0x0010|0x0040)
        self.win.update_idletasks()
        if not aligned():
            self.win.withdraw()
            self.last=None
            return
        self.paint(width,offset,boxes)
        self.last=(marks,pt.x,pt.y)

    def paint(self,width,offset,boxes):
        thick=max(4,round(width/265))
        for x,y,r,b in boxes:
            for color,stroke in [('#13202f',thick+4),('#00ffb3',thick)]:
                self.canvas.create_rectangle(x,y+offset,r,b+offset,outline=color,width=stroke)

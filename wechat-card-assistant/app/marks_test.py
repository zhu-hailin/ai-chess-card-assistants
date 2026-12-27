from unittest.mock import patch
import ctypes as c
from ctypes import wintypes as w
import tkinter as tk
from marks import Marks
import capture

u=capture.u
root=tk.Tk()
root.geometry('120x90+25+40')
root.attributes('-topmost',True)
game=tk.Toplevel(root)
game.overrideredirect(True)
game.attributes('-topmost',True)
game.geometry('560x310+816+151')
game.update()
key=(u.GetParent(game.winfo_id()),1)
m=Marks(root)

def origin(hwnd):
    pt=w.POINT()
    assert u.ClientToScreen(hwnd,c.byref(pt))
    return pt.x,pt.y

try:
    with patch('marks.capture.target',return_value=key),patch.object(u,'GetForegroundWindow',return_value=key[0]):
        for x,y,width,height in [(816,151,560,310),(433,276,560,310),(541,136,600,350)]:
            game.geometry(f'{width}x{height}+{x}+{y}')
            root.update()
            state=(key,width,height,54,((130,152,184,224),(202,152,256,224)))
            for cycle in range(2):
                for _ in range(3):
                    m.update(state)
                    root.update()
                pos=origin(m.canvas.winfo_id())
                ref=origin(key[0])
                box=m.canvas.coords(m.canvas.find_all()[0])
                print(ref,pos,box)
                assert [pos[0]+box[0],pos[1]+box[1]]==[ref[0]+130,ref[1]+206]
                pt=w.POINT(ref[0]+130,ref[1]+220)
                hit=u.GetAncestor(u.WindowFromPoint(pt),2)
                print(hit,key[0],m.hwnd,hex(u.GetWindowLongW(m.hwnd,-20)))
                assert hit==key[0]
                if not cycle:
                    m.hide()
                    root.update()
        m.update(())
        root.update()
        assert not m.win.winfo_ismapped()
finally:
    root.destroy()


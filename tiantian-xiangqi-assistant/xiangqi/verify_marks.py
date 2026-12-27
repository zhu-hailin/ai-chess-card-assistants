from assistant_xq import *
from unittest.mock import patch
from ctypes import wintypes as w,byref

def test():
    u=capture.u
    root=tk.Tk()
    root.geometry('100x90+15+15')
    root.attributes('-topmost',True)
    game=tk.Toplevel(root)
    game.overrideredirect(True)
    game.attributes('-topmost',True)
    game.geometry('530x590+310+133')
    root.update()
    overlay=BoardMarks(root,TITLES)
    key=(u.GetParent(game.winfo_id()),1)
    points=[(65+i%9*50,70+i//9*50,50) for i in range(90)]
    try:
        with patch.object(capture,'target',return_value=key) as target,patch.object(u,'GetForegroundWindow',return_value=key[0]):
            for move,flip,expected in [('h2e2',False,[(415,420),(265,420)]),('h7e7',True,[(115,420),(265,420)]),('e0e1',False,[(265,520),(265,470)])]:
                state=(key,530,590,0,endpoints(points,move,flip))
                for _ in range(3):
                    overlay.update(state)
                    root.update()
                target.assert_called_with(key[0],{'天天象棋'})
                c=overlay.canvas
                shapes=c.find_all()
                print(shapes,c.winfo_geometry(),overlay.last,str(c.itemcget(shapes[-1],'arrow')) if shapes else '')
                assert len(shapes)==6 and str(c.itemcget(shapes[-1],'arrow'))=='last'
                pt=w.POINT()
                assert u.ClientToScreen(c.winfo_id(),byref(pt)) and (pt.x,pt.y)==(310,133)
                for shape,(x,y) in zip(shapes[1:4:2],expected):
                    l,t,r,b=c.coords(shape)
                    assert (round((l+r)/2),round((t+b)/2))==(x,y)
                    assert u.GetAncestor(u.WindowFromPoint(w.POINT(pt.x+round(l),pt.y+y)),2)==key[0]
            with patch.object(u,'GetForegroundWindow',return_value=0):
                overlay.update(state)
                root.update()
                assert not overlay.win.winfo_ismapped()
    finally:
        root.destroy()
    print('PASS board overlay')

if __name__=='__main__':
    test()

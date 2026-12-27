import assistant as a
import cv2
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
sample=cv2.imread('recognition.jpg')

result=[]
opened=[]
def frames(key):
    if not getattr(frames,'failed',False):
        frames.failed=True
        raise RuntimeError('模拟读取异常')
    return sample
def loop(root):
    root.withdraw()
    panel,bar,menu=root.winfo_children()[:3]
    menu.invoke('左家是地主')
    buttons={w.cget('text'):w for w in bar.winfo_children()}
    assert '左家是地主   ▾' in buttons
    def check():
        view=panel.view
        if view.move==('J',):
            result.append(view)
            with patch('subprocess.Popen') as launch:
                buttons['日志'].invoke()
                opened.extend(launch.call_args_list)
            def finish():
                if '模型=ResNet' not in a.log_path.read_text(encoding='utf8'):
                    root.after(100,finish)
                    return
                assert not a.auto.active
                buttons['本局自动出牌'].invoke()
                assert a.auto.active
                buttons['重置'].invoke()
                assert not a.auto.active
                assert buttons['左家是地主   ▾'].cget('text').startswith('自动识别')
                root.destroy()
            next(w for w in root.winfo_children() if isinstance(w,a.tk.Menu) and w!=menu).invoke('DouZero ResNet')
            root.after(600,finish)
        else:root.after(100,check)
    root.after(100,check)
    root.after(30000,root.destroy)
    original(root)
original=a.tk.Tk.mainloop
with patch.object(a,'default_mode','WP'),patch('auto_play.click_game',side_effect=AssertionError),TemporaryDirectory() as temp, patch.object(a.capture,'find',return_value=(1,2)),patch.object(a.capture,'capture',side_effect=frames),patch.object(a.tk.Tk,'mainloop',loop):
    a.log_path=Path(temp)/'logs'/'助手.log'
    a.setting=Path(temp)/'strategy.txt'
    a.main()
    print(result)
    assert result[0].hand[0]=='大王' and '跟牌 7' in result[0].detail
    assert len(opened)==1 and opened[0].args==(['notepad.exe',str(a.log_path)],)
    output=a.log_path.read_text(encoding='utf8')
    print(output[-1200:])
    assert all(v in output for v in ['模拟读取异常','Traceback','识牌 960x540','建议=J 跟牌=7','助手退出'])
    assert a.setting.read_text()=='ResNet' and '模型=ResNet' in output
    assert output.count('建议=')==2 and output.count('识牌 960x540')<5


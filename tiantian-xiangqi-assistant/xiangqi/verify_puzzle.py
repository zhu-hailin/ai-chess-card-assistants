from unittest.mock import patch
import cv2
import numpy as np
from assistant_xq import App, Reader, HERE, expand, validate, apply, tk, threading

frame = cv2.imdecode(np.fromfile(HERE/'残局示例.png', np.uint8), 1)
reader = Reader()
board = expand('2b1kab2/4a4/2c3n2/2r1P1p1p/p4n3/6P1P/P1P6/2N1C4/4A4/2B1KABR1')
validate(board)
for scale in (.65, .75, .8, 1, 1.25, 1.5, 2):
    assert reader.read(cv2.resize(frame, None, fx=scale, fy=scale)) == (board, False)
for gain in [i / 100 for i in range(65, 116, 5)] + [[.9,.8,.85], [1,.95,.9]]:
    adjusted = np.clip(frame * np.array(gain), 0, 255).astype(np.uint8)
    assert reader.read(adjusted) == (board, False), gain
from vision import line_shift
lines = np.full((100, 415), 200, np.uint8)
lines[:, 31:400:45] = 100
assert line_shift(lines, 27, 45, 9) == 4
assert reader.read(frame[:, 100:601]) == (board, False)
assert reader.read(frame) == (board, False)
with patch.object(reader, 'scores', side_effect=AssertionError('cache miss')):
    assert reader.read(frame.copy()) == (board, False)

# 用相邻空格和红兵互换模拟兵五平六，棋盘边界不动。
moved = frame.copy()
moved[200:245, 283:328] = frame[200:245, 328:373]
moved[200:245, 328:373] = frame[200:245, 283:328]
assert reader.read(moved) == (apply(board, 'e6d6'), False)
blocked = frame.copy()
blocked[70:100, 335:365] = 0
try:
    reader.read(blocked)
except ValueError:
    pass
else:
    raise AssertionError('occluded king accepted')
assert reader.read(frame) == (board, False)
print('PASS scale, grid, cache, move, occlusion and recovery')

root = tk.Tk()
root.withdraw()
try:
    with patch.object(threading.Thread, 'start'):
        app = App(root)
        assert [b.cget('text') for b in app.buttons] == ['重播','换黑走','推演','悔棋','继续分析']
        app.latest = (board, False, '')
        app.sync()
        app.toggle()
        assert not app.live and app.b == board
finally:
    root.destroy()
print('PASS controls and local analysis mode')

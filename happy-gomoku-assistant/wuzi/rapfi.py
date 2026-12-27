"""Local Rapfi / Gomocup adapter. One bounded search per confirmed position."""
from pathlib import Path
import re
import subprocess
import threading
from vision import Position

HERE = Path(__file__).resolve().parent
ENGINE = HERE/'engine'/'pbrain-rapfi-windows-avx2.exe'


def line(board, p, color):
    x,y = p%15,p//15
    for dx,dy in ((1,0),(0,1),(1,1),(1,-1)):
        row = [p]
        for sign in (-1,1):
            u,v=x+dx*sign,y+dy*sign
            while 0<=u<15 and 0<=v<15 and board[15*v+u]==color:
                row.append(15*v+u)
                u,v=u+dx*sign,v+dy*sign
        if len(row)>=5:
            return sorted(row)
    return []


def finished(board):
    for p,c in enumerate(board):
        if c!='.' and line(board,p,c):
            return c
    return '' if '.' in board else '='


def command(pos):
    # BOARD labels are relative to the engine. Reconstruct alternating order
    # for snapshots joined mid-game and keep the cross-marked move last.
    by_color = {c:[i for i,v in enumerate(pos.board) if v==c] for c in 'BW'}
    if pos.last is not None:
        group = by_color[pos.board[pos.last]]
        group.remove(pos.last)
        group.append(pos.last)
    count = 225-pos.board.count('.')
    if not count:
        return 'BEGIN'
    lines = ['BOARD']
    for j in range(count):
        c = 'BW'[j%2]
        p = by_color[c][j//2]
        lines.append(f'{p%15},{p//15},{1 if c==pos.mine else 2}')
    return '\n'.join(lines+['DONE'])


def best(pos: Position):
    if pos.mine!=pos.turn or finished(pos.board):
        return None
    proc = subprocess.Popen([str(ENGINE)],cwd=ENGINE.parent,stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            encoding='utf-8',errors='replace',creationflags=subprocess.CREATE_NO_WINDOW)
    timer = threading.Timer(6,proc.kill)
    timer.start()
    try:
        proc.stdin.write('START 15\n')
        proc.stdin.flush()
        for reply in proc.stdout:
            if reply.strip()=='OK':
                break
            if reply.startswith(('ERROR','UNKNOWN')):
                raise RuntimeError(reply.strip())
        else:
            raise RuntimeError('Rapfi 启动失败')
        proc.stdin.write('INFO RULE 0\nINFO THREAD_NUM 4\nINFO MAX_MEMORY 134217728\n'
                         'INFO TIMEOUT_TURN 1200\n'+command(pos)+'\n')
        proc.stdin.flush()
        for reply in proc.stdout:
            if reply.startswith(('ERROR','UNKNOWN')):
                raise RuntimeError(reply.strip())
            if re.fullmatch(r'\d+,\d+',reply.strip()):
                x,y = map(int,reply.split(','))
                if not (0<=x<15 and 0<=y<15 and pos.board[15*y+x]=='.'):
                    raise ValueError('引擎落点与棋盘不符')
                return 15*y+x
        raise RuntimeError('Rapfi 超时或提前退出')
    finally:
        if proc.poll() is None:
            proc.communicate('END\n')
        timer.cancel()
        proc.stdin.close()
        proc.stdout.close()

import json
import logging
from pathlib import Path
import subprocess

from board import coord, dead, other, play, point

HERE = Path(__file__).resolve().parent


class Record:
    """Preserve move history for ko. Never count missing stones during a capture as moves."""
    def __init__(self, position):
        if any(c != '.' and dead(position.board, i) for i,c in enumerate(position.board)):
            raise ValueError('等待提子完成')
        self.initial = self.current = position
        self.moves = []

    def advance(self, new):
        old = self.current
        if new == old:
            return
        if new.n != old.n or (new.board == '.'*new.n**2 and new.turn == 'B' and old.board != new.board):
            self.__init__(new)
            return
        if new.mine != old.mine:
            raise ValueError('棋色变化，请重新同步')
        added = [(c,i) for i,c in enumerate(new.board) if c!='.' and old.board[i]!=c]
        if not added and new.board == old.board:
            added = [(old.turn, None)]
        if len(added) == 2:
            added.sort(key=lambda m:m[0]!=old.turn)
        if not 1 <= len(added) <= 2:
            raise ValueError('等待提子完成或重新同步')
        turn, board = old.turn, old.board
        for c,p in added:
            if c != turn:
                raise ValueError('等待行棋方更新')
            board = play(board, c, p)
            turn = other(turn)
        if board != new.board or turn != new.turn:
            raise ValueError('等待棋盘与回合一致')
        self.moves.extend((c,coord(p,new.n)) for c,p in added)
        self.current = new

    def query(self, version):
        if self.current.turn != self.current.mine:
            return None
        return dict(id=str(version), rules='chinese', komi=7.5, boardXSize=self.current.n, boardYSize=self.current.n,
                    initialPlayer=self.initial.turn, moves=self.moves.copy(),
                    initialStones=[[c,coord(p,self.initial.n)] for p,c in enumerate(self.initial.board) if c!='.'])


class Engine:
    def __init__(self):
        with (HERE/'引擎.log').open('w',encoding='utf-8') as log:
            self.proc = subprocess.Popen([str(HERE/'engine/katago.exe'), 'analysis',
                                          '-model','network.bin.gz','-config','analysis.cfg'],
                                         cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=log, text=True, encoding='utf-8',
                                         creationflags=subprocess.CREATE_NO_WINDOW)

    def analyze(self, query):
        self.proc.stdin.write(json.dumps(query)+'\n')
        self.proc.stdin.flush()
        for line in self.proc.stdout:
            r = json.loads(line)
            if 'error' in r:
                raise RuntimeError(r['error'])
            if 'warning' in r:
                logging.warning('KataGo %s',r['warning'])
                continue
            if r.get('id') == query['id'] and not r.get('isDuringSearch'):
                if not r['moveInfos']:
                    raise ValueError('当前棋局没有可分析的落点')
                best = min(r['moveInfos'],key=lambda m:m['order'])
                return point(best['move'],query['boardXSize']),best['winrate'],best['scoreLead'],r['rootInfo']['visits']
        raise RuntimeError('KataGo 意外退出，请查看引擎日志')

    def close(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                self.proc.wait()
        self.proc.stdout.close()

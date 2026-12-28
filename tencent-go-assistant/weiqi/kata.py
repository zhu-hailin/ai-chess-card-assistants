import json
from dataclasses import dataclass
import threading
import queue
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
        self.previous = None

    @staticmethod
    def checked_play(board,turn,p,previous):
        result = play(board,turn,p)
        if p is not None and result==previous:
            raise ValueError('禁止立即回提')
        return result

    def validate_move(self,p):
        board,turn = self.current.board,self.current.turn
        result = self.checked_play(board,turn,p,self.previous)
        if self.previous is None and p is not None:
            # A snapshot cannot tell whether a reversible single capture
            # was just played. Do not present that recapture as confirmed.
            removed = [i for i,c in enumerate(board) if c!='.' and result[i]=='.']
            if len(removed)==1:
                try:
                    reverse = play(result,other(turn),removed[0])
                except ValueError:
                    return
                if reverse==board:
                    raise ValueError('缺少上手记录，请核对劫争')

    def can_rejoin(self,new):
        old = self.current
        if old.n!=new.n or old.mine!=new.mine:
            return False
        added = tuple((i,c) for i,c in enumerate(new.board) if c!='.' and c!=old.board[i])
        if not 3<=len(added)<=6:
            return False
        expected = other(old.turn) if len(added)%2 else old.turn
        if new.turn!=expected:
            return False
        # Prove that at least one alternating legal sequence leads to the
        # exact target. Never store a guessed ordering as actual history.
        def reachable(board,turn,previous,left):
            if not left:
                return board==new.board
            for i,(p,c) in enumerate(left):
                if c!=turn:
                    continue
                try:
                    nxt = self.checked_play(board,c,p,previous)
                except ValueError:
                    continue
                if reachable(nxt,other(c),board,left[:i]+left[i+1:]):
                    return True
            return False
        return reachable(old.board,old.turn,self.previous,added)


    def advance(self, new, *, confirmed_pass=False):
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
            if not confirmed_pass:
                raise ValueError('等待确认停一手')
            added = [(old.turn, None)]
        if len(added) == 2:
            added.sort(key=lambda m:m[0]!=old.turn)
        if not 1 <= len(added) <= 2:
            raise ValueError('等待提子完成或重新同步')
        turn, board, previous = old.turn, old.board, self.previous
        for c,p in added:
            if c != turn:
                raise ValueError('等待行棋方更新')
            previous,board = board,self.checked_play(board,c,p,previous)
            turn = other(turn)
        if board != new.board or turn != new.turn:
            raise ValueError('等待棋盘与回合一致')
        self.previous = previous
        self.moves.extend((c,coord(p,new.n)) for c,p in added)
        self.current = new

    def query(self, version):
        return dict(id=str(version), rules='chinese', komi=7.5, boardXSize=self.current.n, boardYSize=self.current.n,
                    reportDuringSearchEvery=0.35, includeOwnership=True,
                    initialPlayer=self.initial.turn, moves=self.moves.copy(),
                    initialStones=[[c,coord(p,self.initial.n)] for p,c in enumerate(self.initial.board) if c!='.'])


@dataclass(frozen=True)
class Analysis:
    move: int | None
    black: float
    lead: float
    visits: int
    ownership: tuple
    searching: bool


def parse_result(r,n):
    # analysis.cfg fixes both winrate and ownership to Black's perspective.
    root = r['rootInfo']
    best = min(r['moveInfos'],key=lambda m:m['order'])
    ownership = tuple(r.get('ownership',()))
    if ownership and len(ownership)!=n*n:
        raise ValueError('归属数据与棋盘大小不符')
    return Analysis(point(best['move'],n),root['winrate'],root['scoreLead'],
                    root['visits'],ownership,r.get('isDuringSearch',False))


class EngineExited(RuntimeError):
    """The analysis output pipe closed unexpectedly."""


class Engine:
    def __init__(self, log_path=HERE/'引擎.log'):
        with open(log_path,'w',encoding='utf-8') as log:
            self.proc = subprocess.Popen([str(HERE/'engine/katago.exe'), 'analysis',
                                          '-model','network.bin.gz','-config','analysis.cfg'],
                                         cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=log, text=True, encoding='utf-8',
                                         creationflags=subprocess.CREATE_NO_WINDOW)

        self.lines = queue.Queue()
        self.active = None
        self.reader = threading.Thread(target=self._read,daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def send(self,query):
        self.proc.stdin.write(json.dumps(query)+'\n')
        self.proc.stdin.flush()

    def replace(self,query):
        if self.active:
            old = self.active['id']
            self.send(dict(id='stop-'+old,action='terminate',terminateId=old))
        self.active = query
        if query:
            self.send(query)

    def poll(self,timeout=.05):
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            return None
        if line is None:
            raise EngineExited('KataGo 意外退出，请查看引擎日志')
        r = json.loads(line)
        if r.get('id') is not None and (not self.active or r['id']!=self.active['id']):
            if 'error' in r:
                logging.warning('忽略非当前请求的错误 %s %s',r['id'],r['error'])
            return None
        if 'error' in r:
            raise RuntimeError(r['error'])
        if 'warning' in r:
            logging.warning('KataGo %s',r['warning'])
            return None
        if not self.active or r.get('id')!=self.active['id']:
            return None
        n = self.active['boardXSize']
        moves = self.active.get('moves',[])
        expected = other(moves[-1][0]) if moves else self.active.get('initialPlayer')
        reported = r.get('rootInfo',{}).get('currentPlayer')
        if reported and expected and reported!=expected:
            raise ValueError('引擎行棋方与棋谱不符')
        if not r.get('isDuringSearch'):
            self.active = None
        if not r.get('moveInfos'):
            if self.active:
                return None
            raise ValueError('当前棋局没有可分析的落点')
        return parse_result(r,n)

    def close(self):
        if self.proc.poll() is None:
            try:
                self.replace(None)
                self.proc.stdin.close()
                self.proc.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.terminate()
                self.proc.wait()
        self.reader.join(1)
        self.proc.stdout.close()

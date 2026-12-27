import re
import logging
from dataclasses import dataclass
import subprocess
from pathlib import Path
from threading import Timer, Event, Thread
from vision import START,compress,expand

HERE=Path(__file__).resolve().parent
PIECES=dict(zip('rnbakacpRNBAKACP','车马象士将士炮卒车马相仕帅仕炮兵'))
def index(s):
    return (9-int(s[1]))*9+ord(s[0])-97

def apply(board,move):
    i,j=index(move),index(move[2:])
    b=list(board)
    b[j],b[i]=b[i],'.'
    return ''.join(b)

def validate(b):
    if len(b)!=90 or set(b)-set(PIECES)-{'.'}:
        raise ValueError('棋子格式有误')
    for side in (b,b[::-1].swapcase()):
        if side.count('k')!=1 or any(side.count(p)>expand(START).count(p) for p in 'rnabcp'):
            raise ValueError('请核对棋子数量')
        for i,p in enumerate(side):
            y,x=divmod(i,9)
            if (p=='k' and (y>2 or not 3<=x<=5) or
                p=='a' and i not in (3,5,13,21,23) or
                p=='b' and i not in (2,6,18,22,26,38,42) or
                p=='p' and (y<3 or y<5 and x%2)):
                raise ValueError('请核对将士象和兵卒位置')
    a,z=b.index('k'),b.index('K')
    if a%9==z%9 and not b[a+9:z:9].strip('.'):
        raise ValueError('将帅照面，请核对局面')

def notation(b,m):
    i,j=index(m),index(m[2:])
    p=b[i]
    red=p.isupper()
    num='一二三四五六七八九' if red else '１２３４５６７８９'
    file=lambda k:num[8-k%9 if red else k%9]
    d=(i//9-j//9)*(1 if red else -1)
    same=[a for a in range(i%9,90,9) if b[a]==p][::1 if red else -1]
    name=PIECES[p]+file(i)
    if len(same)>1:
        prefix={2:'前后',3:'前中后',4:'前二三后',5:'前二三四后'}[len(same)]
        name=prefix[same.index(i)]+PIECES[p]
    return name+('进' if d>0 else '退' if d else '平')+(file(j) if i%9!=j%9 else num[abs(d)-1])

def square(i):
    return chr(97+i%9)+str(9-i//9)


def observed_move(before, after):
    diff = [i for i in range(90) if before[i] != after[i]]
    if len(diff) == 2:
        for i, j in (diff, diff[::-1]):
            piece = before[i]
            if (piece != '.' and after[i] == '.' and after[j] == piece
                    and (before[j] == '.' or before[j].isupper() != piece.isupper())):
                return square(i) + square(j)


@dataclass(frozen=True)
class Record:
    # 不可变快照，后台分析、实况和推演各自持有自己的版本。
    positions: tuple
    moves: tuple = ()
    origin: str = ""

    @classmethod
    def start(cls, board, red, origin=""):
        if not origin and board != expand(START):
            origin = "中途接入"
        return cls(((board, red),), (), origin)

    @property
    def current(self):
        return self.positions[-1]

    @property
    def repeats(self):
        return self.positions.count(self.current)

    def advance(self, move):
        board, red = self.current
        return Record(self.positions + ((apply(board, move), not red),), self.moves + (move,), self.origin)

    def observe(self, board, flip):
        before, red = self.current
        if before == board:
            return self
        if len(self.positions)>1 and self.positions[-2][0] == board:
            return Record(self.positions[:-1], self.moves[:-1], self.origin)
        move = observed_move(before, board)
        if move:
            mover = before[index(move)].isupper()
            if mover == red:
                return self.advance(move)
            return Record.start(before, mover, "行棋方修正").advance(move)
        return Record.start(board, board == expand(START) or not flip,
                            "新开局" if board == expand(START) else "漏步或换局")

    def command(self):
        board, red = self.positions[0]
        root = 'position fen '+compress(board)+(' w' if red else ' b')+' - - 0 1'
        return root + (' moves '+' '.join(self.moves) if self.moves else '')


def evaluation(kind, value, red):
    value = value if red else -value
    side = '红方' if value > 0 else '黑方'
    if kind == 'mate':
        return side + '有杀棋' if value else '已终局'
    label = '均势' if abs(value) < 50 else side + ('略优' if abs(value) < 150 else '占优')
    return f'{label}  {value/100:+.2f}'


@dataclass(frozen=True)
class Candidate:
    pv: tuple
    score: str
    cp: int | None
    depth: int
    elapsed: int
    wdl: tuple[int, int, int] | None = None

    @property
    def move(self):
        return self.pv[0]


def native_wdl(fields, red):
    # UCI 输出单位为千分之一，顺序是当前行棋方的胜、和、负。
    if 'wdl' not in fields:
        return None
    start = fields.index('wdl') + 1
    try:
        values = tuple(map(int, fields[start:start+3]))
    except ValueError:
        return None
    if len(values) != 3 or min(values) < 0 or sum(values) != 1000:
        return None
    return values if red else values[::-1]


def parse_candidate(line, red, moves):
    fields = line.split()
    if not all(k in fields for k in ('pv','score','time','depth')):
        return None
    pv = tuple(fields[fields.index('pv')+1:][:3])
    if not pv or pv[0] not in moves:
        return None
    i = fields.index('score')
    kind, value = fields[i+1], int(fields[i+2])
    cp = (value if red else -value) if kind == 'cp' else None
    rank = int(fields[fields.index('multipv')+1]) if 'multipv' in fields else 1
    return rank, Candidate(pv, evaluation(kind, value, red), cp,
                           int(fields[fields.index('depth')+1]), int(fields[fields.index('time')+1]),
                           native_wdl(fields, red))


class Engine:
    def __init__(self):
        self.proc = None
        self.finish = Event()
        self.snapshot = False
        self.on_update = None

    def close(self):
        p, self.proc = self.proc, None
        if p is not None:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdin.close()
            p.stdout.close()

    def search(self, board, red, cancelled=lambda: False, *, record=None, multi=False, finish=None, on_update=None):
        record = record or Record.start(board, red)
        # 无订阅者也无停止信号时，供命令行自检获取一次完整结果。
        self.snapshot = finish is None and on_update is None
        self.on_update = on_update
        self.finish = finish or Event()
        if record.current != (board, red):
            raise ValueError('棋谱与局面不一致')
        for attempt in range(2):
            self.depth = self.elapsed = 0
            self.cp = self.pv = None
            self.candidates = ()
            self.lines = 3 if multi else 1
            self.record = record
            try:
                return self._attempt(board, red, cancelled)
            except (OSError, RuntimeError) as exc:
                logging.warning('引擎异常 第%d次 %s', attempt+1, exc, exc_info=True)
                self.close()
                if cancelled() or self.finish.is_set() or attempt:
                    raise RuntimeError('分析中断，点重试') from exc

    def _attempt(self, board, red, cancelled):
        validate(board)
        if self.proc is None or self.proc.poll() is not None:
            self.close()
            self.proc = subprocess.Popen([str(HERE/'Pikafish-Windows-x86-64-universal.exe')],
                cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                encoding='utf8', creationflags=subprocess.CREATE_NO_WINDOW)
        proc = self.proc
        def timeout():
            logging.warning('引擎准备阶段超时 pid=%s',proc.pid)
            proc.kill()
        timer = self.startup_timer = Timer(8, timeout)
        timer.start()
        try:
            return self._search(board, red, cancelled)
        except Exception:
            self.close()
            raise
        finally:
            timer.cancel()

    def _search(self, board, red, cancelled):
        p = self.proc
        def send(command):
            print(command, file=p.stdin, flush=True)

        send('setoption name UCI_ShowWDL value true')
        send(f'setoption name MultiPV value {self.lines}')
        send(self.record.command())
        # 皮卡鱼可能只接受合法前缀。先核对实际重放结果，再搜索。
        send('d')
        actual = None
        for line in p.stdout:
            if line.startswith('Fen:'):
                actual = line.split()[1:3]
            if line.startswith('Checkers:'):
                break
        else:
            raise RuntimeError('引擎未返回棋盘')
        if actual != [compress(board), 'w' if red else 'b']:
            if not self.record.moves:
                raise RuntimeError('引擎局面不匹配')
            logging.warning('历史重放不一致，从当前局面重新记录')
            self.record = Record.start(board, red, '重放不一致')
            return self._search(board, red, cancelled)
        send('go perft 1')
        moves = []
        for line in p.stdout:
            if line.startswith('Nodes searched:'):
                break
            if re.match('[a-i][0-9][a-i][0-9]:', line):
                moves.append(line[:4])
        else:
            raise RuntimeError('引擎未响应')
        if any(board[index(m[2:])].lower() == 'k' for m in moves):
            raise ValueError('对方被将军，请切换行棋方')
        if not moves:
            return (), None, '黑方胜' if red else '红方胜'
        if getattr(self,'startup_timer',None):
            self.startup_timer.cancel()
        send('go infinite')
        done=Event()
        def guard():
            while not done.wait(.025):
                if cancelled() or self.finish.is_set():
                    try:
                        send('stop')
                    except (OSError,ValueError):
                        return
                    if not done.wait(1.0) and p.poll() is None:
                        logging.warning('stop 后引擎无响应，结束进程 %s',p.pid)
                        p.kill()
                    return
        monitor=Thread(target=guard,daemon=True)
        monitor.start()
        try:
            return self._result(p,red,moves)
        finally:
            done.set()
            monitor.join()

    def _result(self,p,red,moves):
        # 保存各深度的完整候选组，不能让第 3 条覆盖主线评分。
        groups = {}
        bounds = {}
        published = ()
        for line in p.stdout:
            if line.startswith('bestmove '):
                best = line.split()[1]
                if best in moves:
                    for depth in sorted(groups, reverse=True):
                        group = groups[depth]
                        if 1 not in group or group[1].move != best:
                            continue
                        if len({item.move for item in group.values()}) == min(self.lines,len(moves)):
                            break
                    else:
                        group = {}
                    if not group:
                        # 搜索被中断时只显示与最终 bestmove 对应的已知路线。
                        group = next(({1: g[1]} for g in reversed(groups.values())
                                      if 1 in g and g[1].move == best), {})
                    self.candidates = tuple(group[k] for k in sorted(group))
                    if not self.candidates:
                        # 搜索中断可能仅报告界限或最终着法，不套用其他着法的评分。
                        self.candidates = (bounds.get(best, Candidate((best,), '评分待定', None, 0, 0)),)
                    top = self.candidates[0]
                    self.cp, self.pv = top.cp, top.pv
                    self.depth = top.depth
                    self.elapsed = max(item.elapsed for item in self.candidates)
                    return moves, best, top.score
                break
            if line.startswith('info depth '):
                parsed = parse_candidate(line, red, moves)
                if parsed:
                    rank, item = parsed
                    if 'bound' in line:
                        bounds[item.move] = Candidate(item.pv, '评分待定', None, item.depth, item.elapsed)
                        continue
                    if 1 <= rank <= self.lines:
                        group = groups.setdefault(item.depth, {})
                        if rank == 1:
                            group.clear()
                        group[rank] = item
                        complete = len({x.move for x in group.values()}) == min(self.lines, len(moves))
                        # 第一条主线先显示，后续只发布同一深度的完整候选组。
                        if complete or (not published and rank == 1):
                            lines = tuple(group[k] for k in sorted(group))
                            if lines != published and (not published or item.depth >= published[0].depth):
                                published = lines
                                if self.on_update:
                                    self.on_update(self.record, moves, lines)
                                if self.snapshot and complete:
                                    self.finish.set()
        raise RuntimeError('引擎未返回合法走法')


def analyse(board, red):
    engine = Engine()
    try:
        return engine.search(board, red)[:2]
    finally:
        engine.close()

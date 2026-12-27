import sys
import logging
import os
from pathlib import Path
from assistant_xq import App, Reader, tk, Engine, initial

def main():
    root = tk.Tk()
    if sys.argv[1:] == ['--self-test']:
        root.withdraw()
        Reader()
        engine = Engine()
        try:
            moves, best, score = engine.search(initial, True)
        finally:
            engine.close()
        if not score or best not in moves:
            raise RuntimeError('Engine self-test failed')
        root.destroy()
        return
    logs = Path(os.environ['LOCALAPPDATA']) / 'XiangqiAssistant'
    logs.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=logs/'运行.log', encoding='utf8', level=logging.INFO,
                        format='%(asctime)s %(message)s')
    root.report_callback_exception = lambda *args: logging.error('界面异常', exc_info=args)
    App(root)
    root.mainloop()

if __name__ == '__main__':
    main()

@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\tcl8.6\init.tcl" set "TCL_LIBRARY=%CD%\.venv\tcl8.6"
if exist ".venv\tk8.6\tk.tcl" set "TK_LIBRARY=%CD%\.venv\tk8.6"
start "" ".venv\Scripts\pythonw.exe" "xiangqi\assistant_xq.py"

# 天天象棋助手

Windows x64 本地象棋分析工具，适用于微信电脑版「天天象棋」的木纹棋盘。棋盘识别和引擎计算均在本机完成，走棋由用户手动操作。

- 自动识别对局和残局，适配红黑翻转、窗口缩放及偏左棋盘。
- 使用皮卡鱼原生无限分析，实时更新走法箭头、搜索深度、局面评分及红胜、和棋、黑胜估计。可随时停止或继续分析。
- 按需展开前三候选，点击切换提示和预计路线，查看重复局面提示。
- 记录接入后双方的实际走法，检查棋谱连续性，支持本地推演、悔棋和重播。

## 启动

安装带 Tcl/Tk 的 Python 3.12，在本目录打开 PowerShell 运行以下命令。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe xiangqi\assistant_xq.py
```

如需离线练习，直接点「推演」。无限分析会持续占用 CPU，用完可点「停止分析」。请遵守所在平台的对局规则。详见[使用说明](xiangqi/使用说明.md)。

## 引擎与模型

本目录包含助手源码、Windows 引擎、[NNUE 权重](xiangqi/pikafish.nnue)和[棋子识别模板](xiangqi/features.npz)，无需另行下载模型。保留 `app` 和 `xiangqi` 的相对位置。

- 皮卡鱼引擎采用 [GPLv3](xiangqi/Copying.txt)。[对应版本源码及构建说明](https://github.com/official-pikafish/Pikafish/tree/Pikafish-2026-09-06)。
- 权重适用[单独许可](xiangqi/NNUE-License.md)，未经许可不得商用。仓库根目录的 MIT 许可不替代上述第三方许可。

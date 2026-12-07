@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0runtime\python.exe" (
    "%~dp0runtime\python.exe" kittYminesweeper_for_wxz.py
    goto :done
)

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if not errorlevel 1 (
    python kittYminesweeper_for_wxz.py
    goto :done
)

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if not errorlevel 1 (
    py -3 kittYminesweeper_for_wxz.py
    goto :done
)

echo 未检测到可用的 Python 3.8+ 运行环境。
echo 请下载包含 runtime 的完整压缩包，或安装 Python 3 后重试（无需安装任何第三方库）。
pause
exit /b 1

:done
if errorlevel 1 pause

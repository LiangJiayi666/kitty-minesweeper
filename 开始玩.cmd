@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0runtime\python.exe" goto use_runtime

where python >nul 2>nul
if errorlevel 1 goto try_py
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if errorlevel 1 goto try_py
python kittYminesweeper_for_wxz.py %*
goto done

:try_py
where py >nul 2>nul
if errorlevel 1 goto missing
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul
if errorlevel 1 goto missing
py -3 kittYminesweeper_for_wxz.py %*
goto done

:use_runtime
"%~dp0runtime\python.exe" kittYminesweeper_for_wxz.py %*
goto done

:missing
echo Python 3.8+ was not found on this computer.
echo Please use the full zip package with the runtime folder, or install Python 3.
pause
exit /b 1

:done
if errorlevel 1 pause
